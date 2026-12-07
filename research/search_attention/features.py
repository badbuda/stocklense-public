from __future__ import annotations

import csv
import hashlib
import io
from collections import defaultdict
from datetime import date, datetime, timezone
from statistics import mean, pstdev
from typing import Iterable, Mapping, Sequence


DATE_HEADERS = {"week", "day", "month", "year", "date"}
ALLOWED_PROPERTIES = {"web", "news", "image", "youtube", "shopping"}
ALLOWED_QUERY_TYPES = {"search_term", "topic"}
ALLOWED_SCALE_METHODS = {"ui_0_100", "official_api_consistent"}


def _parse_datetime(value: str) -> datetime:
    text = value.strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        raise ValueError("retrieved_at must include a timezone")
    return parsed.astimezone(timezone.utc)


def _parse_period_date(value: str) -> date:
    raw = value.strip()
    for fmt in ("%Y-%m-%d", "%b %d, %Y", "%B %d, %Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            pass
    try:
        return date.fromisoformat(raw[:10])
    except ValueError as exc:
        raise ValueError(f"unsupported Google Trends date: {value!r}") from exc


def validate_metadata(metadata: Mapping[str, str]) -> None:
    required = (
        "source",
        "geo",
        "timeframe",
        "property",
        "query_type",
        "retrieved_at",
        "scale_method",
    )
    missing = [field for field in required if not metadata.get(field)]
    if missing:
        raise ValueError(f"missing metadata fields: {', '.join(missing)}")
    if metadata["property"] not in ALLOWED_PROPERTIES:
        raise ValueError(f"unsupported search property: {metadata['property']}")
    if metadata["query_type"] not in ALLOWED_QUERY_TYPES:
        raise ValueError(f"unsupported query_type: {metadata['query_type']}")
    if metadata["scale_method"] not in ALLOWED_SCALE_METHODS:
        raise ValueError(f"unsupported scale_method: {metadata['scale_method']}")
    _parse_datetime(metadata["retrieved_at"])
    if metadata["scale_method"] == "ui_0_100" and not metadata.get("anchor_term"):
        raise ValueError("Google Trends UI exports require a shared anchor_term")


def parse_google_trends_csv(
    csv_text: str | bytes,
    metadata: Mapping[str, str],
) -> list[dict]:
    """Parse a Google Trends Explore CSV and preserve scale/availability metadata.

    UI values are request-normalized 0-100 indices, not absolute search counts.
    Values of 0 or <1 are treated as censored/low-volume rather than literal
    zero search volume.
    """
    validate_metadata(metadata)
    if metadata["source"] != "google_trends_ui_csv":
        raise ValueError("this parser accepts Google Trends UI CSV exports only")
    if metadata["scale_method"] != "ui_0_100":
        raise ValueError("UI CSV parser requires scale_method='ui_0_100'")
    if not metadata["timeframe"].casefold().startswith("weekly"):
        raise ValueError("initial feature pipeline is weekly; use a separate frequency-specific config for daily/monthly data")

    raw_bytes = csv_text if isinstance(csv_text, bytes) else csv_text.encode("utf-8")
    decoded_text = raw_bytes.decode("utf-8-sig")
    source_snapshot_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    rows = list(csv.reader(io.StringIO(decoded_text)))
    header_index = None
    for index, row in enumerate(rows):
        if row and row[0].strip().casefold() in DATE_HEADERS and len(row) >= 2:
            header_index = index
            break
    if header_index is None:
        raise ValueError("could not find a Week/Day/Month/Year date header")

    headers = [item.strip() for item in rows[header_index]]
    terms = headers[1:]
    if len(terms) != len(set(term.casefold() for term in terms)):
        raise ValueError("duplicate term columns in CSV")
    anchor = metadata["anchor_term"].casefold()
    if anchor not in {term.casefold() for term in terms}:
        raise ValueError("shared anchor_term column is missing from this export")

    retrieved_at = _parse_datetime(metadata["retrieved_at"]).isoformat()
    retrieved_date = _parse_datetime(retrieved_at).date()
    output: list[dict] = []
    for raw_row in rows[header_index + 1 :]:
        if not raw_row or not raw_row[0].strip():
            continue
        if len(raw_row) < len(headers):
            raw_row = raw_row + [""] * (len(headers) - len(raw_row))
        period_date = _parse_period_date(raw_row[0])
        for index, term in enumerate(terms, start=1):
            raw_value = raw_row[index].strip() if index < len(raw_row) else ""
            censored = raw_value in {"", "0", "<1"}
            interest = None if censored else float(raw_value)
            if interest is not None and not 0 <= interest <= 100:
                raise ValueError(f"UI interest value outside 0-100: {raw_value!r}")
            output.append(
                {
                    "period_date": period_date.isoformat(),
                    "term": term,
                    "raw_value": raw_value,
                    "interest_index": interest,
                    "is_censored": censored,
                    "is_historical_backfill": (retrieved_date - period_date).days > 7,
                    "available_at": retrieved_at,
                    "source_snapshot_sha256": source_snapshot_sha256,
                    "source": metadata["source"],
                    "geo": metadata["geo"],
                    "timeframe": metadata["timeframe"],
                    "property": metadata["property"],
                    "query_type": metadata["query_type"],
                    "category": metadata.get("category", "All categories"),
                    "scale_method": metadata["scale_method"],
                    "anchor_term": metadata["anchor_term"],
                    "batch_id": metadata.get("batch_id", ""),
                }
            )
    return output


def records_available_asof(
    records: Iterable[Mapping],
    decision_time: str | datetime,
) -> list[dict]:
    """Return only records actually retrieved by the decision timestamp.

    Historical CSV backfills are not retroactively treated as if they were
    available on their period_date. Their available_at remains retrieval time.
    """
    asof = (
        _parse_datetime(decision_time)
        if isinstance(decision_time, str)
        else decision_time.astimezone(timezone.utc)
    )
    if not isinstance(decision_time, str) and decision_time.tzinfo is None:
        raise ValueError("decision_time must include a timezone")
    return [
        dict(record)
        for record in records
        if _parse_datetime(str(record["available_at"])) <= asof
    ]


def compute_attention_features(
    records: Sequence[Mapping],
    lookback: int = 52,
    min_history: int = 26,
    momentum_lag: int = 4,
) -> list[dict]:
    """Compute lagged attention features using only observations before time t."""
    if lookback < 2 or min_history < 2 or momentum_lag < 1:
        raise ValueError("invalid feature window")

    groups: dict[tuple, list[Mapping]] = defaultdict(list)
    for record in records:
        key = (
            record.get("geo"),
            record.get("property"),
            record.get("batch_id"),
            record.get("term"),
        )
        groups[key].append(record)

    output: list[dict] = []
    for _, series in groups.items():
        series.sort(key=lambda item: item["period_date"])
        for index, record in enumerate(series):
            current = record.get("interest_index")
            history = [
                item.get("interest_index")
                for item in series[max(0, index - lookback) : index]
                if item.get("interest_index") is not None
            ]
            zscore = None
            if current is not None and len(history) >= min_history:
                sigma = pstdev(history)
                if sigma > 0:
                    zscore = (current - mean(history)) / sigma

            momentum = None
            acceleration = None
            if current is not None and index >= momentum_lag:
                previous = series[index - momentum_lag].get("interest_index")
                if previous is not None:
                    momentum = current - previous
            if current is not None and index >= 2 * momentum_lag:
                previous = series[index - momentum_lag].get("interest_index")
                older = series[index - 2 * momentum_lag].get("interest_index")
                if previous is not None and older is not None:
                    acceleration = (current - previous) - (previous - older)

            output.append(
                {
                    "period_date": record["period_date"],
                    "available_at": record["available_at"],
                    "term": record["term"],
                    "geo": record.get("geo"),
                    "property": record.get("property"),
                    "batch_id": record.get("batch_id", ""),
                    "interest_index": current,
                    "is_censored": record.get("is_censored", current is None),
                    "is_historical_backfill": record.get("is_historical_backfill", False),
                    "history_count": len(history),
                    "rolling_zscore_prior_only": zscore,
                    "momentum_lag_index_points": momentum,
                    "acceleration_lag_index_points": acceleration,
                    "momentum_lag_periods": momentum_lag,
                    "attention_spike": bool(
                        zscore is not None
                        and momentum is not None
                        and zscore >= 2.0
                        and momentum > 0
                    ),
                }
            )
    return sorted(output, key=lambda item: (item["period_date"], item["term"]))


def aggregate_group_features(
    features: Sequence[Mapping],
    groups: Mapping[str, Sequence[str]],
    breadth_threshold: float = 1.5,
) -> list[dict]:
    """Aggregate term-level z-scores while retaining breadth and coverage."""
    terms_to_groups: dict[str, list[str]] = defaultdict(list)
    for group_name, terms in groups.items():
        for term in terms:
            terms_to_groups[term.casefold()].append(group_name)

    buckets: dict[tuple, list[Mapping]] = defaultdict(list)
    for row in features:
        for group_name in terms_to_groups.get(str(row["term"]).casefold(), []):
            key = (
                row["period_date"],
                row.get("geo"),
                row.get("property"),
                group_name,
            )
            buckets[key].append(row)

    output = []
    for (period_date, geo, prop, group_name), rows in sorted(buckets.items()):
        valid = [
            row for row in rows
            if row.get("rolling_zscore_prior_only") is not None
        ]
        zscores = [row["rolling_zscore_prior_only"] for row in valid]
        output.append(
            {
                "period_date": period_date,
                "geo": geo,
                "property": prop,
                "group": group_name,
                "term_count": len(rows),
                "valid_zscore_count": len(valid),
                "coverage": len(valid) / len(rows) if rows else 0.0,
                "mean_zscore": mean(zscores) if zscores else None,
                "breadth_above_threshold": (
                    sum(value >= breadth_threshold for value in zscores) / len(valid)
                    if valid else None
                ),
                "spike_count": sum(bool(row.get("attention_spike")) for row in valid),
            }
        )
    return output
