from datetime import date

import pytest

from infra.aws.epoch5_daily_audit import reconcile
from stocklens import paper


def sample():
    state = paper.new_state()
    start = paper.new_state()
    day = date(2026, 11, 27).isoformat()
    prices = {"QQQ": 600., "TQQQ": 40.}
    market = paper.SessionMarket(day, prices, prices, prices, {}, {})
    signal = {"latest": {"asof_date": "2026-11-25", "qqq_weight": .861875,
                         "tqqq_weight": .123125, "level": 1, "target_leverage": 1.25,
                         "defense_active": False}, "action": "NO_CHANGE"}
    trades = paper.rebalance_if_required(state, signal, market, True)
    row = paper.mark_session(state, signal, market, trades, {"dividends_credited": 0}, True)
    return {"start_state": start, "row": row, "state": state, "trades": trades, "session": day}


def test_reconstructs_genesis_fills():
    reconcile(sample())


@pytest.mark.parametrize("field", ["equity", "cash", "qqq_shares", "cumulative_fees", "cumulative_slippage_cost",
                                    "turnover_notional", "trade_count_session", "slippage_bps", "fee_bps"])
def test_drift_fails_closed(field):
    p = sample()
    p["row"][field] += 1
    with pytest.raises(ValueError):
        reconcile(p)

def test_fill_on_wrong_side_of_reference_fails():
    receipt = sample()
    trade = receipt["trades"][0]
    trade["reference_price"] = trade["modeled_fill_price"] / 0.999
    with pytest.raises(ValueError, match="FILL_DIRECTION"):
        reconcile(receipt)


def test_soak_requires_last_state_transition_before_first_open():
    from datetime import datetime, timedelta, timezone
    from infra.aws.epoch5_daily_audit import ALARMS, alarm_coverage

    start = datetime(2026, 11, 24, 14, 30, tzinfo=timezone.utc)
    now = start + timedelta(days=8)
    alarms = [{"AlarmName": name, "StateValue": "OK", "StateTransitionedTimestamp": start}
              for name in ALARMS]
    assert alarm_coverage(alarms, start, now)
    alarms[0]["StateTransitionedTimestamp"] = start + timedelta(minutes=1)
    assert not alarm_coverage(alarms, start, now)
    del alarms[0]["StateTransitionedTimestamp"]
    assert not alarm_coverage(alarms, start, now)
    with pytest.raises(ValueError, match="ACTIVE_ALARMS"):
        alarm_coverage(alarms[:1], start, now)


@pytest.mark.parametrize("fault", ["duplicate", "deleted", "missing", "truncated", "changed"])
def test_version_inventory_rejects_receipt_faults_and_accepts_restored_fixture(fault):
    from types import SimpleNamespace
    from infra.aws.epoch5_daily_audit import receipt_version

    meta = {"key": "paper/sample.json", "version_id": "v1"}
    current = {"Key": meta["key"], "VersionId": "v1", "IsLatest": True}
    page = {"IsTruncated": False, "Versions": [current]}
    s3 = SimpleNamespace(list_object_versions=lambda **kwargs: page)
    assert receipt_version(s3, meta["key"]) == "v1"
    if fault == "duplicate":
        page["Versions"].append(dict(current, VersionId="old", IsLatest=False))
    elif fault == "deleted":
        page["DeleteMarkers"] = [{"Key": meta["key"]}]
    elif fault == "missing":
        page["Versions"] = []
    elif fault == "truncated":
        page["IsTruncated"] = True
    else:
        page["Versions"] = [dict(current, VersionId="v2")]
    if fault == "missing":
        assert receipt_version(s3, meta["key"]) is None
    elif fault == "changed":
        assert receipt_version(s3, meta["key"]) == "v2"
    else:
        with pytest.raises(ValueError):
            receipt_version(s3, meta["key"])
    page = {"IsTruncated": False, "Versions": [current]}
    assert receipt_version(s3, meta["key"]) == "v1"


