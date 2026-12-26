# Relative strength research protocol

Run from the checkout with the existing virtual environment. These are independent simulated portfolios with at most one selection per day per hypothesis. No routing to the worker or live trading. Operational limits remain untouched.

* `.venv/bin/python -m paper.phase3` replays the original 22 names against the already downloaded 2026 Nifty 50 candles.
* `.venv/bin/python -m paper.phase3 --download` fetches a separate 30-stock basket and Nifty 50 for January 2022 through December 24, 2026 via [Upstox V3](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/). There are 1,860 monthly requests on a cold cache. The command reuses the existing local token. Run it again after interruption to validate and reuse completed months. Authentication failure stops the run. Use the existing hidden prompt if renewal is required. Never put a token on the command line.
* `.venv/bin/python -m paper.phase3 --expanded` replays the annual CSV files offline after a successful download. A failed run may leave prior reports in place. Check for a successful exit and the expanded summary. All data stays under the ignored .paper directory. Reports are phase3-original.json, phase3-YYYY.json and phase3-expanded.json.

## Fixed comparison

Use the Phase 2 opening features, market gate, next-open fill, stop, target, 15:15 exit and cost assumptions described in PHASE2.md. Specifically, require six valid opening bars today and on each of the preceding 20 observed dates for every stock. Use the union of index and stock dates. Carry prior November and December data into the following year. Require the Nifty opening bars. Exclude median absolute stock returns of 1% or more. Trend requires an absolute index move of at least 30 bp. Long candidates gain at least 50 bp more than the index, are positive and above bar-based VWAP, and have at least 1.5 times their median opening volume. Reverse for shorts. Resolve ties alphabetically.

| Output | Rule |
|---|---|
| both | Highest relative volume first, then veto if opposed to Nifty |
| long_veto | Same winner, discard shorts without replacement |
| long_first | On positive trends rank longs only by relative volume |
| price_only | On positive trends take the highest return meeting price conditions without the relative volume threshold |
| price_volume | Apply 1.5 times volume to that same price leader without substitution |
| sector | Require long_first's four other sector peers to have a median return above Nifty |

The sector test is only defined for the expanded basket. The six groups of five are research groupings, not official index histories. Historical identifiers come from the [listing snapshot](https://github.com/pavan130/NSELIST/blob/3647729b777eaa27e9a04700a965f35e377460d4/EQUITY_L.csv). The fixed basket is subject to survivorship and selection bias. It is not a point-in-time liquidity screen. Neither the 2026 development sample nor overlapping earlier research periods certify independent forward results.

Net bp subtracts 14 hypothetical basis points round trip from gross entry-relative returns. Separate sensitivities double costs or delay entry five minutes. The final column removes two largest net outcomes. Unknown exits are counted and excluded, never filled forward. Check coverage, unresolved outcomes, annual consistency, differences in trade frequency and selection bias before comparing averages. The strategy variants overlap and must not be pooled to reach 300 trades. No automatic promotion, risk limit changes or profitability claim.

### Interrupted imports

Rerun the same download command. Completed monthly files are validated locally before any new request. The first failure prints the symbol, date window and a sanitized reason. The importer waits 65 and then 125 seconds for HTTP 429 before stopping. Authentication errors stop immediately. No cache or report is a substitute for an authenticated current quote.

On new downloads identical duplicates collapse to one record. A conflicting duplicate, invalid numeric candle or misaligned timestamp removes the affected five-minute slot. Exceptions are recorded privately under .paper/phase3/quality-*.json. Review these files before interpreting coverage. No prices are interpolated. Missing opening slots invalidate that opening, and missing slots during a position leave an unresolved outcome. More than 1% rejected slots in a month, missing timezone, out-of-window dates or an empty month stop the importer. The 1% cutoff is a research data-quality safeguard, not an operational risk setting.

### Instrument changes

KOTAKBANK uses INE237A01036 for Upstox history queries following [NSE/CML/72216](https://nsearchives.nseindia.com/content/circulars/CML72216.pdf). The current lookup key does not establish coverage or volume adjustment before the January 14, 2026 split. Cache names include the ISIN. Verify coverage and split treatment before relying on relative volume around corporate actions. An unrecognized equity key (UDAPI100011) or empty regular session month defers that symbol while the others download. Deferred symbols block the automatic expanded replay. Authentication errors still stop immediately. Only the broker error code is shown for historical HTTP 400 responses.
