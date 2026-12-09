# Design: a reliable state-level power data product

Daily electricity **required**, **supplied** and **shortfall** for Punjab, Uttar Pradesh and Jammu & Kashmir
with Ladakh, 1 to 7 Dec 2026, from two public reports, plus a next-day IEX Day-Ahead Market price (MCP)
forecast. Decisions are recorded in [docs/decisions](docs/decisions/README.md).

## 1. Sources and why

| Source | Access | Used for | Limitations |
|---|---|---|---|
| Grid-India NLDC **daily PSP report** (XLS) | open JSON file API (`webapi.grid-india.in/api/v1/file`), files on `webcdn.grid-india.in`; publisher created/modified timestamps | Primary state values; all-India 15-minute demand/solar/wind and daily energy (forecast inputs) | Provisional, next day ~10:30 IST; headers drift between days; files are sometimes replaced in place |
| NRLDC **daily report** (PDF), section 2(A) | DataTables JSON listing on `nrldc.in` | Secondary value and cross-check for Northern Region states; explicit *Requirement / Shortage / Consumption* | Regional only; PDF; same organisation as NLDC, so not an independent measurement |
| IEX **DAM market snapshot** | server-rendered page with a date-range query | MCP target, cleared volume, buy/sell bids, congestion | Unconstrained all-India MCP; Rs 10,000/MWh cap |
| Open-Meteo **previous-runs API** | JSON | Weather forecasts as issued about 48 h earlier, 8 demand/solar centres | Model forecasts, not observations |

Rejected: Grid-India weekly PSP (no files for FY 2026-27), monthly PSP and CEA (monthly grain), SLDC reports
(one format per state), WRLDC (login). See ADR-002.

**Field mapping to the target model** (energy in MU = million kWh = GWh):

| Target | NLDC daily PSP (section C) | NRLDC section 2(A) |
|---|---|---|
| energy_supplied_mu | Energy Met (MU) | Consumption (Net MU) |
| energy_shortfall_mu | Energy Shortage (MU) | Shortage (Net MU) |
| energy_required_mu | Energy Met + Energy Shortage (CEA definition) | Requirement (Net MU), checked = consumption + shortage |
| peak_demand_met_mw / peak_shortage_mw | Max. Demand Met during the day / Shortage at Maximum Demand | (not used) |
| date | "Date of Reporting" minus one day (checked against the file name) | "Power Supply Position ... For DD-Mon-YYYY" |

Entities are control areas, not geographic states (`src/powerdata/states.py`): J&K and Ladakh are one row,
DVC spans two states, ISTS bulk consumers are separate rows. Labels from both sources resolve through one
alias registry; an unknown label is kept and flagged, never guessed.

## 2. Layers

```mermaid
flowchart LR
  A[Live sites<br/>Grid-India, NRLDC, IEX, Open-Meteo] -->|powerdata fetch| L[Landing<br/>data/samples<br/>raw bytes + .meta.json]
  L -->|sha256, copy once| B[(Bronze<br/>bronze.files manifest<br/>+ immutable files)]
  B -->|parser per source<br/>1 transaction per file| S[(Silver<br/>typed rows, all versions<br/>dq_status + dq_issues)]
  S -->|priority + latest version<br/>diff only| G[(Gold<br/>state_daily_energy<br/>history, corrections_log)]
  S --> V[(Gold views<br/>allindia, IEX, weather)]
  G --> R[Analysis, Q&A agent]
  V --> F[MCP forecast]
```

- **Landing** (`data/samples/<source>/`): exactly what was downloaded plus a sidecar with URL, publisher
  timestamps and fetch time. Manual downloads can be dropped in the same folders.
- **Bronze** (`bronze.files`, `bronze.deliveries`): one row and one stored copy per distinct content
  (SHA-256). Duplicate deliveries are recorded, not re-ingested. Nothing is ever overwritten.
- **Silver**: one typed row per (file, entity) for state energy, plus region totals, the all-India 15-minute
  profile, IEX blocks and hourly weather. All versions are kept; `silver.state_energy_versions` ranks them by
  publisher time. Every row carries `dq_status`; every finding is in `silver.dq_issues`.
- **Gold**: `gold.state_daily_energy`, one row per (entity, day) with lineage (`source`, `source_file_id`,
  `source_published_at_ist`, `source_versions`), cross-check values, `quality_status` (PASS / WARN / MISSING),
  `quality_flags` and `is_provisional`. Plus `gold.state_daily_energy_history` (transaction time),
  `gold.corrections_log`, the table macro `gold.state_daily_energy_as_of(ts)`, and latest-version views for
  forecasting (`gold.allindia_daily`, `gold.allindia_15min`, `gold.iex_dam_15min`, `gold.weather_forecast_hourly`).

Keys and units: entity code + IST calendar day (the Indian grid day); MU for energy, MW for power, Rs/MWh for
prices; all timestamps IST (UTC+05:30, no DST) in `_ist` columns.

## 3. Data quality

