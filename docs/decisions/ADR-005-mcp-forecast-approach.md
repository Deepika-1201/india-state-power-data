# ADR-005: MCP forecast: point-in-time features, gradient boosting, paired evaluation

## Context
The brief asks for a module forecasting the market clearing price (MCP), with its own input data, and asks
whether extra data improves accuracy. IEX Day-Ahead Market (DAM) clears 96 fifteen-minute blocks for day D
on D-1; bids close at 12:00 IST.

## Problem
Which technique, which information set, and how to prove that added data helps rather than leaks?

## Options considered
1. Statistical time series (SARIMA/ETS per block). Needs long history; awkward with exogenous data and the
   price cap.
2. Deep learning. Too little history (about 100 days).
3. Gradient-boosted trees on point-in-time features, compared against seasonal-naive baselines.

## Decision
Option 3 (scikit-learn HistGradientBoosting, absolute-error loss; quantile loss for P10/P90). The forecast is
issued on D-1 at 11:30 IST. Features only use data published by then: IEX results up to D-1, the latest NLDC
report by *publication timestamp* (normally D-2), weather from model runs about 48 h before each hour, and
the calendar. A test tampers with every value published after the issue time and asserts the features do not
change. Evaluation: rolling origin over 28 days, refit daily on strictly earlier days, and a paired day-level
comparison with 95% confidence intervals for each added data family.

## Trade-offs
Three months of history cannot learn seasonality; differences between feature sets are mostly within noise
at this sample size, which the report states instead of over-claiming.

## Consequences
Results are reproducible (single thread, fixed seeds) and honest about uncertainty; adding a data family is
one feature list in `forecast/features.py`.

## Revisit when
Several years of history or day-ahead demand/RE forecasts become available.
