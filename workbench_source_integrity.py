"""Current replay lineage, independent from the frozen LEAN fingerprint."""
import csv
import hashlib
import json
from datetime import date
from pathlib import Path

CSV = Path("historical_replay/daily_states.csv")
SUMMARY = Path("historical_replay/summary.json")
LATEST = Path("shadow_history/latest.json")
DATA = Path("docs/data.json")

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def replay_rows(path=CSV):
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    result = []
    prev = None
    for r in rows:
        lev = float(r["target_leverage"])
        event = None if prev is None or lev == prev else ("BUY_EXPOSURE" if lev > prev else "SELL_EXPOSURE")
        result.append({"date":r["asof_date"], "level":int(r["level"]), "leverage":lev,
                       **{k:float(r[k]) for k in ("close","sma50","sma200","vol20","mom12")},
                       "action":r["action"],"event":event})
        prev = lev
    return result

def source_contract():
    return {"csv_sha256":sha(CSV),"summary_sha256":sha(SUMMARY)}

def compare(w, manifest):
    errors = []
    try:
        rows = replay_rows()
        dates = [date.fromisoformat(r["date"]) for r in rows]
        rep = w["replay"]
        summary = json.loads(SUMMARY.read_text())
        latest = json.loads(LATEST.read_text())
        signal = json.loads(DATA.read_text())["signal"]
        if not dates or dates != sorted(set(dates)):
            errors.append("REPLAY_SOURCE_ORDER")
        else:
            first, last = dates[0].isoformat(), dates[-1].isoformat()
            if (summary["first_date"],summary["last_date"],summary["sessions"]) != (first,last,len(rows)):
                errors.append("REPLAY_SUMMARY_SOURCE")
            if (rep["start"],rep["end"],rep["sessions"]) != (first,last,len(rows)):
                errors.append("REPLAY_WORKBENCH_RANGE")
            if last != signal.get("asof_date"):
                errors.append("REPLAY_SIGNAL_ALIGNMENT")
        if rep["rows"] != rows:
            errors.append("REPLAY_ROW_CONTENT")
        if rep.get("source_contract") != source_contract():
            errors.append("REPLAY_SOURCE_HASH")
        if manifest.get("artifacts",{}).get(str(CSV)) != sha(CSV):
            errors.append("MANIFEST_REPLAY_HASH")
        fields = ("asof_date","level","target_leverage","features")
        expected = {k:latest["latest"][k] for k in fields}
        expected["action"] = latest["action"]
        if any(signal.get(k) != v for k,v in expected.items()):
            errors.append("DASHBOARD_SIGNAL_SOURCE")
        if any(w["live"].get(k) != v for k,v in expected.items()):
            errors.append("WORKBENCH_SIGNAL_SOURCE")
        if w["publication"].get("signal_asof") != expected["asof_date"]:
            errors.append("WORKBENCH_PUBLICATION_SIGNAL")
    except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError):
        errors.append("WORKBENCH_SOURCE_UNREADABLE")
    return errors
