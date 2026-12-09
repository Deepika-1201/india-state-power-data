# Pipeline demonstration (offline, reproducible)

Scope: PB, UP, JK from 2026-12-01 to 2026-12-07. Throw-away warehouse: `warehouse/demo`.

## 1. Initial load, with the NLDC report for 5 Dec (`05.12.26_NLDC_PSP_518.xls`) held back
Expected: 5 Dec falls back to the NRLDC report and is flagged `FALLBACK_SOURCE` (WARN).

`run-20261209T231735-d386c8: files seen=15 new=15 parsed=15 failed=0 (quarantined total=0) gold changes=21 gold checksum=6159f46b46ee4dae`

Gold changes: **NEW_ROW** x21 (JK 2026-12-01, JK 2026-12-02, JK 2026-12-03, JK 2026-12-04...)

| state   | date       |   required |   supplied |   shortfall | source    | status   | flags                             |
|:--------|:-----------|-----------:|-----------:|------------:|:----------|:---------|:----------------------------------|
| JK      | 2026-12-04 |      59.44 |      59.37 |        0.07 | nldc_psp  | PASS     |                                   |
| JK      | 2026-12-05 |      58.14 |      57.65 |        0.49 | nrldc_psp | WARN     | FALLBACK_SOURCE,NOT_CROSS_CHECKED |
| PB      | 2026-12-04 |     172.53 |     167.94 |        4.59 | nldc_psp  | PASS     |                                   |
| PB      | 2026-12-05 |     174.42 |     168.85 |        5.57 | nrldc_psp | WARN     | FALLBACK_SOURCE,NOT_CROSS_CHECKED |
| UP      | 2026-12-04 |     366.13 |     366.13 |        0    | nldc_psp  | PASS     |                                   |
| UP      | 2026-12-05 |     361.17 |     361.17 |        0    | nrldc_psp | WARN     | FALLBACK_SOURCE,NOT_CROSS_CHECKED |

## 2. Rerun with nothing new
Expected: no new files, no gold changes, identical checksum.

`run-20261209T231737-6d358d: files seen=15 new=0 parsed=0 failed=0 (quarantined total=0) gold changes=0 gold checksum=6159f46b46ee4dae`

_(no rows)_

Checksum before: `6159f46b46ee4dae`, after: `6159f46b46ee4dae` -> identical.

## 3. The late NLDC file for 5 Dec arrives
Expected: 5 Dec switches back to the primary source (`PRIMARY_RESTORED`); other days untouched.

`run-20261209T231737-b2001e: files seen=16 new=1 parsed=1 failed=0 (quarantined total=0) gold changes=3 gold checksum=e4de5b1c2d0f3a42`

Gold changes: **PRIMARY_RESTORED** x3 (JK 2026-12-05, PB 2026-12-05, UP 2026-12-05)

| state   | date       |   required |   supplied |   shortfall | source   | status   | flags   |
|:--------|:-----------|-----------:|-----------:|------------:|:---------|:---------|:--------|
| JK      | 2026-12-05 |      58.14 |      57.65 |        0.49 | nldc_psp | PASS     |         |
| PB      | 2026-12-05 |     174.42 |     168.85 |        5.57 | nldc_psp | PASS     |         |
| UP      | 2026-12-05 |     361.17 |     361.17 |        0    | nldc_psp | PASS     |         |

## 4. Correction: NLDC re-issues the 3 Dec report (simulated)
Expected: only Punjab 3 Dec changes (`REVISION`); NRLDC still reports the old value, so the row is also flagged `CROSS_SOURCE_MISMATCH`.

`run-20261209T231737-00df7e: files seen=17 new=1 parsed=1 failed=0 (quarantined total=0) gold changes=3 gold checksum=9f439eb717769e20`

Gold changes: **REVISION** x3 (JK 2026-12-03, PB 2026-12-03, UP 2026-12-03)

| state   | date       |   required |   supplied |   shortfall | source   | status   | flags                                         |
|:--------|:-----------|-----------:|-----------:|------------:|:---------|:---------|:----------------------------------------------|
| JK      | 2026-12-03 |      57.75 |      57.75 |        0    | nldc_psp | WARN     | REVISED,SIMULATED_INPUT                       |
| PB      | 2026-12-03 |     172.74 |     168.43 |        4.31 | nldc_psp | WARN     | CROSS_SOURCE_MISMATCH,REVISED,SIMULATED_INPUT |
| UP      | 2026-12-03 |     360.68 |     360.68 |        0    | nldc_psp | WARN     | REVISED,SIMULATED_INPUT                       |

