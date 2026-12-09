# MCP forecast: IEX Day-Ahead Market, next day, 96 x 15-minute blocks

Target: market clearing price (Rs/MWh, unconstrained all-India MCP) for delivery day D. Issued on D-1 at 11:30 IST, before the DAM bid window closes, using only data published by then:

- IEX DAM results up to D-1 (published on D-2 afternoon): price, cleared volume, buy/sell bid volumes, congestion.
- Latest NLDC report published before the issue time (normally day D-2), chosen by publication timestamp: all-India 15-minute demand, net demand, solar and wind, daily energy.
- Weather forecasts for day D from model runs about 48 h earlier (Open-Meteo previous-runs API, average of 8 demand/solar centres): temperature, irradiance (GHI), cloud cover, 100 m wind.
- Calendar: block, hour, weekday, weekend, Indian public holidays.

Backtest: rolling origin over the last 28 delivery days (2026-11-13 to 2026-12-10); models are refit every 1 days on all earlier days only and features update daily (no look-ahead). History starts 2026-09-01.

## Results

| model                       |   MAE (Rs/MWh) |   RMSE (Rs/MWh) |   MAE of daily average |   skill vs yesterday (%) |
|:----------------------------|---------------:|----------------:|-----------------------:|-------------------------:|
| naive: same block yesterday |          620.7 |          1307.3 |                  533.2 |                      0   |
| naive: same block last week |          853.2 |          1487   |                  705.9 |                    -37.5 |
| naive: 7-day block mean     |          727.2 |          1174.1 |                  577.6 |                    -17.2 |
| GBM calendar+price          |          574.2 |          1076.1 |                  398.5 |                      7.5 |
| GBM +market bids            |          585.3 |           998.9 |                  425.4 |                      5.7 |
| GBM +grid (NLDC)            |          542.2 |           966.3 |                  396.3 |                     12.6 |
| GBM +weather                |          535.7 |           948.2 |                  386.9 |                     13.7 |

Best model: **GBM +weather**. P10-P90 interval coverage (full feature set, quantile GBM): 56% (target 80%). The intervals are too narrow: the quantile models are over-confident when the price regime shifts between days; a conformal correction from recent residuals would widen them.

Does additional data help? Each step adds one data family and is compared with the model without it on the same days (paired daily MAE difference, negative = better, 95% confidence interval):

| step                                          |   MAE change (Rs/MWh) | 95% CI     | days better   | verdict      |
|:----------------------------------------------|----------------------:|:-----------|:--------------|:-------------|
| naive: same block yesterday -> calendar+price |                 -46.4 | [-163, 70] | 11/28         | inconclusive |
| calendar+price -> +market bids                |                  11.1 | [-42, 64]  | 13/28         | inconclusive |
| +market bids -> +grid (NLDC)                  |                 -43.1 | [-99, 13]  | 17/28         | inconclusive |
| +grid (NLDC) -> +weather                      |                  -6.5 | [-39, 26]  | 14/28         | inconclusive |
| naive: same block yesterday -> +weather       |                 -84.9 | [-221, 52] | 12/28         | inconclusive |

With a few weeks of backtest, only steps whose interval excludes zero are real gains; the others are within day-to-day noise and should be re-tested on a longer history before being kept or dropped.

![last 7 days](forecast_last7days.png)

![error by hour](forecast_mae_by_hour.png)

## Next-day forecast for 2026-12-11

Trained on all days up to 2026-12-10; feature set used: +weather (all its inputs available). Forecast daily average MCP: 6039 Rs/MWh. Blocks: `reports/mcp_forecast_2026-12-11.csv` (P10/P50/P90).

## Techniques

- Seasonal naive baselines (yesterday, last week, 7-day mean of the same block): the bar any model must beat.
- Gradient-boosted trees (scikit-learn HistGradientBoosting, absolute-error loss, which targets the median and is robust to price spikes); native missing-value handling, so early days without full lags still train.
- Quantile gradient boosting (P10/P90) for a prediction interval; predictions clipped to [0, price cap].

## Limitations

- About three months of history: seasonality (monsoon, summer peaks, festivals) is not learned; the model mostly extrapolates recent weeks. More history is the single most valuable addition.
- The cap (Rs 10,000/MWh) and the floor make errors asymmetric; MAE is reported on the raw scale.
- Weather is a simple average of eight cities, not demand-weighted, and the grid features are two days old.
- Backtest days are consecutive and few; differences of a few percent between feature sets are within noise.

## Data that would most likely improve accuracy

- Grid-India day-ahead demand forecasts and renewable (solar/wind) generation forecasts for D, instead of D-2 actuals.
- IEX Real-Time Market and Green DAM prices, and the full buy/sell bid curves (supply stack shape near the clearing point).
- Planned/forced generation outages, hydro reservoir levels, coal stock positions, gas availability.
- Transmission constraints and market splitting (area prices) for inter-regional congestion.
- Demand-weighted temperature (by state population or load), festival calendars, regulatory events (price cap changes).
- Several years of history to learn seasonal patterns.
