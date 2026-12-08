# December 7 price exception

Run `python -m research.dec07_quote_replay`. The [ST export](https://github.com/badbuda/stocklense-public/actions/runs/48012468254/artifacts/16145832485) extends the Dec 4 ledger without changing any earlier row. Nine sessions reconcile to USD 101,018.08 versus 100,542.62 in [daily research](https://github.com/badbuda/stocklense-public/blob/5ae6cfe7409269866013409a56a3e6710b648073/docs/portal-history.json).

The Dec 8 Yahoo refetch records 09:31 and 09:32 Eastern opens and 15:59 closes. Four requests per ticker across two hosts and three windows agree. These are a single vendor. Raw response hashes identify the retrievals. Only selected observations are retained.

The 62.76 bp weight deviation exceeds 50 bp despite unchanged target. Both closing marks and the QQQ sale reference match. The TQQQ buy reference changed from 46.655 to 46.935. Replaying the model changes 14 shares to 13 and reduces closing equity by USD 3.91. Substituting the receipt price alone restores both quantity and NAV. Keep price verification blocked pending original timestamped vendor payload and independent minute bars. No causal attribution to feed revision or ingestion error and no ledger rewrite.