## 5. An older draft of the 3 Dec report is delivered last (simulated)
Expected: versions are ordered by publication time, not arrival, so the values stay at the revision. Only the version count changes (`QUALITY_CONTEXT_CHANGED`, no value corrections in the log).

`run-20261209T231737-619eda: files seen=18 new=1 parsed=1 failed=0 (quarantined total=0) gold changes=3 gold checksum=3df3c408fa086f88`

Gold changes: **QUALITY_CONTEXT_CHANGED** x3 (JK 2026-12-03, PB 2026-12-03, UP 2026-12-03)

| state   | date       |   required |   supplied |   shortfall | source   | status   | flags                                         |
|:--------|:-----------|-----------:|-----------:|------------:|:---------|:---------|:----------------------------------------------|
| PB      | 2026-12-03 |     172.74 |     168.43 |        4.31 | nldc_psp | WARN     | CROSS_SOURCE_MISMATCH,REVISED,SIMULATED_INPUT |

## 6. A corrupt (truncated) re-issue of the 6 Dec report arrives (simulated)
Expected: the file is quarantined, the run continues, the last good values stay, and the rows are flagged `NEWER_FILE_QUARANTINED` so users know a newer version exists but could not be read.

`run-20261209T231738-292240: files seen=19 new=1 parsed=0 failed=1 (quarantined total=1) gold changes=3 gold checksum=9351a6c206ccb749`

Quarantined in this run: nldc_psp 7e4721f35ae4: LayoutError: not a readable XLS workbook: array index out of range

Gold changes: **QUALITY_CONTEXT_CHANGED** x3 (JK 2026-12-06, PB 2026-12-06, UP 2026-12-06)

| state   | date       |   required |   supplied |   shortfall | source   | status   | flags                  |
|:--------|:-----------|-----------:|-----------:|------------:|:---------|:---------|:-----------------------|
| JK      | 2026-12-06 |      57.99 |      57.94 |        0.05 | nldc_psp | WARN     | NEWER_FILE_QUARANTINED |
| PB      | 2026-12-06 |     157.38 |     157.38 |        0    | nldc_psp | WARN     | NEWER_FILE_QUARANTINED |
| UP      | 2026-12-06 |     359.89 |     359.89 |        0    | nldc_psp | WARN     | NEWER_FILE_QUARANTINED |

## 7. Audit trail
Corrections log (every field that changed, with the reason):

| state   | date       | field               | old_value                         | new_value                                     | reason                  |
|:--------|:-----------|:--------------------|:----------------------------------|:----------------------------------------------|:------------------------|
| JK      | 2026-12-05 | peak_demand_met_mw  |                                   | 3000.0                                        | PRIMARY_RESTORED        |
| JK      | 2026-12-05 | quality_flags       | FALLBACK_SOURCE,NOT_CROSS_CHECKED |                                               | PRIMARY_RESTORED        |
| JK      | 2026-12-05 | quality_status      | WARN                              | PASS                                          | PRIMARY_RESTORED        |
| JK      | 2026-12-05 | source              | nrldc_psp                         | nldc_psp                                      | PRIMARY_RESTORED        |
| PB      | 2026-12-05 | peak_demand_met_mw  |                                   | 10197.0                                       | PRIMARY_RESTORED        |
| PB      | 2026-12-05 | quality_flags       | FALLBACK_SOURCE,NOT_CROSS_CHECKED |                                               | PRIMARY_RESTORED        |
| PB      | 2026-12-05 | quality_status      | WARN                              | PASS                                          | PRIMARY_RESTORED        |
| PB      | 2026-12-05 | source              | nrldc_psp                         | nldc_psp                                      | PRIMARY_RESTORED        |
| UP      | 2026-12-05 | peak_demand_met_mw  |                                   | 20172.0                                       | PRIMARY_RESTORED        |
| UP      | 2026-12-05 | quality_flags       | FALLBACK_SOURCE,NOT_CROSS_CHECKED |                                               | PRIMARY_RESTORED        |
| UP      | 2026-12-05 | quality_status      | WARN                              | PASS                                          | PRIMARY_RESTORED        |
| UP      | 2026-12-05 | source              | nrldc_psp                         | nldc_psp                                      | PRIMARY_RESTORED        |
| JK      | 2026-12-03 | quality_flags       |                                   | REVISED,SIMULATED_INPUT                       | REVISION                |
| JK      | 2026-12-03 | quality_status      | PASS                              | WARN                                          | REVISION                |
| PB      | 2026-12-03 | energy_shortfall_mu | 3.82                              | 4.31                                          | REVISION                |
| PB      | 2026-12-03 | energy_supplied_mu  | 168.92                            | 168.43                                        | REVISION                |
| PB      | 2026-12-03 | quality_flags       |                                   | CROSS_SOURCE_MISMATCH,REVISED,SIMULATED_INPUT | REVISION                |
| PB      | 2026-12-03 | quality_status      | PASS                              | WARN                                          | REVISION                |
| UP      | 2026-12-03 | quality_flags       |                                   | REVISED,SIMULATED_INPUT                       | REVISION                |
| UP      | 2026-12-03 | quality_status      | PASS                              | WARN                                          | REVISION                |
| JK      | 2026-12-06 | quality_flags       |                                   | NEWER_FILE_QUARANTINED                        | QUALITY_CONTEXT_CHANGED |
| JK      | 2026-12-06 | quality_status      | PASS                              | WARN                                          | QUALITY_CONTEXT_CHANGED |
| PB      | 2026-12-06 | quality_flags       |                                   | NEWER_FILE_QUARANTINED                        | QUALITY_CONTEXT_CHANGED |
| PB      | 2026-12-06 | quality_status      | PASS                              | WARN                                          | QUALITY_CONTEXT_CHANGED |
| UP      | 2026-12-06 | quality_flags       |                                   | NEWER_FILE_QUARANTINED                        | QUALITY_CONTEXT_CHANGED |
| UP      | 2026-12-06 | quality_status      | PASS                              | WARN                                          | QUALITY_CONTEXT_CHANGED |

