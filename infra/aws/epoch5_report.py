"""Offline public demo report constructed only from reconciled ST receipts."""
import csv
import hashlib
import html
import json
import math
from pathlib import Path

from infra.aws.epoch5_portal_reader import FIRST


def observation(paper, signal, signal_meta, paper_meta, continuity_meta):
    row = paper["row"]
    latest = signal["latest"]
    features = latest["features"]
    day = {key: row[key] for key in (
        "session_date", "signal_date", "paper_action", "target_leverage", "cash",
        "qqq_shares", "tqqq_shares", "qqq_close", "tqqq_close", "equity",
        "trade_count_session", "turnover_notional", "cumulative_fees",
        "cumulative_slippage_cost", "dividends_credited_session")}
    day.update({key: features[key] for key in ("close", "sma50", "sma200", "vol20", "mom12")})
    day.update(signal_action=signal["action"], signal_saved_utc=signal_meta["saved_at_utc"],
               signal_sha256=signal_meta["sha256"], paper_sha256=paper_meta["sha256"],
               continuity_sha256=continuity_meta["sha256"],
               feature_window_sha256=signal["data_audit"]["feature_window_sha256"])
    trades = [{k: trade[k] for k in (
        "execution_session", "signal_date", "time_et", "symbol", "side", "qty",
        "reference_price", "modeled_fill_price", "gross_notional", "fee", "modeled_slippage_cost")}
              for trade in paper["trades"]]
    return day, trades


def table(rows, columns):
    headers = "".join(f"<th>{html.escape(k)}</th>" for k in columns)
    body = []
    for row in rows:
        cells = []
        for key in columns:
            value = row[key]
            label = f"{value:,.5f}" if isinstance(value, float) else str(value)
            cells.append(f"<td>{html.escape(label)}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return "<table><tr>" + headers + "</tr>" + "".join(body) + "</table>"


def write_report(observations, folder):
    days = [dict(day) for day, _ in observations]
    trades = [trade for _, fills in observations for trade in fills]
    dates = [d["session_date"] for d in days]
    if not dates or dates[0] != FIRST or dates != sorted(set(dates)):
        raise ValueError("INVALID_REPORT_SEQUENCE")
    previous = 100000
    for day in days:
        day["daily_pnl_usd"] = day["equity"] - previous
        day["net_pnl_usd"] = day["equity"] - 100000
        day["paper_index"] = 100 * day["equity"] / days[0]["equity"]
        day["qqq_price_index"] = 100 * day["qqq_close"] / days[0]["qqq_close"]
        previous = day["equity"]
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in (("sessions", days), ("trades", trades)):
        with (folder / (name + ".csv")).open("w", newline="", encoding="utf-8") as out:
            if rows:
                writer = csv.DictWriter(out, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
    series = [("paper_index", "#126956"), ("qqq_price_index", "#994600")]
    values = [day[key] for day in days for key, _ in series]
    if not all(map(math.isfinite, values)):
        raise ValueError("INVALID_REPORT_INDEX")
    lo, hi = min(values), max(values)
    chart = []
    for key, color in series:
        points = []
        for i, day in enumerate(days):
            x = 12 + 676 * i / max(1, len(days)-1)
            y = 165 - 150 * (day[key]-lo) / max(hi-lo, 0.01)
            points.append(f"{x:.2f},{y:.2f}")
        chart.append(f'<polyline points="{" ".join(points)}" fill="none" stroke="{color}" stroke-width="3"/>')
    page = f"""<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8">
<title>StockLens | ST Paper</title>
<style>body{{font:16px system-ui;margin:3%;color:#143047}}table{{direction:ltr;border-collapse:collapse}}
td,th{{padding:8px;border-bottom:1px solid #cad5df;white-space:nowrap}}div{{overflow:auto}}
svg{{max-width:800px;width:100%;background:#f6f8fc}}a{{margin-left:18px}}</style>
<h1>ספר הדגמה ST · {dates[-1]}</h1>
<p>שווי מדומה {previous:,.2f} דולר · רווח מצטבר {previous-100000:+,.2f} דולר · {len(trades)} פעולות</p>
<p><a href="sessions.csv" download>הורדת נתונים ואינדיקטורים</a>
<a href="trades.csv" download>הורדת פעולות ועלויות</a></p>
<p>שתי הסדרות מתחילות ב־100 בסגירה הראשונה. בירוק שווי Paper לאחר עלויות, בחום מחיר QQQ ללא דיבידנדים.
המחירים מבוססים על מקור יחיד. עמלות והחלקה מחושבות במודל.</p>
<svg viewBox="0 0 700 180" role="img" aria-label="Paper and QQQ indexed to first close">{''.join(chart)}</svg>
<h2>שווי, ביצועים וחשיפה</h2><div>{table(days, ('session_date','equity','daily_pnl_usd','paper_index','qqq_price_index','target_leverage','cash','qqq_shares','tqqq_shares'))}</div>
<h2>הסיגנל ששימש לביצוע</h2><div>{table(days, ('signal_date','signal_action','paper_action','close','sma50','sma200','vol20','mom12'))}</div>
<h2>פעולות מדומות</h2><div>{table(trades, list(trades[0])) if trades else 'אין פעולות'}</div></html>"""
    (folder / "index.html").write_text(page, encoding="utf-8")
    hashes = {name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
              for name in ("sessions.csv", "trades.csv", "index.html")}
    (folder / "manifest.json").write_text(json.dumps(hashes, indent=2), encoding="utf-8")
    print("ST_REPORT", len(days), len(trades), hashes)
