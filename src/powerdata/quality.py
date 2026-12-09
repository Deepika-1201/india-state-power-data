"""Data-quality rules. Each rule returns issues; ERROR makes a record ineligible for gold, WARN is carried as a flag."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from .config import Quality
from .states import BY_CODE, ENTITIES

SEVERITY_ORDER = {"OK": 0, "INFO": 0, "WARN": 1, "ERROR": 2}
CORE_KINDS = ("state", "union_territory", "combined_ut", "utility_area")


@dataclass
class Issue:
    check_name: str
    severity: str
    message: str
    entity_code: str | None = None


def _worse(a: str, b: str) -> str:
    return a if SEVERITY_ORDER[a] >= SEVERITY_ORDER[b] else b


def check_state_rows(rows: list[dict], q: Quality) -> list[Issue]:
    """Row-level checks; sets row['dq_status'] to the worst severity found."""
    issues = []
    for row in rows:
        status, code, label = "OK", row["entity_code"], row["entity_label"]

        def add(check, severity, message):
            nonlocal status
            issues.append(Issue(check, severity, f"{label}: {message}", code))
            status = _worse(status, severity)

        if code is None:
            add("unmapped_entity", "WARN", "label not in entity registry; row kept but unused")
        met, short, req = row.get("energy_met_mu"), row.get("energy_shortage_mu"), row.get("energy_requirement_mu")
        if met is None or short is None:
            add("missing_value", "ERROR", f"energy met={met}, shortage={short}")
        else:
            if met < 0 or short < 0:
                add("negative_value", "ERROR", f"energy met={met}, shortage={short}")
            if req is not None and abs(req - (met + short)) > q.identity_tolerance_mu:
                add("requirement_identity", "ERROR", f"requirement {req} != met {met} + shortage {short}")
            peak = row.get("max_demand_met_mw")
            if peak and met * 1000 / 24 > peak * 1.001:
                add("avg_exceeds_peak", "WARN", f"average load {met * 1000 / 24:.0f} MW > peak demand met {peak:.0f} MW")
        row["dq_status"] = status
    return issues


def check_crossfoot(rows: list[dict], region_totals: dict[str, float | None], q: Quality) -> list[Issue]:
    """Entity rows should add up to the region totals the same report prints."""
    sums = defaultdict(float)
    for row in rows:
        if row["region"] and row["energy_met_mu"] is not None:
            sums[row["region"]] += row["energy_met_mu"]
    issues = []
    for region, total in region_totals.items():
        if not total:
            continue
        gap_pct = abs(sums.get(region, 0.0) - total) / total * 100
        if gap_pct > q.crossfoot_tolerance_pct:
            issues.append(Issue("region_crossfoot", "WARN",
                                f"{region}: entities sum to {sums.get(region, 0.0):.2f} MU, report total {total:.2f} MU "
                                f"({gap_pct:.2f}% gap)", region))
    return issues


def check_coverage(rows: list[dict], regions: tuple[str, ...]) -> list[Issue]:
    """Every state/UT of the covered regions should be present; a silently short table is a parsing risk."""
    present = {r["entity_code"] for r in rows}
    return [Issue("entity_missing", "WARN", f"{e.name} ({e.code}) not in report", e.code)
            for e in ENTITIES if e.region in regions and e.kind in CORE_KINDS and e.code not in present]


def check_duplicates(rows: list[dict]) -> list[Issue]:
    seen, issues = set(), []
    for row in rows:
        code = row["entity_code"]
        if code and code in seen:
            issues.append(Issue("duplicate_entity", "ERROR", f"{BY_CODE[code].name} appears twice", code))
            row["dq_status"] = "ERROR"
        seen.add(code)
    return issues


def check_iex(rows: list[dict], price_cap: float) -> list[Issue]:
    issues, per_day = [], defaultdict(int)
    for row in rows:
        per_day[row["delivery_date"]] += 1
        mcp = row["mcp_rs_mwh"]
        if mcp is None:
            issues.append(Issue("missing_value", "ERROR", f"{row['delivery_date']} block {row['block']}: MCP missing"))
        elif not 0 <= mcp <= price_cap:
            issues.append(Issue("mcp_out_of_range", "WARN", f"{row['delivery_date']} block {row['block']}: MCP {mcp}"))
        bids = [v for v in (row["purchase_bid_mw"], row["sell_bid_mw"]) if v is not None]
        if row["mcv_mw"] is not None and bids and row["mcv_mw"] > min(bids) + 0.01:
            issues.append(Issue("volume_exceeds_bids", "WARN",
                                f"{row['delivery_date']} block {row['block']}: cleared {row['mcv_mw']} > bids {bids}"))
    for day, n in per_day.items():
        if n != 96:
            issues.append(Issue("incomplete_day", "WARN", f"{day}: {n} of 96 blocks"))
    return issues


def check_blocks(rows: list[dict], expected: int, what: str) -> list[Issue]:
    return [] if len(rows) == expected else [Issue("incomplete_day", "WARN", f"{what}: {len(rows)} of {expected} rows")]
