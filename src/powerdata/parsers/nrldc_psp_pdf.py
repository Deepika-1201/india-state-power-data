"""NRLDC daily operation report (PDF), section 2(A): state energy requirement, shortage and consumption."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime

import pdfplumber

from . import LayoutError, num, squash

PARSER_VERSION = "nrldc_psp_pdf/1"
# Numeric columns of section 2(A) after the state label, left to right.
SECTION_2A_FIELDS = (
    "gen_thermal_mu", "gen_hydro_mu", "gen_gas_mu", "gen_solar_mu", "gen_wind_mu", "gen_other_mu",
    "gen_total_mu", "drawal_schedule_mu", "actual_drawal_mu", "od_ud_mu",
    "energy_requirement_mu", "energy_shortage_mu", "energy_met_mu",
)
REQUIRED_HEADERS = ("DRAWALSCH", "ACTDRAWAL", "UI", "REQUIREMENT", "SHORTAGE", "CONSUMPTION")


@dataclass
class NrldcReport:
    report_date: date
    reporting_date: date
    states: list[dict] = field(default_factory=list)
    region_total: dict | None = None


def _compact(cell) -> str:
    return re.sub(r"\s+", "", str(cell or "")).upper()


def parse(content: bytes) -> NrldcReport:
    try:
        pdf = pdfplumber.open(io.BytesIO(content))
    except Exception as exc:
        raise LayoutError(f"not a readable PDF: {exc}") from exc
    with pdf:
        if not pdf.pages:
            raise LayoutError("PDF has no pages")
        page = pdf.pages[0]
        text = page.extract_text() or ""
        tables = page.extract_tables()

    compact_text = re.sub(r"\s+", "", text)
    m = re.search(r"PowerSupplyPositioninNorthernRegionFor(\d{2}-[A-Za-z]{3}-\d{4})", compact_text)
    m2 = re.search(r"DateofReporting:(\d{2}-[A-Za-z]{3}-\d{4})", compact_text)
    if not m or not m2:
        raise LayoutError("report title / reporting date not found on page 1")
    report_date = datetime.strptime(m.group(1), "%d-%b-%Y").date()
    reporting_date = datetime.strptime(m2.group(1), "%d-%b-%Y").date()

    rows = [r for t in tables for r in t]
    start = next((i for i, r in enumerate(rows) if _compact(r[0]).startswith("2(A)")), None)
    if start is None:
        raise LayoutError("section 2(A) not found")
    header = [_compact(c) for c in rows[start + 1] if c]
    positions = [header.index(h) if h in header else -1 for h in REQUIRED_HEADERS]
    if -1 in positions or positions != sorted(positions):
        raise LayoutError(f"section 2(A) header changed: {header}")

    states, region_total = [], None
    for row in rows[start + 2:]:
        cells = [c for c in row if c not in (None, "")]
        if not cells:
            continue
        label = squash(cells[0])
        if _compact(label).startswith("2(B)"):
            break
        values = cells[1:]
        if len(values) != len(SECTION_2A_FIELDS):
            if label and not any(ch.isdigit() for ch in label):
                continue  # wrapped header text such as 'Diesel etc.)'
            raise LayoutError(f"section 2(A) row '{label}' has {len(values)} values, expected {len(SECTION_2A_FIELDS)}")
        record = {"entity_label": label, **{f: num(v) for f, v in zip(SECTION_2A_FIELDS, values)}}
        if _compact(label) == "REGION":
            region_total = record
            break
        states.append(record)
    if not states:
        raise LayoutError("section 2(A) has no state rows")
    return NrldcReport(report_date=report_date, reporting_date=reporting_date, states=states, region_total=region_total)
