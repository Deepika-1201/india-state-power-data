"""Point-in-time correctness: features for delivery day D must not change when data after the issue time changes."""
from datetime import date, datetime

import pandas as pd
import pytest

from powerdata import pipeline, warehouse
from powerdata.config import SAMPLES_DIR, load_config
from powerdata.forecast import features as F


@pytest.fixture(scope="module")
def inputs(tmp_path_factory):
    wh = tmp_path_factory.mktemp("wh")
    cfg = load_config()
    pipeline.run([SAMPLES_DIR], wh, cfg)
    con = warehouse.connect(wh)
    data = F.load_inputs(con)
    con.close()
    return data, cfg


def test_features_ignore_information_published_after_issue_time(inputs):
    data, cfg = inputs
    target = date(2026, 12, 5)
    baseline = F.build(data, [target], cfg)

    tampered = {k: v.copy() for k, v in data.items()}
    iex_days = pd.to_datetime(tampered["iex"]["day"]).dt.date
    tampered["iex"].loc[iex_days >= target, "mcp"] = 99_999.0          # the target day and later
    late = tampered["grid_daily"]["publisher_ts_ist"] > F.issue_time(target, cfg)
    tampered["grid_daily"].loc[late, ["energy_met_mu", "solar_mu", "wind_mu"]] = -1.0
    leaked = F.build(tampered, [target], cfg)

    feature_cols = [c for cols in F.FEATURE_SETS.values() for c in cols]
    pd.testing.assert_frame_equal(baseline[feature_cols], leaked[feature_cols])


def test_grid_features_come_from_latest_report_published_before_issue(inputs):
    data, cfg = inputs
    target = date(2026, 12, 5)
    row = F.build(data, [target], cfg).iloc[0]
    known = data["grid_daily"][data["grid_daily"]["publisher_ts_ist"] <= datetime(2026, 12, 4, 11, 30)]
    assert row["grid_age_days"] == (target - pd.to_datetime(known["day"]).dt.date.max()).days
    assert row["grid_age_days"] >= 2


def test_price_lag_is_previous_delivery_day(inputs):
    data, cfg = inputs
    frame = F.build(data, [date(2026, 12, 4), date(2026, 12, 5)], cfg)
    d4 = frame[frame["day"] == date(2026, 12, 4)].set_index("block")["mcp"]
    d5 = frame[frame["day"] == date(2026, 12, 5)].set_index("block")["mcp_lag1"]
    pd.testing.assert_series_equal(d4, d5, check_names=False)
