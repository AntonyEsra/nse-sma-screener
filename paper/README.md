# Range paper desk

This is a single-user local paper simulation for macOS. The public screener and Pages workflow remain separate. No broker order endpoint for real money exists in this package. The engine never reads your broker balance or reconciles external positions. The dashboard shows only the virtual ledger.

For five-minute opening range research, use the [ORB guide](ORB.md) and the init-orb command. The daily crossover profile below is a separate option.

See the [relative volume study](VOLUME.md) for the optional volume-confirmed paper profile and historical comparisons.

See the [opening gap reversal research](EDGE.md) for the offline basket replay. The separate [paper adapter and fresh-data report](FORWARD.md) use a new, approval-gated plan for the 2× rule.

## Start and stop

Use Python 3.13 on macOS. From the checkout root, run the following once on a new installation. The installer also handles a missing virtual environment.

    python3 -m venv .venv
    .venv/bin/python -m pip install -r paper/requirements.txt
    .venv/bin/python -m unittest -v test_screener test_paper test_orb test_volume test_edge test_gap
    .venv/bin/python -m paper.launch install
    .venv/bin/python -m paper status

You can double-click **Install Paper Desk.command** to run the tests, register a LaunchAgent and open the dashboard. macOS may request Terminal access to this folder. The agent runs under your login and uses this checkout and its environment by absolute path. It cannot trade during sleep or when logged out. Keep the project in place. Verify after logout/login with the two checks below. The first should show a running supervisor and the second a recent heartbeat and live=false.

    launchctl print "gui/$(id -u)/local.range.paperdesk"
    .venv/bin/python -m paper status

**Open Paper Desk.command** opens the private auto-refreshing HTML snapshot. No HTTP listener is used. Without the LaunchAgent, run `.venv/bin/python -m paper.watch` for a standalone process supervisor. It restarts an exited worker after five seconds and terminates a stuck worker after 90 seconds without a heartbeat. A worker lock prevents competing simulators. The supervisor itself requires an external supervisor such as launchd to restart after it exits. The heartbeat normally updates every ten seconds and is marked stale after 45 seconds. A heartbeat only confirms the worker is responsive.

**Emergency Stop.command** or `.venv/bin/python -m paper kill` latches a stop in SQLite. It prevents subsequent fills, including simulated exits. An already committing transaction can finish first. Marks freeze. No order is sent, cancelled or liquidated at a broker. Check the current latch with the status command. Diagnose the issue and review all positions before deliberately running `.venv/bin/python -m paper resume`. Resume removes only that latch. A daily loss lock persists through restart and clears only on a later valid session.

To restart a worker under supervision use `touch .paper/restart-worker` and check that the PID changes. To stop a standalone supervisor use `touch .paper/stop-supervisor`. To stop an installed LaunchAgent, run `.venv/bin/python -m paper.launch stop`. To prevent future login startup, then move the specific plist from ~/Library/LaunchAgents/local.range.paperdesk.plist into a private archive. Stop the worker and verify that the heartbeat has stopped before moving a checkout.

## Local credentials

Obtain your own authorized access tokens using the brokers' portals. Use the hidden terminal prompts, never arguments, chat, logs, screenshots, shell history or Git. The program stores token files as owner-only plaintext inside the ignored .paper directory, which must have mode 0700. Protect the local account and backups. No passwords, TOTP seeds or OTP automation are required. Re-run a prompt to replace an expired token. Revoke compromised tokens at the provider.

    .venv/bin/python -m paper token upstox
    .venv/bin/python -m paper token indmoney
    .venv/bin/python -m paper token sandbox

Use a separate Upstox sandbox app token for the last command. Only the selected market data provider needs a data token. One profile uses one broker to avoid double counting. Upstox uses OAuth-issued bearer tokens. Standard access tokens expire at the broker's 03:30 IST cutoff. INDmoney uses the raw access token. Check its 07:00 IST cutoff. The operator must renew credentials when required. The software never substitutes another provider on rejection.

