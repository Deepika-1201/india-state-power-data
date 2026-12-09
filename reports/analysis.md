# Example analysis: Uttar Pradesh, Punjab, Jammu & Kashmir and Ladakh, 2026-12-01 to 2026-12-07

All values are provisional operational figures from Grid-India (NLDC daily PSP report, primary) cross-checked against the NRLDC daily report. Energy in MU (million kWh = GWh); required = supplied + shortfall.

## Daily dataset (gold)

| state   | date       |   energy_required_mu |   energy_supplied_mu |   energy_shortfall_mu |   shortfall_pct |   peak_demand_met_mw |   peak_shortage_mw | source   | quality_status   | quality_flags   |
|:--------|:-----------|---------------------:|---------------------:|----------------------:|----------------:|---------------------:|-------------------:|:---------|:-----------------|:----------------|
| JK      | 2026-12-01 |                56.89 |                56.89 |                  0    |           0     |                 2930 |                  0 | nldc_psp | PASS             |                 |
| JK      | 2026-12-02 |                58.66 |                58.23 |                  0.43 |           0.733 |                 2874 |                  0 | nldc_psp | PASS             |                 |
| JK      | 2026-12-03 |                57.75 |                57.75 |                  0    |           0     |                 2901 |                  0 | nldc_psp | PASS             |                 |
| JK      | 2026-12-04 |                59.44 |                59.37 |                  0.07 |           0.118 |                 3002 |                  0 | nldc_psp | PASS             |                 |
| JK      | 2026-12-05 |                58.14 |                57.65 |                  0.49 |           0.843 |                 3000 |                  0 | nldc_psp | PASS             |                 |
| JK      | 2026-12-06 |                57.99 |                57.94 |                  0.05 |           0.086 |                 2993 |                  0 | nldc_psp | PASS             |                 |
| JK      | 2026-12-07 |                58.55 |                58.46 |                  0.09 |           0.154 |                 2942 |                  0 | nldc_psp | PASS             |                 |
| PB      | 2026-12-01 |               170.38 |               167.14 |                  3.24 |           1.902 |                 9902 |                  0 | nldc_psp | PASS             |                 |
| PB      | 2026-12-02 |               173.27 |               169.55 |                  3.72 |           2.147 |                10219 |                  0 | nldc_psp | PASS             |                 |
| PB      | 2026-12-03 |               172.74 |               168.92 |                  3.82 |           2.211 |                 9780 |                  0 | nldc_psp | PASS             |                 |
| PB      | 2026-12-04 |               172.53 |               167.94 |                  4.59 |           2.66  |                 9910 |                  0 | nldc_psp | PASS             |                 |
| PB      | 2026-12-05 |               174.42 |               168.85 |                  5.57 |           3.193 |                10197 |                  0 | nldc_psp | PASS             |                 |
| PB      | 2026-12-06 |               157.38 |               157.38 |                  0    |           0     |                 9315 |                  0 | nldc_psp | PASS             |                 |
| PB      | 2026-12-07 |               165.42 |               159.8  |                  5.62 |           3.397 |                 9383 |                  0 | nldc_psp | PASS             |                 |
| UP      | 2026-12-01 |               355.64 |               355.64 |                  0    |           0     |                19791 |                  0 | nldc_psp | PASS             |                 |
| UP      | 2026-12-02 |               356.44 |               356.44 |                  0    |           0     |                19619 |                  0 | nldc_psp | PASS             |                 |
| UP      | 2026-12-03 |               360.68 |               360.68 |                  0    |           0     |                20049 |                  0 | nldc_psp | PASS             |                 |
| UP      | 2026-12-04 |               366.13 |               366.13 |                  0    |           0     |                20158 |                  0 | nldc_psp | PASS             |                 |
| UP      | 2026-12-05 |               361.17 |               361.17 |                  0    |           0     |                20172 |                  0 | nldc_psp | PASS             |                 |
| UP      | 2026-12-06 |               359.89 |               359.89 |                  0    |           0     |                19420 |                  0 | nldc_psp | PASS             |                 |
| UP      | 2026-12-07 |               349.54 |               349.54 |                  0    |           0     |                19751 |                  0 | nldc_psp | PASS             |                 |

