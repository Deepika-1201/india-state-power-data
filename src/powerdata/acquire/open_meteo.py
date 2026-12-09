"""Open-Meteo Previous Runs API: weather *as forecast two days earlier*.

`*_previous_day2` values come from the model run about 48 h before each hour, so every hour of
delivery day D was forecast before the D-1 11:30 issue time (`previous_day1` would leak up to
~12 h of newer runs for late hours of D).
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from .common import now_ist, save_landed, session

SOURCE = "open_meteo"
URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
HOURLY = ("temperature_2m_previous_day2", "shortwave_radiation_previous_day2",
          "cloud_cover_previous_day2", "wind_speed_100m_previous_day2")


def fetch(start: date, end: date, locations: dict[str, tuple[float, float]], landing: Path) -> list[Path]:
    s = session()
    saved = []
    for name, (lat, lon) in locations.items():
        filename = f"open_meteo_{name.lower()}_{start:%Y%m%d}_{end:%Y%m%d}_d2.json"
        if (landing / filename).exists():
            continue
        params = {"latitude": lat, "longitude": lon, "hourly": ",".join(HOURLY),
                  "start_date": start.isoformat(), "end_date": end.isoformat(), "timezone": "Asia/Kolkata"}
        response = s.get(URL, params=params)
        response.raise_for_status()
        meta = {"source": SOURCE, "location": name, "latitude": lat, "longitude": lon,
                "period_start": start.isoformat(), "period_end": end.isoformat(),
                "url": response.url, "fetched_at": now_ist()}
        saved.append(save_landed(landing, filename, response.content, meta))
    return saved
