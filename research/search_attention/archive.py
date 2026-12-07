from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping

from .features import validate_metadata


def _safe_component(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "-", value.strip()).strip("-")
    return cleaned or "unknown"


def archive_google_trends_snapshot(
    raw_bytes: bytes,
    metadata: Mapping[str, str],
    archive_root: str | Path,
) -> dict:
    """Persist exact CSV bytes and a sidecar with source metadata and SHA-256."""
    if not isinstance(raw_bytes, bytes):
        raise TypeError("raw_bytes must be bytes so the archived hash matches the source")
    validate_metadata(metadata)
    digest = hashlib.sha256(raw_bytes).hexdigest()
    retrieved = datetime.fromisoformat(
        metadata["retrieved_at"].replace("Z", "+00:00")
    ).astimezone(timezone.utc)
    day = retrieved.strftime("%Y-%m-%d")
    geo = _safe_component(metadata["geo"])
    batch = _safe_component(metadata.get("batch_id", "batch"))
    folder = Path(archive_root) / day / geo
    folder.mkdir(parents=True, exist_ok=True)
    csv_path = folder / f"{batch}_{digest[:16]}.csv"
    sidecar_path = csv_path.with_suffix(".metadata.json")

    # Content-addressed filename makes repeated ingestion idempotent.
    if csv_path.exists() and hashlib.sha256(csv_path.read_bytes()).hexdigest() != digest:
        raise RuntimeError("content-addressed snapshot path exists with a different hash")
    csv_path.write_bytes(raw_bytes)

    sidecar = dict(metadata)
    sidecar["source_snapshot_sha256"] = digest
    sidecar["archived_at"] = datetime.now(timezone.utc).isoformat()
    sidecar["raw_file"] = csv_path.name
    sidecar_path.write_text(
        json.dumps(sidecar, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {
        "csv_path": str(csv_path),
        "metadata_path": str(sidecar_path),
        "sha256": digest,
    }
