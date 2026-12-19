"""Reproduce a blocked Shadow run's momentum jump from its archived inputs.

Research/diagnostic only: no change to anomaly_detector, the frozen strategy,
readiness, publishing, trades or AWS. The observed-ETF archive is same-vendor
evidence, not an independent source. A mathematical explanation of the
relative change does not authorize clearing the anomaly.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
import statistics
import zipfile

FIELDS = {"close": .15, "sma50": .05, "sma200": .02, "vol20": .75, "mom12": .75}
PRICE = "research/data/observed_etf_qqq_tqqq_adjusted.csv"
REPLAY = "historical_replay/daily_states.csv"
SIGNAL = "output/latest_signal.json"
GUARD = "shadow_history/automation_guard.json"
HEALTH = "shadow_history/health.json"
LIMIT = 20_000_000


def need(ok, message):
    if not ok:
        raise ValueError(message)


def rel(old, new):
    return abs(new - old) / (abs(old) or 1)


def threshold(history, floor):
    med = statistics.median(history) if history else 0
    mad = statistics.median([abs(x-med) for x in history]) if history else 0
    return max(floor, med + 12*mad)


def csv_rows(raw):
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))


def finite(values):
    return all(math.isfinite(v) for v in values)


def load_documents(raw):
    need(0 < len(raw) <= LIMIT, "ARCHIVE_SIZE")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        need(len(names) == len(set(names)), "DUPLICATE_ARCHIVE_NAMES")
        out = {}
        for p in (PRICE, REPLAY, SIGNAL, GUARD, HEALTH):
            need(p in names and 0 < z.getinfo(p).file_size <= LIMIT, "MISSING_OR_LARGE:" + p)
            out[p] = z.read(p)
        return out


def sorted_sessions(rows, field):
    dates = [r[field] for r in rows]
    need(dates == sorted(set(dates))
         and all(re.fullmatch(r"\d{4}-\d\d-\d\d", d) for d in dates),
         "UNSORTED_OR_DUPLICATE_SESSIONS")
    return dates


def audit(raw, expected_sha256):
    digest = hashlib.sha256(raw).hexdigest()
    need(re.fullmatch("[0-9a-f]{64}", expected_sha256) is not None and
         digest == expected_sha256, "ARCHIVE_SHA_MISMATCH")
    d = load_documents(raw)
    prices, replay = csv_rows(d[PRICE]), csv_rows(d[REPLAY])
    signal, guard, health = (json.loads(d[p]) for p in (SIGNAL, GUARD, HEALTH))
    dates = sorted_sessions(prices,"date")
    replay_days = sorted_sessions(replay,"asof_date")
    closes = [float(r["qqq_adjusted_close"]) for r in prices]
    tqqq = [float(r["tqqq_adjusted_close"]) for r in prices]
    need(len(closes) >= 314 and len(replay) >= 62 and finite(closes+tqqq)
         and min(closes+tqqq)>0, "PRICE_HISTORY_INVALID")
    need(dates[-2:] == replay_days[-2:] and dates[-1] == signal["latest"]["asof_date"]
         and dates[-2] == signal["previous"]["asof_date"]
         and guard["signal_date"] == health["asof_date"] == dates[-1]
         and guard["status"] == "BLOCKED"
         and guard["checks"]["paper_pipeline_ready"] is False
         and health["status"] == "RED" and "FEATURE_ANOMALY_BLOCK" in health["problems"]
         and signal["mode"] == "SHADOW_ONLY_NO_BROKER_ACTIONS"
         and signal["execution_plan"]["broker_actions_enabled"] is False,
         "ARCHIVE_NOT_THE_BLOCKED_SIGNAL_RUN")
    mom = [closes[i]/closes[i-252]-1 for i in range(252,len(closes))]
    a,b = mom[-2:]
    for index, sr in ((-2,signal["previous"]),(-1,signal["latest"])):
        r=replay[index]
        need(abs(closes[index]-float(r["close"]))<=1e-8 and
             abs(closes[index]-float(sr["features"]["close"]))<=1e-8 and
             abs(mom[index]-float(r["mom12"]))<=2e-6 and
             abs(mom[index]-float(sr["features"]["mom12"]))<=2e-6,
             "MOMENTUM_OR_PRICE_REPRODUCTION_FAILED")
    checks = {}
    for k, floor in FIELDS.items():
        values = [float(r[k]) for r in replay]
        need(finite(values), "NONFINITE_REPLAY")
        hist = [rel(values[i-1], values[i]) for i in
                range(max(1,len(values)-61),len(values)-1)]
        jump, limit = rel(values[-2],values[-1]), threshold(hist,floor)
        checks[k] = {"relative_change":jump,"effective_limit":limit,"blocks":jump>limit}
    need(checks["mom12"]["blocks"], "MOMENTUM_GUARD_NOT_REPRODUCED")

    # Decompose change exactly into numerator and rolling denominator effects.
    old_close,new_close = closes[-2:]
    old_base,new_base = closes[-254:-252]
    numerator = (new_close-old_close)/old_base
    denominator = new_close/new_base - new_close/old_base
    need(abs((b-a)-(numerator+denominator))<=1e-12,"DECOMPOSITION_MISMATCH")
    # Descriptive history only. This is not a tuned or approved replacement.
    bands={k:{"sessions":0,"relative_alerts":0,"absolute_changes_ge_10pp":0}
           for k in ("abs_mom_below_5pp","abs_mom_5_to_10pp","abs_mom_at_least_10pp")}
    for i in range(61,len(mom)):
        old,new=mom[i-1],mom[i]
        bucket=("abs_mom_below_5pp" if abs(old)<.05 else
                "abs_mom_5_to_10pp" if abs(old)<.10 else "abs_mom_at_least_10pp")
        history=[rel(mom[j-1],mom[j]) for j in range(i-60,i)]
        r=bands[bucket]; r["sessions"]+=1
        r["relative_alerts"]+=rel(old,new)>threshold(history,.75)
        r["absolute_changes_ge_10pp"]+=abs(new-old)>=.10
    return {"status":"SAME_VENDOR_MOMENTUM_JUMP_REPRODUCED_NOT_CLEARED",
            "archive_sha256":digest,"session":dates[-1],"previous_session":dates[-2],
            "momentum_previous":a,"momentum_current":b,
            "momentum_change_pp":100*(b-a),"relative_change":rel(a,b),
            "previous_252_session_close":old_base,"current_252_session_close":new_base,
            "previous_base_session":dates[-254],"current_base_session":dates[-253],
            "qqq_adjusted_daily_return":new_close/old_close-1,
            "tqqq_adjusted_daily_return":tqqq[-1]/tqqq[-2]-1,
            "numerator_effect_pp":100*numerator,"rolling_base_effect_pp":100*denominator,
            "reconstructed_guard":checks,"history_bands":bands,
            "historical_check_sessions":sum(x["sessions"] for x in bands.values()),
            "independent_vendor_verified":False,"anomaly_cleared":False,
            "guard_changed":False,"execution_authorized":False,
            "historical_alerts_are_not_validated_false_positives":True}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("--sha256",required=True)
    args=p.parse_args()
    print(json.dumps(audit(args.archive.read_bytes(),args.sha256),indent=2,sort_keys=True))


if __name__=="__main__":
    main()
