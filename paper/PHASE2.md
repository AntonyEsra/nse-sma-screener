# Five intraday research screens

Run `.venv/bin/python -m paper.phase2` after the local Upstox history download. This module never calls the paper worker, sends an order or sets capital. Private results are in .paper/phase2-broker.json including signal rows, unknown outcomes and diagnostics.

Use `--fetch-nifty` for a separate Nifty 50 replay via the read-only Upstox history endpoint with the existing local credential. Check .paper/phase2-nifty.json and missing_index. A failed fetch does not refresh old results. Without this option the benchmark is the median eligible stock return, including the evaluated stock. It is not Nifty.

Optional `--archives` expects the converted check and confirm CSV directories in ../work for the 2019 to February 2022 public study and recent and holdout for 2023 to 2025. See EDGE.md for archive limitations. Symbols, dates and providers differ. All periods were previously inspected. Treat these as exploratory historical comparisons, never as a fresh prospective sample.

## Research assumptions

At 09:45 IST, require six valid five-minute bars from 09:15 and the same six slots on the preceding 20 observed dates. Use the union of stock dates as a calendar. Missing whole-market dates may escape detection. Only opening data is used for eligibility. This does not change the earlier strategy's full-day validity rule. Require positive first 15-minute range. Relative volume divides first half-hour volume by its prior 20-session median. Skip dates with fewer than five eligible names. full_filtered also requires the entire basket. No independent liquidity or depth guarantee.

Each rule separately chooses one qualifying stock with highest relative volume, alphabetic tie break. Long conditions below are mirrored for shorts. VWAP uses volume-weighted bar typical prices.

* VWAP reversion requires VWAP at least 0.5% above price and declining volume across the last three bars.
* Breakout requires a fresh close above the first 15-minute high and at least 1.5 times volume.
* Failed breakout requires a close below the first range in bar four or five and a final close inside with at least 1.5 times volume.
* Relative strength requires a positive move at least 50 bp ahead of the benchmark, price above VWAP and at least 1.5 times volume.
* Pullback requires a gain of at least 0.5% by bar four, a lower close on lower volume then a close above bar four on rising volume.

Filtered results veto median absolute moves of at least 1%. Otherwise a benchmark move of at least 30 bp in magnitude defines trend. Only aligned breakout, relative strength and pullback signals qualify in trend. Only VWAP and failed breakouts qualify in range. The veto follows selection without replacement.

Next bar open, opposite 15-minute boundary stop, 1.5 range target, 15:15 open exit. Stop first for ambiguous touches, adverse gaps at open, favorable gaps capped at target. Entry already beyond stop incurs an immediate round trip. This can penalize reversal rules severely. Missing or zero-volume bars before resolution leave an unknown outcome excluded from means. No synthetic auction fills. A positive bar volume cannot establish actual execution. Simulated fees 4 bp, half spread 1 bp and slippage 2 bp per side on entry notional. Separate tests double total costs or delay entry five minutes. No portfolio sizing, compounding or trading authorization. Reported PF divides net gains by absolute net losses. Do not select a winner based on these overlapping screens.
