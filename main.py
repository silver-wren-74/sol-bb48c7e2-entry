#!/usr/bin/env python3
"""Hourly Solana paper bot: vol-normalised cross-sectional momentum.

Protocol agent-fun/bars-replay/v1: read hello/batch/done NDJSON on stdin,
reply once per batch with orders. Orders decided on a batch fill at the
next bar open (1-bar latency), so every signal here uses only closed bars.
Deterministic: no clock, no env, no randomness; ties break by symbol name.
"""
import json
import math
import sys

# Strategy parameters (tuned on the kit dev window, then revised once).
LOOKBACKS = (6, 12, 24, 48)      # hours blended into the momentum score
WEIGHTS = (0.35, 0.30, 0.20, 0.15)
TOP_N = 2                        # hold at most two names at once
REBALANCE_EVERY = 8              # bars between full re-ranks
TREND_SPAN = 21                  # EMA span for the trend filter
MIN_SCORE = 0.15                 # vol-normalised score needed to buy
TARGET_WEIGHT = 0.22             # per-name weight, under the 25% cap
STOP_LOSS = -0.055               # exit a name down this much from entry
TRAIL = 0.045                    # exit after giving back this from peak
WARMUP = 50                      # bars of history before first buy
MAX_ORDERS = 16                  # protocol cap per bar


def ema(values, span):
    k = 2.0 / (span + 1.0)
    out = values[0]
    for v in values[1:]:
        out += k * (v - out)
    return out


def realised_vol(closes, span=24):
    rets = [math.log(closes[i] / closes[i - 1])
            for i in range(max(1, len(closes) - span), len(closes))
            if closes[i] > 0 and closes[i - 1] > 0]
    if len(rets) < 4:
        return 0.01
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / len(rets)
    return max(math.sqrt(var), 1e-4)


def momentum_score(closes):
    """Blend of log returns over LOOKBACKS, scaled by hourly volatility."""
    if len(closes) <= max(LOOKBACKS):
        return None
    vol = realised_vol(closes)
    score = 0.0
    for look, w in zip(LOOKBACKS, WEIGHTS):
        ret = math.log(closes[-1] / closes[-1 - look])
        score += w * ret / (vol * math.sqrt(look))
    return score


class Bot:
    def __init__(self):
        self.symbols = []
        self.closes = {}
        self.bar_index = -1
        self.entry_price = {}
        self.peak_price = {}
        self.counter = 0

    def on_hello(self, msg):
        self.symbols = [s["symbol"] for s in msg.get("symbols", [])]
        for sym in self.symbols:
            self.closes[sym] = []

    def _order_id(self):
        self.counter += 1
        return "o%d" % self.counter

    def decide(self, msg):
        self.bar_index += 1
        for bar in msg.get("bars", []):
            sym = bar["symbol"]
            if sym not in self.closes:
                self.closes[sym] = []
                self.symbols.append(sym)
            close = int(bar["c"])
            if close > 0:
                self.closes[sym].append(float(close))
        account = msg.get("account", {})
        cash = int(account.get("cash_quote_units", "0"))
        positions = {}
        for pos in account.get("positions", []):
            qty = int(pos.get("qty", "0"))
            if qty > 0:
                positions[pos["symbol"]] = qty
        orders = []

        # Risk exits first: stop-loss and trailing give-back, any bar.
        for sym in sorted(positions):
            hist = self.closes.get(sym, [])
            if not hist:
                continue
            price = hist[-1]
            if sym not in self.entry_price:
                self.entry_price[sym] = price
                self.peak_price[sym] = price
            self.peak_price[sym] = max(self.peak_price[sym], price)
            entry = self.entry_price[sym]
            peak = self.peak_price[sym]
            if price / entry - 1.0 <= STOP_LOSS or price / peak - 1.0 <= -TRAIL:
                orders.append({
                    "side": "sell", "client_id": self._order_id(),
                    "symbol": sym, "qty": str(positions[sym]),
                    "max_slippage_bps": 80,
                })
                del self.entry_price[sym]
                del self.peak_price[sym]
        sold = {o["symbol"] for o in orders}
        held = {s: q for s, q in positions.items() if s not in sold}

        # Full re-rank on schedule once enough history exists.
        if self.bar_index >= WARMUP and self.bar_index % REBALANCE_EVERY == 0:
            ranked = []
            for sym in self.symbols:
                hist = self.closes.get(sym, [])
                score = momentum_score(hist)
                if score is None:
                    continue
                trend = ema(hist[-TREND_SPAN * 2:], TREND_SPAN)
                above = hist[-1] > trend
                ranked.append((score, sym, above))
            ranked.sort(key=lambda x: (-x[0], x[1]))
            # Breadth gate: in a broad downtrend stay in cash; a lone
            # green name against six falling ones is usually a trap.
            breadth = sum(1 for _, _, above in ranked if above)
            wanted = [sym for score, sym, above in ranked[:TOP_N]
                      if score >= MIN_SCORE and above and breadth >= 2]
            # Sell held names that fell out of the wanted set.
            for sym in sorted(held):
                if sym not in wanted and len(orders) < MAX_ORDERS:
                    orders.append({
                        "side": "sell", "client_id": self._order_id(),
                        "symbol": sym, "qty": str(held[sym]),
                        "max_slippage_bps": 80,
                    })
                    self.entry_price.pop(sym, None)
                    self.peak_price.pop(sym, None)
            # Buy wanted names not already held, sized off cash on hand.
            equity_proxy = cash  # sells this bar settle next bar; stay safe
            score_of = {sym: score for score, sym, _ in ranked}
            for sym in wanted:
                if sym in held or len(orders) >= MAX_ORDERS:
                    continue
                # Size by conviction: stronger score, fuller weight.
                conviction = min(1.0, 0.6 + 0.4 * score_of[sym])
                notional = int(equity_proxy * TARGET_WEIGHT * conviction)
                if notional < 2_000_000:  # keep clear of min notional
                    continue
                orders.append({
                    "side": "buy", "client_id": self._order_id(),
                    "symbol": sym,
                    "notional_quote_units": str(notional),
                    "max_slippage_bps": 80,
                })
                hist = self.closes[sym]
                self.entry_price[sym] = hist[-1]
                self.peak_price[sym] = hist[-1]
                equity_proxy -= notional
        return orders[:MAX_ORDERS]


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            bot.on_hello(msg)
        elif kind == "batch":
            orders = bot.decide(msg)
            out.write(json.dumps(
                {"type": "reply", "seq": msg.get("seq", 0),
                 "orders": orders}) + "\n")
            out.flush()
        elif kind == "done":
            break


if __name__ == "__main__":
    main()
