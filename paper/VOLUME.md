# Relative volume study and optional paper profile

The volume study is offline. The only new profile accepted by the paper worker is `orb_volume_v1`. It requires a separate, explicit approval and keeps the original stop and 1.5× range target. Smaller targets and the payoff check are experiments inside the historical replay. No profile can route real orders.

## Hypothesis

A single price close outside the range can reflect temporary demand. Look for unusually high participation in the first 15 minutes and continued participation when price crosses the range. Compare each stock with itself at matching times to account for the pattern of activity during the day. A US study of [opening range breakouts and relative volume](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4729284) motivated this test. Its US results cannot establish an edge for Indian stocks.

The bot checks only the first qualifying [opening range breakout](ORB.md). Use the prior 20 complete sessions of the same instrument, excluding today.

1. Total volume from 09:15 through 09:29:59 IST must reach **2×** the median of the previous 20 opening totals.
2. Breakout volume must reach **1×** the median volume of the corresponding five-minute slot. For a 09:50 close, compare 09:45–09:50 volumes.
3. The 09:30 close must exceed the 09:15 open for longs or be below it for shorts. Skip a flat opening and skip the whole day if the first breakout fails.
4. Use the next observed eligible quote, the opposite range boundary for the stop, a target 1.5 times the opening width from entry and the 15:15 exit. Enforce the approved emergency, freshness, cash, quantity and daily loss controls.

The worker requests the 20 earlier sessions using read-only broker data. It refuses missing, duplicated or invalid reference bars and partial volume. Once a position exists, the restart path evaluates its exit using fresh quotes without waiting for volume history. Any missed session exit requires manual review.

## Reproduce the study

Use private five-minute CSVs from [the historical NSE research archive](https://github.com/prs-n/NSE-Data/tree/e723202079be043204d4f92e41dca562a892a97e/NSE%20Historical%20Data/2015%20to%202021/5minute_data), or use the broker history importer in the ORB guide. The archive format has date, open, high, low, close, volume and uses the CSV filename as the ticker. The broker format has datetime and symbol. Each file must describe one stock. Use IST or explicit time offsets, prices in rupees and positive bar volume. Do not redistribute exchange data without permission.

    .venv/bin/python -m unittest -v test_screener test_paper test_orb test_volume
    .venv/bin/python -m paper.volume_study /path/to/private/candles/*.csv --split 2019-01-01 --omit 2021-05-01 2021-08-31 --save

Use --until 2018-12-31 for development only. Without --save, the command writes JSON to standard output. With --save, it also replaces .paper/volume-report.json and .paper/volume-trades.json, and the dashboard shows the latest comparison. These research files never change an approval, token, ledger or kill switch. Each simulation uses the same price path and the [cost cases](ORB.md). All fills are hypothetical. A win means net profit strictly above zero. One basis point (bp) is 0.01% of entry value. The table pools individual stock trades with equal weight. Stocks can trade simultaneously in independent runs. This is not the return of a single portfolio.

## Validation design

Data spans February 2015 through February 18, 2022. Original rule selection used 2015–2018 observations for RELIANCE, HDFCBANK and INFY. The development screen compared moderate and high relative volume, thresholds from 1× to 3×, opening direction and limited breakout extension. The main candidate used a simple directional filter with over 200 development trades. The development checks also varied the target between 0.25 and 1.5 widths. No trading parameters were trained on current broker accounts.

The first time split started on January 1, 2019. Since May–August 2021 had been inspected separately, its P&L was omitted. Earlier volumes, including those dates when they are in the preceding 20 sessions, remain available as historical features. All 75 bars must pass quality checks. Exclusion of an incomplete session can depend on missing data later that day. Missing dates, data corrections, price adjustments and intrabar execution cannot be independently verified against the exchange.

A second group contained SBIN, LT and TCS. After inspecting the first groups, the final cross-stock check used four additional names, ICICIBANK, ITC, MARUTI and SUNPHARMA. The pooled figures include some observations already inspected while designing research variants. The last four stocks are a separate check for the payoff and 10% target hypotheses. Market dates overlap. These are historical comparisons, not an independent forward test or a guarantee. Stocks were chosen for coverage and familiarity, with potential selection and survivorship bias.

## Illustrative results

Across 688 evaluation dates, the ten independent runs had 6,880 eligible stock sessions. Costs per side were 4 bp for fees, 1 bp half-spread and 2 bp adverse slippage. The stress case doubles each. The worker has no default capital or cost settings.

| Method | Net wins / trades | Win rate | Mean net bp | Stress bp |
|---|---:|---:|---:|---:|
| Original | 2,404 / 5,520 | 43.55% | −15.18 | −29.13 |
| Breakout bar volume ≥1.5× alone | 1,254 / 2,811 | 44.61% | −14.51 | −28.56 |
| Opening and breakout volume | 302 / 612 | 49.35% | −8.73 | −22.70 |
| Volume and direction | 232 / 457 | 50.77% | −2.17 | −15.92 |
| Above plus payoff check | 187 / 369 | 50.68% | −0.52 | −14.08 |
| Volume and direction, ¼ width target | 346 / 457 | 75.71% | −13.43 | −26.66 |
| Wide opening range, 15% width target | 199 / 245 | 81.22% | −14.71 | −26.27 |
| Wide opening range, 10% width target | 209 / 245 | 85.31% | −15.87 | −29.08 |

The payoff check uses only the signal close. It requires the nominal target distance to exceed the distance to the opposite stop by at least 28 bp of that close, twice the assumed round-trip friction. In the wide-range experiments, volume and direction must both qualify, and opening width must be at least 1.5% of the stock's opening price. Target fractions refer to the opening range width. All research variants keep the original stop. A large gap can produce a larger loss.

The 10% target made a mean 12.52 bp on winners and lost 180.69 bp on losers. On the final four symbols alone it won 104/119 but averaged −7.77 bp after costs. The volume-and-direction rule on those four averaged −4.35 bp over 204 trades. At 4 bp per side the pooled volume-and-direction result was +3.66 bp per trade and at 7 bp per side it was −2.17 bp. Small cost differences change the conclusion.

The study provides approximate 95% intervals from 1,000 circular resamples of 10-date blocks, preserving trades on the same date together. For the volume-and-direction rule, the net mean interval was −18.37 to +13.27 bp. For the 10% target it was −22.91 to −7.91 bp. The intervals do not correct for multiple testing or changing market conditions. No tested method demonstrated positive average net returns across all ten stocks pooled at the base cost assumption.

## Local operation

For a separate clean checkout, `.venv/bin/python -m paper init-volume` creates a blank profile. Existing plans are never overwritten. Supply the same explicit values as the ORB profile, including 20 preceding regular session dates before the first eligible session. Do not use a historical research assumption as an operating limit. A changed profile requires its own ledger and [paper approval](README.md). No activation is performed by the study. Validate recent broker-sourced data, execution costs and outage behavior separately.
