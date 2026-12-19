# StockLens 8.0 Shadow Signal

**As of completed QQQ close:** 2026-12-18  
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

- QQQ adjusted close: **677.9000**
- SMA50: **678.1330**
- SMA200: **686.3508**
- VOL20 annualized: **44.31%**
- MOM12: **13.44%**

## Frozen execution plan

Signal uses the latest **completed** QQQ daily close only.

If the target changed:
- reductions / sells: next session open + 1 minute
- additions / buys: next session open + 2 minutes

**Broker integration is disabled. This is shadow-only.**

## Data audit

- Rows: 4772
- First date: 2008-01-02
- Last date: 2026-12-18
- Source: QQQ adjusted daily data
- Raw last date: 2026-12-18
- Last completed date used: 2026-12-18
- Dropped incomplete current session: **False**
- NY validation time: 2026-12-18T21:34:39.619082-05:00
