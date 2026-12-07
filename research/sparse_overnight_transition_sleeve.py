"""SL-62 follow-up: sparse one-night QQQ-to-TQQQ transition sleeve.

Post-hoc retrospective proxy research only. No MOC/MOO fill, broker execution,
tax-lot model, independent holdout, AWS mutation or model promotion.
"""
from __future__ import annotations
import argparse, json, math
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from observed_etf_two_question_audit import START_CAPITAL, _metrics, _prices
from stocklens.core import TARGET_INVESTED_FRACTION, weights_for_leverage
from tradable_tqqq_execution_comparison import _mark, _rebalance

SOURCE = Path("research/frozen_sources/observed_qqq_tqqq_ml_20100211_20261009.json")
OUT = Path("research/results/SL-62-sparse-overnight-transition.json")
SHA256 = "bd2e53c6bbaa4d47247cc0b9c80094c268bb8354c1873c53901030f4b4011129"
SLEEVE = 0.05
REPS = 1000
SEED = 62026


def load(path=SOURCE):
    src = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = src.get("daily", [])
    if (src.get("evidence") != "REAL_QQQ_TQQQ_ADJUSTED_DAILY_OPEN_EXECUTION_PROXY"
            or src.get("snapshot_sha256") != SHA256
            or src.get("full_lean_broker_parity") is not False
            or src.get("live_trading_authorized") is not False
            or len(rows) != 4191
            or src.get("period", {}).get("sessions") != len(rows)
            or rows[0]["date"] != "2010-02-11"
            or rows[-1]["date"] != "2026-10-09"):
        raise ValueError("UNTRUSTED_OR_INCOMPLETE_SOURCE")
    previous = None
    for row in rows:
        date.fromisoformat(row["date"])
        if previous is not None and row.get("signal") != previous:
            raise ValueError("SIGNAL_NOT_PREVIOUS_SESSION")
        if row.get("signal", "") >= row["date"] or row.get("contribution") != 0:
            raise ValueError("LOOKAHEAD_OR_EXTERNAL_CASHFLOW")
        if row.get("l") not in (0, 1.25, 2.0, 3.0):
            raise ValueError("UNKNOWN_FROZEN_LEVEL")
        if not all(isinstance(row.get(k), (int, float)) and
                   math.isfinite(row[k]) and row[k] > 0
                   for k in ("qo", "qc", "to", "tc")):
            raise ValueError("INVALID_PRICE")
        previous = row["date"]
    return src


def target(level):
    if level == 0:
        return {"QQQ": 0.0, "TQQQ": 0.0}
    q, t = weights_for_leverage(level)
    return {"QQQ": q * TARGET_INVESTED_FRACTION,
            "TQQQ": t * TARGET_INVESTED_FRACTION}


def detect_events(rows):
    events, records = set(), []
    for i in range(1, len(rows) - 1):
        before, after = float(rows[i-1]["l"]), float(rows[i]["l"])
        if before < after and after in (1.25, 2.0):
            events.add(i)
            records.append({"date": rows[i]["date"], "signal_date": rows[i]["signal"],
                            "from": before, "to": after})
    return events, records


def run(rows, events, *, fee=2.0, slip=10.0, delay=0, direction=1):
    if fee < 0 or slip < 0 or delay not in (0, 1) or direction not in (-1, 1):
        raise ValueError("INVALID_ASSUMPTION")
    p = {"cash": float(START_CAPITAL), "shares": {"QQQ": 0, "TQQQ": 0},
         "fees": 0.0, "slippage": 0.0, "trades": 0, "turnover_notional": 0.0}
    navs, previous, active = [], None, False
    for i, row in enumerate(rows):
        level = float(row["l"])
        weights, prices = target(level), _prices(row)
        if previous is None or level != previous or active:
            _rebalance(p, prices, weights, fee, slip)
            active = False
        eligible = level in (1.25, 2.0) and weights["QQQ"] >= SLEEVE
        if i-delay in events and eligible and i < len(rows)-1:
            shift = SLEEVE * direction
            tilted = {"QQQ": weights["QQQ"]-shift, "TQQQ": weights["TQQQ"]+shift}
            if min(tilted.values()) < -1e-12:
                raise ValueError("OVERLAY_EXCEEDS_BASE_WEIGHT")
            close_prices = {s: {"open": prices[s]["close"], "close": prices[s]["close"]}
                            for s in ("QQQ", "TQQQ")}
            _rebalance(p, close_prices, tilted, fee, slip)
            active = True
        nav = _mark(p, prices, "close")
        if not math.isfinite(nav) or nav <= 0 or p["cash"] < -1e-5:
            raise ValueError("INVALID_ACCOUNT")
        navs.append(nav)
        previous = level
    stats = _metrics(navs, [r["date"] for r in rows], START_CAPITAL)
    return {**stats, "orders": p["trades"], "modeled_fees": p["fees"],
            "modeled_slippage": p["slippage"],
            "turnover_notional": p["turnover_notional"], "navs": navs}


class LCG:
    def __init__(self, seed=SEED):
        self.state = seed & 0xFFFFFFFF

    def random(self):
        self.state = (1664525*self.state + 1013904223) & 0xFFFFFFFF
        return self.state / 4294967296.0


