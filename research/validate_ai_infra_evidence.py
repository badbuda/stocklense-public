from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "research/reports/supply_chain_evidence_register_20261207.json"
MATRIX = ROOT / "research/reports/AI_INFRA_BOTTLENECK_EQUITY_EVIDENCE_MATRIX_20261207.json"
HPS_PANEL = ROOT / "research/data/hpsa_quarterly_panel_2024q4_2026q3.json"
HPS_12Q_PANEL = ROOT / "research/data/hpsa_quarterly_panel_2023q4_2026q3.json"
HPS_12Q_PANEL = ROOT / "research/data/hpsa_quarterly_panel_2023q4_2026q3.json"
HPS_12Q_ANALYZER = ROOT / "research/analyze_hpsa_quarterly_panel.py"
REPORT = ROOT / "research/reports/SUPPLY_CHAIN_BOTTLENECK_MAP_20261207.md"


def load(path: Path):
    if not path.is_file():
        raise AssertionError(f"missing artifact: {path.relative_to(ROOT)}")
    return json.loads(path.read_text(encoding="utf-8"))


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def validate_register(data: dict) -> None:
    sources = data.get("sources", [])
    ids = [item.get("id") for item in sources]
    require(len(sources) >= 29, f"expected >=29 source records, got {len(sources)}")
    require(len(ids) == len(set(ids)), "duplicate source IDs")
    for item in sources:
        require(item.get("id"), "source missing id")
        require(item.get("company"), f"source {item.get('id')} missing company")
        require(item.get("published"), f"source {item.get('id')} missing publication date")
        require(item.get("url"), f"source {item.get('id')} missing URL")
        require(item.get("reported_facts"), f"source {item.get('id')} missing reported facts")
    values = data.get("valuation_snapshot", {}).get("values", [])
    tickers = [item.get("ticker") for item in values]
    require(len(values) >= 21, f"expected >=21 valuation snapshots, got {len(values)}")
    require(len(tickers) == len(set(tickers)), "duplicate valuation tickers")
    for item in values:
        require(item.get("ticker") and item.get("company"), "valuation missing ticker/company")
        require(item.get("market_cap", 0) > 0, f"invalid market cap for {item.get('ticker')}")
        require(item.get("market_cap_currency"), f"missing currency for {item.get('ticker')}")
        require(item.get("snapshot_date"), f"missing snapshot date for {item.get('ticker')}")
    artifacts = data.get("data_artifacts", [])
    require(any(x.get("id") == "HPSA_8Q_PANEL_2024Q4_2026Q3" for x in artifacts),
            "HPS 8-quarter data panel not registered")


def validate_matrix(data: dict) -> None:
    companies = data.get("companies", [])
    tickers = [item.get("ticker") for item in companies]
    require(len(companies) >= 12, f"expected >=12 companies, got {len(companies)}")
    require(len(tickers) == len(set(tickers)), "duplicate company tickers in matrix")
    require(data.get("scoring_policy", {}).get("no_single_composite_score") is True,
            "matrix must not introduce a single composite score")
    required = (
        "ai_revenue_visibility",
        "orders_visibility",
        "margin_direction",
        "cash_conversion",
        "funding_dilution_risk",
        "valuation_pressure",
        "next_gate",
    )
    for item in companies:
        for field in required:
            require(item.get(field) not in (None, ""), f"{item.get('ticker')} missing {field}")
    hps = next((x for x in companies if x.get("ticker") == "HPS.A"), None)
    require(hps is not None, "HPS.A missing from matrix")