def test_receipt_report_uses_same_first_close_and_excludes_private_metadata(tmp_path):
    import csv
    import hashlib
    import json
    from infra.aws.epoch5_report import observation, write_report

    receipt = sample()
    features = dict(close=600., sma50=590., sma200=580., vol20=.2, mom12=.1)
    signal = {"latest": {"features": features}, "action": "NO_CHANGE",
              "data_audit": {"feature_window_sha256": "b" * 64}}
    meta = {"sha256": "a" * 64, "saved_at_utc": "2026-11-24T05:00:00Z",
            "version_id": "PRIVATE_VERSION"}
    day, trades = observation(receipt, signal, meta, meta, meta)
    first = dict(day, session_date="2026-11-24", signal_date="2026-11-23", equity=99000.)
    second = dict(day, session_date="2026-11-25", signal_date="2026-11-24", equity=99990., qqq_close=612.)
    write_report([(first, trades), (second, [])], tmp_path)
    rows = list(csv.DictReader((tmp_path / "sessions.csv").open()))
    assert float(rows[1]["paper_index"]) == 101
    assert float(rows[1]["qqq_price_index"]) == 102
    assert float(rows[1]["daily_pnl_usd"]) == 990
    assert float(rows[1]["net_pnl_usd"]) == -10
    for name, digest in json.loads((tmp_path / "manifest.json").read_text()).items():
        raw = (tmp_path / name).read_bytes()
        assert b"PRIVATE_VERSION" not in raw
        assert hashlib.sha256(raw).hexdigest() == digest
    with pytest.raises(ValueError, match="INVALID_REPORT_SEQUENCE"):
        write_report([(first, trades), (first, trades)], tmp_path)

@pytest.mark.parametrize("absent", [("paper",), ("continuity",), ("paper", "continuity")])
def test_missing_pair_names_only_inventory_proven_absences(absent):
    from infra.aws.epoch5_daily_audit import pair_versions

    class Inventory:
        def list_object_versions(self, *, Bucket, Prefix, MaxKeys):
            name = "paper" if "/sessions/" in Prefix else "continuity"
            keys = [] if name in absent else [dict(Key=Prefix, IsLatest=True, VersionId="v1")]
            return dict(IsTruncated=False, Versions=keys)

    with pytest.raises(ValueError, match="2026-12-16:" + ",".join(absent) + "$"):
        pair_versions(Inventory(), "2026-12-16")


@pytest.mark.parametrize("absent", [("paper",), ("continuity",), ("paper", "continuity")])
@pytest.mark.parametrize("verified_count", [0, 15])
def test_missing_receipt_diagnostic_preserves_only_verified_prefix(tmp_path, absent, verified_count):
    import json
    from infra.aws.epoch5_daily_audit import pair_versions_with_diagnostic

    class Inventory:
        def list_object_versions(self, *, Bucket, Prefix, MaxKeys):
            name = "paper" if "/sessions/" in Prefix else "continuity"
            keys = [] if name in absent else [dict(Key=Prefix, IsLatest=True, VersionId="v1")]
            return dict(IsTruncated=False, Versions=keys)

    previous = {"row": {"session_date": "2026-12-15", "equity": 97541.98},
                "private": "MUST_NOT_EXPORT"} if verified_count else None
    with pytest.raises(ValueError, match="MISSING_VERIFIED_BY_VERSION_INVENTORY"):
        pair_versions_with_diagnostic(Inventory(), "2026-12-16", diagnostic_folder=tmp_path,
                                      verified_count=verified_count, prior_payload=previous)
    raw = (tmp_path / "missing-receipts.json").read_text()
    report = json.loads(raw)
    assert report["status"] == "BLOCKED_MISSING_RECEIPTS"
    assert report["missing_receipts"] == list(absent)
    assert report["verified_sessions"] == verified_count
    assert report["last_verified_session"] == ("2026-12-15" if verified_count else None)
    assert report["last_verified_nav_usd"] == (97541.98 if verified_count else None)
    assert report["current_nav_usd"] is None
    assert "MUST_NOT_EXPORT" not in raw


