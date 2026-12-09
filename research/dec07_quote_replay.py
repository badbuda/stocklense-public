"""Reproduce the Monday price discrepancy without editing the original ledger."""
import json
import math
import re
from urllib.parse import urlparse
from pathlib import Path
from research.receipt_attribution import load, check, match, bridge
from stocklens import paper
from paper_rebalance_math import weight_gap

ROOT = Path(__file__).parent / "reports/epoch5_dec07"
DAY = "2026-12-07"


def replay(sources, *, tqqq_0932_override=None):
    rows, fills, daily = load(ROOT)
    old, old_fills, _ = load()
    check(rows[:-1] == old and fills[:len(old_fills)] == old_fills, "prefix changed")
    result = bridge(rows, fills, daily, through=DAY)[-1]
    prices = {}
    expected_bars = {DAY + 'T' + t for t in ('14:31', '14:32', '20:59')}
    check(len(sources) == 8, 'source coverage')
    check(all(s.get('symbol') in paper.SYMBOLS for s in sources), 'source symbol')
    for s in sources:
        url = urlparse(s.get('url', ''))
        check(url.scheme == 'https' and url.hostname in {
            'query1.finance.yahoo.com', 'query2.finance.yahoo.com'}
            and url.path == '/v8/finance/chart/' + s['symbol'], 'source identity')
        check(isinstance(s.get('sha256'), str) and
              re.fullmatch(r'[0-9a-f]{64}', s['sha256']) is not None, 'source hash format')
        bars = s.get('bars_utc', {})
        check(set(bars) == expected_bars and all(
            type(v) in (int, float) and math.isfinite(v) and v > 0
            for v in bars.values()), 'invalid selected bars')
    for symbol in paper.SYMBOLS:
        views = [s for s in sources if s["symbol"] == symbol]
        check(len(views) == len({s["url"] for s in views}) == 4, "source coverage")
        check(all(v["bars_utc"] == views[0]["bars_utc"] for v in views), "window conflict")
        prices[symbol] = views[0]["bars_utc"]
    p31, p32, close = [{s: b[DAY+"T"+t] for s, b in prices.items()}
                       for t in ("14:31", "14:32", "20:59")]
    if tqqq_0932_override is not None:
        check(type(tqqq_0932_override) in (int, float) and
              math.isfinite(tqqq_0932_override) and tqqq_0932_override > 0,
              'invalid counterfactual price')
        p32['TQQQ'] = tqqq_0932_override
    prev = old[-1]
    state = paper.new_state()
    state.update(cash=float(prev["cash"]), shares={s:int(prev[s.lower()+"_shares"]) for s in prices})
    weights = dict(QQQ=.861875, TQQQ=.123125)
    gap = weight_gap(state["shares"], weights, p31, paper._portfolio_value(state,p31))
    signal = {"latest": {"asof_date": prev["session_date"], "qqq_weight": weights["QQQ"],
                         "tqqq_weight": weights["TQQQ"]}, "action":"NO_CHANGE"}
    market = paper.SessionMarket(DAY,p31,p32,close,{}, {})
    orders = paper.rebalance_if_required(state,signal,market,False)
    for s in prices:
        match(rows[-1][s.lower()+"_close"],close[s],"mark")
    actual = fills[len(old_fills):]
    check(len(actual) == len(orders) == 2, "order count")
    differences = []
    for a, b in zip(actual,orders):
        check(all(a[k] == b[k] for k in ("symbol","time_et","side")), "fill identity")
        if abs(float(a["reference_price"])-b["reference_price"]) > 1e-7 or int(a["qty"]) != b["qty"]:
            differences.append([a["symbol"],a["time_et"],float(a["reference_price"]),
                                b["reference_price"],int(a["qty"]),b["qty"]])
    revised = paper._portfolio_value(state,close)
    return dict(result, gap_bps=gap*10000, replay_equity=revised, delta=revised-result["paper"],
                differences=differences, price_status="BLOCKED" if differences else "SAME_VENDOR_ONLY",
                counterfactual=tqqq_0932_override is not None,
                tqqq_buy_qty=next(o["qty"] for o in orders if o["symbol"]=="TQQQ" and o["side"]=="BUY"),
                independent_vendor_verified=False)


if __name__ == "__main__":
    print(json.dumps(replay(json.loads((ROOT/"input.json").read_text())["sources"]),indent=2))
