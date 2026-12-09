# ADR-004: Versions, corrections and history

## Context
Grid-India re-issues and replaces reports: in the downloaded history 7 NLDC files were modified more than
30 minutes after their first upload (one a day later, named `v3`), and 15 Oct 2026 was re-issued as a separate
file. Files can also arrive late or out of order, or be corrupt.

## Problem
How does the pipeline pick the right value, never lose an old one, and explain every change?

## Options considered
1. Overwrite by report date (last file wins). Simple; loses history; a late *older* file would win.
2. Order versions by arrival time. A stale draft delivered last would win.
3. Identity by content hash; order versions by publisher timestamp; derive gold deterministically and record
   changes with transaction time.

## Decision
Option 3.
- A file's identity is its SHA-256; re-delivery is a no-op; new bytes for a report date are a new version.
- Versions are ordered by publisher modified time (then ingestion time), not arrival.
- A file that fails parsing is quarantined (`parse_status = 'failed'` with the error) and never blocks others;
  gold keeps the last good value and flags `NEWER_FILE_QUARANTINED`.
- Gold is a pure function of silver + config. Each run applies only the difference; every change appends to
  `gold.state_daily_energy_history` (valid_from / valid_to) and `gold.corrections_log` with a reason
  (`REVISION`, `PRIMARY_RESTORED`, `SOURCE_FALLBACK`, `LATE_DATA`, `QUALITY_CONTEXT_CHANGED`, ...).
- `gold.state_daily_energy_as_of(ts)` answers "what did the dataset say at time ts".

## Trade-offs
Versions replaced in place before we polled are unrecoverable; only frequent polling captures them.
Transaction time is our system's time; publication time is kept alongside for backtests.

## Consequences
Reruns change nothing (checksum identical), late and corrected files update only the affected days, and
analysts can reproduce any earlier answer.

## Revisit when
A source publishes explicit version numbers or revision notices.