def validate_hps_panel(data: dict) -> None:
    series = data.get("series", [])
    expected = [
        "2024-Q4", "2025-Q1", "2025-Q2", "2025-Q3",
        "2025-Q4", "2026-Q1", "2026-Q2", "2026-Q3",
    ]
    require([x.get("period") for x in series] == expected, "HPS quarter sequence mismatch")
    require(data.get("methodology", {}).get("currency") == "CAD", "HPS panel currency must be CAD")
    for item in series:
        require(item.get("sales", 0) > 0, f"invalid sales in {item.get('period')}")
        require(item.get("adjusted_ebitda", 0) > 0, f"invalid adjusted EBITDA in {item.get('period')}")
        expected_margin = round(item["adjusted_ebitda"] / item["sales"] * 100, 1)
        require(abs(expected_margin - item["adjusted_ebitda_margin_pct"]) <= 0.1,
                f"adjusted EBITDA margin mismatch in {item.get('period')}")
    derived = data.get("derived", {})
    yoy = derived.get("sales_yoy_pct", {})
    for period, prior_index in (("2025-Q4", 0), ("2026-Q1", 1), ("2026-Q2", 2), ("2026-Q3", 3)):
        current = next(x for x in series if x["period"] == period)
        prior = series[prior_index]
        expected_yoy = round((current["sales"] / prior["sales"] - 1) * 100, 1)
        require(abs(expected_yoy - yoy.get(period, 10_000)) <= 0.1,
                f"sales YoY mismatch in {period}")
    q2 = derived.get("latest_q2_2026", {})
    require(q2.get("power_magnetics_backlog_yoy_pct") == 96.9,
            "HPS Q2 backlog evidence mismatch")
    latest = derived.get("latest_q3_2026", {})
    require(latest.get("power_magnetics_backlog_yoy_pct") == 61.1,
            "HPS backlog evidence mismatch")
    require(latest.get("power_magnetics_backlog_qoq_pct") == -3.8,
            "HPS sequential backlog caveat missing")
    require(latest.get("net_debt_ex_capital_leases_cad_m") == 352.917,
            "HPS net debt figure mismatch")
    capacity = latest.get("fort_worth_capacity_plan", {})
    require(capacity.get("initial_annual_capacity_cad_m") == 250,
            "HPS Fort Worth initial capacity mismatch")
    require(capacity.get("production_start") == "2027-Q4",
            "HPS Fort Worth production-start milestone missing")


def validate_hps_12q_panel(data: dict, hps8: dict) -> None:
    series = data.get("series", [])
    expected = [
        "2023-Q4", "2024-Q1", "2024-Q2", "2024-Q3",
        "2024-Q4", "2025-Q1", "2025-Q2", "2025-Q3",
        "2025-Q4", "2026-Q1", "2026-Q2", "2026-Q3",
    ]
    require([x.get("period") for x in series] == expected, "HPS 12-quarter sequence mismatch")
    require(data.get("methodology", {}).get("period_basis") == "12 consecutive reported quarters, 2023-Q4 through 2026-Q3",
            "HPS 12-quarter period basis missing")
    require(len(data.get("sources", [])) == 2, "HPS 12-quarter source set mismatch")
    for row in series:
        require(row.get("source_id") in {"HPS_Q3_2025", "HAMMOND_Q3_2026"}, f"unknown source for {row.get('period')}")
        require(row.get("sales", 0) > 0 and row.get("adjusted_ebitda", 0) > 0,
                f"invalid HPS 12Q operating values in {row.get('period')}")
        expected_margin = round(row["adjusted_ebitda"] / row["sales"] * 100, 1)
        require(abs(expected_margin - round(row["adjusted_ebitda_margin_pct"], 1)) <= 0.1,
                f"HPS 12Q adjusted EBITDA margin mismatch in {row.get('period')}")
    overlap = {x["period"]: x for x in series if x.get("cross_check_source_id") == "HAMMOND_Q3_2026"}
    old = {x["period"]: x for x in hps8.get("series", [])}
    require(set(overlap) == {"2024-Q4", "2025-Q1", "2025-Q2", "2025-Q3"},
            "HPS cross-report overlap missing")
    for period, row in overlap.items():
        other = old.get(period)
        require(other is not None, f"missing 8Q comparison for {period}")
        for field in ("sales", "operating_income", "ebitda", "adjusted_ebitda", "net_earnings",
                      "total_assets", "noncurrent_liabilities", "total_liabilities", "equity",
                      "net_operating_cash", "operating_cash_flow", "basic_eps", "adjusted_eps",
                      "dividends", "usd_cad", "book_value_per_share"):
            require(abs(row[field] - other[field]) <= 0.001, f"HPS overlap mismatch {period}:{field}")
    require((ROOT / "research/analyze_hpsa_quarterly_panel.py").is_file(),
            "missing HPS 12Q analyzer")
    require((ROOT / "tests/test_hpsa_quarterly_panel.py").is_file(),
            "missing HPS 12Q tests")


