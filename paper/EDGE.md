# Opening gap reversal research

This is an offline, one-trade-per-day experiment for comparing baskets of NSE stocks. It cannot place an order, change a plan or lift an emergency stop. A successful historical replay does not qualify a strategy for deployment.

## Why change the hypothesis?

The [opening range study](VOLUME.md) showed that a high percentage of small wins could hide losses many times larger. Its 10% range target won 85.31% of trades and averaged −15.87 basis points (bp) after simulated costs. The alternative here tests whether heavy trading in the first five minutes, accompanied by a reversal of the overnight move, identifies a price move that continues intraday. It keeps the stop close to the observed opening action and removes the profit cap. The analysis cannot establish the market participants' motives.

### Reproducible rules

1. For each stock, measure the gap from the previous observed regular session’s final five-minute candle close to today’s 09:15 IST open. This proxy can differ from the official NSE closing price. Require an absolute move strictly above 1% and strictly below 10%. The upper bound removes some extreme moves, including possible price adjustments.
2. Only use 09:15–09:20 once complete. If price gapped down, require a green candle and simulate long. If price gapped up, require a red candle and simulate short. Do not require a full gap fill. Ignore flat candles.
3. Divide that candle’s volume by the median first-candle volume of the same stock’s preceding 20 complete sessions. The primary rule requires at least 2×. The stricter comparison requires at least 4×. Choose the largest relative volume in the eligible basket. Break ties by ascending symbol. No replacement if the selected trade cannot be evaluated.
4. Simulate one share at the following bar’s opening price at 09:20. A delayed replay waits until 09:25 with the original signal and stop. The long stop is the signal low. The short stop is the signal high. Exit on a touch, using a worse observed opening price if it has already crossed the stop. Otherwise exit at the 15:15 bar open. Do not add a target, average down, re-enter or carry overnight.
5. One trade at most across each whole basket per rule and date. Baskets and rules are separate comparisons. Do not add their returns. No capital, exposure, daily loss or stale quote threshold is inferred.

### Execution and uncertainty

