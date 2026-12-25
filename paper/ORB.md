# Opening range breakout candidate

This research module tests a precise version of the [QuantPower opening range description](https://quantpower.tech/opening-range-breakout-strategy#the-rules). Its worked example is hypothetical. No live performance is implied. The original daily screener remains separate.

## Rule clock in India

Use one verified, liquid NSE cash equity and a calendar of regular trading sessions. Five-minute bar timestamps label the start of each interval. The 09:15, 09:20 and 09:25 bars set the high and low. Starting with the 09:30 bar, take the first completed close strictly above the high or below the low. A wick or equality is insufficient. The last eligible close is 10:55, since 11:00 is excluded.

Enter long above the range or short below. Historical entry uses the next bar open and the worker uses the first fresh post-close quote it observes. No entry uses the breakout bar close. One attempt per session. Missing an entire next bar suppresses a delayed entry. If the first received quote is already beyond the protective stop, the worker skips the entry. For an open position, the opposite range edge is the stop. The target lies 1.5 range widths from the filled entry in the direction of the trade. Twice the target is kept as an integer to avoid rounding half-paise thresholds.

At 15:15, exit any open simulation at the first eligible price. Data interruptions can delay or prevent exits. Missing an entire session exit blocks the next session for review. There is no guaranteed fill or unattended broker liquidation. Shorting here only represents a local negative quantity, without actual borrowing or a margin model.

## Test on authorized five-minute history

If you have a valid local token, use the data-only importer. Substitute a verified broker key and inclusive dates in ISO format. No approved operational plan is necessary for historical analysis.

    .venv/bin/python -m paper orb-history BROKER 'KEY' START END
    .venv/bin/python -m paper.orb_test .paper/orb-bars.csv 'KEY' SPLIT

Alternatively supply a CSV with datetime, symbol, open, high, low, close, volume in that order. Date/time values must be ISO timestamps, with naive local timestamps interpreted as IST. Prices are in rupees. Run the same second command with the CSV path and exact symbol. Keep the resulting .paper/orb-report.json and .paper/orb-trades.json private. The dashboard reads the latest study. Each run replaces those two research files, leaving the ledger unchanged.

All 75 regular bars must be present exactly once, have a positive finite volume and conform to OHLC ordering. Pre-open and post-close rows are ignored. Check for fully absent dates separately against the exchange calendar. Choose the split date before measuring performance. Earlier sessions and holdout sessions are processed independently, with the split date included in the holdout. No parameters are fitted.

The offline simulator uses one hypothetical share, no compounding and no assumed operational capital or daily stop. Entry and exit prices include adverse half-spread plus slippage. Proportional fees apply to each filled value. Costs round upward to the paise. There is no separate fixed fee in these test cases. All rates below are hypothetical basis points per side.

| Case | Fees | Half-spread | Slippage | Combined |
|---|---:|---:|---:|---:|
| Zero | 0 | 0 | 0 | 0 |
| Low | 2 | 1 | 1 | 4 |
| Base | 4 | 1 | 2 | 7 |
| Stress | 8 | 2 | 4 | 14 |

A gap through an exit uses the observed opening price. Within a bar, the stop takes priority when both levels are reached. For non-gap touches the reference is the threshold, rounded to a full paise in the trigger direction. No prices after 15:15 are used for fills. A synthetic intrabar touch cannot reconstruct a tick sequence. Real spreads, brokerage, taxes, tick sizes, depth, latency and broker square-off policies can differ. P&L is the sum of closed trades. Drawdown compares cumulative closed P&L with its previous high. Mean basis points is the unweighted average net P&L relative to each entry value.

## Activating only a local simulation

Use `.venv/bin/python -m paper init-orb` in a new checkout. It creates an empty private plan with only mode and strategy populated. Existing plans are never overwritten. Set the following fields in .paper/plan.json.

- Keep mode as paper and strategy as orb. Set broker to upstox or indmoney, and instruments to an array containing exactly one verified cash key. Use sessions for an ordered, unique list of ISO dates.
- The positive integer capital_paise and per_position_paise constrain whole-share sizing including entry charges. max_shares caps quantity. For shorts the same notional budget applies, and proceeds are offset by the negative marked liability.
- The positive integer daily_loss_paise is checked against starting equity including paid costs and marked P&L. A breach initiates a simulated close and latches a daily lock. A loss can exceed the configured amount.
- Set fee_bps, fixed_fee_paise, half_spread_bps and slippage_bps explicitly to nonnegative integers. Set max_age_seconds explicitly from 1 through 60. The research assumptions are never copied.
- Follow [the paper approval and stop procedures](README.md). Releasing the emergency latch and approving a plan are separate steps. Verify charge assumptions, the calendar, quote freshness and outages before relying on any simulation. Broker order placement remains disabled.

## Review after changes

Run `.venv/bin/python -m unittest -v test_screener test_paper test_orb`. Verify the new process heartbeat after restart. Test both broker data paths using authorized tokens during a real session. Review unexpected gaps, out-of-order messages, unresolved positions and actual quotes against the independent broker display. A successful offline run alone does not establish profitability, execution quality or regulatory readiness.
