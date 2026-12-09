"""Pipeline orchestration: landing -> bronze -> silver -> gold, safe to rerun at any time."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import bronze, gold, silver, warehouse
from .acquire.common import IST
from .config import Config


@dataclass
class RunSummary:
    run_id: str
    files_seen: int
    files_new: int
    files_parsed: int
    files_failed: int
    gold_changes: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    checksum: str = ""
    quarantined_total: int = 0

    def line(self) -> str:
        return (f"{self.run_id}: files seen={self.files_seen} new={self.files_new} parsed={self.files_parsed} "
                f"failed={self.files_failed} (quarantined total={self.quarantined_total}) "
                f"gold changes={len(self.gold_changes)} gold checksum={self.checksum}")


def run(landing_dirs: list[Path], warehouse_dir: Path, cfg: Config, retry_failed: bool = False) -> RunSummary:
    now = datetime.now(IST).replace(tzinfo=None)
    run_id = f"run-{now:%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:6]}"
    con = warehouse.connect(warehouse_dir)
    con.execute("INSERT INTO ops.runs (run_id, started_at_ist, landing, status) VALUES (?, ?, ?, 'running')",
                [run_id, now, ";".join(str(d) for d in landing_dirs)])
    status = "failed"
    try:
        ingested = bronze.ingest(con, landing_dirs, warehouse_dir / "bronze", run_id, now)
        parsed = silver.process(con, cfg, now, retry_failed=retry_failed)
        changes = gold.apply(con, gold.compute(con, cfg), cfg, run_id, now)
        summary = RunSummary(run_id, ingested.seen, ingested.new, parsed.parsed, parsed.failed, changes, parsed.errors,
                             gold.checksum(con),
                             con.execute("SELECT count(*) FROM bronze.files WHERE parse_status = 'failed'").fetchone()[0])
        status = "succeeded" if parsed.failed == 0 else "succeeded_with_quarantined_files"
        con.execute("""UPDATE ops.runs SET files_seen = ?, files_new = ?, files_parsed = ?, files_failed = ?,
                           gold_changes = ? WHERE run_id = ?""",
                    [summary.files_seen, summary.files_new, summary.files_parsed, summary.files_failed,
                     len(changes), run_id])
        return summary
    finally:
        con.execute("UPDATE ops.runs SET status = ?, finished_at_ist = ? WHERE run_id = ?",
                    [status, datetime.now(IST).replace(tzinfo=None), run_id])
        con.close()
