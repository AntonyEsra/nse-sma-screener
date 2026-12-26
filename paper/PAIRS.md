# Intraday pairs research

Run `.venv/bin/python -m paper.pairs` on the existing Phase 3 cache. The only output file is private .paper/pairs.json. No broker calls, order settings or live recommendations. Rows include reference prices a.price and b.price, predicted moves in basis points and actual moves. Multiply each reference price by one plus the predicted move divided by 10,000 to recover its predicted price.

## Specification

Study HDFCBANK/ICICIBANK, TCS/INFY, ONGC/GAIL and TATASTEEL/JSWSTEEL. At 10:15 IST regress log A on log B with an intercept using the previous 120 valid paired first-hour closes. Compute the current residual in training standard deviations. Skip nonpositive hedge ratios. Use a two-sided threshold of two standard deviations. Buy the relatively cheap leg and short the other in absolute notional proportions 1 to beta for A and B. Select at most one pair per variant per session, highest absolute deviation first. Hold fixed weights from the 10:20 open to 14:45 open. Missing fills remain unresolved.

Use an Engle–Granger residual ADF with one lag, no residual intercept and [MacKinnon 2010 Table II](https://ageconsearch.umn.edu/record/273723/files/qed_wp_1227.pdf) 5% critical value for two series with a first-stage constant. Estimate half-life in sessions from residual AR(1) for 0 < rho < 1. Cointegration filter requires both the critical value test and a finite half-life. These overlapping rolling diagnostics assume integrated prices and do not establish a permanent relationship. There is no correction for multiple comparisons.

* Pattern requires the long to recover above its first half-hour low after breaking below it, or the short to fall back below its first half-hour high after breaking above it.
* Volume requires either first-hour volume to reach 1.5 times its preceding 20-session median.
* Trend requires the last half-hour hedge-adjusted log return to point toward convergence.
* Combined requires all three. Confirmed also requires cointegration and the forecast filter.

## Forecast and costs

Fit a separate standardized ridge model for each leg with penalty 20, monthly, on up to 252 preceding paired observations with at least 100 targets. Predict 10:15 reference to 14:45 open return. Features include spread deviation, both first-hour moves, last half-hour move, opening-range breakouts and reversals, log relative volume, 20-session momentum and a volume/return interaction. Direction accuracy counts strictly correct signs. Compare mean absolute error to an unchanged price. Forecast filter requires the predicted gross hedged move above 14 bp. Signals use no execution or exit prices. The forecast horizon begins five minutes before simulated fills.

Per leg per side assume 4 bp fees, 1 bp half-spread and 2 bp slippage. Four executions cost 14 bp of combined entry notional. Separately double costs or delay both entries to 10:25. Results omit lot rounding, fixed minimum fees, asymmetric fills, short availability and margin. Short eligibility is unverified. No additional price stop is modeled. Historical data and periods were explored previously. The 2025–26 comparison is retrospective. Warmup can exclude dates, no new data are fetched, and simulated profits are not guaranteed.
