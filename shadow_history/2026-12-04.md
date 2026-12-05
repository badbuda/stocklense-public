# StockLens 8.0 Shadow Signal

**As of completed QQQ close:** 2026-12-04  
**Action:** NO_CHANGE  
**Changed vs prior session:** NO

## Current state

- Level: **1**
- Defense: **OFF**
- Target leverage: **1.25x**
- QQQ target weight: **86.19%**
- TQQQ target weight: **12.31%**
- Cash / buffer: **1.50%**

## Features

- QQQ adjusted close: **654.4100**
- SMA50: **698.2970**
- SMA200: **684.3342**
- VOL20 annualized: **43.03%**
- MOM12: **5.45%**

## Frozen execution plan

Signal uses the latest **completed** QQQ daily close only.

If the target changed:
- reductions / sells: next session open + 1 minute
- additions / buys: next session open + 2 minutes

**Broker integration is disabled. This is shadow-only.**

## Data audit

- Rows: 4762
- First date: 2008-01-02
- Last date: 2026-12-04
- Source: QQQ adjusted daily data
- Raw last date: 2026-12-04
- Last completed date used: 2026-12-04
- Dropped incomplete current session: **False**
- NY validation time: 2026-12-04T23:34:12.955951-05:00
