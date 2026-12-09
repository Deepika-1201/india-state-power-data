"""Generate the clearly-labelled simulated inputs used by the demo (outputs are committed).

Grid-India re-issued one real report in our sample period (15 Oct 2026) but that re-issue only
changed a column we do not model, so the value-changing correction in the demo is simulated.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import xlrd
from xlutils.copy import copy as copy_workbook

from .config import DEMO_INPUTS_DIR, SAMPLES_DIR
from .parsers import compact

ORIGINAL_DEC3 = "03.12.26_NLDC_PSP_863.xls"
ORIGINAL_DEC6 = "06.12.26_NLDC_PSP_466.xls"


def _edit_state_cells(src: Path, dst: Path, entity_label: str, energy_met: float, energy_shortage: float):
    book = xlrd.open_workbook(str(src), formatting_info=True)
    sheet = book.sheet_by_name("MOP_E")
    row = next(r for r in range(sheet.nrows) if compact(sheet.cell_value(r, 1)) == compact(entity_label))
    top = next(r for r in range(sheet.nrows) if compact(sheet.cell_value(r, 0)).startswith("CPOWERSUPPLYPOSITIONINSTATES"))
    header = [compact(f"{a} {b}") for a, b in zip(sheet.row_values(top + 1), sheet.row_values(top + 2))]
    met_col = next(i for i, h in enumerate(header) if h.startswith("ENERGYMETMU"))
    short_col = next(i for i, h in enumerate(header) if h.startswith("ENERGYSHORTAGEMU"))
    writable = copy_workbook(book)
    ws = writable.get_sheet(book.sheet_names().index("MOP_E"))
    ws.write(row, met_col, energy_met)
    ws.write(row, short_col, energy_shortage)
    dst.parent.mkdir(parents=True, exist_ok=True)
    writable.save(str(dst))


def _meta(original: Path, publisher_time: datetime, note: str) -> dict:
    meta = json.loads(original.with_name(original.name + ".meta.json").read_text())
    meta.update({"simulated": True, "note": note, "url": f"simulated://{original.name}",
                 "publisher_created_at": publisher_time.isoformat(), "publisher_modified_at": publisher_time.isoformat()})
    meta.pop("publisher_record", None)
    return meta


def _write(dst: Path, meta: dict):
    dst.with_name(dst.name + ".meta.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")


def make(out: Path = DEMO_INPUTS_DIR, samples: Path = SAMPLES_DIR):
    nldc = samples / "nldc_psp"
    original = nldc / ORIGINAL_DEC3
    published = datetime.fromisoformat(json.loads((nldc / f"{ORIGINAL_DEC3}.meta.json").read_text())["publisher_modified_at"])

    revision = out / "revision" / "nldc_psp" / "03.12.26_NLDC_PSP_863_rev1.xls"
    _edit_state_cells(original, revision, "Punjab", 168.43, 4.31)
    _write(revision, _meta(original, published + timedelta(hours=6),
                           "SIMULATED re-issue for the correction demo: Punjab energy met 168.92 -> 168.43 MU, "
                           "energy shortage 3.82 -> 4.31 MU (requirement unchanged)"))

    stale = out / "stale" / "nldc_psp" / "03.12.26_NLDC_PSP_863_draft.xls"
    _edit_state_cells(original, stale, "Punjab", 169.24, 3.50)
    _write(stale, _meta(original, published - timedelta(hours=2),
                        "SIMULATED draft published two hours BEFORE the original but delivered last: must not win"))

    corrupt_src = nldc / ORIGINAL_DEC6
    corrupt = out / "corrupt" / "nldc_psp" / "06.12.26_NLDC_PSP_466_rev1.xls"
    corrupt.parent.mkdir(parents=True, exist_ok=True)
    corrupt.write_bytes(corrupt_src.read_bytes()[:40_000])
    published6 = datetime.fromisoformat(json.loads((nldc / f"{ORIGINAL_DEC6}.meta.json").read_text())["publisher_modified_at"])
    _write(corrupt, _meta(corrupt_src, published6 + timedelta(hours=3),
                          "SIMULATED truncated re-issue (first 40 KB only): must be quarantined, not crash the run"))
    return [revision, stale, corrupt]
