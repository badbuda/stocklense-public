"""HPS event-label feasibility study, not a prospective or universe backtest."""
from __future__ import annotations
import argparse
from datetime import date
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import exchange_calendars as xcals

HORIZONS=(20,60,120,250)
SYMBOLS=("HPS-A.TO","XIC.TO")
CUTOFF="2026-12-07"
START="2022-01-01"
MOMENTUM=60
THRESHOLD=50.0
def valid_price(x):
    return isinstance(x,(float,int)) and not isinstance(x,bool) and math.isfinite(x) and x>0

def prices_for(rows):
    out={}
    for r in rows:
        d=r["date"]
        date.fromisoformat(d)
        if d in out: raise ValueError("duplicate price date")
        if not all(valid_price(r[k]) for k in ("open","close")): raise ValueError("bad price")
        out[d]=r
    return out

def sessions(start=START,end=CUTOFF):
    cal=xcals.get_calendar("XTSE")
    return [str(x.date()) for x in cal.sessions_in_range(start,end)]

def label(days, a, b, i, h):
    if i<0 or i+h>len(days): return None
    window=days[i:i+h]
    if any(d not in a or d not in b for d in window): return None
    s,e=window[0],window[-1]
    ra=a[e]["close"]/a[s]["open"]-1
    rb=b[e]["close"]/b[s]["open"]-1
    return {"entry":s,"exit":e,"stock_return":ra,"benchmark_return":rb,
            "excess_return":ra-rb,"relative_log_return":math.log1p(ra)-math.log1p(rb)}

def momentum(days,a,b,i):
    if i<MOMENTUM+1:return None
    window=days[i-MOMENTUM-1:i]
    if any(d not in a or d not in b for d in window):return None
    s,e=window[0],window[-1]
    return math.log(a[e]["close"]/a[s]["close"])-math.log(b[e]["close"]/b[s]["close"])

def matched(days,a,b,i,h,event_indices):
    m=momentum(days,a,b,i)
    if m is None:return []
    candidates=[]
    for j in range(max(MOMENTUM+1,i-504),i-h+1):
        # Controls finish before the event. Exclude any control outcome window
        # containing a release in this register. No forward return in matching.
        if any(j<=k<j+h for k in event_indices):continue
        jm=momentum(days,a,b,j)
        if jm is None or abs(jm-m)>.05:continue
        r=label(days,a,b,j,h)
        if r is not None:candidates.append((abs(jm-m),j,r))
    selected=[]
    for dist,j,r in sorted(candidates,key=lambda x:(x[0],x[1])):
        if any(abs(j-k)<h for k,_ in selected):continue
        selected.append((j,r))
        if len(selected)==10:break
    return [r for _,r in selected]

def study(register,raw,days):
    if register.get("research_only") is not True:raise ValueError("not research")
    if days!=sorted(set(days)):raise ValueError("bad session grid")
    a,b=(prices_for(raw[x]) for x in SYMBOLS)
    events=[]
    for r in register["records"]:
        d=date.fromisoformat(r["published"]).isoformat()
        i=next((k for k,v in enumerate(days) if v>d),None)
        if i is None:continue
        g=r.get("backlog_yoy")
        scope=r.get("backlog_scope")
        if g is not None and (scope!="consolidated" or not math.isfinite(g)):
            raise ValueError("invalid backlog scope or value")
        events.append((r,i, None if g is None else g>=THRESHOLD))
    indices=[i for _,i,_ in events]
    out=[]
    for r,i,trigger in events:
        item={"quarter":r["quarter"],"published":r["published"],"entry":days[i],
              "backlog_yoy":r.get("backlog_yoy"),"trigger":trigger,"horizons":{}}
        for h in HORIZONS:
            x=label(days,a,b,i,h)
            if x is None:
                item["horizons"][str(h)]={"status":"UNMATURED" if i+h>len(days) else "MISSING_SESSIONS"}
                continue
            controls=matched(days,a,b,i,h,indices) if trigger is True else []
            item["horizons"][str(h)]={"status":"OBSERVED","label":x,
                "matched_prior_nonoverlapping_controls":len(controls),
                "control_median_excess":median(c["excess_return"] for c in controls) if controls else None}
        out.append(item)
    summary={}
    for h in HORIZONS:
        groups={}
        for name,t in (("trigger",True),("known_nontrigger",False),("unknown",None)):
            rows=[x for x in out if x["trigger"] is t and x["horizons"][str(h)]["status"]=="OBSERVED"]
            values=[x["horizons"][str(h)]["label"]["excess_return"] for x in rows]
            last=-1;n=0
            for x in sorted(rows,key=lambda x:x["entry"]):
                i=days.index(x["entry"])
                if i>last:n+=1;last=i+h-1
            groups[name]={"observed":len(rows),"nonoverlapping":n,
                          "median_excess":median(values) if values else None}
        summary[str(h)]=groups
    return {"status":"DESCRIPTIVE_OBSERVED_LABELS" if any(v["trigger"]["observed"] for v in summary.values()) else "BLOCKED_NO_OBSERVED_TRIGGER_LABELS",
        "promotion_allowed":False,"strict_pit_eligible":0,"threshold_pct":THRESHOLD,
        "events":out,"summary":summary,
        "limitations":["Retrospective chosen winner and hypothesis; no independent historical first-seen receipt, no cross-sectional universe, no delisted securities, no execution fees/tax, no statistical inference. Adjusted OHLC is a vendor total-return proxy, not raw executable quotes. Prior controls are descriptive and may be scarce. Unknown backlog is never a nontrigger."]}

def fetch(symbol):
    import yfinance as yf
    from datetime import timedelta
    df=yf.Ticker(symbol).history(start=START,end=(date.fromisoformat(CUTOFF)+timedelta(days=1)).isoformat(),interval="1d",auto_adjust=True,raise_errors=True)
    if df.empty:raise ValueError("empty history")
    rows=[{"date":str(i.date()),"open":float(r["Open"]),"close":float(r["Close"])} for i,r in df.iterrows()]
    prices_for(rows)
    return rows

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--register",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    register=json.loads(args.register.read_text())
    raw={}; errors={}; receipts={}
    for symbol in SYMBOLS:
        try:
            rows=fetch(symbol)
            raw[symbol]=rows
            receipts[symbol]={"rows":len(rows),"first":rows[0]["date"],"last":rows[-1]["date"],
                "canonical_adjusted_ohlc_sha256":hashlib.sha256(json.dumps(rows,sort_keys=True,allow_nan=False).encode()).hexdigest()}
        except Exception as e:
            errors[symbol]=type(e).__name__+": "+str(e)[:300]
    if errors:
        result={"status":"BLOCKED_PRICE_PROVIDER","errors":errors,"promotion_allowed":False}
    else:
        result=study(register,raw,sessions())
    result["receipts"]=receipts
    result["cutoff"]=CUTOFF
    result["provider"]="Yahoo Finance via yfinance; retrospectively retrieved adjusted OHLC"
    args.output.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="events"},indent=2,allow_nan=False))
if __name__=="__main__": main()
