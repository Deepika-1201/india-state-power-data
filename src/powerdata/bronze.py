"""Bronze layer: immutable, content-addressed copies of every distinct raw file, plus a manifest.

Identity is the SHA-256 of the bytes, so re-delivering the same file is a no-op and a re-issued
report (different bytes, same report date) becomes a new version rather than an overwrite.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from .acquire.common import IST

KNOWN_SOURCES = ("nldc_psp", "nrldc_psp", "iex_dam", "open_meteo")


@dataclass
class IngestResult:
    seen: int = 0
    new: int = 0


def _to_ist_naive(value: str | None) -> datetime | None:
    if not value:
        return None
    ts = datetime.fromisoformat(value)
    return ts.astimezone(IST).replace(tzinfo=None) if ts.tzinfo else ts


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _extension(name: str) -> str:
    p = Path(name)
    return "".join(p.suffixes[-2:]) if name.endswith(".gz") else p.suffix


def _read_meta(path: Path) -> dict:
    sidecar = path.with_name(path.name + ".meta.json")
    if sidecar.exists():
        return json.loads(sidecar.read_text())
    # Manually dropped file without a sidecar: the folder name says which source it is.
    return {"source": path.parent.name, "note": "no sidecar: metadata inferred from folder name"}


def landed_files(landing_dirs: list[Path]) -> list[Path]:
    files = []
    for d in landing_dirs:
        files += [p for p in d.rglob("*") if p.is_file() and not p.name.endswith(".meta.json")
                  and not p.name.startswith(".")]
    return sorted(files)


def ingest(con, landing_dirs: list[Path], bronze_root: Path, run_id: str, now: datetime) -> IngestResult:
    result = IngestResult()
    for path in landed_files(landing_dirs):
        content = path.read_bytes()
        file_id = hashlib.sha256(content).hexdigest()
        meta = _read_meta(path)
        source = meta.get("source")
        if source not in KNOWN_SOURCES:
            raise ValueError(f"{path}: unknown source {source!r}; put files under a folder named after the source")
        result.seen += 1
        con.execute("INSERT OR IGNORE INTO bronze.deliveries VALUES (?, ?, ?)", [str(path), file_id, run_id])
        if con.execute("SELECT 1 FROM bronze.files WHERE file_id = ?", [file_id]).fetchone():
            continue
        target = bronze_root / source / file_id[:2] / f"{file_id}{_extension(path.name)}"
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(content)
        os.replace(tmp, target)
        con.execute(
            """INSERT INTO bronze.files (file_id, source, original_name, report_date, period_start, period_end,
                   location, publisher_created_ist, publisher_ts_ist, fetched_at_ist, source_url, simulated, note,
                   size_bytes, bronze_path, first_seen_run, ingested_at_ist, parse_status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')""",
            [file_id, source, path.name, _date(meta.get("report_date")), _date(meta.get("period_start")),
             _date(meta.get("period_end")), meta.get("location"), _to_ist_naive(meta.get("publisher_created_at")),
             _to_ist_naive(meta.get("publisher_modified_at") or meta.get("publisher_created_at")),
             _to_ist_naive(meta.get("fetched_at")), meta.get("url"), bool(meta.get("simulated", False)),
             meta.get("note"), len(content), str(target), run_id, now],
        )
        result.new += 1
    return result
