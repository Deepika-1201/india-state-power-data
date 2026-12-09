"""Silver layer: parse each bronze file into typed, validated rows (one transaction per file).

A file that cannot be parsed is quarantined (parse_status='failed' with the error) and never
blocks other files. Re-parsing happens automatically when a parser version changes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd

from . import quality
from .config import Config
from .parsers import LayoutError, iex_dam_html, nldc_psp_xls, nrldc_psp_pdf, open_meteo_json
from .states import REGIONS, resolve

SILVER_TABLES = ("silver.state_energy", "silver.region_energy", "silver.allindia_15min",
                 "silver.iex_dam_15min", "silver.weather_hourly", "silver.dq_issues")
STATE_FIELDS = ("energy_met_mu", "energy_shortage_mu", "energy_requirement_mu", "max_demand_met_mw",
                "shortage_at_max_demand_mw", "drawal_schedule_mu", "actual_drawal_mu", "od_ud_mu")


@dataclass
class Loaded:
    report_date: object
    tables: dict[str, list[dict]] = field(default_factory=dict)
    issues: list[quality.Issue] = field(default_factory=list)


@dataclass
class ParseResult:
    parsed: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)


def _state_rows(file_id, source, report_date, raw_rows) -> list[dict]:
    rows = []
    for raw in raw_rows:
        entity = resolve(raw["entity_label"])
        rows.append({"file_id": file_id, "source": source, "report_date": report_date,
                     "entity_label": raw["entity_label"], "entity_code": entity.code if entity else None,
                     "region": entity.region if entity else None,
                     **{f: raw.get(f) for f in STATE_FIELDS}})
    return rows


def _check_label(file_row, content_date):
    labelled = file_row["report_date"]
    if labelled is not None and labelled != content_date:
        raise LayoutError(f"file is labelled {labelled} but its content is for {content_date}")


def _load_nldc(content: bytes, file_row, cfg: Config) -> Loaded:
    rep = nldc_psp_xls.parse(content)
    _check_label(file_row, rep.report_date)
    fid = file_row["file_id"]
    states = _state_rows(fid, "nldc_psp", rep.report_date, rep.states)
    issues = quality.check_state_rows(states, cfg.quality) + quality.check_duplicates(states)
    issues += quality.check_coverage(states, REGIONS)
    issues += quality.check_crossfoot(states, {r["region"]: r["energy_met_mu"] for r in rep.regions if r["region"] in REGIONS},
                                      cfg.quality)
    issues += quality.check_blocks(rep.timeseries, 96, "all-India 15-minute profile")
    regions = [{"file_id": fid, "source": "nldc_psp", "report_date": rep.report_date, **r} for r in rep.regions]
    ts = [{"file_id": fid, "report_date": rep.report_date, **t} for t in rep.timeseries]
    return Loaded(rep.report_date, {"silver.state_energy": states, "silver.region_energy": regions,
                                    "silver.allindia_15min": ts}, issues)


def _load_nrldc(content: bytes, file_row, cfg: Config) -> Loaded:
    rep = nrldc_psp_pdf.parse(content)
    _check_label(file_row, rep.report_date)
    fid = file_row["file_id"]
    states = _state_rows(fid, "nrldc_psp", rep.report_date, rep.states)
    issues = quality.check_state_rows(states, cfg.quality) + quality.check_duplicates(states)
    issues += quality.check_coverage(states, ("NR",))
    regions = []
    if rep.region_total:
        t = rep.region_total
        issues += quality.check_crossfoot(states, {"NR": t["energy_met_mu"]}, cfg.quality)
        regions.append({"file_id": fid, "source": "nrldc_psp", "report_date": rep.report_date, "region": "NR",
                        "energy_met_mu": t["energy_met_mu"], "energy_shortage_mu": t["energy_shortage_mu"],
                        "energy_requirement_mu": t["energy_requirement_mu"]})
    else:
        issues.append(quality.Issue("region_total_missing", "WARN", "section 2(A) has no Region total row"))
    return Loaded(rep.report_date, {"silver.state_energy": states, "silver.region_energy": regions}, issues)


def _load_iex(content: bytes, file_row, cfg: Config) -> Loaded:
    rows = [{"file_id": file_row["file_id"], **r} for r in iex_dam_html.parse(content)]
    issues = quality.check_iex(rows, cfg.forecast.price_cap_rs_mwh)
    start, end = file_row["period_start"], file_row["period_end"]
    if start and end:
        outside = sorted({r["delivery_date"] for r in rows if not start <= r["delivery_date"] <= end})
        if outside:
            issues.append(quality.Issue("unexpected_dates", "WARN", f"dates outside requested period: {outside[:3]}"))
    return Loaded(None, {"silver.iex_dam_15min": rows}, issues)


def _load_weather(content: bytes, file_row, cfg: Config) -> Loaded:
    location = file_row["location"]
    if not location:
        raise LayoutError("weather file has no location in its metadata")
    rows = [{"file_id": file_row["file_id"], "location": location, **r} for r in open_meteo_json.parse(content)]
    missing = sum(1 for r in rows for k in ("temperature_c", "ghi_wm2", "cloud_cover_pct") if r[k] is None)
    issues = [quality.Issue("missing_value", "WARN", f"{missing} missing hourly values")] if missing else []
    return Loaded(None, {"silver.weather_hourly": rows}, issues)


LOADERS = {
    "nldc_psp": (nldc_psp_xls.PARSER_VERSION, _load_nldc),
    "nrldc_psp": (nrldc_psp_pdf.PARSER_VERSION, _load_nrldc),
    "iex_dam": (iex_dam_html.PARSER_VERSION, _load_iex),
    "open_meteo": (open_meteo_json.PARSER_VERSION, _load_weather),
}


def _delete_file_rows(con, file_id: str):
    for table in SILVER_TABLES:
        con.execute(f"DELETE FROM {table} WHERE file_id = ?", [file_id])


def _rollback_quietly(con):
    try:
        con.execute("ROLLBACK")
    except duckdb.TransactionException:
        pass  # the failure happened before the transaction started


def _insert(con, table: str, rows: list[dict]):
    if rows:
        df = pd.DataFrame(rows)
        con.register("rows_df", df)
        con.execute(f"INSERT INTO {table} BY NAME SELECT * FROM rows_df")
        con.unregister("rows_df")


def process(con, cfg: Config, now: datetime, retry_failed: bool = False) -> ParseResult:
    result = ParseResult()
    files = con.execute("""SELECT file_id, source, bronze_path, report_date, period_start, period_end, location,
                                  parse_status, parser_version
                           FROM bronze.files ORDER BY ingested_at_ist, file_id""").df()
    for f in files.to_dict("records"):
        f = {k: (None if pd.isna(v) else v) for k, v in f.items()}
        for k in ("report_date", "period_start", "period_end"):
            if f[k] is not None:
                f[k] = pd.Timestamp(f[k]).date()
        version, loader = LOADERS[f["source"]]
        if f["parser_version"] == version and (f["parse_status"] == "parsed" or not retry_failed):
            continue
        try:
            loaded = loader(Path(f["bronze_path"]).read_bytes(), f, cfg)
            con.execute("BEGIN TRANSACTION")
            _delete_file_rows(con, f["file_id"])
            for table, rows in loaded.tables.items():
                _insert(con, table, rows)
            _insert(con, "silver.dq_issues", [
                {"file_id": f["file_id"], "source": f["source"], "report_date": loaded.report_date,
                 "entity_code": i.entity_code, "check_name": i.check_name, "severity": i.severity, "message": i.message}
                for i in loaded.issues])
            con.execute("""UPDATE bronze.files SET parse_status = 'parsed', parser_version = ?, parse_error = NULL,
                               parsed_at_ist = ?, report_date = coalesce(report_date, ?) WHERE file_id = ?""",
                        [version, now, loaded.report_date, f["file_id"]])
            con.execute("COMMIT")
            result.parsed += 1
        except Exception as exc:  # quarantine the file, keep processing the rest
            _rollback_quietly(con)
            message = f"{type(exc).__name__}: {exc}"[:500]
            con.execute("BEGIN TRANSACTION")
            _delete_file_rows(con, f["file_id"])
            _insert(con, "silver.dq_issues", [{"file_id": f["file_id"], "source": f["source"],
                                               "report_date": f["report_date"], "entity_code": None,
                                               "check_name": "parse_failed", "severity": "ERROR", "message": message}])
            con.execute("""UPDATE bronze.files SET parse_status = 'failed', parser_version = ?, parse_error = ?,
                               parsed_at_ist = ? WHERE file_id = ?""", [version, message, now, f["file_id"]])
            con.execute("COMMIT")
            result.failed += 1
            result.errors.append(f"{f['source']} {f['file_id'][:12]}: {message}")
    return result
