"""Bounded read-only daily gap price evidence, not execution or recovery.

Fetch one day per request to avoid long-window missing final candles.
Cross-check unadjusted Yahoo close against Nasdaq historical close. Corporate
actions are reported by Yahoo alone: lack of an event in a valid complete
response is provider-reported absence, NOT independent verification.
Archive raw responses even when validation fails. Never write AWS.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import re
import csv
import io
import hashlib
import json
from pathlib import Path
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

import exchange_calendars as xcals

SYMBOLS = ("QQQ", "TQQQ")
ANCHOR = "2026-12-15"
FIRST_GAP = "2026-12-16"
NY = ZoneInfo("America/New_York")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def decode(raw):
    def unique(pairs):
        result = {}
        for k, v in pairs:
            require(k not in result, "DUPLICATE_JSON_FIELD")
            result[k] = v
        return result

    def invalid(_):
        raise ValueError("INVALID_JSON_CONSTANT")

    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid,
                      parse_float=Decimal)


def number(v):
    if isinstance(v, str):
        require(re.fullmatch(r"\$?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?", v.strip()),
                "INVALID_NUMERIC_FIELD")
    require(not isinstance(v, bool) and v is not None, "INVALID_NUMERIC_FIELD")
    try:
        d = Decimal(str(v).replace("$", "").replace(",", ""))
    except InvalidOperation as exc:
        raise ValueError("INVALID_NUMERIC_FIELD") from exc
    require(d.is_finite() and d > 0, "NONPOSITIVE_OR_NONFINITE_FIELD")
    return d


def day_of(ts):
    require(type(ts) is int, "INVALID_VENDOR_TIMESTAMP")
    return datetime.fromtimestamp(ts, NY).date().isoformat()


def chart_observation(symbol, day, yahoo):
    require(symbol in SYMBOLS, "UNSUPPORTED_SYMBOL")
    require(yahoo["chart"].get("error") is None, "YAHOO_CHART_ERROR")
    rr = yahoo["chart"]["result"]
    require(len(rr) == 1, "YAHOO_RESULT_COUNT")
    y = rr[0]
    require(y["meta"]["symbol"] == symbol and
            y["meta"]["exchangeTimezoneName"] == "America/New_York",
            "YAHOO_SYMBOL_OR_TZ_MISMATCH")
    meta = y["meta"]
    require(meta.get("currency", "USD") == "USD", "NON_USD_QUOTE")
    require(meta.get("instrumentType", "ETF") == "ETF", "NOT_ETF")
    require([day_of(ts) for ts in y["timestamp"]] == [day],
            "YAHOO_SINGLE_SESSION_MISMATCH")
    stamp = y["timestamp"][0]
    require(meta.get("dataGranularity", "1d") == "1d", "NOT_DAILY")
    cal = xcals.get_calendar("XNYS")
    opening = int(cal.session_open(day).timestamp())
    closing = int(cal.session_close(day).timestamp())
    if stamp != opening:
        # A same-day daily candle can carry the regular closing print.
        regular = meta.get("currentTradingPeriod", {}).get("regular", {})
        require(closing <= stamp <= closing + 60 and stamp == meta.get("regularMarketTime")
                and regular.get("start") == opening and regular.get("end") == closing
                and meta.get("dataGranularity") == "1d", "NOT_REGULAR_OPEN_OR_CLOSE")
    quote = y["indicators"]["quote"]
    require(len(quote) == 1 and len(quote[0]["close"]) == 1,
            "YAHOO_CLOSE_COUNT")
    yc = number(quote[0]["close"][0])
    if stamp != opening:
        require(abs(yc-number(meta.get("regularMarketPrice"))) <= Decimal("0.005"),
                "CLOSE_PRINT_MISMATCH")
    events = y.get("events", {})
    require(type(events) is dict and set(events) <= {"dividends", "splits", "capitalGains"},
            "UNKNOWN_CORPORATE_ACTION_SCHEMA")
    actions = {}
    for kind in ("dividends", "splits", "capitalGains"):
        group = events.get(kind, {})
        require(type(group) is dict and len(group) <= 1, "AMBIGUOUS_CORPORATE_ACTIONS")
        for ev in group.values():
            require(type(ev) is dict and day_of(ev["date"]) == day, "ACTION_DATE_MISMATCH")
            if kind == "splits":
                ratio = number(ev["numerator"]) / number(ev["denominator"])
                if "splitRatio" in ev:
                    left, right = ev["splitRatio"].split(":")
                    require(number(left)/number(right) == ratio, "SPLIT_RATIO_CONFLICT")
                actions[kind] = str(ratio)
            else:
                require(ev.get("currency", "USD") == "USD", "NON_USD_DISTRIBUTION")
                actions[kind] = str(number(ev["amount"]))
    require("capitalGains" not in actions, "CAPITAL_GAINS_DISTRIBUTION_REQUIRES_ACCOUNTING_REVIEW")
    return yc, actions


def verify(symbol, day, yahoo, nasdaq):
    yc, actions = chart_observation(symbol, day, yahoo)
    require(nasdaq.get("status", {}).get("rCode") == 200,
            "NASDAQ_RESPONSE_NOT_SUCCESS")
    d = nasdaq["data"]
    require(d.get("totalRecords", 1) in (1, "1") and type(d.get("totalRecords")) is not bool,
            "NASDAQ_TRUNCATED")
    require(d.get("symbol") == symbol, "NASDAQ_SYMBOL_MISMATCH")
    rows = d["tradesTable"]["rows"]
    require(len(rows) == 1 and datetime.strptime(rows[0]["date"], "%m/%d/%Y").date().isoformat() == day,
            "NASDAQ_SINGLE_SESSION_MISMATCH")
    nc = number(rows[0]["close"])
    require(nc == nc.quantize(Decimal("0.01")), "NASDAQ_SUBCENT")
    require(abs(yc - nc) <= Decimal("0.01"), "DAILY_CLOSE_PROVIDER_MISMATCH")
    return {"symbol": symbol, "session": day, "yahoo_unadjusted_close": str(yc),
            "nasdaq_close": str(nc), "absolute_difference": str(abs(yc-nc)),
            "corporate_actions_yahoo_reported": actions,
            "corporate_action_independent_verification": False,
            "execution_minute_price_qualified": False}


def urls(symbol, day):
    start = datetime.combine(date.fromisoformat(day), datetime.min.time(), timezone.utc)
    end = start + timedelta(days=1)
    query = urllib.parse.urlencode({"period1": int(start.timestamp()),
        "period2": int(end.timestamp()), "interval": "1d", "events": "div,splits,capitalGains"})
    nquery = urllib.parse.urlencode({"assetclass": "etf", "fromdate": day, "todate": day, "limit": 5})
    return {"yahoo": "https://query1.finance.yahoo.com/v8/finance/chart/"+symbol+"?"+query,
            "nasdaq": "https://api.nasdaq.com/api/quote/"+symbol+"/historical?"+nquery}


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent":
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
        "Accept": "application/json", "Origin": "https://www.nasdaq.com",
        "Referer": "https://www.nasdaq.com/"})
    with urllib.request.urlopen(req, timeout=8) as response:
        data = response.read(1_000_001)
    require(len(data) <= 1_000_000, "VENDOR_RESPONSE_TOO_LARGE")
    return data


def client_fetch(url, *, client=None):
    """Archive original chart bytes via the project's pinned Yahoo client."""
    if urllib.parse.urlsplit(url).hostname != "query1.finance.yahoo.com":
        return fetch(url)
    if client is None:
        from yfinance.data import YfData
        client = YfData()
    try:
        response = client.get(url=url, timeout=8)
    except Exception as exc:
        if type(exc).__name__ == "YFRateLimitError":
            from urllib.error import HTTPError
            raise HTTPError(url, 429, "rate limited", {}, None) from exc
        raise ValueError("CHART_TRANSPORT_"+type(exc).__name__) from None
    if response.status_code != 200:
        from urllib.error import HTTPError
        raise HTTPError(url, response.status_code, "chart request failed", {}, None)
    require(len(response.content) <= 1_000_000, "VENDOR_RESPONSE_TOO_LARGE")
    return response.content


