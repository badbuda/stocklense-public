# StockLens 8.0 Shadow Signal

**As of completed QQQ close:** 2026-12-01  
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

- QQQ adjusted close: **670.0100**
- SMA50: **703.0358**
- SMA200: **683.3921**
- VOL20 annualized: **48.19%**
- MOM12: **8.71%**

## Frozen execution plan

Signal uses the latest **completed** QQQ daily close only.

If the target changed:
- reductions / sells: next session open + 1 minute
- additions / buys: next session open + 2 minutes

**Broker integration is disabled. This is shadow-only.**

## Data audit

- Rows: 4759
- First date: 2008-01-02
- Last date: 2026-12-01
- Source: QQQ adjusted daily data
- Raw last date: 2026-12-02
- Last completed date used: 2026-12-01
- Dropped incomplete current session: **True**
- NY validation time: 2026-12-02T13:34:24.459488-05:00
