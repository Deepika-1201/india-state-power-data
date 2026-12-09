"""Gold layer: one trusted row per (entity, day) with lineage, quality flags and full change history.

The gold table is a pure function of silver + config (`compute`). Each run applies only the
difference (`apply`), so a rerun with no new information changes nothing, and every change is
recorded in the history table and the corrections log with a reason.
"""
from __future__ import annotations

import hashlib
import math
from datetime import datetime, timedelta

import pandas as pd

from .acquire.common import daterange
from .config import Config
from .states import BY_CODE

KEY = ["entity_code", "date"]
VALUE_COLUMNS = [
    "entity_name", "region", "energy_required_mu", "energy_supplied_mu", "energy_shortfall_mu", "shortfall_pct",
    "peak_demand_met_mw", "peak_shortage_mw", "source", "source_file_id", "source_published_at_ist",
    "source_versions", "crosscheck_source", "crosscheck_supplied_mu", "crosscheck_shortfall_mu",
    "quality_status", "quality_flags", "is_provisional",
]
HISTORY_COLUMNS = ["energy_required_mu", "energy_supplied_mu", "energy_shortfall_mu", "shortfall_pct",
                   "peak_demand_met_mw", "source", "source_file_id", "source_published_at_ist",
                   "quality_status", "quality_flags"]
TRACKED_FIELDS = ["energy_required_mu", "energy_supplied_mu", "energy_shortfall_mu", "peak_demand_met_mw",
                  "source", "quality_status", "quality_flags"]
WARN_FLAGS = {"FALLBACK_SOURCE", "CROSS_SOURCE_MISMATCH", "SOURCE_ROW_WARN", "SIMULATED_INPUT",
              "UNUSUAL_DAY_OVER_DAY", "NEWER_FILE_QUARANTINED", "REPLACED_IN_PLACE"}
REPLACED_IN_PLACE_AFTER = timedelta(minutes=30)


def _nn(value):
    """Native Python value; None for NULL/NaN/NaT so comparisons and inserts are uniform."""
    if value is None:
        return None
    if isinstance(value, pd.Timestamp):
        return None if pd.isna(value) else value.to_pydatetime()
    if hasattr(value, "item"):  # numpy scalar
        value = value.item()
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def _round(value, digits=3):
    value = _nn(value)
    return None if value is None else round(float(value), digits)


def compute(con, cfg: Config) -> pd.DataFrame:
    """Desired gold state for the configured scope (no side effects)."""
    first = cfg.start_date - timedelta(days=1)  # previous day is needed for the day-over-day check
    versions = con.execute(
        """SELECT v.*, f.publisher_created_ist FROM silver.state_energy_versions v
           JOIN bronze.files f USING (file_id)
           WHERE v.version_rank = 1 AND v.report_date BETWEEN ? AND ?""", [first, cfg.end_date]).df()
    versions = versions[versions.entity_code.isin(cfg.states)]
    latest = {(r["source"], r["entity_code"], pd.Timestamp(r["report_date"]).date()): r
              for r in versions.to_dict("records")}
    quarantined = con.execute("""SELECT source, report_date, publisher_ts_ist FROM bronze.files
                                 WHERE parse_status = 'failed' AND report_date IS NOT NULL""").df()
    tol = cfg.quality.cross_source_tolerance_mu

    rows = []
    for code in cfg.states:
        entity = BY_CODE[code]
        for day in daterange(first, cfg.end_date):
            flags = set()
            candidates = [(src, latest.get((src, code, day))) for src in cfg.source_priority]
            for src, r in candidates:
                if r is not None and r["dq_status"] == "ERROR":
                    flags.add(f"ERROR_IN_{src.upper()}")
            usable = [(src, r) for src, r in candidates if r is not None and r["dq_status"] != "ERROR"]
            row = {"entity_code": code, "entity_name": entity.name, "region": entity.region, "date": day,
                   "is_provisional": True}
            if not usable:
                flags.add("NO_USABLE_SOURCE")
                rows.append({**row, "_flags": flags})
                continue
            src, r = usable[0]
            supplied, shortfall = _round(r["energy_met_mu"]), _round(r["energy_shortage_mu"])
            reported_req = _round(r["energy_requirement_mu"])
            required = reported_req if reported_req is not None else _round(supplied + shortfall)
            if src != cfg.source_priority[0]:
                flags.add("FALLBACK_SOURCE")
            if r["version_count"] > 1:
                flags.add("REVISED")
            if r["dq_status"] == "WARN":
                flags.add("SOURCE_ROW_WARN")
            if r["simulated"]:
                flags.add("SIMULATED_INPUT")
            created, published = _nn(r["publisher_created_ist"]), _nn(r["publisher_ts_ist"])
            if created is not None and published is not None and published - created > REPLACED_IN_PLACE_AFTER:
                flags.add("REPLACED_IN_PLACE")
            cross = {}
            if len(usable) > 1:
                src2, r2 = usable[1]
                cross = {"crosscheck_source": src2, "crosscheck_supplied_mu": _round(r2["energy_met_mu"]),
                         "crosscheck_shortfall_mu": _round(r2["energy_shortage_mu"])}
                if (abs(cross["crosscheck_supplied_mu"] - supplied) > tol
                        or abs(cross["crosscheck_shortfall_mu"] - shortfall) > tol):
                    flags.add("CROSS_SOURCE_MISMATCH")
            else:
                flags.add("NOT_CROSS_CHECKED")
            newer_bad = quarantined[(pd.to_datetime(quarantined.report_date).dt.date == day)
                                    & quarantined.source.isin(cfg.source_priority)
                                    & (quarantined.publisher_ts_ist > published)] if published is not None else []
            if len(newer_bad):
                flags.add("NEWER_FILE_QUARANTINED")
            rows.append({**row, **cross, "_flags": flags,
                         "energy_required_mu": required, "energy_supplied_mu": supplied, "energy_shortfall_mu": shortfall,
                         "shortfall_pct": _round(shortfall / required * 100) if required else None,
                         "peak_demand_met_mw": _round(r["max_demand_met_mw"], 1),
                         "peak_shortage_mw": _round(r["shortage_at_max_demand_mw"], 1),
                         "source": src, "source_file_id": r["file_id"], "source_published_at_ist": published,
                         "source_versions": int(r["version_count"])})

    df = pd.DataFrame(rows).reindex(columns=KEY + VALUE_COLUMNS + ["_flags"]).sort_values(KEY).reset_index(drop=True)
    previous = df.groupby("entity_code")["energy_supplied_mu"].shift(1)
    swing = (df["energy_supplied_mu"] / previous - 1).abs() * 100
    for i in df.index[swing > cfg.quality.day_over_day_change_pct]:
        df.at[i, "_flags"].add("UNUSUAL_DAY_OVER_DAY")
    df = df[df["date"] >= cfg.start_date].reset_index(drop=True)

    def status(flags):
        if "NO_USABLE_SOURCE" in flags:
            return "MISSING"
        return "WARN" if flags & WARN_FLAGS or any(f.startswith("ERROR_IN_") for f in flags) else "PASS"

    df["quality_status"] = df["_flags"].map(status)
    df["quality_flags"] = df["_flags"].map(lambda f: ",".join(sorted(f)))
    return df.drop(columns="_flags")


