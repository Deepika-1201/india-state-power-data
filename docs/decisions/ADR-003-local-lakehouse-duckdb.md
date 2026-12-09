# ADR-003: Local lakehouse: content-addressed raw files plus one DuckDB file

## Context
Local execution is enough; the data is small (about 120 files, a few MB of rows), but the design should
show how it would scale and stay auditable.

## Problem
Where do bronze, silver and gold live, and how are reruns kept safe?

## Options considered
1. Parquet files per layer with a manifest. Portable, but multi-table atomic updates need extra machinery.
2. PostgreSQL. Transactions, but a server to run on the reviewer's machine.
3. DuckDB file for tables + raw bytes on disk named by SHA-256.

## Decision
Option 3. Bronze keeps every distinct raw file once (`warehouse/<name>/bronze/<source>/<sha[:2]>/<sha>.<ext>`)
with a manifest table; silver and gold are DuckDB tables; one transaction per file in silver and one for the
whole gold diff. DuckDB's file lock makes a concurrent second run fail fast instead of interleaving.

## Trade-offs
Single writer. Not a shared, multi-user warehouse.

## Consequences
`make run` is idempotent and needs no server. The same layout maps onto object storage (bronze) plus a cloud
warehouse (silver/gold) later; the SQL is standard.

## Revisit when
Several writers, many users or terabytes of data.
