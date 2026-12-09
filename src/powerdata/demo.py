"""Reproducible demonstration: rerun, late file, correction, stale version, corrupt file, time travel.

Runs entirely offline against the committed samples and simulated demo inputs, in a throw-away
warehouse (`warehouse/demo`), and writes the narrative to reports/demo_output.md.
"""
from __future__ import annotations

import json
import shutil
from datetime import date, timedelta
from pathlib import Path

from . import pipeline, warehouse
from .config import DEMO_INPUTS_DIR, REPORTS_DIR, SAMPLES_DIR, WAREHOUSE_DIR, Config

GOLD_VIEW = """SELECT entity_code AS state, date::VARCHAR AS date, energy_required_mu AS required,
                      energy_supplied_mu AS supplied, energy_shortfall_mu AS shortfall, source,
                      quality_status AS status, quality_flags AS flags
               FROM gold.state_daily_energy WHERE {where} ORDER BY state, date"""


class Narrative:
    def __init__(self):
        self.lines: list[str] = []

    def say(self, text: str = ""):
        print(text)
        self.lines.append(text)

    def table(self, df):
        df = df.astype(object).where(df.notna(), None)
        self.say(df.to_markdown(index=False, missingval="") if len(df) else "_(no rows)_")
        self.say()


def _stage(landing: Path, files: list[Path]):
    for f in files:
        target = landing / f.parent.name
        target.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, target / f.name)
        sidecar = f.with_name(f.name + ".meta.json")
        if sidecar.exists():
            shutil.copy2(sidecar, target / sidecar.name)


def _window_files(cfg: Config, source: str, exclude: tuple[str, ...] = ()) -> list[Path]:
    out = []
    for p in sorted((SAMPLES_DIR / source).glob("*")):
        if p.name.endswith(".meta.json") or p.name in exclude:
            continue
        d = date.fromisoformat(json.loads(p.with_name(p.name + ".meta.json").read_text())["report_date"])
        if cfg.start_date - timedelta(days=1) <= d <= cfg.end_date:
            out.append(p)
    return out