def test_inventory_permission_error_does_not_claim_missing_receipts(tmp_path):
    from infra.aws.epoch5_daily_audit import pair_versions_with_diagnostic

    class Denied:
        def list_object_versions(self, **kwargs):
            raise PermissionError("Denied")

    with pytest.raises(PermissionError):
        pair_versions_with_diagnostic(Denied(), "2026-12-16", diagnostic_folder=tmp_path,
                                      verified_count=0, prior_payload=None)
    assert not (tmp_path / "missing-receipts.json").exists()


def test_tail_preserves_block_and_checks_each_key(tmp_path):
    import json
    from infra.aws.epoch5_daily_audit import pair_versions_with_diagnostic

    class Inventory:
        def list_object_versions(self, *, Bucket, Prefix, MaxKeys):
            if "12-17" in Prefix and "/sessions/" in Prefix:
                raise PermissionError("PRIVATE")
            present = "12-18" in Prefix or "12-21" in Prefix and "/sessions/" in Prefix
            versions = [dict(Key=Prefix, IsLatest=True, VersionId="PRIVATE")] if present else []
            return dict(IsTruncated=False, Versions=versions)

    days = ["2026-12-17", "2026-12-18", "2026-12-21"]
    with pytest.raises(ValueError, match="2026-12-16:paper,continuity"):
        pair_versions_with_diagnostic(Inventory(), "2026-12-16", diagnostic_folder=tmp_path,
                                      verified_count=0, prior_payload=None, later_days=days)
    raw = (tmp_path / "missing-receipts.json").read_text()
    doc = json.loads(raw)
    assert "PRIVATE" not in raw and doc["current_nav_usd"] is None
    assert doc["later_sessions_inventory_only"] == [
        dict(session=days[0], paper="UNKNOWN", continuity="ABSENT"),
        dict(session=days[1], paper="PRESENT_UNVERIFIED", continuity="PRESENT_UNVERIFIED"),
        dict(session=days[2], paper="PRESENT_UNVERIFIED", continuity="ABSENT")]


@pytest.mark.parametrize("problem", ["truncated", "deleted", "duplicate"])
def test_ambiguous_tail_inventory_stays_unknown(problem):
    from infra.aws.epoch5_daily_audit import remaining_inventory

    class Inventory:
        def list_object_versions(self, *, Bucket, Prefix, MaxKeys):
            v = dict(Key=Prefix, IsLatest=True, VersionId="private")
            return dict(IsTruncated=problem == "truncated",
                        DeleteMarkers=[v] if problem == "deleted" else [],
                        Versions=[v,v] if problem == "duplicate" else [])

    day = "2026-12-17"
    assert remaining_inventory(Inventory(), [day]) == [
        dict(session=day, paper="UNKNOWN", continuity="UNKNOWN")]


@pytest.mark.parametrize("kind,expected", [
    ("correct", "PINNED_PREOPEN"), ("late", "INVALID_OR_LATE"),
    ("missing", "ABSENT"), ("drift", "UNKNOWN"), ("denied", "UNKNOWN"),
    ("unsafe", "INVALID_OR_LATE")])
def test_gap_dependency(monkeypatch, kind, expected):
    from infra.aws import epoch5_daily_audit as a
    def inventory(s3, key):
        if not key.startswith("signals/"):
            return None
        assert key == "signals/2026-12-16.json"
        if kind == "denied":
            raise PermissionError("private")
        return next(versions)
    versions = iter([None if kind == "missing" else "v1", "v2" if kind == "drift" else "v1"])
    monkeypatch.setattr(a, "receipt_version", inventory)
    doc = dict(mode="SHADOW_ONLY_NO_BROKER_ACTIONS", latest=dict(asof_date="2026-12-16"),
               execution_plan=dict(broker_actions_enabled=kind == "unsafe"),
               generated_at_utc="2026-12-16T23:00:00Z")
    saved = "2026-12-17T14:30:00Z" if kind == "late" else "2026-12-17T01:00:00Z"
    monkeypatch.setattr(a.reader, "read", lambda *args, **kw: (doc, dict(saved_at_utc=saved)))
    row = a.dependency_snapshot(None, "2026-12-17")
    assert row["signal"] == expected
    assert row["previous_pair_inventory"]["continuity"] == "ABSENT"