Telegram is opt-in. Set a dedicated bot token with `.venv/bin/python -m paper token telegram` and a private numeric chat ID with `.venv/bin/python -m paper token chat`. Verify the destination before configuring both. Configuring both enables delivery of the queue, including earlier worker transitions, emergency stops and fills with instrument and quantity. Messages have no trading controls. Delivery is retried and can duplicate after an ambiguous network failure. The worker cannot send a notice if the entire machine or supervisor is down.

## Approving a daily crossover paper plan

Start with `.venv/bin/python -m paper init` to create a blank, ignored .paper/plan.json. Fill in the exact rules yourself. No example budget or strategy is active. These are the supported semantics. If yours differ, leave the plan unapproved and implement and test the required rule first.

| Field | Meaning |
| --- | --- |
| mode, broker | Only paper. Choose upstox or indmoney. |
| instruments | An ordered list of 1–20 broker-verified NSE cash equity keys. Upstox uses NSE_EQ followed by a pipe and ISIN. INDmoney uses NSE_ followed by the numeric security ID. Verify mapping and current series with the broker instrument master. Earlier keys have allocation priority. |
| sessions | Explicit sorted ISO dates for consecutive exchange sessions including history, warmup and intended execution dates. Validate against the exchange calendar. Only regular 09:15 to before 15:30 IST sessions are supported. Exclude special sessions if their hours differ and restart with a validated history. History in one request must span less than 365 days. |
| indicator, fast, slow | SMA or EMA of completed daily closes, integer windows with fast smaller than slow and slow at most 150. Include at least slow + 1 complete prior sessions. EMA starts from a simple average. |
| enter, exit | Opposite Bullish and Bearish crossover events. Cash long only. An equal pair followed by a strict crossing qualifies. No pyramiding or shorting. |
| fill_rule | first_fresh_batch_after_daily_close. Use yesterday's completed exchange session signal on the first complete, valid quote batch seen in the next approved session, possibly later than open after downtime. No retries for rejected sizes that session. |
| sizing | whole_shares_fixed_cash. Whole shares fitting both available cash and the position budget after entry charges. |
| capital_paise, per_position_paise, max_positions | Positive integer starting cash, maximum entry cost per instrument in paise, and simultaneous position cap. One rupee equals 100 paise. |
| stop_bps | Positive fixed distance below the simulated entry price in basis points. Round the stop up to paise. Exit at the first observed price at or below it, less slippage. Gaps can exceed it. |
| daily_loss_paise, daily_action | Positive loss amount. flatten_paper_and_lock triggers simulated exits and blocks entries when the loss from the previous observed session's final marked equity reaches the limit. Includes unrealized P&L and paid costs. The prior mark may differ from the official close. |
| fee_bps, fixed_fee_paise, slippage_bps | Explicit nonnegative integers per side. Approximate charges with a proportional and a fixed component. Adverse slippage per share, rounded up. No assumed tax schedule. One basis point is 0.01%. |
| max_age_seconds | Positive whole seconds up to the implementation ceiling of 60. Every instrument in the batch must have an eligible exchange trade time. |

Review the exact plan with `.venv/bin/python -m paper check`. Run the offline backtest below. To authorize that exact simulation, use `.venv/bin/python -m paper approve-paper DIGEST`, replacing DIGEST with the printed SHA-256. This is a local operator confirmation and change detector. It cannot enable live orders. The first accepted batch pins the profile to this ledger. For different rules or calendar dates use a separate, clean checkout after reviewing any open simulation. Never delete a ledger to clear a stop.

## Daily historical verification

    .venv/bin/python -m paper audit "/path/to/dated/NSE/cache"
    .venv/bin/python -m paper history
    .venv/bin/python -m paper backtest .paper/bars.json

Audit is independent of the other two commands. It replays the repository's original 6/30 SMA on each prefix of dated YYYY-MM-DD.json files. Each file maps symbol to raw close or to [high, low, close, volume, previous close, ISIN]. It excludes incomplete series and changed or missing ISINs in the latter format. It measures raw close change from session t+1 to t+2 following a crossover at t. It makes no trade assumption. The cohort can have survivorship bias, unadjusted corporate actions and missing sessions. No cache is published.

