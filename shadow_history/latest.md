# StockLens 8.0 Shadow Signal

**As of completed QQQ close:** 2026-12-14  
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

- QQQ adjusted close: **631.8000**
- SMA50: **686.3412**
- SMA200: **685.4024**
- VOL20 annualized: **42.02%**
- MOM12: **1.47%**

## Frozen execution plan

Signal uses the latest **completed** QQQ daily close only.

If the target changed:
- reductions / sells: next session open + 1 minute
- additions / buys: next session open + 2 minutes

**Broker integration is disabled. This is shadow-only.**

## Data audit

- Rows: 4768
- First date: 2008-01-02
- Last date: 2026-12-14
- Source: QQQ adjusted daily data
- Raw last date: 2026-12-15
- Last completed date used: 2026-12-14
- Dropped incomplete current session: **True**
- NY validation time: 2026-12-15T12:04:20.955524-05:00
