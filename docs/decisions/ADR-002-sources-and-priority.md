# ADR-002: Sources and priority: NLDC daily PSP primary, NRLDC daily report secondary

## Context
Candidate public sources for daily state energy figures: Grid-India (NLDC) daily Power Supply Position (PSP)
report, the regional load despatch centres' daily reports, Grid-India weekly/monthly PSP reports, CEA monthly
power supply position, state SLDC reports.

## Problem
Which sources give *daily* state values for the target fields, reliably and reproducibly, and which one wins
when they overlap?

## Options considered
1. NLDC daily PSP (XLS + PDF via an open JSON file API; all states; next day ~11:00 IST; energy met, energy
   shortage, peak demand met, shortage at peak).
2. NRLDC daily report (PDF; Northern Region only; next day ~08:00-09:00 IST; section 2(A) has *requirement*,
   *shortage* and *consumption* explicitly).
3. Grid-India weekly PSP: no files published for FY 2026-27. Monthly PSP: monthly, 5-8 MB PDFs.
4. CEA monthly PSP: authoritative definitions but monthly grain only.
5. SLDC reports: a different format per state.

## Decision
NLDC daily PSP (XLS) is the primary source: one national format, every state, so the product scales by
configuration. NRLDC is the secondary source and cross-check for Northern Region states. Rule per state-day:
take the latest version of each source; the first source in `sources.priority` whose latest row has no ERROR
wins; the next usable source is the cross-check. A superseded version is never resurrected.

Mapping: supplied = NLDC "Energy Met" (= NRLDC "Consumption"); shortfall = "Energy Shortage" (= NRLDC
"Shortage"); required = NRLDC "Requirement" when reported, otherwise supplied + shortfall (CEA definition:
requirement = energy supplied + energy not supplied).

## Trade-offs
The two reports are not independent measurements (NLDC compiles RLDC data), so agreement proves parsing and
timeliness, not metering. NRLDC is earlier but regional and PDF-only.

## Consequences
Every gold row records its source, file and publication time, and is flagged `FALLBACK_SOURCE`,
`CROSS_SOURCE_MISMATCH` or `NOT_CROSS_CHECKED` when applicable. Real data: the two agreed exactly on 90 of 90
Northern Region entity-days compared.

## Revisit when
Final (CEA) figures are needed, or a source with metered state data becomes available.
