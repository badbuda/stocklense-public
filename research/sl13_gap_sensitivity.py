"""Offline, same-vendor HOLD sensitivity. Never accepts this as a receipt."""
import csv
import hashlib
import io
import json
from decimal import Decimal as D
from zipfile import ZipFile

SHA = ("f0cb37aa78c9ad33916ae14495d61e9b86dc69a5abc6537b30b78c55c759c61d",
       "c50430236a277a99cdee45b8ace1695714bbd83b1a1176d611e72b2962b04a87")
DAYS = ("2026-12-15", "2026-12-16", "2026-12-17")
TICKERS = ("QQQ", "TQQQ")
PATH = "research/data/observed_etf_qqq_tqqq_adjusted.csv"


def require(ok):
    if not ok:
        raise ValueError("UNVERIFIED_HOLD_INPUT")


def read(raw, digest, days):
    require(hashlib.sha256(raw).hexdigest() == digest)
    with ZipFile(io.BytesIO(raw)) as z:
        require(z.namelist().count(PATH) == 1 and z.getinfo(PATH).file_size < 5000000)
        rows = list(csv.DictReader(io.StringIO(z.read(PATH).decode())))
    dates = [r["date"] for r in rows]
    require(dates == sorted(set(dates)) and dates[-len(days):] == list(days))
    prices = [[D(r[s.lower()+"_adjusted_close"]) for s in TICKERS]
              for r in rows[-len(days):]]
    require(all(x.is_finite() and x > 0 for row in prices for x in row))
    return prices


def estimate(state, marks, prices):
    require(state["last_mark_session"] == DAYS[0] and set(state["shares"]) == set(TICKERS))
    q = [state["shares"][k] for k in TICKERS]
    require(all(type(x) is int and x >= 0 for x in q))
    cash, nav = D(str(state["cash"])), D(str(state["last_equity"]))
    base = [D(str(marks[k])) for k in TICKERS]
    require(all(x.is_finite() and x > 0 for x in base+[nav]) and cash.is_finite() and cash>=0)
    require(len(prices)==3 and all(len(row)==2 and all(x.is_finite() and x>0 for x in row) for row in prices))
    def value(p):
        return cash + sum(n*x for n,x in zip(q,p))
    require(abs(value(base)-nav) < D(".00001"))
    rows = []
    for day, p in zip(DAYS, prices):
        ratios = [b*x/y for b,x,y in zip(base,p,prices[0])]
        rows.append(dict(session=day, adjusted_close_proxy=str(value(p)),
                         anchored_change=str(nav+value(p)-value(prices[0])),
                         anchored_return=str(value(ratios))))
    return dict(status="HYPOTHETICAL_HOLD_SENSITIVITY",rows=rows,
                verified_paper_nav=None, independent_source=False, recovery_authorized=False,
                assumptions="Fixed shares and cash. No separate distributions or fills modeled. Adjusted returns can embed distributions.")


def run(raw227,raw228,state,marks):
    short=read(raw227,SHA[0],DAYS[:2])
    full=read(raw228,SHA[1],DAYS)
    require(short==full[:2])
    return dict(estimate(state,marks,full),archive_sha256=SHA,overlap_prices_matched=4)


if __name__=="__main__":
    import sys
    from pathlib import Path
    a,b,anchor=map(Path,sys.argv[1:])
    print(json.dumps(run(a.read_bytes(),b.read_bytes(),**json.loads(anchor.read_text())),indent=2))
