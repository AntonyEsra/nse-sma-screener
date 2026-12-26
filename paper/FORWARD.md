# 2026 validation and local paper adapter

**Decision on December 26, 2026 — do not activate.** The data cannot demonstrate profitability for the intended basket. The unchanged 2× reversal lost money in the less restrictive diagnostic. The 4× comparison depends on a few trades and is outside the executable profile.

## Test boundary

Before evaluating 2026 returns, the research fixed the previous [22-stock combined universe](EDGE.md), a 2× relative opening volume requirement, and at most one selection per day. Testing required positive net mean with base costs, doubled costs and delayed entries, and a positive lower end of the 95% block interval. A pass would still require separate execution and risk review. The 4× comparison, price-only ranking, unrestricted volume ranking, momentum and screened breakout were already defined in the previous study. No parameter was refitted on 2026 outcomes.

The [source archive at a fixed revision](https://github.com/olo-founder/olo-ai-training-data-nse-min-candle/tree/0570761182b96724da3c43fdef547c139a3e93e8/Minute/NSE) supplied 181 daily stock ZIPs dated January 1 through September 24, 2026. The analysis used 259,810 five-minute bars. Twenty initial dates provided warmup, leaving 161 dates from February 1. Calendar coverage is inferred from source dates. Exchange completeness, subsequent dates in 2026, executable market depth and live fills are unverified.

The source has [no explicit timezone](https://github.com/olo-founder/olo-ai-training-data-nse-min-candle/blob/0570761182b96724da3c43fdef547c139a3e93e8/docs/DATA_DICTIONARY.md). We assume IST and treat HH:MM:59 as the minute beginning HH:MM:00. We require all five minute observations and positive aggregate volume. No zero filling or carry-forward is used. All 1,404 converted bars on January 8 matched an independent Python conversion. A spot check against [a second public minute dataset](https://github.com/TusharQLab/market-data/blob/bc816e733d2b191ce4ffdd41b65dc6d1dbdb71c1/data/1m/master_1m_2026_06.csv) used RELIANCE and SBIN for June 1. Of 150 five-minute bars, 144 closing prices matched within half a paise, while 19 total volumes matched exactly. That source showed zero volume in both opening minutes. These two stocks were used only to check the time convention. Neither volume series is authoritative.

## Findings

**Full-basket simulation.** The adapter requires 20 complete consecutive reference sessions and a valid first candle for every approved stock. No day had all 22. The maximum was six. ACI had just one complete session. The resulting zero entries have no win rate or profitability estimate. Data gaps can arise from source limitations or illiquidity. They are not evidence that exchanges were closed.

**Diagnostic only.** The table permits a changing subset, with the last 20 complete sessions of each available name. Each name needs the preceding session close and the current first candle. The screen never replaces a selected trade with a different stock because of a missing exit. In this replay, 21 names had enough history to be processed. ACI remained in the strict coverage test.

| Rule | Net wins / completed | Gross bp | Net bp | 95% interval on net bp | Double costs | Delayed 5 min |
|---|---:|---:|---:|---:|---:|---:|
| 2× reversal | 23 / 56 | −4.32 | −18.64 | −61.17 to +28.09 | −32.64 | −27.23 |
| 4× reversal | 15 / 26 | +45.34 | +31.01 | −38.82 to +102.78 | +16.94 | +20.77 |
| Relative volume ranking without floor | 37 / 94 | +6.69 | −7.72 | −41.71 to +28.10 | −21.75 | −12.41 |
| Price-only reversal | 35 / 93 | +7.95 | −6.42 | −39.74 to +26.22 | −20.47 | −10.11 |
| 4× momentum | 20 / 48 | +0.62 | −13.68 | −76.81 to +40.06 | −27.71 | −17.55 |

All values are simulated mean basis points per completed trade. Base costs per side are 4 bp fees, 1 bp half-spread, 2 bp slippage. Stress doubles them and the delay case keeps base costs. These are illustrative assumptions, separate from all runtime limits. Intervals use 1,000 circular resamples of 10-session blocks. Limited samples, shared market dates, measurement error and multiple tests make these intervals approximate. A gain in this table cannot establish future performance.

- The primary rule won 41.07%, had profit factor 0.746, and averaged +133.40 bp on winners versus −124.60 bp on losers. Long trades averaged −59.21 bp over 17 entries and shorts −0.95 bp over 39. Costs deepened an existing gross loss. A missing April 6 outcome for SBFC was excluded. Assigning it an illustrative −500 bp gives −27.08 bp. Omitting the 13 interrupted trades leaves −38.90 bp. The delayed row had 57 completed trades. The other displayed base and delayed counts agree, except price-only, with 94 delayed versus 93 base.
- At 4×, dropping the five best outcomes changes +31.01 to −26.78 bp. Seven paths had gaps. This stricter variant also lost in the previous 12-stock check. It was not promoted.
- For a secondary completeness check, we chose the two names with at least 99% complete sessions before inspecting returns. This selects on full-period data quality, so it is exploratory. NETWEB and TATATECH had 160 eligible dates and just 8 strict entries, 3 wins and −91.15 bp per trade.
- The 2× screen followed by the original opening range breakout produced 12 wins in 29 trades, −32.10 bp after costs and −45.88 bp at stress. Fifteen incomplete selections were excluded and thirteen produced no breakout. The unrestricted original breakout across all stocks independently had 604 wins from 1,298 trades at −3.80 bp. These counts can include simultaneous trades in different stocks.
- An independent recalculation from the five-minute files reproduced the selected symbol, side-dependent stop, entry, exit and paise P&L for all 56 and 26 base-cost reversal trades.

## Run locally

The worker does not fetch public archives. Keep market data private and follow provider access and use terms. Point the converter at the stock ZIPs for the correct dates and use a new, empty destination path. Its files are distinct from trading state.

    .venv/bin/python -m paper.forward --start 2026-01-01 --convert-to /private/bars26 --save /private/zips/*.zip
    .venv/bin/python -m paper.forward --start 2026-01-01 /private/bars26/NETWEB.csv /private/bars26/TATATECH.csv
    .venv/bin/python -m paper.edge_benchmark --start 2026-01-01 /private/bars26/{AADHARHFC,BHARTIHEXA,BIKAJI,CELLO,CONCORDBIO,DOMS,EMCURE,FIVESTAR,GODIGIT,HONASA,INOXINDIA,IREDA,JIOFIN,JSWINFRA,KFINTECH,MANKIND,MEDANTA,NETWEB,RRKABEL,SBFC,TATATECH}.csv

Alternatively supply local five-minute CSVs in [the same OHLCV format](EDGE.md) directly, omitting --convert-to. With --save the CLI writes .paper/forward-report.json and .paper/forward-trades.json and the worker shows a historical panel. The log includes the changing-subset trades. The strict summary only includes dates with full coverage. No capital, P&L or fills are imported into the worker.

## Paper adapter

The [original study](EDGE.md) is still offline. An optional new profile named `gap_reversal_2x_v1` reuses its signal functions with a distinct approval. The sample report never selects a profile. There is no live order route.

- Use `.venv/bin/python -m paper init-gap` once for a **blank** private draft at .paper/gap-plan.json. It will refuse to overwrite one. It leaves .paper/plan.json, its approval and the emergency latch untouched. The draft contains no operational trading defaults.
- Only after independent review, configure a single read-only data provider, one to 22 validated cash-equity identifiers and a symbols dictionary mapping each identifier to its distinct exchange ticker. Provide a sorted list of consecutive regular exchange sessions including at least twenty earlier sessions. The operator must verify the actual exchange calendar and identifiers. For example, an omitted exchange date is not reliably detectable from the feed alone.
- All existing [ORB settings](ORB.md) for available cash, per-position cash, maximum shares, daily loss, fee rate, fixed charge, half-spread, slippage and maximum quote age require explicit values. Use integer paise, bp, shares and seconds as named. The only stop is the opposite end of the opening five-minute candle. No profit target is applied.
- A reviewed draft would need to become the active plan in an isolated checkout with no conflicting ledger, followed by the [local check and approval](README.md). Neither approval nor release of the stop is automatic. Revalidate after any plan change. This evaluation does not justify such a release.
- The worker loads each stock's data for the 20 regular sessions before the signal. After the 09:20 close, it requires every first candle before ranking by relative volume and then symbol. It waits for an exchange trade timestamp strictly later than the completed ranking. At 09:25 the entry expires. The historical next-open approximation can be materially more favorable than this actual sequencing.
- The quantity is constrained by cash, position allocation, share cap and the projected loss at the modeled stop including both fees. Skip a crossed stop or insufficient budget. A market gap can still exceed the loss budget. A stop, daily loss lock or first eligible quote at or after 15:15 can close the local position. After a fill the ledger blocks re-entry that day. If the worker restarts with an open position, quote monitoring resumes without waiting for historical volume.
- The kill switch inhibits both entries and exits. Missing authorization, stale data or outages can prevent a simulated exit. A prior-day unclosed position requires review. The local supervisor monitors heartbeats and restarts failed workers. macOS login registration requires permission on the host. It cannot keep the Mac awake or trade when logged out.
- The provider contract tests run on synthetic data with mocked transports. They do not certify a working token, live quotes, fill quality, sandbox order handling, regulatory clearance or real-world profitability. Never send tokens in chat. The public-data run did not use broker accounts or send Telegram messages.

Reference contracts include [Upstox historical bars](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/), [Upstox intraday bars](https://upstox.com/developer/api-documentation/v3/get-intra-day-candle-data/), [Upstox quotes](https://upstox.com/developer/api-documentation/get-full-market-quote-v3/), [INDmoney candle timestamps](https://api-docs.indstocks.com/historicalData/) and [INDmoney WebSocket exchange times](https://api-docs.indstocks.com/Websockets/). Any future real order system needs a separate review against current broker, [SEBI](https://www.sebi.gov.in/legal/circulars.html) and [exchange](https://www.nseindia.com/) requirements.
