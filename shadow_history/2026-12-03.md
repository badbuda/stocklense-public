# StockLens 8.0 Shadow Signal

**As of completed QQQ close:** 2026-12-03  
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

- QQQ adjusted close: **672.1600**
- SMA50: **700.0308**
- SMA200: **684.0693**
- VOL20 annualized: **48.14%**
- MOM12: **8.57%**

## Frozen execution plan

Signal uses the latest **completed** QQQ daily close only.

If the target changed:
- reductions / sells: next session open + 1 minute
- additions / buys: next session open + 2 minutes

**Broker integration is disabled. This is shadow-only.**

## Data audit

- Rows: 4761
- First date: 2008-01-02
- Last date: 2026-12-03
- Source: QQQ adjusted daily data
- Raw last date: 2026-12-03
- Last completed date used: 2026-12-03
- Dropped incomplete current session: **False**
- NY validation time: 2026-12-04T06:52:17.312600-05:00
