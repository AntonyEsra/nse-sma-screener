# Range · NSE close screener

[Dashboard](https://antonyesra.github.io/nse-sma-screener/) · [Refresh history](https://github.com/AntonyEsra/nse-sma-screener/actions/workflows/market.yml) · [Synthetic demo](https://antonyesra.github.io/nse-sma-screener/demo.html)

Market-wide cloud version in market.py. NSE EQ, BE, BZ, SM, ST and SZ with INE identifiers. Plans only for liquid EQ. Paper research, unadjusted closes, no broker or live feed. See dashboard for assumptions. Archived [Twitter scanner discussions](https://buzzchronicles.com/b/screener/) inspired the breakout and volume filters. No historical edge established.

Actions attempts at 18:47, 21:47 and 04:47 IST. Requires Actions enabled and write access for GITHUB_TOKEN. Pages should serve main /docs. The dashboard also checks the raw main snapshot because bot commits may skip Pages builds. Run Market close manually after setup. Failed builds retain the previous snapshot. A 404 is treated as an absent session, so verify session dates against the exchange, especially around holidays. Stale data disables plans after 16:00 IST on weekdays. Check exchange data usage permissions before redistributing.

Local cloud-version check with Python 3.12, curl and numpy 2.2.6

    python -m unittest test_market
    python market.py
    python -m http.server 8000 --directory docs --bind 127.0.0.1

## Private paper trading workspace

[Setup, controls and limitations](paper/README.md) · [Opening range breakout study](paper/ORB.md) · [Relative volume tests](paper/VOLUME.md). The local paper worker uses a separate ledger and dashboard. It remains idle without an explicitly approved configuration. It has no live order route. Never publish your local state directory.

## Original local NIFTY 100 project
## Run it on your Mac

Requires Python 3.10+ and curl. No third-party Python packages.

    git clone https://github.com/AntonyEsra/nse-sma-screener.git
    cd nse-sma-screener
    python3 screener.py serve --mode public --open

Or double-click **Start NSE Public Screener.command**. Keep the terminal open and go to **http://127.0.0.1:8767/** on the same computer. The app listens only on your own machine. If you already have a screener open on port 8767, stop that instance with Control+C in its terminal or add **--port 8768** to the command above.

For a quick offline run with synthetic prices:

    python3 screener.py serve --mode demo --port 8768 --open

## How to navigate

1. **Latest NSE close** shows the date of the data; **Last scan** is when the app processed it. The first public scan builds a local cache, so it can take a minute or longer.
2. Pick **All**, **Bullish**, or **Bearish**. The table shows each stock’s latest crossover in the lookback window, sorted by signal date. **Sessions ago** tells you its age.
3. Click a ticker for its chart: white is the close, green the 6-session average, and orange the 30-session average. Green moving from at/below orange to above is bullish; the reverse is bearish.
4. Click **Refresh scan** to look for newer reports. **Skipped** or daily file warnings indicate missing or unusable data rather than hidden errors.

## Data and verification

The app downloads the [official NIFTY 100 constituent CSV](https://www.niftyindices.com/indices/equity/broad-based-indices/nifty-100) and the final CM-UDiFF bhavcopy from [NSE's daily reports](https://www.nseindia.com/all-reports), takes completed equity closes, and calculates both rolling averages locally. It attempts to load 60 exchange sessions and limits concurrent downloads. The initial local validation processed **100/100** symbols across **60** sessions through **4 December 2026**. The repo ships no market-data cache or credentials.

If direct downloads are blocked, save official daily ZIPs with original filenames and the official constituent CSV, then use:

    python3 screener.py serve --reports "/path/to/NSE-files" --constituents "/path/to/ind_nifty100list.csv" --open

Run the offline unit tests with **python3 -m unittest -v**. Tests cover crossover direction, timing, invalid and duplicate candles, public ZIP parsing and chart links.

**Limits:** End-of-day, not live. Raw closes are not adjusted for splits or bonuses. The constituent list reflects current membership, so this is not a historical index backtest. The project is for education and research, not investment advice, an order tool, or evidence of profitability. NSE data remains subject to its provider terms.
