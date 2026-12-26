# Offline intraday cross-sectional study

From the repository root run `.venv/bin/python -m paper.cross_section`, then `.venv/bin/python -m paper.gap_timing`. These only read the Phase 3 and original Upstox caches and save private .paper/cross-section.json and .paper/timing.json. No broker connection or changes to worker settings.

## Ranking

Use the first six completed candles through 09:45 IST. Require 20 preceding opening windows per name, the preceding 15:10 candle close as a proxy for the prior session closing price, and at least 18 prior matched intraday intervals. Exclude opening gaps above 10% in magnitude. Require all five names in each included group and at least 20 eligible stocks overall. Select one stock or one equal-notional pair within the same group per variant, using only information available before a 09:50 entry. Exit at 14:45. Outcomes without both fills remain unknown. Delay sensitivity enters at 09:55.

* Momentum follows the largest absolute opening return divided by trailing opening volatility with a 10 bp denominator floor. Reversal opposes it.
* Periodicity follows the most extreme mean divided by volatility for prior 09:50 to 14:45 returns. Inspired by [Heston, Korajczyk and Sadka](https://www.kellogg.northwestern.edu/academics-research/research/detail/2010/intraday-patterns-in-the-cross-section-of-stock-returns/). This is a different interval and market.
* Gap fade opposes the largest volatility-scaled gap already reversing with at least 1.5 times median volume.
* Pressure uses signed candle volume divided by total volume times relative volume capped at five. Require agreement with the opening move. This is a proxy, not actual order flow.
* Regime requires at least a 30 bp Nifty move, aligned opening direction and 15-minute range breakout, and at least 1.5 times volume.
* Pair trend and reversal take opposite sides of the widest within-group peer-relative opening spread.
* Ensemble averages all 55 two-feature interactions of discretized opening momentum, gap, relative volume, signed volume, close location, chart breakout, periodicity, Nifty return, relative traded value, sector residual and peer return. Each cell shrinks toward the pooled training mean with 50 pseudo-observations. Train every January using prior years only with training responses clipped to ±500 bp. Evaluation uses actual uncapped returns. Follow the largest absolute prediction or use the largest within-sector prediction difference.

2022 initializes the model. Rank by 2023–24 net mean requiring 100 completed trades. The highest rank is a diagnostic even if negative. Review 2025–26 separately. The intervals resample calendar months containing trades with replacement 5,000 times. They omit model search uncertainty.

## Exploratory timing comparison

After reviewing the first study, test a related alternative. Use 09:15 open versus the previous 15:10 bar close, absolute gap from 1% inclusive to 10% exclusive. Require the 09:15 candle to move against the gap with at least twice median opening volume over 20 prior observed dates. Pick highest relative volume, then reverse the gap. Compare 09:25 to 09:50 entry on identical picks, exit 14:45. Repeat on the separate original 22-stock basket for 2026. This is not a pure time change from the first study. The matched control inside the second study isolates timing.

Simulated friction is 4 bp fees, 1 bp half spread and 2 bp slippage per side per leg, 14 bp total on combined gross entry exposure. Stress doubles friction or delays entry five minutes. No additional price stop. Short availability, margin, actual fills, auctions, corporate actions and fixed charges are unverified. The observed calendar can miss entire dates. All windows have been researched before, variants overlap and none constitutes independent forward trading evidence.
