"""Rolling-origin backtest, feature-set ablation, prediction intervals and a next-day MCP forecast."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.ensemble import HistGradientBoostingRegressor  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from .. import warehouse  # noqa: E402
from ..config import REPORTS_DIR, Config  # noqa: E402
from . import features as F  # noqa: E402

BASELINES = {"naive: same block yesterday": "mcp_lag1", "naive: same block last week": "mcp_lag7",
             "naive: 7-day block mean": "mcp_mean7"}
FULL_SET = list(F.FEATURE_SETS)[-1]


def _gbm(quantile: float | None = None) -> HistGradientBoostingRegressor:
    loss = {"loss": "quantile", "quantile": quantile} if quantile is not None else {"loss": "absolute_error"}
    return HistGradientBoostingRegressor(max_iter=150, learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=30,
                                         l2_regularization=1.0, early_stopping=False, random_state=0, **loss)


def _training_rows(frame: pd.DataFrame, before) -> pd.DataFrame:
    return frame[(frame["day"] < before) & frame["mcp"].notna() & frame["mcp_lag7"].notna()]


def backtest(frame: pd.DataFrame, test_days: list, cap: float, refit_every: int = 1) -> pd.DataFrame:
    out, models = [], {}
    for i, day in enumerate(test_days):
        test = frame[frame["day"] == day].copy()
        if i % refit_every == 0:  # refit on everything strictly before this day
            train = _training_rows(frame, day)
            models = {name: _gbm().fit(train[cols], train["mcp"]) for name, cols in F.FEATURE_SETS.items()}
            full = F.FEATURE_SETS[FULL_SET]
            models.update({f"p{int(q * 100)}": _gbm(q).fit(train[full], train["mcp"]) for q in (0.1, 0.9)})
        pred = test[["day", "block", "hour", "mcp"]].rename(columns={"mcp": "actual"})
        for name, col in BASELINES.items():
            pred[name] = test[col].to_numpy()
        for name, cols in F.FEATURE_SETS.items():
            pred[f"GBM {name}"] = np.clip(models[name].predict(test[cols]), 0, cap)
        for q in ("p10", "p90"):
            pred[q] = np.clip(models[q].predict(test[F.FEATURE_SETS[FULL_SET]]), 0, cap)
        out.append(pred)
    return pd.concat(out, ignore_index=True)


def score(pred: pd.DataFrame) -> pd.DataFrame:
    models = list(BASELINES) + [f"GBM {n}" for n in F.FEATURE_SETS]
    reference = (pred["naive: same block yesterday"] - pred["actual"]).abs().mean()
    rows = []
    for m in models:
        err = pred[m] - pred["actual"]
        daily = pred.groupby("day").apply(lambda g: g[m].mean() - g["actual"].mean(), include_groups=False)
        rows.append({"model": m, "MAE (Rs/MWh)": err.abs().mean(), "RMSE (Rs/MWh)": np.sqrt((err ** 2).mean()),
                     "MAE of daily average": daily.abs().mean(),
                     "skill vs yesterday (%)": 100 * (1 - err.abs().mean() / reference)})
    return pd.DataFrame(rows).round(1)


def paired_steps(pred: pd.DataFrame) -> pd.DataFrame:
    """Each added data family vs the model without it, compared day by day (paired) with a 95% CI."""
    daily = {m: pred.assign(e=(pred[m] - pred["actual"]).abs()).groupby("day")["e"].mean()
             for m in list(BASELINES) + [f"GBM {n}" for n in F.FEATURE_SETS]}
    models = ["naive: same block yesterday"] + [f"GBM {n}" for n in F.FEATURE_SETS]
    rows = []
    for before, after in list(zip(models, models[1:])) + [(models[0], models[-1])]:
        diff = daily[after] - daily[before]
        half = 1.96 * diff.std(ddof=1) / np.sqrt(len(diff))
        lo, hi = diff.mean() - half, diff.mean() + half
        verdict = "helps" if hi < 0 else "hurts" if lo > 0 else "inconclusive"
        rows.append({"step": f"{before.removeprefix('GBM ')} -> {after.removeprefix('GBM ')}",
                     "MAE change (Rs/MWh)": round(diff.mean(), 1), "95% CI": f"[{lo:.0f}, {hi:.0f}]",
                     "days better": f"{int((diff < 0).sum())}/{len(diff)}", "verdict": verdict})
    return pd.DataFrame(rows)


def _charts(pred: pd.DataFrame, best: str, out_dir: Path) -> list[str]:
    last = pred[pred["day"] >= sorted(pred["day"].unique())[-7]].reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(13, 4.5))
    x = np.arange(len(last))
    ax.fill_between(x, last["p10"], last["p90"], color="tab:blue", alpha=0.15, label="P10-P90 (GBM quantiles)")
    ax.plot(x, last["actual"], color="black", lw=1.2, label="actual MCP")
    ax.plot(x, last[best], color="tab:blue", lw=1.2, label=best)
    ax.plot(x, last["naive: same block yesterday"], color="tab:orange", lw=0.9, ls="--", label="same block yesterday")
    ticks = np.arange(0, len(last), 96)
    ax.set_xticks(ticks, [str(d) for d in last["day"].iloc[ticks]])
    ax.set_ylabel("Rs/MWh")
    ax.set_title("IEX DAM MCP: last 7 backtest days (forecast issued D-1 11:30 IST)")
    ax.legend(loc="upper left", fontsize=8, ncols=4)
    fig.tight_layout()
    fig.savefig(out_dir / "forecast_last7days.png", dpi=110)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 4))
    for m in ("naive: same block yesterday", "naive: same block last week", best):
        ax.plot(pred.assign(e=(pred[m] - pred["actual"]).abs()).groupby("hour")["e"].mean(), marker=".", label=m)
    ax.set_xlabel("hour of day (IST)")
    ax.set_ylabel("MAE (Rs/MWh)")
    ax.set_title("Forecast error by hour of day (backtest)")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out_dir / "forecast_mae_by_hour.png", dpi=110)
    plt.close(fig)
    return ["forecast_last7days.png", "forecast_mae_by_hour.png"]


def next_day(frame_all: pd.DataFrame, target, cfg: Config) -> tuple[pd.DataFrame, str]:
    test = frame_all[frame_all["day"] == target]
    usable = [n for n, cols in F.FEATURE_SETS.items() if not test[cols].isna().all().any()]
    name = usable[-1]
    cols = F.FEATURE_SETS[name]
    train = _training_rows(frame_all, target)
    cap = cfg.forecast.price_cap_rs_mwh
    start = pd.to_datetime(test["block"].sub(1).mul(15), unit="m").dt.strftime("%H:%M")
    end = pd.to_datetime(test["block"].mul(15), unit="m").dt.strftime("%H:%M").replace("00:00", "24:00")
    out = pd.DataFrame({"delivery_date": target, "block": test["block"], "time_ist": start + "-" + end,
                        "p10": np.clip(_gbm(0.1).fit(train[cols], train["mcp"]).predict(test[cols]), 0, cap),
                        "p50": np.clip(_gbm().fit(train[cols], train["mcp"]).predict(test[cols]), 0, cap),
                        "p90": np.clip(_gbm(0.9).fit(train[cols], train["mcp"]).predict(test[cols]), 0, cap)})
    return out.round(0), name


def run(warehouse_dir: Path, cfg: Config) -> Path:
    with threadpool_limits(limits=cfg.forecast.max_threads):
        return _run(warehouse_dir, cfg)


def _run(warehouse_dir: Path, cfg: Config) -> Path:
    con = warehouse.connect(warehouse_dir)
    inputs = F.load_inputs(con)
    con.close()
    f = cfg.forecast
    last_actual = max(pd.to_datetime(inputs["iex"]["day"]).dt.date)
    target = last_actual + timedelta(days=1)
    days = [f.history_start + timedelta(days=i) for i in range((target - f.history_start).days + 1)]
    frame = F.build(inputs, days, cfg)
    test_days = days[-f.backtest_days - 1:-1]
    pred = backtest(frame, test_days, f.price_cap_rs_mwh, f.refit_every_days)
    scores = score(pred)
    best = scores[scores["model"].str.startswith("GBM")].sort_values("MAE (Rs/MWh)").iloc[0]["model"]
    REPORTS_DIR.mkdir(exist_ok=True)
    charts = _charts(pred, best, REPORTS_DIR)
    pred.to_csv(REPORTS_DIR / "forecast_backtest_predictions.csv", index=False)
    coverage = ((pred["actual"] >= pred["p10"]) & (pred["actual"] <= pred["p90"])).mean() * 100
    forecast, used_set = next_day(frame, target, cfg)
    forecast.to_csv(REPORTS_DIR / f"mcp_forecast_{target}.csv", index=False)

    naive = scores.set_index("model")["MAE (Rs/MWh)"]
    steps_table = paired_steps(pred)
    daily_avg = forecast["p50"].mean()
    lines = [
        "# MCP forecast: IEX Day-Ahead Market, next day, 96 x 15-minute blocks",
        "",
        f"Target: market clearing price (Rs/MWh, unconstrained all-India MCP) for delivery day D. Issued on D-1 at "
        f"{f.issue_time_ist} IST, before the DAM bid window closes, using only data published by then:",
        "",
        "- IEX DAM results up to D-1 (published on D-2 afternoon): price, cleared volume, buy/sell bid volumes, congestion.",
        "- Latest NLDC report published before the issue time (normally day D-2), chosen by publication timestamp: "
        "all-India 15-minute demand, net demand, solar and wind, daily energy.",
        "- Weather forecasts for day D from model runs about 48 h earlier (Open-Meteo previous-runs API, average of "
        f"{len(f.weather_locations)} demand/solar centres): temperature, irradiance (GHI), cloud cover, 100 m wind.",
        "- Calendar: block, hour, weekday, weekend, Indian public holidays.",
        "",
        f"Backtest: rolling origin over the last {len(test_days)} delivery days ({test_days[0]} to {test_days[-1]}); "
        f"models are refit every {f.refit_every_days} days on all earlier days only and features update daily "
        f"(no look-ahead). History starts {f.history_start}.",
        "",
        "## Results",
        "",
        scores.to_markdown(index=False),
        "",
        f"Best model: **{best}**. P10-P90 interval coverage (full feature set, quantile GBM): {coverage:.0f}% "
        "(target 80%)." + (" The intervals are too narrow: the quantile models are over-confident when the "
                           "price regime shifts between days; a conformal correction from recent residuals would "
                           "widen them." if coverage < 75 else ""),
        "",
        "Does additional data help? Each step adds one data family and is compared with the model without it "
        "on the same days (paired daily MAE difference, negative = better, 95% confidence interval):",
        "",
        steps_table.to_markdown(index=False),
        "",
        "With a few weeks of backtest, only steps whose interval excludes zero are real gains; the others are "
        "within day-to-day noise and should be re-tested on a longer history before being kept or dropped.",
        "",
        f"![last 7 days]({charts[0]})",
        "",
        f"![error by hour]({charts[1]})",
        "",
        f"## Next-day forecast for {target}",
        "",
        f"Trained on all days up to {last_actual}; feature set used: {used_set} (all its inputs available). "
        f"Forecast daily average MCP: {daily_avg:.0f} Rs/MWh. Blocks: `reports/mcp_forecast_{target}.csv` "
        "(P10/P50/P90).",
        "",
        "## Techniques",
        "",
        "- Seasonal naive baselines (yesterday, last week, 7-day mean of the same block): the bar any model must beat.",
        "- Gradient-boosted trees (scikit-learn HistGradientBoosting, absolute-error loss, which targets the median "
        "and is robust to price spikes); native missing-value handling, so early days without full lags still train.",
        "- Quantile gradient boosting (P10/P90) for a prediction interval; predictions clipped to [0, price cap].",
        "",
        "## Limitations",
        "",
        "- About three months of history: seasonality (monsoon, summer peaks, festivals) is not learned; the model "
        "mostly extrapolates recent weeks. More history is the single most valuable addition.",
        "- The cap (Rs 10,000/MWh) and the floor make errors asymmetric; MAE is reported on the raw scale.",
        "- Weather is a simple average of eight cities, not demand-weighted, and the grid features are two days old.",
        "- Backtest days are consecutive and few; differences of a few percent between feature sets are within noise.",
        "",
        "## Data that would most likely improve accuracy",
        "",
        "- Grid-India day-ahead demand forecasts and renewable (solar/wind) generation forecasts for D, instead of D-2 actuals.",
        "- IEX Real-Time Market and Green DAM prices, and the full buy/sell bid curves (supply stack shape near the clearing point).",
        "- Planned/forced generation outages, hydro reservoir levels, coal stock positions, gas availability.",
        "- Transmission constraints and market splitting (area prices) for inter-regional congestion.",
        "- Demand-weighted temperature (by state population or load), festival calendars, regulatory events (price cap changes).",
        "- Several years of history to learn seasonal patterns.",
    ]
    out = REPORTS_DIR / "forecast_report.md"
    out.write_text("\n".join(lines) + "\n")
    return out
