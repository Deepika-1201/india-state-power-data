"""End-to-end pipeline behaviour: rerun, late file, correction, stale version, corrupt file, time travel."""
import json
import shutil
from datetime import date
from pathlib import Path

import duckdb
import pytest

from powerdata import pipeline
from powerdata.config import load_config

ROOT = Path(__file__).resolve().parents[1]
SAMPLES, DEMO = ROOT / "data" / "samples", ROOT / "data" / "demo_inputs"


def _report_date(path: Path) -> date:
    return date.fromisoformat(json.loads(path.with_name(path.name + ".meta.json").read_text())["report_date"])


def _stage(landing: Path, files):
    for f in files:
        (landing / f.parent.name).mkdir(parents=True, exist_ok=True)
        for p in (f, f.with_name(f.name + ".meta.json")):
            shutil.copy2(p, landing / f.parent.name / p.name)


def _window(source):
    return [p for p in sorted((SAMPLES / source).glob("*")) if not p.name.endswith(".meta.json")
            and date(2026, 11, 30) <= _report_date(p) <= date(2026, 12, 7)]


def _gold(wh: Path, state: str, day: str):
    con = duckdb.connect(str(wh / "warehouse.duckdb"), read_only=True)
    row = con.execute("""SELECT energy_supplied_mu, energy_shortfall_mu, energy_required_mu, source, quality_status,
                                quality_flags FROM gold.state_daily_energy WHERE entity_code = ? AND date = ?""",
                      [state, day]).fetchone()
    con.close()
    return row


@pytest.fixture(scope="module")
def scenario(tmp_path_factory):
    cfg = load_config()
    wh, landing = tmp_path_factory.mktemp("wh"), tmp_path_factory.mktemp("landing")
    late = next(p for p in _window("nldc_psp") if p.name.startswith("05.12.26"))
    _stage(landing, [p for p in _window("nldc_psp") if p != late] + _window("nrldc_psp"))
    results = {"initial": pipeline.run([landing], wh, cfg)}
    results["initial_dec5"] = _gold(wh, "PB", "2026-12-05")
    results["rerun"] = pipeline.run([landing], wh, cfg)
    _stage(landing, [late])
    results["late"] = pipeline.run([landing], wh, cfg)
    results["late_dec5"] = _gold(wh, "PB", "2026-12-05")
    _stage(landing, (DEMO / "revision" / "nldc_psp").glob("*.xls"))
    results["revision"] = pipeline.run([landing], wh, cfg)
    results["revision_dec3"] = _gold(wh, "PB", "2026-12-03")
    _stage(landing, (DEMO / "stale" / "nldc_psp").glob("*.xls"))
    results["stale"] = pipeline.run([landing], wh, cfg)
    results["stale_dec3"] = _gold(wh, "PB", "2026-12-03")
    _stage(landing, (DEMO / "corrupt" / "nldc_psp").glob("*.xls"))
    results["corrupt"] = pipeline.run([landing], wh, cfg)
    results["corrupt_dec6"] = _gold(wh, "UP", "2026-12-06")
    results["wh"] = wh
    return results


def test_initial_load_builds_every_state_day(scenario):
    assert len(scenario["initial"].gold_changes) == 21
    assert scenario["initial"].files_failed == 0


def test_missing_primary_falls_back_and_is_flagged(scenario):
    supplied, shortfall, required, source, status, flags = scenario["initial_dec5"]
    assert source == "nrldc_psp" and status == "WARN" and "FALLBACK_SOURCE" in flags
    assert (supplied, shortfall, required) == (168.85, 5.57, 174.42)


def test_rerun_is_a_no_op(scenario):
    rerun = scenario["rerun"]
    assert rerun.files_new == 0 and rerun.gold_changes == [] and rerun.checksum == scenario["initial"].checksum


def test_late_primary_file_replaces_fallback(scenario):
    assert {c["reason"] for c in scenario["late"].gold_changes} == {"PRIMARY_RESTORED"}
    assert {c["date"] for c in scenario["late"].gold_changes} == {date(2026, 12, 5)}
    assert scenario["late_dec5"][3:5] == ("nldc_psp", "PASS")


def test_revision_updates_only_its_day_and_is_logged(scenario):
    supplied, shortfall, required, source, status, flags = scenario["revision_dec3"]
    assert (supplied, shortfall, required) == (168.43, 4.31, 172.74)
    assert {"REVISED", "CROSS_SOURCE_MISMATCH"} <= set(flags.split(","))
    assert {c["date"] for c in scenario["revision"].gold_changes} == {date(2026, 12, 3)}
    con = duckdb.connect(str(scenario["wh"] / "warehouse.duckdb"), read_only=True)
    log = con.execute("""SELECT old_value, new_value FROM gold.corrections_log
                         WHERE entity_code = 'PB' AND field = 'energy_shortfall_mu'""").fetchall()
    con.close()
    assert log == [("3.82", "4.31")]


def test_older_version_arriving_late_does_not_win(scenario):
    assert scenario["stale_dec3"][:3] == (168.43, 4.31, 172.74)


def test_corrupt_file_is_quarantined_and_last_good_value_kept(scenario):
    corrupt = scenario["corrupt"]
    assert corrupt.files_failed == 1 and corrupt.quarantined_total == 1
    supplied, shortfall, required, source, status, flags = scenario["corrupt_dec6"]
    assert supplied == 359.89 and source == "nldc_psp" and "NEWER_FILE_QUARANTINED" in flags


def test_history_supports_time_travel(scenario):
    con = duckdb.connect(str(scenario["wh"] / "warehouse.duckdb"), read_only=True)
    first_run_time = con.execute("SELECT min(valid_from_ist) FROM gold.state_daily_energy_history").fetchone()[0]
    then = con.execute("""SELECT energy_shortfall_mu FROM gold.state_daily_energy_as_of(?::TIMESTAMP)
                          WHERE entity_code = 'PB' AND date = '2026-12-03'""", [first_run_time]).fetchone()[0]
    versions = con.execute("""SELECT count(*) FROM gold.state_daily_energy_history
                              WHERE entity_code = 'PB' AND date = '2026-12-03'""").fetchone()[0]
    con.close()
    assert then == 3.82 and versions >= 2
