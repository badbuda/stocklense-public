from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Mapping

from .archive import archive_google_trends_snapshot
from .features import parse_google_trends_csv


def ingest_csv_bytes(
    raw_bytes: bytes,
    metadata: Mapping[str, str],
    archive_root: str | Path,
    parsed_output: str | Path | None = None,
) -> dict:
    archived = archive_google_trends_snapshot(raw_bytes, metadata, archive_root)
    records = parse_google_trends_csv(raw_bytes, metadata)
    if parsed_output is not None:
        output_path = Path(parsed_output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(records, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return {
        "archive": archived,
        "records": records,
        "row_count": len(records),
        "source_snapshot_sha256": archived["sha256"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Archive and parse a Google Trends weekly CSV export."
    )
    parser.add_argument("--csv", required=True, help="Path to the original Google Trends CSV")
    parser.add_argument("--metadata", required=True, help="JSON sidecar with geo/query/anchor metadata")
    parser.add_argument("--archive-root", required=True, help="Directory for content-addressed raw snapshots")
    parser.add_argument("--parsed-output", required=True, help="Output JSON path for parsed observations")
    args = parser.parse_args()

    raw_bytes = Path(args.csv).read_bytes()
    metadata = json.loads(Path(args.metadata).read_text(encoding="utf-8"))
    result = ingest_csv_bytes(raw_bytes, metadata, args.archive_root, args.parsed_output)
    print(json.dumps({
        "row_count": result["row_count"],
        "source_snapshot_sha256": result["source_snapshot_sha256"],
        "raw_archive": result["archive"]["csv_path"],
        "metadata_sidecar": result["archive"]["metadata_path"],
        "parsed_output": args.parsed_output,
    }, indent=2))


if __name__ == "__main__":
    main()
