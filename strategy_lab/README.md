# NSE Strategy Lab

This educational, paper-only research tool compares a market-breadth and breakout rule
with a 6/30 moving-average baseline and equal-weight buy-and-hold. It does not predict
prices, send background alerts, connect to a broker or place orders.

Run the root NSE screener in public mode first and let its first scan finish; this
populates the local close cache. Then, from the repository root:

    python3 strategy_lab/lab.py --open
    python3 -m unittest discover -s strategy_lab -v

Read the HTML report and the paper review-trigger history produced in this folder.
To research longer history, use a CSV of completed daily closes with date,symbol,close:

    python3 strategy_lab/lab.py --csv /path/to/adjusted-data.csv --open

Rules are fixed experimental hypotheses: 20-session breakout confirmed by breadth;
exits on weakening breadth, a 10-session low, or an 8% decline from a peak close.
The simulation uses next-close fills and compares 10, 25 and 50 basis points
per side. Live, executable market data is not distributed by this repository.
Raw closes, short samples, fixed constituents and missing prices limit interpretation.
