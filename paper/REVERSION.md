# Short-term reversal study

Run `.venv/bin/python -m paper.reversion` after the Phase 3 cache is complete. Private output is .paper/reversion.json. There is no order transport or worker integration.

The [published two-period RSI setup](https://www.thedtterminal.com/academy/strategies/rsi2_mean_reversion) motivates an adaptation. No verified X post is required to run it. Compare a sector-relative alternative under identical assumptions.

Use Phase 4's 09:15–15:15 IST daily proxy and 30-stock groups. Require 200 session closes without missing dates or a greater than 13% overnight discontinuity, complete most recent 21 sessions, and price above the 200-session mean. Older partial sessions use the last available price. Choose the most extreme qualifying stock with alphabetical ties.

* RSI uses Wilder smoothing initialized from the first two changes in the rolling window. Buy if RSI(2) is at most 5.
* Sector Z subtracts the median of four sector peers' daily returns from the stock return. Buy on a residual at least two sample standard deviations below the mean of 60 preceding residuals.
* Volume variants require current volume at least 1.5 times the median of 20 prior sessions before ranking.

Simulate a single long at the next session's 09:20 open. Exit at 09:20 following the first close above the five-session mean or after five overnight intervals, whichever is earlier. No price stop in this research model. Unknown fills or discontinuous holdings are excluded and counted. End-of-file positions without a scheduled exit are omitted. Overlapping variants cannot be combined.

Report basis points per completed trade after 40 bp hypothetical round trip (30 fees and taxes, 4 spread, 6 slippage), 80 bp stress and separate 09:35 fills. The Nifty comparator is gross over the same base timestamps. Bootstrap intervals resample completed trades independently and do not capture serial dependence or model selection. Early exits before 2025 and signals from 2025 onward form contrasting windows. Trades spanning the boundary only enter full results. These dates and stocks have been studied previously. Results are retrospective and subject to selection bias, corporate actions, omitted dividends and execution uncertainty.