def test_metrics_missing_denied_and_real_zero():
    from infra.aws import epoch5_daily_audit as a
    class Metrics:
        def get_metric_statistics(self, **kw):
            assert kw["Dimensions"][0]["Value"] == "stocklens-st-epoch5-paper-dark"
            if kw["MetricName"] == "Invocations":
                return dict(Datapoints=[])
            if kw["MetricName"] == "Errors":
                e = PermissionError("private")
                e.response = {"Error":{"Code":"AccessDenied"}}
                raise e
            return dict(Datapoints=[dict(Timestamp=kw["StartTime"], Sum=0.0)])
    assert a.writer_counts(Metrics(), "2026-12-17") == dict(
        Invocations="NO_DATA", Errors="DENIED", Throttles=0)


@pytest.mark.parametrize("day,missing", [("2026-12-16","signals/2026-12-15.json"),
                                         ("2026-12-17","/sessions/2026-12-16.json")])
def test_epoch5_missing_dependency_prevents_market_and_writes(monkeypatch, day, missing):
    from datetime import datetime
    from infra.aws import sl64_epoch5_prospective_runtime as runtime
    from infra.aws import sl64_epoch5_immutable_store as store
    monkeypatch.setenv("STOCKLENS_ST_FIRST_SESSION", "2026-11-24")
    monkeypatch.setattr(runtime.adapter, "_approval", lambda *a: {})
    monkeypatch.setattr(runtime, "resume_existing_paper_if_any", lambda *a: None)
    def verified(s3, key):
        if key.endswith(missing):
            raise LookupError("missing dependency")
        assert key == "signals/2026-12-16.json"
        return dict(saved_utc=datetime.fromisoformat("2026-12-17T01:00:00+00:00"),
                    payload=dict(mode="SHADOW_ONLY_NO_BROKER_ACTIONS",
                    generated_at_utc="2026-12-16T23:00:00Z",
                    execution_plan=dict(broker_actions_enabled=False),
                    latest=dict(asof_date="2026-12-16")))
    monkeypatch.setattr(runtime.adapter, "_verified", verified)
    with pytest.raises(LookupError, match="missing dependency"):
        runtime.run_current_session(object(), now=datetime.fromisoformat(day+"T21:42:00+00:00"),
                                    market_fetch=lambda *a: pytest.fail("unexpected quote request"))


@pytest.mark.parametrize("mode,expected", [
    ("stable", "CURRENT_PREOPEN_ONLY"), ("changed", "UNKNOWN"),
    ("absent", "NO_CURRENT_KEY"), ("forbidden", "UNKNOWN"),
    ("deleted", "UNKNOWN"), ("late", "INVALID_OR_LATE")])
def test_current_signal_evidence(monkeypatch, mode, expected):
    from infra.aws import epoch5_daily_audit as a
    def inventory(s3, key):
        if mode == "deleted":
            raise ValueError("RECEIPT_DELETED")
        error = PermissionError()
        error.response = {"Error": {"Code": "AccessDenied"}}
        raise error
    calls = []
    def read(s3, key, version=None):
        calls.append(version)
        if mode == "absent":
            return None
        if mode == "forbidden":
            raise PermissionError()
        saved = "2026-12-17T15:00:00Z" if mode == "late" else "2026-12-17T01:00:00Z"
        return (dict(mode="SHADOW_ONLY_NO_BROKER_ACTIONS", latest=dict(asof_date="2026-12-16"),
                     execution_plan=dict(broker_actions_enabled=False),
                     generated_at_utc="2026-12-16T23:00:00Z"),
                dict(version_id="v2" if mode == "changed" and len(calls) == 3 else "v1",
                     saved_at_utc=saved))
    monkeypatch.setattr(a, "receipt_version", inventory)
    monkeypatch.setattr(a.reader, "read", read)
    row = a.dependency_snapshot(None, "2026-12-17")
    assert row["signal"] == expected
    if mode == "deleted":
        assert calls == []
    elif mode not in ("absent", "forbidden"):
        assert calls == [None, "v1", None]