def run(cfg: Config) -> Path:
    n = Narrative()
    wh = WAREHOUSE_DIR / "demo"
    shutil.rmtree(wh, ignore_errors=True)
    landing = wh / "landing"

    def step(where: str = "TRUE"):
        summary = pipeline.run([landing], wh, cfg)
        n.say(f"`{summary.line()}`")
        n.say()
        if summary.errors:
            n.say("Quarantined in this run: " + "; ".join(summary.errors))
            n.say()
        if summary.gold_changes:
            changes = {}
            for c in summary.gold_changes:
                changes.setdefault(c["reason"], []).append(f"{c['entity_code']} {c['date']}")
            n.say("Gold changes: " + "; ".join(f"**{k}** x{len(v)} ({', '.join(v[:4])}{'...' if len(v) > 4 else ''})"
                                               for k, v in changes.items()))
            n.say()
        con = warehouse.connect(wh)
        n.table(con.execute(GOLD_VIEW.format(where=where)).df())
        con.close()
        return summary

    late_name = next(p.name for p in _window_files(cfg, "nldc_psp") if p.name.startswith("05.12.26"))
    n.say("# Pipeline demonstration (offline, reproducible)")
    n.say()
    n.say(f"Scope: {', '.join(cfg.states)} from {cfg.start_date} to {cfg.end_date}. Throw-away warehouse: `warehouse/demo`.")
    n.say()

    n.say(f"## 1. Initial load, with the NLDC report for 5 Dec (`{late_name}`) held back")
    n.say("Expected: 5 Dec falls back to the NRLDC report and is flagged `FALLBACK_SOURCE` (WARN).")
    n.say()
    _stage(landing, _window_files(cfg, "nldc_psp", exclude=(late_name,)) + _window_files(cfg, "nrldc_psp"))
    first = step("date IN ('2026-12-04', '2026-12-05')")
    con = warehouse.connect(wh)
    after_first = con.execute("SELECT max(valid_from_ist) FROM gold.state_daily_energy_history").fetchone()[0]
    con.close()

    n.say("## 2. Rerun with nothing new")
    n.say("Expected: no new files, no gold changes, identical checksum.")
    n.say()
    second = step("FALSE")
    n.say(f"Checksum before: `{first.checksum}`, after: `{second.checksum}` -> "
          f"{'identical' if first.checksum == second.checksum else 'DIFFERENT'}.")
    n.say()

    n.say("## 3. The late NLDC file for 5 Dec arrives")
    n.say("Expected: 5 Dec switches back to the primary source (`PRIMARY_RESTORED`); other days untouched.")
    n.say()
    _stage(landing, [SAMPLES_DIR / "nldc_psp" / late_name])
    step("date = '2026-12-05'")

    n.say("## 4. Correction: NLDC re-issues the 3 Dec report (simulated)")
    n.say("Expected: only Punjab 3 Dec changes (`REVISION`); NRLDC still reports the old value, so the row is "
          "also flagged `CROSS_SOURCE_MISMATCH`.")
    n.say()
    _stage(landing, sorted((DEMO_INPUTS_DIR / "revision" / "nldc_psp").glob("*.xls")))
    step("date = '2026-12-03'")

    n.say("## 5. An older draft of the 3 Dec report is delivered last (simulated)")
    n.say("Expected: versions are ordered by publication time, not arrival, so the values stay at the revision. "
          "Only the version count changes (`QUALITY_CONTEXT_CHANGED`, no value corrections in the log).")
    n.say()
    _stage(landing, sorted((DEMO_INPUTS_DIR / "stale" / "nldc_psp").glob("*.xls")))
    step("date = '2026-12-03' AND entity_code = 'PB'")

    n.say("## 6. A corrupt (truncated) re-issue of the 6 Dec report arrives (simulated)")
    n.say("Expected: the file is quarantined, the run continues, the last good values stay, and the rows are "
          "flagged `NEWER_FILE_QUARANTINED` so users know a newer version exists but could not be read.")
    n.say()
    _stage(landing, sorted((DEMO_INPUTS_DIR / "corrupt" / "nldc_psp").glob("*.xls")))
    step("date = '2026-12-06'")

    con = warehouse.connect(wh)
    n.say("## 7. Audit trail")
    n.say("Corrections log (every field that changed, with the reason):")
    n.say()
    n.table(con.execute("""SELECT entity_code AS state, date::VARCHAR AS date, field, old_value, new_value, reason
                           FROM gold.corrections_log ORDER BY detected_at_ist, state, date, field""").df())
    n.say("History of Punjab, 3 Dec (transaction time):")
    n.say()
    n.table(con.execute("""SELECT energy_supplied_mu AS supplied, energy_shortfall_mu AS shortfall, source,
                                  quality_flags AS flags, change_reason, valid_from_ist, valid_to_ist
                           FROM gold.state_daily_energy_history WHERE entity_code = 'PB' AND date = '2026-12-03'
                           ORDER BY valid_from_ist""").df())
    n.say(f"Time travel: what the dataset said for 3 and 5 Dec as of the end of step 1 (`{after_first}`):")
    n.say()
    n.table(con.execute("""SELECT entity_code AS state, date::VARCHAR AS date, energy_supplied_mu AS supplied,
                                  energy_shortfall_mu AS shortfall, source, quality_status AS status
                           FROM gold.state_daily_energy_as_of(?::TIMESTAMP)
                           WHERE date IN ('2026-12-03', '2026-12-05') ORDER BY state, date""", [after_first]).df())
    n.say("Bronze manifest (every version kept; nothing overwritten):")
    n.say()
    n.table(con.execute("""SELECT original_name, report_date::VARCHAR AS report_date, publisher_ts_ist, simulated,
                                  parse_status, left(file_id, 12) AS file_id
                           FROM bronze.files WHERE report_date IN ('2026-12-03', '2026-12-06') AND source = 'nldc_psp'
                           ORDER BY report_date, publisher_ts_ist""").df())
    con.close()

    REPORTS_DIR.mkdir(exist_ok=True)
    out = REPORTS_DIR / "demo_output.md"
    out.write_text("\n".join(n.lines) + "\n")
    return out
