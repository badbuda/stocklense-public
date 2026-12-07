# SL-62 follow-up — sparse overnight transition sleeve

**Status: post-hoc exploratory research only. No model promotion.**

Source: bd2e53c6bbaa4d47247cc0b9c80094c268bb8354c1873c53901030f4b4011129; 4,191 observed adjusted daily sessions, 2010-02-11–2026-10-09.

## Fixed rule

When the prior-completed-session StockLens 8.0 target rises into 1.25x or 2.0x, transfer 5% of NAV from QQQ to TQQQ at that session's daily adjusted close proxy, then restore the unchanged frozen 8.0 target at the next session's daily adjusted open proxy. The sleeve does not add capital or exceed a 2.10x effective target.

This rule was evaluated after the historical sample had already been examined. It is not preregistered or out-of-sample.

Eligible transitions: **14**. All occurred by 2022; there were no eligible events in 2023–2026.

| Cost per side | Baseline ending NAV | Overlay ending NAV | Δ ending NAV | Δ MaxDD | Extra orders |
|---|---:|---:|---:|---:|---:|
| 2 + 5 bps | USD 28,524,756.91 | USD 28,604,400.59 | +USD 79,643.68 (+0.279%) | +0.048 pp | 46 |
| 2 + 10 bps | USD 27,256,917.95 | USD 27,299,877.43 | +USD 42,959.48 (+0.158%) | +0.035 pp | 46 |
| 2 + 20 bps | USD 24,883,052.45 | USD 24,862,109.64 | −USD 20,942.80 (−0.084%) | +0.009 pp | 46 |

At 2+10 bps, the CAGR difference is only **+0.0132 percentage points**. The extra 46 orders add approximately USD 2.98M of turnover, USD 595 in modeled fees and USD 2,976 in modeled slippage.

## Timing falsification

- One-session delayed overlay vs baseline: **−USD 97,438.61**.
- Reverse QQQ/TQQQ tilt on the same dates vs baseline: **−USD 170,362.32**.
- 1,000 matched placebo schedules preserve the event count by calendar year and destination level. The actual result ranks at the **88.2nd percentile**; 118 placebo schedules equal or beat it. The finite-sample one-sided exceedance rate is **11.89%**.

The matched-placebo rank is descriptive, not a formal significance test: the event rule was selected post hoc on a reused sample, and the 14 events are sparse and concentrated before 2023.

## Decision

Do **not** promote this overlay. The gain is economically tiny, disappears under the 20 bps slippage stress, reverses with one extra session of delay, and is not unusual enough against matched placebo dates. StockLens 8.0 remains the unchanged reference.

A future test would need to freeze the rule before collecting genuinely new forward observations.

## Limitations

- Yahoo auto-adjusted daily close/open are proxies, not actual MOC/MOO fills, NBBO quotes or broker executions.
- No Israeli tax-lot, FX, broker minimum, auction participation, market-impact or missed-fill model.
- The 2010–2026 history is reused research data; no independent holdout or statistical-significance claim.
- No AWS, ST/PROD, Paper ledger, broker, or real-order mutation.