def matched_placebo(rows, actual, rng):
    counts = Counter((rows[i]["date"][:4], float(rows[i]["l"])) for i in sorted(actual))
    pools = defaultdict(list)
    for i in range(1, len(rows)-1):
        key = (rows[i]["date"][:4], float(rows[i]["l"]))
        if i not in actual and key[1] in (1.25, 2.0):
            pools[key].append(i)
    selected = set()
    for key, count in counts.items():
        pool = list(pools[key])
        if len(pool) < count:
            raise ValueError("INSUFFICIENT_PLACEBO_POOL")
        for j in range(len(pool)-1, 0, -1):
            k = int(rng.random()*(j+1))
            pool[j], pool[k] = pool[k], pool[j]
        selected.update(pool[:count])
    return selected


def placebo_test(rows, actual, baseline_end, actual_delta, repetitions=REPS):
    rng, deltas = LCG(), []
    for _ in range(repetitions):
        placebo = matched_placebo(rows, actual, rng)
        deltas.append(run(rows, placebo)["ending_equity"]-baseline_end)
    deltas.sort()
    n = len(deltas)
    exceed = sum(x >= actual_delta for x in deltas)
    return {"repetitions": n, "seed": SEED,
            "p05_delta_usd": deltas[int(.05*(n-1))],
            "median_delta_usd": deltas[int(.50*(n-1))],
            "p95_delta_usd": deltas[int(.95*(n-1))],
            "actual_percentile": sum(x <= actual_delta for x in deltas)/n,
            "placebos_equal_or_better": exceed,
            "finite_sample_one_sided_exceedance_rate": (exceed+1)/(n+1),
            "formal_significance_claim": False}


def compact(result):
    return {k: v for k, v in result.items() if k != "navs"}


def evaluate(src, repetitions=REPS):
    rows = src["daily"]
    events, records = detect_events(rows)
    if len(events) != 14:
        raise ValueError("UNEXPECTED_EVENT_COUNT")
    costs = []
    for slip in (5.0, 10.0, 20.0):
        base, overlay = run(rows, set(), slip=slip), run(rows, events, slip=slip)
        costs.append({
            "fee_bps_per_side": 2.0, "slippage_bps_per_side": slip,
            "baseline": compact(base), "overlay": compact(overlay),
            "delta_ending_equity_usd": overlay["ending_equity"]-base["ending_equity"],
            "delta_ending_equity_pct": overlay["ending_equity"]/base["ending_equity"]-1,
            "delta_max_drawdown_pp": 100*(overlay["max_drawdown"]-base["max_drawdown"]),
            "extra_orders": overlay["orders"]-base["orders"],
            "extra_fees_usd": overlay["modeled_fees"]-base["modeled_fees"],
            "extra_slippage_usd": overlay["modeled_slippage"]-base["modeled_slippage"],
            "extra_turnover_usd": overlay["turnover_notional"]-base["turnover_notional"],
        })
    base, actual = run(rows, set()), run(rows, events)
    delayed, reverse = run(rows, events, delay=1), run(rows, events, direction=-1)
    placebo = placebo_test(rows, events, base["ending_equity"],
                           actual["ending_equity"]-base["ending_equity"], repetitions)
    return {
        "experiment": "SL62_SPARSE_OVERNIGHT_TRANSITION_SLEEVE",
        "status": "POST_HOC_EXPLORATORY_RETROSPECTIVE_PROXY_ONLY",
        "source": {"sha256": src["snapshot_sha256"], **src["period"],
                   "price_source": "YAHOO_AUTO_ADJUSTED_DAILY_OPEN_CLOSE"},
        "design": {"frozen_stocklens8_unchanged": True,
                   "event_rule": "prior frozen level rises into 1.25x or 2.0x",
                   "entry": "same-session daily adjusted close proxy",
                   "exit": "next-session daily adjusted open proxy",
                   "sleeve": "transfer 5% NAV from QQQ to TQQQ for one night",
                   "max_effective_target_leverage": 2.10,
                   "fee_bps_per_side": 2.0, "slippage_scenarios_bps_per_side": [5,10,20],
                   "tax_model": "NOT_INCLUDED", "actual_moc_moo_or_broker_fills": False,
                   "independent_vendor_parity": False, "clean_holdout": False,
                   "post_hoc_not_preregistered": True},
        "event_count": len(events), "event_dates": records,
        "event_years": sorted({r["date"][:4] for r in records}),
        "cost_scenarios": costs, "baseline_2_plus_10": compact(base),
        "actual_overlay_2_plus_10": compact(actual),
        "one_session_delayed_2_plus_10": compact(delayed),
        "reverse_control_2_plus_10": compact(reverse),
        "matched_placebo_2_plus_10": placebo,
        "automatic_model_promotion": False, "automated_live_trading_authorized": False,
        "aws_or_paper_mutations": False,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--placebo-repetitions", type=int, default=REPS)
    args = parser.parse_args()
    result = evaluate(load(args.source), args.placebo_repetitions)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    print(json.dumps({"experiment": result["experiment"], "status": result["status"],
                      "events": result["event_count"], "placebos": result["matched_placebo_2_plus_10"]["repetitions"],
                      "output": str(args.out)}))


if __name__ == "__main__":
    main()
