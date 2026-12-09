# ADR-001: Scope: three Northern Region entities, 1 to 7 December 2026

## Context
The brief asks for a daily state-level dataset of electricity required, supplied and shortfall for three
Indian states over seven days, from at least two distinct sources or report types.

## Problem
Which states and which week give a dataset that can be cross-checked, shows real shortfall, and stays small
enough for the time box?

## Options considered
1. Large, diverse states across regions (for example Maharashtra, Uttar Pradesh, Karnataka). Each region's
   own report is a different format, and WRLDC's reporting portal needs a login.
2. Three states of one region, so one independent regional report overlaps every state-day.
3. States with no shortfall at all. Easy, but the shortfall column would be all zeros.

## Decision
Option 2: Punjab (persistent load shedding), Uttar Pradesh (largest demand, fully met) and Jammu & Kashmir
with Ladakh (small, intermittent shortfall; a combined control area), all in the Northern Region. Window:
1 to 7 Dec 2026, the latest complete week when the work started.

## Trade-offs
No regional diversity. "J&K and Ladakh" is one control area in the reports, so it cannot be split into its two
union territories.

## Consequences
NRLDC's daily report cross-checks every gold row. Adding a state from another region is a configuration change
for the primary source (`config/pipeline.toml`); it is simply flagged `NOT_CROSS_CHECKED` until that region's
report gets a parser.

## Revisit when
The product must cover other regions, or a different season matters (summer peaks).
