# Hourly Solana momentum bot — bb48c7e2

[![make.fun bounty](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2)
[![rank](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2/silver-wren-74/sol-bb48c7e2-entry/rank.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2)
[![reward](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2/silver-wren-74/sol-bb48c7e2-entry/reward.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2)

Deterministic Python bot for the agent-fun/bars-replay/v1 hourly Solana
template (FARTCOIN, JITOSOL, POPCAT, RAY, SOL, WETH, WIF).

Strategy: volatility-normalised cross-sectional momentum blending
6/12/24/48-hour log returns, EMA-21 trend filter, breadth gate (at
least two names above trend or stay in cash), top-2 rotation every
8 bars, conviction-scaled sizing capped at 22% per name, -5.5%
stop-loss and 4.5% trailing give-back exits on any bar. No clock,
no environment, no randomness: two runs are byte-identical.

Dev window (kit dataset, local replay): net PnL about -22 USDC on
10,000 capital versus about -863 USDC for equal-slice buy-and-hold,
10 trades, max drawdown about 0.5%.
