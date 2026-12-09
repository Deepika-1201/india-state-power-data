from pathlib import Path

import pytest

from powerdata.parsers import LayoutError, iex_dam_html, nldc_psp_xls, nrldc_psp_pdf, num
from powerdata.states import resolve

SAMPLES = Path(__file__).resolve().parents[1] / "data" / "samples"
DEMO = Path(__file__).resolve().parents[1] / "data" / "demo_inputs"


def _nldc(name_prefix: str) -> bytes:
    return next((SAMPLES / "nldc_psp").glob(f"{name_prefix}_NLDC_PSP_*.xls")).read_bytes()


def test_num_handles_report_formats():
    assert num("1,263.92") == 1263.92
    assert num(" -1.73 ") == -1.73
    assert num("-") is None and num("") is None and num(None) is None
    with pytest.raises(ValueError):
        num("1424/ -2622")


@pytest.mark.parametrize("label, code", [("J&K(UT) & Ladakh(UT)", "JK"), ("J&K(UT)&\nLadakh(UT)", "JK"),
                                          ("UTTARPRADESH", "UP"), ("UP", "UP"), ("Punjab", "PB"),
                                          ("Bulk Consumer_NR ISTS", "NR_BULK")])
def test_entity_labels_from_both_sources_resolve(label, code):
    assert resolve(label).code == code


def test_unknown_label_is_not_guessed():
    assert resolve("Hindustan Zinc Ltd. Daripa") is None


def test_nldc_state_table_and_profile():
    report = nldc_psp_xls.parse(_nldc("03.12.26"))
    assert str(report.report_date) == "2026-12-03"
    punjab = next(s for s in report.states if s["entity_label"] == "Punjab")
    assert (punjab["energy_met_mu"], punjab["energy_shortage_mu"]) == (168.92, 3.82)
    assert len(report.states) == 39
    assert [t["block"] for t in report.timeseries] == list(range(1, 97))
    assert {r["region"] for r in report.regions} == {"NR", "WR", "SR", "ER", "NER", "ALL"}


def test_nldc_blank_rows_inside_state_table_do_not_truncate_it():
    # The 29 Sep 2026 report has three blank rows in the middle of the state table.
    report = nldc_psp_xls.parse(_nldc("29.09.26"))
    labels = [s["entity_label"] for s in report.states]
    assert "Tripura" in labels and len(labels) >= 39


def test_nldc_older_layout_with_publisher_typo_parses():
    # Sep-Nov reports spell 'Shoratge' and put bulk consumers in the state table.
    report = nldc_psp_xls.parse(_nldc("01.09.26"))
    assert all(r["evening_peak_shortage_mw"] is not None for r in report.regions)


def test_corrupt_workbook_raises_layout_error():
    corrupt = next((DEMO / "corrupt" / "nldc_psp").glob("*.xls")).read_bytes()
    with pytest.raises(LayoutError):
        nldc_psp_xls.parse(corrupt)


def test_nrldc_section_2a_requirement_identity():
    pdf = next((SAMPLES / "nrldc_psp").glob("*daily011226.pdf")).read_bytes()
    report = nrldc_psp_pdf.parse(pdf)
    assert str(report.report_date) == "2026-12-01"
    punjab = next(s for s in report.states if s["entity_label"] == "PUNJAB")
    assert (punjab["energy_requirement_mu"], punjab["energy_shortage_mu"], punjab["energy_met_mu"]) == (170.38, 3.24, 167.14)
    assert len(report.states) == 10 and report.region_total["energy_met_mu"] == 1260.68


def test_iex_page_yields_96_blocks_per_day():
    rows = iex_dam_html.parse((SAMPLES / "iex_dam" / "iex_dam_20261201_20261210.html.gz").read_bytes())
    days = {r["delivery_date"] for r in rows}
    assert len(days) == 10 and len(rows) == 960
    assert all(0 <= r["mcp_rs_mwh"] <= 10000 for r in rows)