def validate_hps_12q_panel(data: dict, hps8: dict) -> None:
    series = data.get("series", [])
    expected = [
        "2023-Q4", "2024-Q1", "2024-Q2", "2024-Q3",
        "2024-Q4", "2025-Q1", "2025-Q2", "2025-Q3",
        "2025-Q4", "2026-Q1", "2026-Q2", "2026-Q3",
    ]
    require([x.get("period") for x in series] == expected, "HPS 12-quarter sequence mismatch")
    require(data.get("methodology", {}).get("period_basis") ==
            "12 consecutive reported quarters, 2023-Q4 through 2026-Q3",
            "HPS 12-quarter period basis missing")
    require({x.get("id") for x in data.get("sources", [])} == {"HPS_Q3_2025", "HAMMOND_Q3_2026"},
            "HPS 12-quarter source set mismatch")
    for row in series:
        require(row.get("source_id") in {"HPS_Q3_2025", "HAMMOND_Q3_2026"},
                f"unknown source for {row.get('period')}")
        require(row.get("sales", 0) > 0 and row.get("adjusted_ebitda", 0) > 0,
                f"invalid HPS 12Q operating values in {row.get('period')}")
        expected_margin = round(row["adjusted_ebitda"] / row["sales"] * 100, 1)
        require(abs(expected_margin - round(row["adjusted_ebitda_margin_pct"], 1)) <= 0.1,
                f"HPS 12Q adjusted EBITDA margin mismatch in {row.get('period')}")
    overlap = {x["period"]: x for x in series if x.get("cross_check_source_id") == "HAMMOND_Q3_2026"}
    old = {x["period"]: x for x in hps8.get("series", [])}
    require(set(overlap) == {"2024-Q4", "2025-Q1", "2025-Q2", "2025-Q3"},
            "HPS cross-report overlap missing")
    for period, row in overlap.items():
        other = old.get(period)
        require(other is not None, f"missing 8Q comparison for {period}")
        for field in ("sales", "operating_income", "ebitda", "adjusted_ebitda", "net_earnings",
                      "total_assets", "noncurrent_liabilities", "total_liabilities", "equity",
                      "net_operating_cash", "operating_cash_flow", "basic_eps", "adjusted_eps",
                      "dividends", "usd_cad", "book_value_per_share"):
            require(abs(row[field] - other[field]) <= 0.001,
                    f"HPS overlap mismatch {period}:{field}")
    fx = next(x for x in series if x["period"] == "2025-Q3")
    require(fx.get("usd_cad") == 1.376 and fx.get("fx_source_id") == "HAMMOND_Q3_2026",
            "HPS Q3 2025 FX discrepancy not reconciled")
    require(len(data.get("source_discrepancies", [])) == 1,
            "HPS FX source discrepancy must remain auditable")
    require((ROOT / "research/analyze_hpsa_quarterly_panel.py").is_file(),
            "missing HPS 12Q analyzer")
    require((ROOT / "tests/test_hpsa_quarterly_panel.py").is_file(),
            "missing HPS 12Q tests")


def main() -> None:
    register = load(REGISTER)
    matrix = load(MATRIX)
    hps = load(HPS_PANEL)
    hps12 = load(HPS_12Q_PANEL)
    hps12 = load(HPS_12Q_PANEL)
    require(REPORT.is_file(), "missing supply-chain bottleneck report")
    report_text = REPORT.read_text(encoding="utf-8")
    require("Hammond versus Powell" in report_text, "HPS/POWL comparison missing from report")
    require("10x hurdle" in report_text, "HPS reverse-valuation hurdle missing from report")
    require("96.9%" in report_text and "CAD 250M" in report_text,
            "HPS Q2 backlog or Fort Worth capacity evidence missing from report")
    validate_register(register)
    validate_matrix(matrix)
    validate_hps_panel(hps)
    validate_hps_12q_panel(hps12, hps)
    validate_hps_12q_panel(hps12, hps)
    print(
        "AI_INFRA_EVIDENCE_VALIDATION_PASS "
        f"sources={len(register['sources'])} "
        f"valuations={len(register['valuation_snapshot']['values'])} "
        f"companies={len(matrix['companies'])} "
        f"hps_quarters={len(hps['series'])} "
        f"hps_12q_quarters={len(hps12['series'])}"
    )


if __name__ == "__main__":
    main()
