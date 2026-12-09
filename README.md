# India state power data product

Daily electricity **required**, **supplied** and **shortfall** for three Indian states, built from two public
grid-operator reports through a bronze / silver / gold pipeline that handles reruns, late files, corrections
and corrupt files, plus a forecast of the next day's IEX Day-Ahead Market clearing price (MCP).

Take-home for Arborum Labs, Forward Deployed Engineer (Power), Assignment 1. Short design explanation:
[DESIGN.md](DESIGN.md). Decision records: [docs/decisions](docs/decisions/README.md).

## Results

Punjab, Uttar Pradesh, and Jammu & Kashmir with Ladakh, 1 to 7 December 2026 (energy in MU = GWh):

| State | Required | Supplied | Shortfall | Shortfall % | Days with shortfall |
|---|---:|---:|---:|---:|---:|
| Uttar Pradesh | 2,509.49 | 2,509.49 | 0.00 | 0.00 | 0 of 7 |
| Punjab | 1,186.14 | 1,159.58 | 26.56 | 2.24 | 6 of 7 |
| Jammu & Kashmir and Ladakh | 407.42 | 406.29 | 1.13 | 0.28 | 5 of 7 |

- Punjab sheds 1.9-3.4% of its requirement on six of seven days, yet reports 0 MW shortage at its daily peak:
  the deficit is spread across the day, so a peak-only metric would miss it.
- All 21 state-days passed every check and NLDC and NRLDC agree exactly (90 of 90 Northern Region
  entity-days compared). The reports are provisional; see the limitations below.
- The pipeline found real problems in the source files: a state table with blank rows (an early parser
  silently read 16 of 39 entities), header typos and drift, 7 files replaced in place hours or a day after
  publication, and one re-issued report.
- MCP forecast (28-day rolling backtest, issued D-1 11:30 IST): gradient boosting with price, bid, grid and
  weather features has MAE 536 Rs/MWh against 621 for "same block yesterday" (-14%) and cuts RMSE by 27%
  (fewer large misses). With only 28 test days the MAE gain is not statistically significant (paired 95% CI
  -221 to +52 Rs/MWh); the largest single step came from NLDC grid data. The P10-P90 band covers only 56% of
  outcomes, so it is too narrow. Next-day forecast for 11 Dec 2026: average 6,039 Rs/MWh, with P10/P50/P90
  per block. Results are bit-for-bit reproducible.

Generated reports: [analysis](reports/analysis.md), [pipeline demonstration](reports/demo_output.md),
[MCP forecast](reports/forecast_report.md), dataset with lineage
[gold_state_daily_energy.csv](reports/gold_state_daily_energy.csv).

## Quick start (offline, from the included samples)

Requires Python 3.11+ and `make` (macOS/Linux). If `python3` is older, use `make setup PYTHON=python3.11`.

```bash
make setup      # .venv + pinned dependencies
make run        # landing -> bronze -> silver -> gold; run it twice: the second run changes nothing
make status     # the gold table and file status
make demo       # rerun, late file, correction, stale version, corrupt file, time travel -> reports/demo_output.md
make analyze    # example analysis -> reports/analysis.md
make forecast   # MCP backtest, ablation and next-day forecast -> reports/forecast_report.md (single thread, ~2 min)
make test       # 35 tests
```

Without `make`: `PYTHONPATH=src .venv/bin/python -m powerdata <run|status|demo|analyze|forecast|ask|fetch>`.
`make fetch` downloads from the live websites into the same landing folders (append-only; existing files are
never overwritten). It is optional: everything else works offline.

Ask the curated data (rule-based, no API key; every answer lists its caveats):

```bash
PYTHONPATH=src .venv/bin/python -m powerdata ask "What was the shortfall in Punjab on 3 Dec?"
PYTHONPATH=src .venv/bin/python -m powerdata ask "Which state had the highest shortage?"
PYTHONPATH=src .venv/bin/python -m powerdata ask "Shortfall in Maharashtra on 3 Dec"   # refused: out of scope
```