def csv_observations(raw, days):
    # Stooq may adjust historical bars. Never substitute for a raw close.
    require(not raw.lstrip().lower().startswith((b"<!doctype html", b"<html")), "HTML_NOT_CSV")
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    require(next(rows, []) == ["Date", "Open", "High", "Low", "Close", "Volume"],
            "CSV_SCHEMA")
    result = {}
    for row in rows:
        require(len(row) == 6 and row[0] in days and row[0] not in result, "CSV_SESSION")
        require(all(v.isascii() and v.replace(".", "", 1).isdigit() for v in row[1:]), "CSV_FIELD")
        op, high, low, close, volume = map(number, row[1:])
        require(low <= min(op, close) <= max(op, close) <= high and volume == int(volume), "CSV_BAR")
        result[row[0]] = str(close)
    require(set(result) == set(days), "CSV_INCOMPLETE")
    return result


def supplemental(output, days, retrieve):
    observations = []
    for symbol in SYMBOLS:
        query = urllib.parse.urlencode(dict(s=symbol.lower()+".us", i="d",
            d1=days[0].replace("-", ""), d2=days[-1].replace("-", "")))
        url = "https://stooq.com/q/d/l/?" + query
        item = dict(requested_symbol=symbol, url=url, eligible_for_accounting=False,
                    adjustment_basis="UNKNOWN", symbol_in_payload=False)
        observations.append(item)
        try:
            raw = retrieve(url)
            name = symbol+"_stooq.csv"
            if raw.lstrip().lower().startswith((b"<!doctype html", b"<html")):
                name += ".txt"
            (output / name).write_bytes(raw)
            item.update(file=name, sha256=hashlib.sha256(raw).hexdigest(),
                        retrieved_utc=datetime.now(timezone.utc).isoformat())
            item["closes"] = csv_observations(raw, days)
        except Exception as exc:
            item["error"] = type(exc).__name__
            item["detail"] = str(exc)[:120]
            if getattr(exc, "code", None) == 429 or str(exc) == "HTML_NOT_CSV":
                break
    return observations