| Check | Level | Severity | Effect |
|---|---|---|---|
| Layout: sections, headers, column order (compared as alphanumerics) | file | ERROR | file quarantined, run continues |
| Content date = labelled date | file | ERROR | file quarantined |
| Unknown entity label | row | WARN | row kept, unused |
| Missing or negative energy | row | ERROR | row ineligible; next source used |
| Requirement = consumption + shortage (NRLDC, 0.02 MU) | row | ERROR | row ineligible |
| Average load (MU x 1000 / 24) above peak demand met | row | WARN | flag `SOURCE_ROW_WARN` |
| Duplicate entity in one report | row | ERROR | row ineligible |
| Entities sum to the printed region total (1%) | file | WARN | logged |
| Every state/UT of the region present | file | WARN | logged |
| NLDC vs NRLDC within 0.05 MU | gold | WARN | flag `CROSS_SOURCE_MISMATCH` |
| Day-over-day change in supplied above 25% | gold | WARN | flag `UNUSUAL_DAY_OVER_DAY` |
| No usable source for a state-day | gold | MISSING | row kept with NULL values: the gap is visible |
| IEX: 96 blocks/day, MCP in [0, cap], cleared volume within bids | file | WARN/ERROR | logged |

Real issues the pipeline found in the downloaded reports (details in `reports/analysis.md`):
- 29 Sep 2026: three blank rows in the middle of the NLDC state table. The first parser stopped at the first
  blank row and silently returned 16 of 39 entities; the parser now skips spacer rows and the coverage check
  catches any future truncation.
- Sep-Nov 2026 reports spell "Shoratge"; the evening-peak hour moved from 20:00 to 19:00; "Max.Demand" became
  "Max. Demand"; bulk consumers moved out of the state table.
- 7 NLDC files were replaced in place hours or a day after upload (gold flag `REPLACED_IN_PLACE`); 15 Oct was
  re-issued as a new file (only one Area Control Error cell changed).
- DVC's average load exceeded its reported peak on 5 days; in 4 September reports the Western Region entities
  sum to about 8% above the region total.

## 4. Reruns, failures, late files and corrections

| Situation | Rule | Demonstrated |
|---|---|---|
| Rerun with nothing new | content hash: 0 new files; gold diff empty; checksum unchanged | demo step 2, `test_rerun_is_a_no_op` |
| Primary file late | state-day falls back to NRLDC, flagged; when NLDC arrives the day switches back (`PRIMARY_RESTORED`) | demo steps 1 and 3 |
| Correction (re-issued report) | new version, newer publisher time, wins; only that day changes; corrections log records old to new (`REVISION`) | demo step 4 |
| Older version delivered last | versions ordered by publisher time, not arrival: values unchanged | demo step 5 |
| Corrupt or changed-layout file | quarantined with the error, run continues (exit code 2), last good value kept, flagged `NEWER_FILE_QUARANTINED`; `--retry-failed` or a new parser version re-processes it | demo step 6 |
| Parser fix | bumping a parser version re-parses that source's files on the next run | `PARSER_VERSION` in each parser |
| What did we know then? | `gold.state_daily_energy_as_of(ts)` | demo step 7 |

The simulated inputs (`data/demo_inputs/`) are generated from real files by `powerdata.demo_inputs`, carry
`"simulated": true` in their metadata, and every gold row built from them is flagged `SIMULATED_INPUT`.

## 5. Communicating limitations

`quality_status` and `quality_flags` sit on every gold row; `is_provisional` is always true for these
operational reports. The Q&A agent (`powerdata ask`) answers only from gold, lists the flags of the rows it
used and the standing caveats, and refuses out-of-scope states or dates instead of guessing.

## 6. MCP forecast

- **Target**: 96 fifteen-minute IEX DAM MCPs for day D, issued D-1 at 11:30 IST.
- **Information set**: IEX up to D-1; latest NLDC report *published* before the issue time (by publisher
  timestamp, usually D-2); weather from runs about 48 h earlier; calendar and Indian holidays.
  `tests/test_forecast_features.py` tampers with everything published after the issue time and asserts the
  features do not change.
- **Techniques**: seasonal-naive baselines; HistGradientBoosting (absolute-error loss) with four nested feature
  sets for the ablation; quantile models for P10/P90; clipping to [0, cap].
- **Evaluation**: rolling origin over 28 days with daily refits on strictly earlier days; MAE, RMSE, daily-average
  MAE, interval coverage; paired day-level differences with 95% confidence intervals. Results and the next-day
  forecast: `reports/forecast_report.md`.
- **More data**: day-ahead demand and renewable forecasts, real-time and green market prices, bid curves,
  outages, hydro and coal positions, transmission constraints, demand-weighted temperature, and above all more
  history.

## 7. Automating acquisition

`powerdata fetch` already downloads from the live sites and writes the same landing layout. In production:
schedule it every 30 minutes from 07:00 to 20:00 IST (reports land around 08:00-11:30 and are replaced in place
hours later), then run the pipeline (idempotent, so overlapping schedules are harmless). Alert when a report
is not published by its usual time, when a file is quarantined, or when a gold row turns WARN or MISSING. Keep
the landing zone on object storage with versioning; move silver and gold to a shared warehouse.

## 8. Trade-offs and requirement changes

- Small data, single writer: DuckDB is simpler than a server and the SQL ports.
- Two sources from one organisation: agreement proves parsing, not metering; documented, not hidden.
- Gold recomputes the whole (small) scope every run and writes only differences; at scale this becomes
  per-partition recomputation of the dates touched by new silver rows.

Typical changes and where they go: another state or another week: `config/pipeline.toml` then `make run`;
different source priority or tolerances: the same file; a new source: a parser module plus one entry in
`silver.LOADERS` and `sources.priority`; a new gold metric: silver already keeps every parsed field.