Full table with lineage: `reports/gold_state_daily_energy.csv`.

## Week summary

| state                      |   days |   required_mu |   supplied_mu |   shortfall_mu |   shortfall_pct |   days_with_shortfall |   worst_day_mu |   max_peak_met_mw |   max_peak_shortage_mw |   non_pass_days |
|:---------------------------|-------:|--------------:|--------------:|---------------:|----------------:|----------------------:|---------------:|------------------:|-----------------------:|----------------:|
| Uttar Pradesh              |      7 |       2509.49 |       2509.49 |           0    |            0    |                     0 |           0    |             20172 |                      0 |               0 |
| Punjab                     |      7 |       1186.14 |       1159.58 |          26.56 |            2.24 |                     6 |           5.62 |             10219 |                      0 |               0 |
| Jammu & Kashmir and Ladakh |      7 |        407.42 |        406.29 |           1.13 |            0.28 |                     5 |           0.49 |              3002 |                      0 |               0 |

![shortfall](analysis_shortfall.png)

## Findings

- Punjab is the only one of the three with a material energy shortfall: 1.9-3.4% of requirement on 6 of 7 days, yet the shortage at the moment of maximum demand is 0 MW on every day. The deficit is managed by load shedding spread across the day rather than at the peak, so a peak-only metric would miss it entirely.
- Punjab's zero shortfall on Sunday 06 Dec coincides with a -10% change in requirement versus the day before; the shortfall reappears the next day. Requirement is reported demand, so shortfall is sensitive to demand dips.
- Jammu & Kashmir and Ladakh (reported as one control area) has small, intermittent shortfalls (below 1% of requirement). Uttar Pradesh, the largest demand in the region, met its full requirement every day.

Share of Northern Region consumption, average load and daily load factor (average load / peak met):

| state                      |   share_of_nr_pct |   avg_load_mw |   load_factor_pct |
|:---------------------------|------------------:|--------------:|------------------:|
| Uttar Pradesh              |              28.4 |         14937 |              75.2 |
| Punjab                     |              13.1 |          6902 |              70.3 |
| Jammu & Kashmir and Ladakh |               4.6 |          2418 |              82   |

Punjab by weekday:

| state   | weekday   | date       |   energy_supplied_mu |   energy_shortfall_mu |
|:--------|:----------|:-----------|---------------------:|----------------------:|
| PB      | Tuesday   | 2026-12-01 |               167.14 |                  3.24 |
| PB      | Wednesday | 2026-12-02 |               169.55 |                  3.72 |
| PB      | Thursday  | 2026-12-03 |               168.92 |                  3.82 |
| PB      | Friday    | 2026-12-04 |               167.94 |                  4.59 |
| PB      | Saturday  | 2026-12-05 |               168.85 |                  5.57 |
| PB      | Sunday    | 2026-12-06 |               157.38 |                  0    |
| PB      | Monday    | 2026-12-07 |               159.8  |                  5.62 |

## How far to trust these numbers

Cross-source agreement (latest NLDC vs latest NRLDC version, all Northern Region entities and days ingested):

|   state_days_compared |   max_abs_diff_supplied_mu |   max_abs_diff_shortfall_mu |
|----------------------:|---------------------------:|----------------------------:|
|                    90 |                          0 |                           0 |

The two reports agree to the published precision. They are not independent measurements (NLDC compiles RLDC data), so agreement confirms parsing and timing, not the underlying metering.

Publication latency (hours from the end of the operating day to the first upload):

| source    |   files |   median_hours_after_day_end |   max_hours_after_day_end |
|:----------|--------:|-----------------------------:|--------------------------:|
| nldc_psp  |     100 |                         10.5 |                      18   |
| nrldc_psp |       9 |                          8.1 |                       9.3 |

Real re-issued or replaced-in-place NLDC reports found in the downloaded history:

| original_name                      | report_date   | publisher_created_ist   | publisher_modified_ist   | file_id      |
|:-----------------------------------|:--------------|:------------------------|:-------------------------|:-------------|
| 03.09.26_NLDC_PSP_912.xls          | 2026-09-03    | 2026-09-04 10:55:00     | 2026-09-04 13:29:00      | 6fb0675cbde8 |
| 21.09.26_NLDC_PSP_745.xls          | 2026-09-21    | 2026-09-22 11:11:00     | 2026-09-22 14:21:00      | e77dbf55cbc6 |
| 24.09.26_NLDC_PSP_752.xls          | 2026-09-24    | 2026-09-25 09:05:00     | 2026-09-25 10:03:00      | 7f6156ee6dde |
| 15.10.26_NLDC_PSP_269.xls          | 2026-10-15    | 2026-10-16 10:47:00     | 2026-10-16 10:47:00      | cf05c8254f45 |
| 15.10.26_NLDC_PSP_269_611.xls      | 2026-10-15    | 2026-10-16 16:38:00     | 2026-10-16 16:39:00      | bffdc8e19580 |
| 24.10.26_NLDC_PSP_372.xls          | 2026-10-24    | 2026-10-25 09:36:00     | 2026-10-25 10:10:00      | 8e8ec2c697f4 |
| 09.11.26_NLDC_PSP_938.xls          | 2026-11-09    | 2026-11-10 11:25:00     | 2026-11-10 18:13:00      | f2ba7e9e5a4c |
| 17.11.26_NLDC_PSP_634.xls          | 2026-11-17    | 2026-11-18 10:08:00     | 2026-11-18 13:25:00      | 3ce38d39749a |
| 23.11.26_NLDC_PSP_H&E%20v3_913.xls | 2026-11-23    | 2026-11-24 10:06:00     | 2026-11-25 13:10:00      | b8bf6b52dc4d |

- 7 files were modified more than 30 minutes after first upload (replaced in place at the publisher); re-issued as a separate file: 2026-10-15.
- 15 Oct 2026 was re-issued the same day: only one Area Control Error cell changed, a field this product does not model, so gold would record a new version without a value change.
- The 23 Nov 2026 file is named `v3` and was modified a day after creation: earlier versions were overwritten in place and are not retrievable. Only frequent polling with content hashing captures such versions; the gold flag `REPLACED_IN_PLACE` warns users when this happened to their row.

Data-quality issues across all ingested files (including the forecast history):

| source   | check_name          | severity   |   issues |   files | example                                                             |
|:---------|:--------------------|:-----------|---------:|--------:|:--------------------------------------------------------------------|
| nldc_psp | avg_exceeds_peak    | WARN       |        5 |       5 | DVC: average load 2827 MW > peak demand met 2767 MW                 |
| nldc_psp | region_crossfoot    | WARN       |        4 |       4 | WR: entities sum to 1388.60 MU, report total 1285.00 MU (8.06% gap) |
| iex_dam  | volume_exceeds_bids | WARN       |        1 |       1 | 2026-10-19 block 33: cleared 11771.0 > bids [22443.9, 11083.5]      |

Files processed:

| source     | parse_status   |   files | first_day   | last_day   |
|:-----------|:---------------|--------:|:------------|:-----------|
| iex_dam    | parsed         |       4 | 2026-09-01  | 2026-12-10 |
| nldc_psp   | parsed         |     100 | 2026-09-01  | 2026-12-08 |
| nrldc_psp  | parsed         |       9 | 2026-11-30  | 2026-12-08 |
| open_meteo | parsed         |       8 | 2026-09-01  | 2026-12-11 |

## Limitations

- Provisional: operational reports published the next morning; final figures (CEA) can differ.
- Shortfall is load shedding as reported by states. It does not capture suppressed demand (consumers not connected, voltage reduction, or demand that never appears because supply is known to be short).
- Entities are control areas, not geographic states: J&K and Ladakh are combined, DVC spans two states, bulk consumers are separate rows.
- Seven days in winter; no seasonal conclusions.
