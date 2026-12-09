# SL-27: second-source minute-bar audit (research only)

Massive REST custom bars: https://massive.com/docs/rest/stocks/aggregates/custom-bars
Authentication: https://massive.com/docs/rest

For the original 2026-12-07 exception, use unadjusted one-minute aggregate bars, timestamped at bar start. Compare 09:31 and 09:32 ET opens and the 15:59 ET close (not the next minute, auction print or adjusted daily close). The parser handles DST and half-days using the XNYS calendar and reports coverage without inventing missing bars.

With an authorized Massive API key already stored in your local environment, run from the repository root (never commit raw market data or keys; retain private under your data agreement):

```bash
set -euo pipefail
: "${MASSIVE_API_KEY:?Set your authorized key privately}"
umask 077
work=$(mktemp -d)
for symbol in QQQ TQQQ; do
  curl --fail --silent --show-error --max-time 40 \
    --header "Authorization: Bearer $MASSIVE_API_KEY" \
    "https://api.massive.com/v2/aggs/ticker/$symbol/range/1/minute/2026-12-07/2026-12-07?adjusted=false&sort=asc&limit=50000" \
    --output "$work/$symbol.json"
done
python -m research.independent_minute_audit \
  --qqq "$work/QQQ.json" --tqqq "$work/TQQQ.json"
```

The report gives SHA-256 of exact response bytes, selected UTC timestamps, coverage, six price deviations in basis points, and distances to the original disputed receipt and Yahoo refetch separately. The default 10 bps threshold is exploratory, not a release gate. Vendor aggregation eligibility and corrections can legitimately differ; a numerical match cannot authenticate the source or certify fills. Source response identity, permissions, original timestamped receipt payload and independent verification remain open. An offline JSON file is not proof that a vendor delivered the contents. All test fixtures are synthetic. No production changes, AWS actions or orders.