History requires a valid plan and a market data token. It fetches all supplied dates strictly before today. The backtest also accepts a local JSON map of instrument to date to [open, high, low, close] in integer paise. Each series must match those dates exactly. Reject malformed, duplicate or missing bars before use. The simulation computes indicators through the previous day, fills at next open with costs, then observes daily lows together and finally the closing prices. Low timestamps are synthetic. This stress approximation can overstate drawdowns and misses intraday sequencing. No volume, depth, delays, partial fills, tick tables, dividends, corporate actions or forced final exit. Inspect .paper/results.json for the exact fills, fees, open positions, equity path and maximum observed drawdown. Results from test fixtures have no investment interpretation.

## Network and operational boundaries

Upstox V3 full quotes poll about every three seconds. INDmoney uses full WebSocket messages and exchange ltt. Both feeds require exact instrument coverage, exchange timestamps and matching historical sessions. Network, malformed responses, expired credentials, stale quotes and calendar mismatches pause fills and trigger reconnection with bounded backoff. Cached historical decisions are discarded on error. Exits cannot be guaranteed during outages. Review .paper/service.log and .paper/health.json. Logs are rotated and never intentionally include HTTP payloads or token values. Keep OS time synchronized.

The database commits decisions, cash, positions, alerts, trade timestamps and unique session/instrument/side fill IDs atomically. A missing initialized database or failed integrity check blocks startup. With processes stopped, back up the full private .paper directory securely. Validate database integrity and ledger identity before restoring. Reconcile manually after any lost data. Do not share these files.

The optional sandbox command is a single independent Upstox delivery LIMIT BUY test with an operator-specified instrument, quantity and price in paise. It requires a sandbox token and a released emergency stop. Use `.venv/bin/python -m paper probe INSTRUMENT QUANTITY LIMIT_PAISE` and quote any key containing a pipe. The attempt is reserved before the network call. If the outcome is ambiguous, verify the sandbox before manually archiving .paper/sandbox-attempt. There is no automatic resubmission. INDmoney documents a live-only environment, so it has no order probe.

## Before considering real execution

The package cannot place real trades. An independent implementation and review would be required for any change to that boundary. Check the current SEBI framework, exchange requirements, broker registration and approvals, account eligibility, static IP mapping, tagging, order limits and data entitlements. Test broker reconciliation, idempotency for uncertain orders, outage procedures and the actual strategy with the owner. This build does not certify compliance.

- [SEBI retail algorithmic trading framework](https://www.sebi.gov.in/legal/circulars/feb-2025/safer-participation-of-retail-investors-in-algorithmic-trading_91614.html) and [NSE FAQ](https://nsearchives.nseindia.com/web/sites/default/files/inline-files/FAQ_Retail%20Algo_03112025_NSE.pdf)
- Upstox [authentication](https://upstox.com/developer/api-documentation/authentication/), [V3 quotes](https://upstox.com/developer/api-documentation/get-full-market-quote-v3/), [historical candles](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/) and [sandbox](https://upstox.com/developer/api-documentation/sandbox/)
- INDmoney [access and environment](https://api-docs.indstocks.com/faq/), [WebSocket](https://api-docs.indstocks.com/Websockets/), [candles](https://api-docs.indstocks.com/historicalData/) and [IP requirements](https://api-docs.indstocks.com/Users/)

### Upstox historical validation

From the repository root use `.venv/bin/python -m paper token upstox` at the hidden local prompt, then `.venv/bin/python -m paper.upstox_data`. This reads market history only. A fallback to historical identifiers does not confirm current listing status. Keep all downloads and reports under the ignored .paper directory. Run `.venv/bin/python -m paper.upstox_review` offline to rebuild upstox-report.json and upstox-trades.json. Public comparisons require matching CSVs in ../work/forward26.

Read complete_basket_dates before interpreting returns. Zero eligible dates means no strict test. The changing subset and independent per-stock breakouts are diagnostics only. Review zero-volume intervals and exchange auction schedules before assuming a 15:15 fill. The later window starts September 25, 2026 and overlaps the full sample. Reusing it to select parameters invalidates it as a fresh holdout. Nothing here enables orders or changes operational risk limits.
