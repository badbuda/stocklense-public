"""Retrospective dated-release operating study; never a live signal."""
import argparse
import json
import math
from datetime import date
from pathlib import Path
from statistics import mean

def quarter_index(q):
    y, n = q.split("-Q")
    n = int(n)
    if n not in (1,2,3,4): raise ValueError("bad quarter")
    return int(y)*4+n

def validate(d):
    if d.get("research_only") is not True: raise ValueError("research only")
    rows=d["records"]
    keys=[quarter_index(r["quarter"]) for r in rows]
    if keys != list(range(keys[0],keys[-1]+1)): raise ValueError("missing/duplicate quarter")
    dates=[date.fromisoformat(r["published"]) for r in rows]
    if dates != sorted(set(dates)): raise ValueError("nonmonotonic publication")
    for r in rows:
        if not r["url"].startswith("https://") or not math.isfinite(r["sales"]) or r["sales"]<=0: raise ValueError("bad record")
        if r["backlog_yoy"] is not None and r["backlog_scope"]!="consolidated": raise ValueError("mixed backlog scope")
        if date.fromisoformat(r["published"])>date.fromisoformat(d["retrieved_on"]): raise ValueError("future release")

def asof(d, day):
    validate(d)
    # Date-only observations become usable strictly AFTER publication day.
    return [r for r in d["records"] if r["published"]<day]

def growth(rows, i):
    return (rows[i]["sales"]/rows[i-4]["sales"]-1)*100 if i>=4 else None

def study(d):
    validate(d)
    rows=d["records"]
    features=[]
    pairs=[]
    for i,r in enumerate(rows):
        g=growth(rows,i)
        previous=growth(rows,i-1) if i>=5 else None
        margin=None if r["adjusted_ebitda"] is None else 100*r["adjusted_ebitda"]/r["sales"]
        features.append({"quarter":r["quarter"],"published":r["published"],"sales_yoy_pct":g,
             "acceleration_pp":None if previous is None else g-previous,
             "adjusted_ebitda_margin_pct":margin,"backlog_yoy_pct":r["backlog_yoy"]})
        if g is None or i+1>=len(rows): continue
        target=growth(rows,i+1)
        pairs.append({"quarter":r["quarter"],"target_quarter":rows[i+1]["quarter"],
            "feature_date":r["published"],"target_available_date":rows[i+1]["published"],
            "current_yoy_pct":g,"next_yoy_pct":target,"persistence_error_pp":abs(target-g),
            "backlog_yoy_pct":r["backlog_yoy"],"acceleration_pp":None if previous is None else g-previous,
            "acceleration_correct":None if previous is None else (g>previous)==(target>g)})
    acc=[p for p in pairs if p["acceleration_correct"] is not None]
    back=[p for p in pairs if p["backlog_yoy_pct"] is not None]
    return {"status":"DESCRIPTIVE_ONLY_NO_EQUITY_RETURNS","rows":features,"pairs":pairs,
      "next_quarter_pairs":len(pairs),"persistence_mae_pp":mean(p["persistence_error_pp"] for p in pairs),
      "acceleration_direction_correct":sum(p["acceleration_correct"] for p in acc),"acceleration_pairs":len(acc),
      "consolidated_backlog_pairs":back,"strict_pit_eligible":0,
      "limitations":["Retrospective selection of a known winner, no contemporaneous delivery proof, overlapping operating comparisons, acquisition-driven growth, no return labels or control universe. No thresholds optimized."]}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--input",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    a.output.write_text(json.dumps(study(json.loads(a.input.read_text())),indent=2,allow_nan=False)+"\n")