@pytest.mark.parametrize("at,pending,following", [
    ("2026-12-18T20:59:59+00:00", False, None),
    ("2026-12-18T21:00:00+00:00", True, "2026-12-21"),
    ("2026-12-18T21:59:59+00:00", True, "2026-12-21"),
    ("2026-12-18T22:00:00+00:00", False, "2026-12-21"),
    ("2026-12-19T21:30:00+00:00", False, "2026-12-21"),
    ("2026-12-20T21:30:00+00:00", False, "2026-12-21"),
    ("2026-12-21T13:00:00+00:00", False, "2026-12-21"),
    ("2026-12-25T21:30:00+00:00", False, "2026-12-28"),
    ("2026-12-24T18:15:00+00:00", True, "2026-12-28"),
])
def test_non_authoritative_window(monkeypatch, at, pending, following):
    from datetime import datetime
    from infra.aws import epoch5_daily_audit as a
    class CW:
        def describe_alarms(self, AlarmNames):
            assert AlarmNames == list(a.ALARMS)
            return {"MetricAlarms":[dict(AlarmName=AlarmNames[0], StateValue="ALARM",
                                         StateReason="private", AlarmArn="private")]}
    monkeypatch.setattr(a, "receipt_version", lambda *_: None)
    snap = a.live_diagnostic(None, CW(), datetime.fromisoformat(at))
    assert ("pending_not_due" in snap) == pending
    assert snap.get("next_session_inputs_only", {}).get("session") == following
    assert snap["alarms"][a.ALARMS[0]]["state"] == "ALARM"
    assert snap["alarms"][a.ALARMS[1]] == "UNKNOWN"
    assert "private" not in str(snap)
    if pending:
        assert snap["pending_not_due"]["inventory_only"]["paper"] == "ABSENT"


def test_alarm_denial_does_not_hide_evidence():
    from datetime import datetime
    from infra.aws import epoch5_daily_audit as a
    snap = a.live_diagnostic(None, None, datetime.fromisoformat("2026-12-18T21:45:00Z"))
    assert snap["alarm_read"] == "UNAVAILABLE"
    assert snap["pending_not_due"]["inventory_only"]["paper"] == "UNKNOWN"
    assert snap["next_session_inputs_only"]["signal"] == "UNKNOWN"


def test_long_gap_never_drops_first_missing_session(monkeypatch):
    from infra.aws import epoch5_daily_audit as a
    dates = ["2026-12-10", "2026-12-11", "2026-12-14", "2026-12-15",
             "2026-12-16", "2026-12-17", "2026-12-18"]
    monkeypatch.setattr(a, "dependency_snapshot", lambda s3, day: {"session": day})
    monkeypatch.setattr(a, "writer_counts", lambda cw, day: {})
    assert [r["session"] for r in a.gap_evidence(None, None, dates)] == [dates[0], *dates[-4:]]
    assert [r["session"] for r in a.gap_evidence(None, None, dates[:3])] == dates[:3]
    assert a.gap_evidence(None, None, []) == []


@pytest.mark.parametrize("field", ["cumulative_fees", "cumulative_slippage_cost", "cumulative_dividends"])
def test_legacy_end_state_cash_accounting_cannot_drift(field):
    p = sample()
    p["state"][field] += 1
    with pytest.raises(ValueError):
        reconcile(p)
