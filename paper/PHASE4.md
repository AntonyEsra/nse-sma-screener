# Offline swing research

Run `.venv/bin/python -m paper.phase4` from the checkout with the Phase 3 annual files present. The report at .paper/phase4.json contains simulations only. It overwrites the preceding private report on success. No downloads, worker integration, capital allocation or orders.

## Hypotheses and timing

Use the 30-stock Phase 3 basket and Nifty 50 over the union of observed dates. The daily proxy is the six hours from 09:15 to 15:15 IST, ending before the auction intervals seen in 2026. It excludes the final 15 minutes of ordinary sessions. Use only complete 72-bar windows for signals. Require the last 21 sessions for the stock, four group peers and index. Skip windows with an absolute opening gap above 13% from the previous proxy close. This research data check cannot fully adjust for corporate actions.

After 15:15 rank qualifying stocks by trailing 20-session return, breaking ties alphabetically. Require a rising index over those 20 sessions and stock performance above it. Each simulation takes one name at a time. The checks below are separate alternatives.

* strength uses the baseline alone.
* sector requires performance above the peer median and that median above Nifty. The original rank versus peers alone was redundant for the top-ranked stock, so the sector test was revised during exploration.
* hour requires performance above peers, a positive final hour and a close above the previous session high.
* volume requires performance above peers, lower average volume over the five prior days than the preceding 15, current volume at least 1.5 times its prior 20-day median and an up close.
* flow requires performance above peers and positive ten-day signed volume. Count the entire session volume as positive or negative according to the close change and zero on flat days. This cannot identify institutional investors.
* quality uses only the four overlapping stocks among the top ten of the [March 2023 SBI Nifty 200 Quality 30 ETF factsheet](https://www.sbimf.com/docs/default-source/scheme-factsheets/sbi-index-solutions-factsheet---march-2023.pdf#page=12) from May 2023 onward. All four are IT stocks. This fixed proxy confounds sector with quality and does not test quarterly fundamentals or historic index membership changes.

Buy at the next observed session's 09:20 bar open and sell five sessions later at 09:20. Delay sensitivity shifts both fills to 09:35. No stops or targets in this isolated time-exit experiment. No overlap within a rule. Missing fill prices, missing sessions within the observed calendar and flagged gaps within a holding window leave an unresolved result. Reserve its holding period. Exclude end-of-file signals with no full horizon. No artificial pricing or dividend reinvestment.

## Validation

Hypothetical delivery cost is 40 bp round trip (30 bp fees and taxes, 4 bp spread and 6 bp slippage). Double cost is 80 bp. Flat costs approximate friction only. Actual brokerage and depository charges depend on order size and plan. See [broker schedule](https://upstox.com/brokerage-charges/). Net, double, delayed, excess and drop_two are mean basis points per completed trade. Excess compares net returns to gross Nifty price movement over identical timestamps. PF divides summed positive net outcomes by absolute summed negative outcomes. These are not account returns.

For each year from 2023 through 2026 select the highest positive net mean among rules with at least 20 completed trades before January 1, otherwise stay flat. Score only that calendar year's signals exiting inside the year from the continuously simulated rule histories. The rule's simulated cooldown can carry across a year boundary even if previously unselected. Training uses rounded means. The same universe and historical periods have been explored before. Treat this as retrospective walk-forward analysis with selection and survivorship bias, not fresh forward evidence. Strategies overlap, so never sum counts to claim independent trades.
