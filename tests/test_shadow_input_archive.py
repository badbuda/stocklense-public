import hashlib
import json
import sys

import pandas as pd

from stocklens import shadow
from stocklens.core import replay_levels
from stocklens.data import _feature_window_sha256


def test_cli_archives_exact_history_used_in_decision(tmp_path, monkeypatch):
    dates = pd.bdate_range("2008-01-02", "2010-01-05")
    df = pd.DataFrame({"Date": dates, "Close": [100 + i / 37 for i in range(len(dates))]})
    audit = {"source": "fixture", "feature_window_sha256": _feature_window_sha256(df)}
    monkeypatch.setattr(shadow, "load_qqq_history", lambda csv_path: (df, audit))
    monkeypatch.setattr(sys, "argv", ["shadow", "--out-dir", str(tmp_path)])
    assert shadow.main() == 0
    source = (tmp_path / "signal_inputs.json").read_bytes()
    signal = (tmp_path / "latest_signal.json").read_bytes()
    manifest = json.loads((tmp_path / "signal_input_manifest.json").read_bytes())
    assert hashlib.sha256(source).hexdigest() == manifest["input_sha256"]
    assert hashlib.sha256(signal).hexdigest() == manifest["signal_sha256"]
    rows = json.loads(source)
    days, closes = zip(*rows)
    assert list(closes) == list(df["Close"])
    payload = "\n".join(f"{d},{v:.12g}" for d, v in rows[-253:]).encode()
    assert hashlib.sha256(payload).hexdigest() == manifest["feature_window_sha256"]
    decisions = replay_levels(closes, days)
    assert decisions[-1].to_dict() == json.loads(signal)["latest"]
    assert decisions[-2].to_dict() == json.loads(signal)["previous"]
