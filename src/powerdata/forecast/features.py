"""Point-in-time feature table: for delivery day D, only data published before D-1 at the issue time.

IEX results for D-1 are published on D-2 afternoon, so price lags of 1 day are allowed. NLDC
reports arrive around 11:00 the next day, so the latest grid day is chosen by its *publication
timestamp* (usually D-2). Weather comes from model runs about 48 h before each hour.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

import holidays
import numpy as np
import pandas as pd

from ..config import Config

CALENDAR = ["block", "hour", "dow", "is_weekend", "is_holiday"]
PRICE = ["mcp_lag1", "mcp_lag7", "mcp_mean7", "mcp_lag1_daymean", "mcp_lag1_daymax", "mcp_lag1_daymin"]
MARKET = ["buy_bid_lag1", "sell_bid_lag1", "buy_sell_ratio_lag1", "mcv_lag1", "congestion_lag1"]
GRID = ["grid_demand_mw", "grid_net_demand_mw", "grid_solar_mw", "grid_wind_mw", "grid_energy_met_mu",
        "grid_solar_mu", "grid_wind_mu", "grid_age_days"]
WEATHER = ["wx_temp_c", "wx_ghi_wm2", "wx_cloud_pct", "wx_wind100_kmh", "wx_temp_daymean"]

FEATURE_SETS = {
    "calendar+price": CALENDAR + PRICE,
    "+market bids": CALENDAR + PRICE + MARKET,
    "+grid (NLDC)": CALENDAR + PRICE + MARKET + GRID,
    "+weather": CALENDAR + PRICE + MARKET + GRID + WEATHER,
}


def issue_time(day: date, cfg: Config) -> datetime:
    hh, mm = map(int, cfg.forecast.issue_time_ist.split(":"))
    return datetime.combine(day - timedelta(days=1), time(hh, mm))


def load_inputs(con) -> dict[str, pd.DataFrame]:
    # Averages are taken in pandas over sorted rows: DuckDB's parallel avg() can differ in the last bits
    # between runs, which is enough to change tree splits and break bit-for-bit reproducibility.
    weather = con.execute("""SELECT ts_ist, location, temperature_c AS temp_c, ghi_wm2 AS ghi,
                                    cloud_cover_pct AS cloud, wind_speed_100m_kmh AS wind100
                             FROM gold.weather_forecast_hourly ORDER BY ts_ist, location""").df()
    return {
        "iex": con.execute("""SELECT delivery_date AS day, block, mcp_rs_mwh AS mcp, purchase_bid_mw AS buy_bid,
                                     sell_bid_mw AS sell_bid, mcv_mw AS mcv, congestion::INT AS congestion
                              FROM gold.iex_dam_15min ORDER BY day, block""").df(),
        "grid_daily": con.execute("""SELECT date AS day, energy_met_mu, solar_mu, wind_mu, publisher_ts_ist
                                     FROM gold.allindia_daily ORDER BY day""").df(),
        "grid_15min": con.execute("""SELECT date AS day, block, demand_met_mw, net_demand_met_mw, solar_mw, wind_mw
                                     FROM gold.allindia_15min ORDER BY day, block""").df(),
        "weather": weather.groupby("ts_ist", as_index=False)[["temp_c", "ghi", "cloud", "wind100"]].mean(),
    }


def _wide(df: pd.DataFrame, column: str) -> pd.DataFrame:
    wide = df.pivot(index="day", columns="block", values=column)
    wide.index = pd.to_datetime(wide.index).date
    return wide


def build(inputs: dict[str, pd.DataFrame], days: list[date], cfg: Config) -> pd.DataFrame:
    """One row per (day, block) for the requested delivery days; `mcp` is the target (NaN if unknown)."""
    iex = inputs["iex"]
    mcp, buy, sell, mcv, cong = (_wide(iex, c) for c in ("mcp", "buy_bid", "sell_bid", "mcv", "congestion"))
    grid_daily = inputs["grid_daily"].assign(day=lambda d: pd.to_datetime(d["day"]).dt.date)
    grid15 = {c: _wide(inputs["grid_15min"], c) for c in ("demand_met_mw", "net_demand_met_mw", "solar_mw", "wind_mw")}
    wx = inputs["weather"].assign(day=lambda d: d["ts_ist"].dt.date, hour=lambda d: d["ts_ist"].dt.hour)
    wx_idx = wx.set_index(["day", "hour"])
    wx_daymean = wx.groupby("day")["temp_c"].mean()
    india_holidays = holidays.India(years=sorted({d.year for d in days}))
    blocks = np.arange(1, 97)

    def row_values(table, day):
        return table.loc[day].reindex(blocks).to_numpy() if day in table.index else np.full(96, np.nan)

    frames = []
    for day in days:
        d1, d7 = day - timedelta(days=1), day - timedelta(days=7)
        lag1 = pd.Series(row_values(mcp, d1))
        last7 = pd.DataFrame([row_values(mcp, day - timedelta(days=k)) for k in range(1, 8)])
        f = pd.DataFrame({"day": day, "block": blocks, "mcp": row_values(mcp, day)})
        f["hour"] = (blocks - 1) // 4
        f["dow"] = day.weekday()
        f["is_weekend"] = int(day.weekday() >= 5)
        f["is_holiday"] = int(day in india_holidays)
        f["mcp_lag1"] = lag1.to_numpy()
        f["mcp_lag7"] = row_values(mcp, d7)
        f["mcp_mean7"] = last7.mean(axis=0).to_numpy()
        f["mcp_lag1_daymean"] = lag1.mean()
        f["mcp_lag1_daymax"] = lag1.max()
        f["mcp_lag1_daymin"] = lag1.min()
        f["buy_bid_lag1"] = row_values(buy, d1)
        f["sell_bid_lag1"] = row_values(sell, d1)
        f["buy_sell_ratio_lag1"] = f["buy_bid_lag1"] / f["sell_bid_lag1"].replace(0, np.nan)
        f["mcv_lag1"] = row_values(mcv, d1)
        f["congestion_lag1"] = row_values(cong, d1)

        known = grid_daily[grid_daily["publisher_ts_ist"] <= issue_time(day, cfg)]
        if len(known):
            g = known.sort_values("day").iloc[-1]
            f["grid_demand_mw"] = row_values(grid15["demand_met_mw"], g["day"])
            f["grid_net_demand_mw"] = row_values(grid15["net_demand_met_mw"], g["day"])
            f["grid_solar_mw"] = row_values(grid15["solar_mw"], g["day"])
            f["grid_wind_mw"] = row_values(grid15["wind_mw"], g["day"])
            f["grid_energy_met_mu"], f["grid_solar_mu"], f["grid_wind_mu"] = g["energy_met_mu"], g["solar_mu"], g["wind_mu"]
            f["grid_age_days"] = (day - g["day"]).days
        else:
            for c in GRID:
                f[c] = np.nan

        hourly = wx_idx.reindex(pd.MultiIndex.from_arrays([[day] * 96, f["hour"]]))
        f["wx_temp_c"] = hourly["temp_c"].to_numpy()
        f["wx_ghi_wm2"] = hourly["ghi"].to_numpy()
        f["wx_cloud_pct"] = hourly["cloud"].to_numpy()
        f["wx_wind100_kmh"] = hourly["wind100"].to_numpy()
        f["wx_temp_daymean"] = wx_daymean.get(day, np.nan)
        frames.append(f)
    return pd.concat(frames, ignore_index=True)