## Sources

| Source | Report | Role |
|---|---|---|
| [Grid-India](https://grid-india.in/en/reports/daily-psp-report) (NLDC) | Daily Power Supply Position report, XLS | Primary state values; all-India demand, solar and wind for the forecast |
| [NRLDC](https://nrldc.in/daily/daily-psp-report) | Daily operation report, PDF, section 2(A) | Secondary values and cross-check (Northern Region) |
| [IEX](https://www.iexindia.com/market-data/day-ahead-market/market-snapshot) | Day-Ahead Market snapshot, 15-minute blocks | MCP, volumes and bids |
| [Open-Meteo](https://open-meteo.com/en/docs/previous-runs-api) | Previous-runs API | Weather as forecast about 48 h earlier |

Why these, their limitations and the field mapping: [DESIGN.md section 1](DESIGN.md#1-sources-and-why) and
[ADR-002](docs/decisions/ADR-002-sources-and-priority.md).

## Included data

`data/samples/` is the landing zone as downloaded on 9 Dec 2026, so the solution reproduces without the live
sites. Each file has a `.meta.json` sidecar (URL, publisher timestamps, fetch time).

| Folder | Content |
|---|---|
| `nldc_psp/` | 100 NLDC daily reports, 1 Sep to 8 Dec 2026 (product window plus forecast history), about 30 MB |
| `nrldc_psp/` | 9 NRLDC daily reports, 30 Nov to 8 Dec 2026 |
| `iex_dam/` | 4 IEX pages (gzip), 15-minute DAM results 1 Sep to 10 Dec 2026 |
| `open_meteo/` | 8 cities, hourly forecasts issued two days ahead, 1 Sep to 11 Dec 2026 |

`data/demo_inputs/` holds three **simulated** files for the demonstration (a re-issued report, an older draft
delivered last, a truncated file). They are generated from real files by `powerdata.demo_inputs`, marked
`"simulated": true`, and any gold row built from them is flagged `SIMULATED_INPUT`.

## Layout

```
config/pipeline.toml        scope (states, dates), source priority, tolerances, forecast settings
src/powerdata/
  acquire/                  live downloads -> landing (Grid-India API, NRLDC, IEX, Open-Meteo)
  parsers/                  one parser per report format; fail loudly on layout changes
  bronze.py silver.py gold.py pipeline.py   the three layers and the orchestrator
  quality.py                data-quality rules
  states.py                 entity registry and label aliases
  warehouse.py              DuckDB schema (tables, views, as-of macro)
  analysis.py demo.py agent.py cli.py
  forecast/features.py      point-in-time features
  forecast/report.py        backtest, ablation, intervals, next-day forecast
tests/                      parsers, quality rules, end-to-end pipeline, forecast leakage, agent
reports/                    generated results (committed so they can be read without running anything)
warehouse/                  generated (git-ignored); `make clean` deletes it
```

## Assumptions

- The operating day is the IST calendar day; a report published on D+1 describes day D.
- Shortfall is load shedding as reported by states; suppressed or latent demand is not included.
- Entities are grid control areas: Jammu & Kashmir and Ladakh are reported as one.
- Values are provisional operational figures; no final (CEA) figures are available at daily grain.
- The MCP forecast is issued on D-1 at 11:30 IST, before the day-ahead bid window closes at 12:00.

## Not done (next steps)

- Monthly reconciliation against CEA's final power supply position.
- Cross-check parsers for the other regional centres; states outside the Northern Region would be flagged
  `NOT_CROSS_CHECKED` today.
- Scheduling and alerting (design in [DESIGN.md section 7](DESIGN.md#7-automating-acquisition)).
- Calibrated forecast intervals (the P10-P90 band is too narrow) and a longer price history.
- An LLM front end for the Q&A agent; the current one parses questions with rules.
