"""NLDC daily PSP report (XLS): state table, regional summary and all-India 15-minute profile.

Headers drift between days (e.g. 'Max.Demand' vs 'Max. Demand', 'ACE²' vs 'ACE³'), so labels are
compared as upper-case alphanumerics. Anything structurally unexpected raises LayoutError.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import xlrd

from . import LayoutError, compact, num, squash

PARSER_VERSION = "nldc_psp_xls/1"
REGION_COLUMNS = ("NR", "WR", "SR", "ER", "NER", "TOTAL")

REGION_ROWS = {
    "DEMANDMETMWDURINGEVENINGPEAK": "evening_peak_demand_met_mw",
    "SHORTAGEMWDURINGEVENINGPEAK": "evening_peak_shortage_mw",
    "SHORATGEMWDURINGEVENINGPEAK": "evening_peak_shortage_mw",  # publisher typo used until Nov 2026
    "ENERGYMETMU": "energy_met_mu",
    "HYDROGENMU": "hydro_mu",
    "WINDGENMU": "wind_mu",
    "SOLARGENMU": "solar_mu",
    "ENERGYSHORTAGEMU": "energy_shortage_mu",
    "MAXIMUMDEMANDMETDURINGTHEDAY": "max_demand_met_mw",
}

STATE_COLUMNS = (
    ("max_demand_met_mw", ("MAXDEMANDMETDURINGTHEDAY",)),
    ("shortage_at_max_demand_mw", ("SHORTAGEATMAXIMUMDEMAND", "SHORTAGEDURINGMAXIMUMDEMAND")),
    ("energy_met_mu", ("ENERGYMETMU",)),
    ("drawal_schedule_mu", ("DRAWALSCHEDULE",)),
    ("od_ud_mu", ("ODUD",)),
    ("energy_shortage_mu", ("ENERGYSHORTAGEMU",)),
)

TIMESERIES_COLUMNS = (
    ("demand_met_mw", "DEMANDMET"),
    ("net_demand_met_mw", "NETDEMANDMET"),
    ("wind_mw", "WIND"),
    ("solar_mw", "SOLAR"),
    ("hydro_mw", "HYDRO"),
    ("thermal_mw", "THERMAL"),
    ("nuclear_mw", "NUCLEAR"),
    ("gas_mw", "GAS"),
)


@dataclass
class NldcReport:
    report_date: date
    reporting_date: date
    states: list[dict] = field(default_factory=list)
    regions: list[dict] = field(default_factory=list)
    timeseries: list[dict] = field(default_factory=list)


def _find_row(sheet, prefix: str) -> int:
    for r in range(sheet.nrows):
        if compact(sheet.cell_value(r, 0)).startswith(prefix):
            return r
    raise LayoutError(f"section '{prefix}' not found in sheet {sheet.name}")


def _reporting_date(sheet) -> date:
    for r in range(min(sheet.nrows, 10)):
        row = [squash(v) for v in sheet.row_values(r)]
        for i, v in enumerate(row):
            if compact(v).startswith("DATEOFREPORTING"):
                for candidate in row[i + 1:]:
                    if candidate:
                        return datetime.strptime(candidate, "%d-%b-%Y").date()
    raise LayoutError("'Date of Reporting' not found")


def _covers_previous_day(sheet) -> bool:
    return any(compact(sheet.cell_value(r, 0)).startswith("REPORTFORPREVIOUSDAY") for r in range(min(sheet.nrows, 10)))


def _parse_regions(sheet) -> list[dict]:
    top = _find_row(sheet, "APOWERSUPPLYPOSITION")
    header = [compact(v) for v in sheet.row_values(top + 1)]
    if any(name not in header for name in REGION_COLUMNS):
        raise LayoutError(f"section A region columns changed: {header}")
    cols = {name: header.index(name) for name in REGION_COLUMNS}
    values = {name: {"region": "ALL" if name == "TOTAL" else name} for name in REGION_COLUMNS}
    found = set()
    for r in range(top + 2, min(sheet.nrows, top + 14)):
        label = compact(sheet.cell_value(r, 0))
        fld = next((f for prefix, f in REGION_ROWS.items() if label.startswith(prefix)), None)
        if fld:
            found.add(fld)
            for name, c in cols.items():
                values[name][fld] = num(sheet.cell_value(r, c))
    missing = set(REGION_ROWS.values()) - found
    if missing:
        raise LayoutError(f"section A rows missing: {sorted(missing)}")
    return list(values.values())


def _parse_states(sheet) -> list[dict]:
    top = _find_row(sheet, "CPOWERSUPPLYPOSITIONINSTATES")
    joined = [compact(f"{a} {b}") for a, b in zip(sheet.row_values(top + 1), sheet.row_values(top + 2))]
    cols = {}
    for fld, alternatives in STATE_COLUMNS:
        matches = [i for i, h in enumerate(joined) if h.startswith(alternatives)]
        if len(matches) != 1:
            raise LayoutError(f"state table column {alternatives[0]} not found exactly once: {joined}")
        cols[fld] = matches[0]
    if "STATES" not in joined:
        raise LayoutError(f"state table has no 'States' column: {joined}")
    label_col = joined.index("STATES")
    rows = []
    for r in range(top + 3, sheet.nrows):
        first = squash(sheet.cell_value(r, 0))
        label = squash(sheet.cell_value(r, label_col))
        if re.match(r"^[D-Z]\.", first):
            break
        if not label:
            continue  # blank spacer rows occur mid-table (e.g. 29 Sep 2026); never stop on them
        rows.append({"entity_label": label, **{fld: num(sheet.cell_value(r, c)) for fld, c in cols.items()}})
    if not rows:
        raise LayoutError("state table is empty")
    return rows


def _parse_timeseries(book) -> list[dict]:
    try:
        sheet = book.sheet_by_name("TimeSeries")
    except xlrd.biffh.XLRDError as exc:
        raise LayoutError("sheet 'TimeSeries' missing") from exc
    header_row = next((r for r in range(min(sheet.nrows, 10)) if compact(sheet.cell_value(r, 0)) == "TIME"), None)
    if header_row is None:
        raise LayoutError("TimeSeries header row not found")
    header = [compact(v) for v in sheet.row_values(header_row)]
    cols = {}
    for fld, prefix in TIMESERIES_COLUMNS:
        matches = [i for i, h in enumerate(header) if h.startswith(prefix)]
        if not matches:
            raise LayoutError(f"TimeSeries column '{prefix}' missing")
        cols[fld] = matches[0]
    rows = []
    for r in range(header_row + 1, sheet.nrows):
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", squash(sheet.cell_value(r, 0)))
        if m:
            block = (int(m.group(1)) * 60 + int(m.group(2))) // 15 + 1
            rows.append({"block": block, **{fld: num(sheet.cell_value(r, c)) for fld, c in cols.items()}})
    return rows


def parse(content: bytes) -> NldcReport:
    try:
        book = xlrd.open_workbook(file_contents=content, logfile=io.StringIO())
    except Exception as exc:  # xlrd raises several unrelated types for corrupt files
        raise LayoutError(f"not a readable XLS workbook: {exc}") from exc
    try:
        sheet = book.sheet_by_name("MOP_E")
    except xlrd.biffh.XLRDError as exc:
        raise LayoutError("sheet 'MOP_E' missing") from exc
    if not _covers_previous_day(sheet):
        raise LayoutError("report no longer states it covers the previous day")
    reporting = _reporting_date(sheet)
    return NldcReport(
        report_date=reporting - timedelta(days=1),
        reporting_date=reporting,
        states=_parse_states(sheet),
        regions=_parse_regions(sheet),
        timeseries=_parse_timeseries(book),
    )
