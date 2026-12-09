"""Paths and configuration loading."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config" / "pipeline.toml"
SAMPLES_DIR = ROOT / "data" / "samples"
DEMO_INPUTS_DIR = ROOT / "data" / "demo_inputs"
WAREHOUSE_DIR = ROOT / "warehouse"
REPORTS_DIR = ROOT / "reports"


@dataclass(frozen=True)
class Quality:
    cross_source_tolerance_mu: float
    identity_tolerance_mu: float
    crossfoot_tolerance_pct: float
    day_over_day_change_pct: float


@dataclass(frozen=True)
class ForecastConfig:
    history_start: date
    history_end: date
    backtest_days: int
    refit_every_days: int
    max_threads: int
    issue_time_ist: str
    price_cap_rs_mwh: float
    weather_locations: dict[str, tuple[float, float]] = field(default_factory=dict)


@dataclass(frozen=True)
class Config:
    states: tuple[str, ...]
    start_date: date
    end_date: date
    source_priority: tuple[str, ...]
    quality: Quality
    forecast: ForecastConfig


def load_config(path: Path = CONFIG_PATH) -> Config:
    raw = tomllib.loads(path.read_text())
    scope, q, f = raw["scope"], raw["quality"], raw["forecast"]
    start, end = date.fromisoformat(scope["start_date"]), date.fromisoformat(scope["end_date"])
    if end < start:
        raise ValueError("scope.end_date is before scope.start_date")
    return Config(
        states=tuple(scope["states"]),
        start_date=start,
        end_date=end,
        source_priority=tuple(raw["sources"]["priority"]),
        quality=Quality(**q),
        forecast=ForecastConfig(
            history_start=date.fromisoformat(f["history_start"]),
            history_end=date.fromisoformat(f["history_end"]),
            backtest_days=int(f["backtest_days"]),
            refit_every_days=int(f.get("refit_every_days", 1)),
            max_threads=int(f.get("max_threads", 2)),
            issue_time_ist=f["issue_time_ist"],
            price_cap_rs_mwh=float(f["price_cap_rs_mwh"]),
            weather_locations={k: (float(v[0]), float(v[1])) for k, v in f.get("weather_locations", {}).items()},
        ),
    )