All fees, spread and slippage are hypothetical. Per side, the base model charges 4 bp fees, 1 bp half-spread and 2 bp adverse slippage. Stress doubles each component. The low case uses 2, 1 and 1 bp respectively. Zero removes them. Each fill and fee is rounded adversely to the paise. No fixed charge, market depth, partial fills, exchange tick table, borrow availability, circuits, taxes beyond the fee proxy or trading impact is modeled. Actual broker charges vary with order size and time. Consult [Upstox pricing](https://upstox.com/brokerage-charges/) before a new simulation.

A win requires strictly positive net P&L. Net bp = 10,000 times net one-share P&L divided by executed entry price. Profit factor divides the sum of positive net bp by the absolute sum of negative net bp. Drawdown uses the cumulative sum of per-trade bp at constant notional. This is not account drawdown, annual return or an investable equity curve.

Intervals use 1,000 circular block resamples of ten dates each, keeping nontrade dates in the sampling calendar. They estimate uncertainty in average bp per trade. The resamples cannot account for strategy search, changes in trading conditions, sample selection or systematic data errors. The sensitivity that removes the best five trades is a concentration diagnostic. It does not prescribe skipping these trades. Excluding one stock in the summary drops its trades without reranking other stocks.

### What was selected

The original ten stocks had already been used to evaluate the opening range rules. Exploratory screening on their pre-2019 dates compared reversal, continuation, gap and extreme-move setups over 5, 15 and 30 minutes, with direction and volume variants. The screen used approximate trading costs. The final replay below uses the exact paise rules. This is a multiple-comparison study. No result on the discovery group is a blind test.

Before evaluating the new rules after 2018 or on other stocks, the five-minute reversal, 2× threshold, 4× variant, no minimum volume and a 4× momentum comparison were fixed. The original 2× rule failed its stress and uncertainty tests in the first replication. A separate 30-stock group was checked next. A price-only control was added after the first replication. Later, another source allowed a time check on stocks with newer listings. The 4× variant was chosen for the final separate stock test after examining the earlier comparisons. Do not treat all tests as independent. The stock groups within each era share market dates.

## Comparison

These are completed simulations. Each value is an average per trade. Late uses the base cost assumption with entry delayed by a full five-minute bar.

| Basket and evaluation window | Volume | Wins / trades | Net bp | 95% interval, bp | Stress bp | Late bp |
|---|---:|---:|---:|---:|---:|---:|
| Discovery, Mar 2015–Dec 2018 | 2× | 79 / 167 | +33.20 | +8.92 to +57.13 | +19.20 | +32.14 |
| Discovery, Mar 2015–Dec 2018 | 4× | 45 / 82 | +52.13 | +14.58 to +94.25 | +38.13 | +49.88 |
| Discovery, Jan 2019–Feb 2022 | 2× | 66 / 141 | +35.97 | +9.16 to +62.21 | +21.99 | +36.34 |
| Discovery, Jan 2019–Feb 2022 | 4× | 30 / 59 | +41.04 | −0.58 to +83.98 | +27.05 | +46.64 |
| Replication, Jan 2019–Feb 2022 | 2× | 61 / 154 | +12.71 | −12.30 to +37.67 | −1.27 | +14.63 |
| Replication, Jan 2019–Feb 2022 | 4× | 23 / 65 | +26.49 | −18.60 to +77.36 | +12.48 | +36.48 |
| Confirmation, Jan 2019–Feb 2022 | 2× | 176 / 372 | +37.58 | +17.58 to +58.87 | +23.58 | +23.41 |
| Confirmation, Jan 2019–Feb 2022 | 4× | 88 / 176 | +38.94 | +6.83 to +70.38 | +24.97 | +24.14 |
| Recent, Jan 2023–Dec 2025 | 2× | 82 / 185 | +7.87 | −21.54 to +36.29 | −6.09 | −0.68 |
| Recent, Jan 2023–Dec 2025 | 4× | 42 / 91 | +30.27 | −14.15 to +77.83 | +16.32 | +30.99 |
| Holdout, Jan 2023–Dec 2025 | 2× | 95 / 198 | +15.60 | −10.58 to +40.77 | +1.59 | +2.03 |
| Holdout, Jan 2023–Dec 2025 | 4× | 53 / 112 | −1.86 | −37.20 to +32.07 | −15.91 | −9.02 |

**Decision.** Retain the 2× reversal as an offline research candidate. It had positive average base results in each later basket, but stress losses in the replication and recent baskets and intervals covering zero in both newer baskets. The 4× alternative failed the last test. Neither meets the original 80% win objective or establishes dependable profits.

The 2× holdout averaged +182.77 bp per winner and −138.58 bp per loser. Its profit factor was 1.216. The largest loss was 457.32 bp. Removing the five best trades left +0.87 bp per trade. Three trades had missing bars while open. Excluding those left +14.63 bp. The 2025 result alone was −0.65 bp across 92 trades. On the earlier recent basket, the 4× rule averaged +30.27 bp but only +3.22 after removing its best five. The 4× holdout earned +12.53 before friction and lost 1.86 after it. The holdout files contained 69,569 identical duplicate minute rows and 342 rejected stock dates.

### Combining both newer groups

This is an exploratory rerun with **one stock per day across all 22**, using the same dates after inspecting the separate baskets. With 2× volume it won 148 of 309 trades (47.90%). The average was +13.91 bp with a 95% interval from −7.93 to +34.74. At doubled costs it was −0.08 bp and at a five-minute delay +4.61 bp. In 2025 it lost 11.88 bp per trade. A 4× minimum averaged +11.89 bp across 178 trades. The price-only control averaged +16.14 bp on 526 completed trades with two unresolved outcomes. The tests do not demonstrate that a volume threshold by itself improves profitability across universes.

### Another way to reuse the old strategy

The second experiment uses the same gap and 2× volume conditions at 09:20 to select one stock. It then waits for the [original breakout](ORB.md) on that stock. Direction is set by the first qualifying breakout on either side, even when it differs from the opening candle. The stop, target, cutoff and time exit are unchanged. The comparison requires complete sessions and is vulnerable to selection by later missing bars. No replacement is chosen for an incomplete day or absent breakout.

In the two newer groups combined, the original independent runs won 3,721 of 8,140 trades (45.71%) and averaged −10.28 bp. The average win was 124.42 bp versus an average loss of 123.71 bp. With nearly equal gains and losses, fewer than half the entries won. Only 1,416 hit target. Stops accounted for 2,022 exits and the time limit for 4,702. The independent runs can overlap, so this is a per-trade diagnostic.

The screened version won 103 of 197 (52.28%), averaged +24.74 bp with a 95% interval of −2.16 to +50.67, and averaged +10.05 bp at doubled costs. A five-minute delay returned +29.58 bp and omitting the five best trades left +11.58 bp. The largest loss was 753.68 bp. Four selected days had incomplete prices and 108 had no breakout. The separate recent and holdout baskets averaged +16.62 and +19.08 bp. The discovery and replication groups in 2019–2022 averaged +15.54 and +17.25 bp. The 30-stock confirmation group **lost 21.35 bp** over 274 trades. The screen was proposed after looking at overlapping results. No fresh holdout remains for that combination.

    .venv/bin/python -m paper.edge_benchmark --start 2023-01-01 --unrestricted --save \
      /private/recent/*.csv /private/holdout/*.csv

For the combined reversal test run the main study with both sets of files in the --recent argument and omit --holdout. The benchmark command optionally writes .paper/benchmark-report.json. Running studies without --save leaves the previous dashboard in place.


### Controls on the later samples

| Basket | Largest absolute gap, no volume ranking | Ranked by volume, no minimum | Reversal 2× | Reversal 4× | Momentum 4× |
|---|---:|---:|---:|---:|---:|
| Discovery | +15.88 | +18.53 | +35.97 | +41.04 | +23.27 |
| Replication | −2.93 | +2.80 | +12.71 | +26.49 | −6.01 |
| Confirmation | +22.93 | +26.07 | +37.58 | +38.94 | +10.24 |
| Recent | +19.50 | +12.66 | +7.87 | +30.27 | +11.67 |
| Holdout | +4.80 | +1.00 | +15.60 | −1.86 | −51.65 |

All entries are base net bp per completed trade. Momentum follows an opening candle with a body at least 1% of the opening price and relative volume at least 4×, with no gap reversal requirement. It retains the 10% gap exclusion. The two first columns keep the original reversal signal but vary how the daily winner is picked. The 4× filter trades less often. For instance, in the 30-stock confirmation the 4× rule earned +8.83 bp per observed date counting idle dates as zero, versus +18.01 for 2×. A higher average per trade need not produce higher total profit.

### Data coverage and limitations

- [Five-minute archive](https://github.com/prs-n/NSE-Data/tree/e723202079be043204d4f92e41dca562a892a97e/NSE%20Historical%20Data/2015%20to%202021/5minute_data) covers February 2, 2015 through February 18, 2022. Older confirmation dates run from January 1, 2019 without the separate 2021 exclusion used by the previous breakout study. Dates were shared across names and some had previously been inspected. Results for the two strategies do not represent a matched portfolio comparison.
- [Minute archive](https://github.com/rahulkanadia/IndianMarkets_DataBackfill/tree/af4d583e9bc0b5d7567b33bd5ec575cee5cbae3a) uses a different source and universe, including recent listings. Only bars from 2023 onward count toward the newer comparisons. Coverage starts at different times. Some tickers with larger files could not be fetched. In the first recent basket, BHARTIHEXA, NETWEB and BIKAJI replaced unavailable DELHIVERY, LICI and AWL before performance evaluation. The data conversion consolidated 77,095 exact duplicate minute records and excluded 314 stock dates with conflicts or invalid records before aggregation for that basket. No data from 2026 was evaluated.
- Neither source is a verified broker fill log. Timestamps are treated as bar starts in India. In the minute archive a naive date is interpreted as IST. Only blocks with all five minutes and positive combined volume are kept. The older CSV archive is read in paise. The CSV reader rejects corrupt dates including duplicate five-minute bars. Insufficient information, corporate actions, adjusted prices and the difference between last traded and official closing prices can create artificial gaps.
- Volume lookbacks require 20 complete 75-bar sessions. Prices from missing sessions are never filled forward over another stock's observed session. There is no official exchange calendar. If an entire date is absent for every stock, it can be missed. The reader keeps partial sessions for trade selection and flags gaps in the holding period. Dropping corrupt or conflicting dates can itself produce selection bias.
- Missing entries or exits stay unresolved. In 2019–2022, discovery had two unresolved 2× signals and one unresolved 4× signal. Both confirmation thresholds missed two outcomes, on September 23, 2019 and February 24, 2021. Assigning an illustrative −500 bp to each of the latter two leaves +34.70 bp for 2× and +32.88 bp for 4×. This sensitivity is neither a worst case nor an operational loss limit.
- The handpicked symbols are subject to survivorship and liquidity selection. Short trades may be infeasible at the shown price. A single five-minute bar cannot establish market depth, fills at the next open, availability of shorting, a bounded stop loss or compliance with a broker's intraday cutoff. No live suitability, fee accuracy, financial return or regulatory clearance follows from these results.

## Reproduce privately

Each basket directory holds one file named TICKER.csv per stock. Use date, open, high, low, close, volume with IST time or explicit offsets. Broker files may instead contain datetime and symbol. Keep the same symbol identity across all files. Do not redistribute raw data.

| Folder | Symbols |
|---|---|
| discovery | HDFCBANK ICICIBANK INFY ITC LT MARUTI RELIANCE SBIN SUNPHARMA TCS |
| replication | ASIANPAINT AXISBANK BAJFINANCE BHARTIARTL DRREDDY HINDUNILVR KOTAKBANK ONGC TATASTEEL WIPRO |
| confirmation | ADANIPORTS APOLLOHOSP BAJAJ-AUTO BAJAJFINSV BPCL BRITANNIA CIPLA COALINDIA DIVISLAB EICHERMOT GAIL GRASIM HCLTECH HDFC HEROMOTOCO HINDALCO INDUSINDBK IOC JSWSTEEL LUPIN NESTLEIND NTPC POWERGRID TATACONSUM TATAMOTORS TECHM TITAN ULTRACEMCO UPL VEDL |
| recent | BHARTIHEXA BIKAJI IREDA JIOFIN JSWINFRA KFINTECH MANKIND MEDANTA NETWEB TATATECH |
| holdout | AADHARHFC ACI CELLO CONCORDBIO DOMS EMCURE FIVESTAR GODIGIT HONASA INOXINDIA RRKABEL SBFC |

For the two newer directories, convert the original minute files separately. Use a current, trusted installation of PyArrow in a research environment. The study, dashboard, unit tests and paper service need no PyArrow dependency. The converter creates new files and refuses to overwrite existing ones.

    python -m paper.edge_data /private/minute/recent/*.parquet --output /private/recent
    python -m paper.edge_data /private/minute/holdout/*.parquet --output /private/holdout
    .venv/bin/python -m unittest -q
    .venv/bin/python -m paper.edge --split 2019-01-01 --recent-split 2023-01-01 \
      --discovery /private/discovery/*.csv --replication /private/replication/*.csv \
      --confirmation /private/confirmation/*.csv --recent /private/recent/*.csv \
      --holdout /private/holdout/*.csv --save

The last three baskets are optional. Omit --save to print the report without writing local state. With --save the study atomically replaces each of .paper/edge-report.json and .paper/edge-trades.json for local inspection. The dashboard reads the aggregate file. There is no trade path from that report to the paper worker. Never commit market files, credentials, alerts or the private ledger.

Before any operational decision, use an independently sourced forward sample of the intended universe, verify the broker’s actual pricing, stop behavior and short eligibility, and test with timestamped executable quotes. Keep the strategy fixed during that evaluation. Any new threshold or direction requires a new untouched sample. Paper activation and all limits require separate explicit approval.
