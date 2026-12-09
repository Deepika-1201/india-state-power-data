from powerdata.config import Quality
from powerdata.quality import check_crossfoot, check_state_rows

Q = Quality(cross_source_tolerance_mu=0.05, identity_tolerance_mu=0.02, crossfoot_tolerance_pct=1.0,
            day_over_day_change_pct=25.0)


def row(**kw):
    base = {"entity_label": "Punjab", "entity_code": "PB", "region": "NR", "energy_met_mu": 167.14,
            "energy_shortage_mu": 3.24, "energy_requirement_mu": 170.38, "max_demand_met_mw": 9902.0}
    return {**base, **kw}


def test_consistent_row_is_ok():
    rows = [row()]
    assert check_state_rows(rows, Q) == [] and rows[0]["dq_status"] == "OK"


def test_requirement_identity_violation_is_an_error():
    rows = [row(energy_requirement_mu=175.0)]
    issues = check_state_rows(rows, Q)
    assert [i.check_name for i in issues] == ["requirement_identity"] and rows[0]["dq_status"] == "ERROR"


def test_average_load_above_peak_is_a_warning():
    rows = [row(max_demand_met_mw=5000.0)]
    issues = check_state_rows(rows, Q)
    assert [i.check_name for i in issues] == ["avg_exceeds_peak"] and rows[0]["dq_status"] == "WARN"


def test_negative_and_missing_values_are_errors():
    rows = [row(energy_shortage_mu=-1.0, energy_requirement_mu=None), row(energy_met_mu=None)]
    check_state_rows(rows, Q)
    assert [r["dq_status"] for r in rows] == ["ERROR", "ERROR"]


def test_unmapped_entity_is_flagged_not_dropped():
    rows = [row(entity_code=None, region=None, entity_label="New Entity")]
    issues = check_state_rows(rows, Q)
    assert issues[0].check_name == "unmapped_entity" and rows[0]["dq_status"] == "WARN"


def test_crossfoot_flags_region_gap():
    rows = [row(energy_met_mu=100.0), row(entity_code="UP", energy_met_mu=50.0)]
    assert check_crossfoot(rows, {"NR": 150.5}, Q) == []
    assert check_crossfoot(rows, {"NR": 160.0}, Q)[0].check_name == "region_crossfoot"