History of Punjab, 3 Dec (transaction time):

|   supplied |   shortfall | source   | flags                                         | change_reason           | valid_from_ist             | valid_to_ist               |
|-----------:|------------:|:---------|:----------------------------------------------|:------------------------|:---------------------------|:---------------------------|
|     168.92 |        3.82 | nldc_psp |                                               | NEW_ROW                 | 2026-12-09 23:17:35.267775 | 2026-12-09 23:17:37.776543 |
|     168.43 |        4.31 | nldc_psp | CROSS_SOURCE_MISMATCH,REVISED,SIMULATED_INPUT | REVISION                | 2026-12-09 23:17:37.776543 | 2026-12-09 23:17:37.905291 |
|     168.43 |        4.31 | nldc_psp | CROSS_SOURCE_MISMATCH,REVISED,SIMULATED_INPUT | QUALITY_CONTEXT_CHANGED | 2026-12-09 23:17:37.905291 |                            |

Time travel: what the dataset said for 3 and 5 Dec as of the end of step 1 (`2026-12-09 23:17:35.267775`):

| state   | date       |   supplied |   shortfall | source    | status   |
|:--------|:-----------|-----------:|------------:|:----------|:---------|
| JK      | 2026-12-03 |      57.75 |        0    | nldc_psp  | PASS     |
| JK      | 2026-12-05 |      57.65 |        0.49 | nrldc_psp | WARN     |
| PB      | 2026-12-03 |     168.92 |        3.82 | nldc_psp  | PASS     |
| PB      | 2026-12-05 |     168.85 |        5.57 | nrldc_psp | WARN     |
| UP      | 2026-12-03 |     360.68 |        0    | nldc_psp  | PASS     |
| UP      | 2026-12-05 |     361.17 |        0    | nrldc_psp | WARN     |

Bronze manifest (every version kept; nothing overwritten):

| original_name                   | report_date   | publisher_ts_ist    | simulated   | parse_status   | file_id      |
|:--------------------------------|:--------------|:--------------------|:------------|:---------------|:-------------|
| 03.12.26_NLDC_PSP_863_draft.xls | 2026-12-03    | 2026-12-04 08:48:00 | True        | parsed         | d6ff6f5de6b7 |
| 03.12.26_NLDC_PSP_863.xls       | 2026-12-03    | 2026-12-04 10:48:00 | False       | parsed         | 392c9b59f002 |
| 03.12.26_NLDC_PSP_863_rev1.xls  | 2026-12-03    | 2026-12-04 16:48:00 | True        | parsed         | cbe3edd889a4 |
| 06.12.26_NLDC_PSP_466.xls       | 2026-12-06    | 2026-12-07 11:10:00 | False       | parsed         | 41b6d2fb14a7 |
| 06.12.26_NLDC_PSP_466_rev1.xls  | 2026-12-06    | 2026-12-07 14:10:00 | True        | failed         | 7e4721f35ae4 |

