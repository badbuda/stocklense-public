# SL-62 | Overnight exposure across 35 cost and period combinations

Run the Python block from the root of PR 181 at commit 4686c68a0b648a27e9d24abd44aea77d742437d2. The script verifies every consecutive signal date and matches the full baseline NAV path. The frozen sample contains 4,191 adjusted daily bars from 2010-02-11 through 2026-10-09. Each slice restarts with USD 100,000 in cash. 2026 is partial. The prior signal determines exposure at close and the next open exits. Final NAV marks any final position without forced liquidation. Costs include 2 bp commission per side and the balance as slippage.

Reject nightly rotation for advancement. At 12 bp per side only 2022 beats the baseline among six slices, still losing 30.32%. Even at 2 bp it trails over the full sample. At extreme costs capital exhaustion prevents whole-share orders. These are retrospective pre-tax simulations. Independent holdout, auction prints, capacity, missed executions and FX-aware lot taxes remain unresolved.

```python
from research.overnight_session_timing_study import replay, load, frozen_run
rows = load()['daily']
assert all(b['signal']==a['date'] for a,b in zip(rows,rows[1:]))
assert replay(rows)['navs']==frozen_run(rows)['navs']
print('period,bps_per_side,base_usd,night_usd,night_orders,night_drawdown_pct')
for year in ['full','2015','2018','2020','2022','2025','2026']:
    sample = [r for r in rows if year=='full' or r['date'].startswith(year)]
    for cost in [2, 7, 12, 20, 30]:
        base, night = [replay(sample, day_fraction=d, fee=2, slip=cost-2) for d in (1,0)]
        high = 100000
        dd = 0
        for v in night['navs']:
            high = max(high,v)
            dd = min(dd,v/high-1)
        print(year,cost,round(base['navs'][-1],2),round(night['navs'][-1],2),
              night['orders'],round(100*dd,2),sep=',')
```

```csv
period,bps_per_side,base_usd,night_usd,night_orders,night_drawdown_pct
full,2,29851076.98,4627145.72,8899,-46.88
full,7,28524756.91,97618.75,8899,-65.94
full,12,27256917.95,2148.94,8899,-98.14
full,20,25341001.53,34.59,7362,-99.97
full,30,23129571.61,6.58,4728,-99.99
2015,2,98458.65,110352.37,579,-28.64
2015,7,98254.71,86123.57,579,-30.32
2015,12,98036.44,67201.52,579,-41.06
2015,20,97697.11,45164.5,579,-59.09
2015,30,97290.25,27458.59,579,-74.14
2018,2,94093.72,128626.78,564,-12.71
2018,7,93846.56,101142.75,564,-19.09
2018,12,93613.7,79516.16,564,-29.43
2018,20,93242.55,54088.9,564,-48.08
2018,30,92759.05,33385.6,564,-66.9
2020,2,227208.29,157895.18,657,-46.86
2020,7,226536.95,123114.56,657,-48.18
2020,12,225884.53,96002.19,657,-49.46
2020,20,224834.23,64438.98,657,-52.17
2020,30,223518.54,39154.19,657,-64.42
2022,2,55796.49,81105.73,280,-20.31
2022,7,55565.91,75184.69,280,-25.4
2022,12,55337.88,69676.52,280,-30.36
2022,20,54975.81,61704.13,280,-38.3
2022,30,54506.94,52980.56,280,-47.02
2025,2,126965.75,131962.19,587,-35.2
2025,7,126706.39,103237.33,587,-40.4
2025,12,126466.57,80714.27,587,-45.22
2025,20,126056.0,54408.19,587,-53.61
2025,30,125523.28,33258.29,587,-69.73
2026,2,146984.05,116968.62,441,-26.21
2026,7,146542.1,96688.27,441,-28.37
2026,12,146091.73,79913.86,441,-31.74
2026,20,145407.7,58873.27,441,-45.49
2026,30,144561.94,40161.71,441,-61.28
```