def exchange_check(raw, symbol, days, prices):
    doc = decode(raw)
    require(doc.get("symbol") == symbol, "CBOE_SYMBOL_MISMATCH")
    rows = doc["data"]
    require(isinstance(rows, list) and rows, "CBOE_EMPTY")
    observed = {}
    for row in rows:
        day = row["date"]
        if day not in days:
            continue
        require(day not in observed, "CBOE_DUPLICATE")
        low, close, high = (number(row[k]) for k in ("low", "close", "high"))
        require(low <= close <= high, "CBOE_BAR")
        observed[day] = close
    require(set(observed) == set(days), "CBOE_INCOMPLETE")
    pairs = []
    for day in days:
        require((symbol, day) in prices, "MISSING_YAHOO_REFERENCE")
        delta = abs(observed[day] - number(prices[symbol, day]))
        pairs.append(dict(session=day, close=str(observed[day]), delta=str(delta),
                          within_cent=delta <= Decimal("0.01")))
    return pairs


def exchange_snapshot(output, report, retrieve):
    days = report["completed_gap_sessions"]
    prices = {(r["symbol"], r["session"]): r["raw_close"] for r in report["single_source_only"]}
    prices.update({(r["symbol"], r["session"]): r["yahoo_unadjusted_close"] for r in report["rows"]})
    checks = []
    for symbol in SYMBOLS:
        url = "https://cdn.cboe.com/api/global/delayed_quotes/charts/historical/"+symbol+".json"
        item = dict(symbol=symbol, url=url, eligible_for_accounting=False)
        checks.append(item)
        try:
            raw = retrieve(url)
            name = symbol+"_cboe.json"
            (output/name).write_bytes(raw)
            item.update(file=name, sha256=hashlib.sha256(raw).hexdigest(),
                        retrieved_utc=datetime.now(timezone.utc).isoformat())
            item["pairs"] = exchange_check(raw, symbol, days, prices)
            item["matched"] = all(r["within_cent"] for r in item["pairs"])
        except Exception as exc:
            item.update(error=type(exc).__name__, detail=str(exc)[:120])
            if getattr(exc, "code", None) == 429:
                break
    return checks


def exchange_fetch(url):
    with urllib.request.urlopen(url, timeout=15) as response:
        data = response.read(5_000_001)
    require(len(data) <= 5_000_000, "CBOE_SIZE")
    return data


