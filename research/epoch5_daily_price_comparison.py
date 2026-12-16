"""Compare Nasdaq daily ETF prices with two Yahoo chart windows for the ST book."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from observed_etf_two_question_audit import _run


def compare(directory, sessions):
    dates = [r["session_date"] for r in sessions]
    if dates != sorted(set(dates)) or not dates:
        raise ValueError("Session dates must be unique and sorted")
    series = {key: {d: dict(date=d, l=float(r["target_leverage"])) for d, r in zip(dates, sessions)}
              for key in ("nasdaq", "yahoo")}
    hashes, gaps, exceptions = {}, [], []
    for symbol in ("QQQ", "TQQQ"):
        def source(tag):
            name = f"{symbol}_{tag}.json"
            raw = (directory / name).read_bytes()
            hashes[name] = hashlib.sha256(raw).hexdigest()
            return json.loads(raw)

        nasdaq = source("nasdaq")["data"]["tradesTable"]["rows"]
        y = source("yahoo")["chart"]["result"][0]
        last = source("yahoo_final_day")["chart"]["result"][0]
        def day(t):
            return datetime.fromtimestamp(t, timezone.utc).date().isoformat()
        nd = {datetime.strptime(row["date"], "%m/%d/%Y").date().isoformat(): row for row in nasdaq}
        if (len(nasdaq) != len(dates) or set(nd) != set(dates)
                or list(map(day, y["timestamp"])) != dates or list(map(day, last["timestamp"])) != dates[-1:]):
            raise ValueError("Provider session coverage mismatch")
        for i, date in enumerate(dates):
            for field in ("open", "close"):
                n = float(nd[date][field])
                value = y["indicators"]["quote"][0][field][i]
                if date == dates[-1]:
                    short = last["indicators"]["quote"][0][field][0]
                    if value is None:
                        gaps.append(dict(date=date, symbol=symbol, field=field))
                        value = short
                    elif short != value:
                        raise ValueError("Conflicting observed Yahoo windows")
                if value is None or not (0 < n < float("inf") and 0 < value < float("inf")):
                    raise ValueError("Missing or invalid observed field")
                if abs(n-value) > 0.01:
                    exceptions.append(dict(date=date, symbol=symbol, field=field, nasdaq=n, yahoo=value))
                key = symbol[0].lower() + field[0]
                series["nasdaq"][date][key] = n
                series["yahoo"][date][key] = value
    outcomes = {}
    for vendor, table in series.items():
        replay = _run(list(table.values()))
        outcomes[vendor] = dict(terminal_nav=replay["navs"][-1], trades=replay["trades"])
    return dict(sessions=len(dates), observations=len(dates)*4, source_sha256=hashes,
                missing_long_window=gaps, differences_above_one_cent=exceptions, frozen_replay=outcomes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("sessions_csv", type=Path)
    args = parser.parse_args()
    with args.sessions_csv.open() as stream:
        print(json.dumps(compare(args.directory, list(csv.DictReader(stream))), indent=2))
