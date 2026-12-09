"""Open-Meteo previous-runs JSON: hourly day-ahead weather forecasts for one location."""
from __future__ import annotations

import json
from datetime import datetime

from . import LayoutError

PARSER_VERSION = "open_meteo_json/2"
FIELDS = {
    "temperature_2m_previous_day2": "temperature_c",
    "shortwave_radiation_previous_day2": "ghi_wm2",
    "cloud_cover_previous_day2": "cloud_cover_pct",
    "wind_speed_100m_previous_day2": "wind_speed_100m_kmh",
}


def parse(content: bytes) -> list[dict]:
    payload = json.loads(content)
    hourly = payload.get("hourly") or {}
    if payload.get("timezone") != "Asia/Kolkata" or "time" not in hourly:
        raise LayoutError("expected hourly data in Asia/Kolkata time")
    missing = [f for f in FIELDS if f not in hourly]
    if missing:
        raise LayoutError(f"weather variables missing: {missing}")
    return [
        {"ts_ist": datetime.fromisoformat(t), **{out: hourly[src][i] for src, out in FIELDS.items()}}
        for i, t in enumerate(hourly["time"])
    ]