def _comparable(value):
    value = _nn(value)
    return round(value, 6) if isinstance(value, float) else value


def _same(old: dict, new: dict) -> bool:
    return all(_comparable(old.get(c)) == _comparable(new.get(c)) for c in VALUE_COLUMNS)


def _reason(old: dict | None, new: dict, primary: str) -> str:
    if old is None:
        return "NEW_ROW"
    if old["quality_status"] == "MISSING" and new["quality_status"] != "MISSING":
        return "LATE_DATA"
    if new["quality_status"] == "MISSING":
        return "DATA_WITHDRAWN"
    if old["source"] != new["source"]:
        return "PRIMARY_RESTORED" if new["source"] == primary else "SOURCE_FALLBACK"
    if old["source_file_id"] != new["source_file_id"]:
        return "REVISION"
    return "QUALITY_CONTEXT_CHANGED"


def _fmt(value) -> str | None:
    value = _nn(value)
    return None if value is None else str(value)


def apply(con, desired: pd.DataFrame, cfg: Config, run_id: str, now: datetime) -> list[dict]:
    """Apply the difference between the current gold table and `desired`; return the changes."""
    current = {(r["entity_code"], pd.Timestamp(r["date"]).date()): r
               for r in con.execute("SELECT * FROM gold.state_daily_energy").df().to_dict("records")}
    changes = []
    con.execute("BEGIN TRANSACTION")
    try:
        for new in desired.to_dict("records"):
            new = {k: _nn(v) for k, v in new.items()}
            key = (new["entity_code"], new["date"])
            old = current.pop(key, None)
            if old is not None and _same(old, new):
                continue
            reason = _reason(old, new, cfg.source_priority[0])
            con.execute("DELETE FROM gold.state_daily_energy WHERE entity_code = ? AND date = ?", list(key))
            con.execute(f"""INSERT INTO gold.state_daily_energy ({', '.join(KEY + VALUE_COLUMNS)}, last_changed_run,
                                last_changed_at_ist) VALUES ({', '.join('?' * (len(KEY) + len(VALUE_COLUMNS) + 2))})""",
                        [new[c] for c in KEY + VALUE_COLUMNS] + [run_id, now])
            con.execute("""UPDATE gold.state_daily_energy_history SET valid_to_ist = ?
                           WHERE entity_code = ? AND date = ? AND valid_to_ist IS NULL""", [now, *key])
            con.execute(f"""INSERT INTO gold.state_daily_energy_history ({', '.join(KEY + HISTORY_COLUMNS)},
                                valid_from_ist, valid_to_ist, change_reason, run_id)
                            VALUES ({', '.join('?' * (len(KEY) + len(HISTORY_COLUMNS) + 4))})""",
                        [new[c] for c in KEY + HISTORY_COLUMNS] + [now, None, reason, run_id])
            if old is not None:
                for fld in TRACKED_FIELDS:
                    if _fmt(old.get(fld)) != _fmt(new.get(fld)):
                        con.execute("INSERT INTO gold.corrections_log VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                    [run_id, now, key[0], key[1], fld, _fmt(old.get(fld)), _fmt(new.get(fld)), reason,
                                     _nn(old.get("source_file_id")), new.get("source_file_id")])
            changes.append({"entity_code": key[0], "date": key[1], "reason": reason})
        for key in current:  # rows that left the configured scope
            con.execute("DELETE FROM gold.state_daily_energy WHERE entity_code = ? AND date = ?", list(key))
            con.execute("""UPDATE gold.state_daily_energy_history SET valid_to_ist = ?
                           WHERE entity_code = ? AND date = ? AND valid_to_ist IS NULL""", [now, *key])
            changes.append({"entity_code": key[0], "date": key[1], "reason": "OUT_OF_SCOPE"})
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return changes


def checksum(con) -> str:
    """Fingerprint of gold values (excluding bookkeeping columns) to prove reruns change nothing."""
    df = con.execute(f"SELECT {', '.join(KEY + VALUE_COLUMNS)} FROM gold.state_daily_energy ORDER BY entity_code, date").df()
    return hashlib.sha256(df.to_csv(index=False).encode()).hexdigest()[:16]