def run(output, *, now, retrieve=fetch, diagnostic_fetch=None, exchange=None):
    require(now.tzinfo is not None, "AWARE_CLOCK_REQUIRED")
    now = now.astimezone(timezone.utc)
    cal = xcals.get_calendar("XNYS")
    days = [s.date().isoformat() for s in cal.sessions_in_range(FIRST_GAP, max(FIRST_GAP, now.date().isoformat()))
            if cal.session_close(s).to_pydatetime() + timedelta(minutes=20) <= now]
    require(0 < len(days) <= 5, "NO_COMPLETED_OR_TOO_MANY_GAP_SESSIONS")
    output.mkdir(parents=True, exist_ok=True)
    rows, errors, sources = [], [], []
    single = []
    limited = {}
    failures = dict(yahoo=0, nasdaq=0)
    for day in days:
        for symbol in SYMBOLS:
            payloads = {}
            for vendor, url in urls(symbol, day).items():
                try:
                    if vendor in limited:
                        errors.append(dict(session=day, symbol=symbol, source=vendor,
                                           error=limited[vendor]))
                        continue
                    raw = retrieve(url)
                    name = f"{day}_{symbol}_{vendor}.json"
                    (output / name).write_bytes(raw)
                    sources.append({"file": name, "url": url, "sha256": hashlib.sha256(raw).hexdigest(),
                                    "retrieved_utc": datetime.now(timezone.utc).isoformat()})
                    payloads[vendor] = decode(raw)
                    failures[vendor] = 0
                except Exception as exc:
                    if getattr(exc, "code", None) == 429:
                        limited[vendor] = "SKIPPED_AFTER_HTTP_429"
                    elif isinstance(getattr(exc, "reason", exc), TimeoutError):
                        failures[vendor] += 1
                        if failures[vendor] >= 2:
                            limited[vendor] = "SKIPPED_AFTER_REPEATED_TIMEOUT"
                    errors.append({"session": day, "symbol": symbol, "source": vendor,
                                   "error": type(exc).__name__, "detail": str(exc)[:160]})
            if "yahoo" in payloads and "nasdaq" not in payloads:
                try:
                    close, actions = chart_observation(symbol, day, payloads["yahoo"])
                    single.append(dict(symbol=symbol, session=day, raw_close=str(close),
                                       reported_actions=actions, eligible_for_accounting=False))
                except Exception as exc:
                    errors.append(dict(session=day, symbol=symbol, source="chart_validation",
                                       error=type(exc).__name__, detail=str(exc)[:120]))
            if len(payloads) == 2:
                try:
                    rows.append(verify(symbol, day, **payloads))
                except Exception as exc:
                    errors.append({"session": day, "symbol": symbol, "error": type(exc).__name__,
                                   "detail": str(exc)[:160]})
    complete = not errors and len(rows) == len(days)*len(SYMBOLS)
    report = {"status": "DAILY_CLOSES_CROSS_CHECKED_ACTIONS_SINGLE_VENDOR" if complete else "GAP_INPUTS_BLOCKED",
              "checked_utc": now.isoformat(), "anchor_session": ANCHOR, "completed_gap_sessions": days,
              "single_source_only": single, "rows": rows, "errors": errors, "sources": sources,
              "historical_receipts_created": False, "recovery_authorized": False,
              "independent_corporate_actions_verified": False, "current_paper_nav_verified": False}
    if exchange is not None:
        report["exchange_diagnostic"] = exchange_snapshot(output, report, exchange)
        if any(x.get("matched") is False for x in report["exchange_diagnostic"]):
            report["errors"].append(dict(source="CBOE", error="CLOSE_DISAGREEMENT"))
            report["status"] = "GAP_INPUTS_BLOCKED"
    if diagnostic_fetch is not None:
        report["supplemental_only"] = supplemental(output, days, diagnostic_fetch)
    (output / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True)+"\n")
    return report


if __name__ == "__main__":
    import sys
    report = run(Path("sl13-gap-observed"), now=datetime.now(timezone.utc),
                 retrieve=client_fetch if "--project-client" in sys.argv else fetch,
                 exchange=exchange_fetch)
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["status"] == "DAILY_CLOSES_CROSS_CHECKED_ACTIONS_SINGLE_VENDOR" else 2)
