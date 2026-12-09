"""DuckDB warehouse: schema for the bronze, silver and gold layers plus run bookkeeping.

All timestamps are IST (UTC+05:30, no DST) stored as naive TIMESTAMP columns suffixed `_ist`.
Energy is in MU (million kWh = GWh), power in MW, prices in Rs/MWh.
"""
from __future__ import annotations

from pathlib import Path

import duckdb

DDL = """
CREATE SCHEMA IF NOT EXISTS ops;
CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;

CREATE TABLE IF NOT EXISTS ops.runs (
    run_id VARCHAR PRIMARY KEY,
    started_at_ist TIMESTAMP NOT NULL,
    finished_at_ist TIMESTAMP,
    landing VARCHAR NOT NULL,
    files_seen INTEGER, files_new INTEGER, files_parsed INTEGER, files_failed INTEGER,
    gold_changes INTEGER,
    status VARCHAR NOT NULL
);

-- One row per distinct file content (sha256). A new version of a report is a new row.
CREATE TABLE IF NOT EXISTS bronze.files (
    file_id VARCHAR PRIMARY KEY,
    source VARCHAR NOT NULL,
    original_name VARCHAR NOT NULL,
    report_date DATE,
    period_start DATE,
    period_end DATE,
    location VARCHAR,
    publisher_created_ist TIMESTAMP,
    publisher_ts_ist TIMESTAMP,          -- latest publisher time (modified, else created): orders versions
    fetched_at_ist TIMESTAMP,
    source_url VARCHAR,
    simulated BOOLEAN NOT NULL,
    note VARCHAR,
    size_bytes BIGINT NOT NULL,
    bronze_path VARCHAR NOT NULL,
    first_seen_run VARCHAR NOT NULL,
    ingested_at_ist TIMESTAMP NOT NULL,
    parse_status VARCHAR NOT NULL,      -- pending | parsed | failed (quarantined)
    parser_version VARCHAR,
    parse_error VARCHAR,
    parsed_at_ist TIMESTAMP
);

-- Every landing path at which a file content was seen (duplicate deliveries are recorded, not re-ingested).
CREATE TABLE IF NOT EXISTS bronze.deliveries (
    landed_path VARCHAR NOT NULL,
    file_id VARCHAR NOT NULL,
    first_seen_run VARCHAR NOT NULL,
    PRIMARY KEY (landed_path, file_id)
);

CREATE TABLE IF NOT EXISTS silver.state_energy (
    file_id VARCHAR NOT NULL,
    source VARCHAR NOT NULL,
    report_date DATE NOT NULL,
    entity_label VARCHAR NOT NULL,
    entity_code VARCHAR,
    region VARCHAR,
    energy_met_mu DOUBLE,
    energy_shortage_mu DOUBLE,
    energy_requirement_mu DOUBLE,        -- only when the source reports it (NRLDC)
    max_demand_met_mw DOUBLE,
    shortage_at_max_demand_mw DOUBLE,
    drawal_schedule_mu DOUBLE,
    actual_drawal_mu DOUBLE,
    od_ud_mu DOUBLE,
    dq_status VARCHAR NOT NULL,          -- OK | WARN | ERROR (worst row-level check)
    PRIMARY KEY (file_id, entity_label)
);

CREATE TABLE IF NOT EXISTS silver.region_energy (
    file_id VARCHAR NOT NULL,
    source VARCHAR NOT NULL,
    report_date DATE NOT NULL,
    region VARCHAR NOT NULL,             -- NR, WR, SR, ER, NER or ALL
    energy_met_mu DOUBLE,
    energy_shortage_mu DOUBLE,
    energy_requirement_mu DOUBLE,
    max_demand_met_mw DOUBLE,
    evening_peak_demand_met_mw DOUBLE,
    evening_peak_shortage_mw DOUBLE,
    hydro_mu DOUBLE,
    wind_mu DOUBLE,
    solar_mu DOUBLE,
    PRIMARY KEY (file_id, region)
);

CREATE TABLE IF NOT EXISTS silver.allindia_15min (
    file_id VARCHAR NOT NULL,
    report_date DATE NOT NULL,
    block INTEGER NOT NULL,              -- 1..96, block 1 = 00:00-00:15 IST
    demand_met_mw DOUBLE, net_demand_met_mw DOUBLE, wind_mw DOUBLE, solar_mw DOUBLE,
    hydro_mw DOUBLE, thermal_mw DOUBLE, nuclear_mw DOUBLE, gas_mw DOUBLE,
    PRIMARY KEY (file_id, block)
);

CREATE TABLE IF NOT EXISTS silver.iex_dam_15min (
    file_id VARCHAR NOT NULL,
    delivery_date DATE NOT NULL,
    block INTEGER NOT NULL,
    purchase_bid_mw DOUBLE, sell_bid_mw DOUBLE, mcv_mw DOUBLE, scheduled_volume_mw DOUBLE,
    mcp_rs_mwh DOUBLE,
    congestion BOOLEAN,
    PRIMARY KEY (file_id, delivery_date, block)
);

CREATE TABLE IF NOT EXISTS silver.weather_hourly (
    file_id VARCHAR NOT NULL,
    location VARCHAR NOT NULL,
    ts_ist TIMESTAMP NOT NULL,
    temperature_c DOUBLE, ghi_wm2 DOUBLE, cloud_cover_pct DOUBLE, wind_speed_100m_kmh DOUBLE,
    PRIMARY KEY (file_id, location, ts_ist)
);

CREATE TABLE IF NOT EXISTS silver.dq_issues (
    file_id VARCHAR NOT NULL,
    source VARCHAR NOT NULL,
    report_date DATE,
    entity_code VARCHAR,
    check_name VARCHAR NOT NULL,
    severity VARCHAR NOT NULL,           -- INFO | WARN | ERROR
    message VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS gold.state_daily_energy (
    entity_code VARCHAR NOT NULL,
    entity_name VARCHAR NOT NULL,
    region VARCHAR NOT NULL,
    date DATE NOT NULL,
    energy_required_mu DOUBLE,
    energy_supplied_mu DOUBLE,
    energy_shortfall_mu DOUBLE,
    shortfall_pct DOUBLE,
    peak_demand_met_mw DOUBLE,
    peak_shortage_mw DOUBLE,
    source VARCHAR,
    source_file_id VARCHAR,
    source_published_at_ist TIMESTAMP,
    source_versions INTEGER,
    crosscheck_source VARCHAR,
    crosscheck_supplied_mu DOUBLE,
    crosscheck_shortfall_mu DOUBLE,
    quality_status VARCHAR NOT NULL,     -- PASS | WARN | MISSING
    quality_flags VARCHAR NOT NULL,
    is_provisional BOOLEAN NOT NULL,
    last_changed_run VARCHAR NOT NULL,
    last_changed_at_ist TIMESTAMP NOT NULL,
    PRIMARY KEY (entity_code, date)
);

-- Transaction-time history: every value the gold table has ever held, and when.
CREATE TABLE IF NOT EXISTS gold.state_daily_energy_history (
    entity_code VARCHAR NOT NULL,
    date DATE NOT NULL,
    energy_required_mu DOUBLE,
    energy_supplied_mu DOUBLE,
    energy_shortfall_mu DOUBLE,
    shortfall_pct DOUBLE,
    peak_demand_met_mw DOUBLE,
    source VARCHAR,
    source_file_id VARCHAR,
    source_published_at_ist TIMESTAMP,
    quality_status VARCHAR NOT NULL,
    quality_flags VARCHAR NOT NULL,
    valid_from_ist TIMESTAMP NOT NULL,
    valid_to_ist TIMESTAMP,
    change_reason VARCHAR NOT NULL,
    run_id VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS gold.corrections_log (
    run_id VARCHAR NOT NULL,
    detected_at_ist TIMESTAMP NOT NULL,
    entity_code VARCHAR NOT NULL,
    date DATE NOT NULL,
    field VARCHAR NOT NULL,
    old_value VARCHAR,
    new_value VARCHAR,
    reason VARCHAR NOT NULL,
    old_source_file_id VARCHAR,
    new_source_file_id VARCHAR
);
"""

VIEWS = """
CREATE OR REPLACE VIEW silver.state_energy_versions AS
SELECT s.*, f.publisher_ts_ist, f.ingested_at_ist, f.simulated, f.original_name,
       row_number() OVER w AS version_rank,
       count(*) OVER (PARTITION BY s.source, s.report_date, s.entity_code) AS version_count
FROM silver.state_energy s JOIN bronze.files f USING (file_id)
WHERE s.entity_code IS NOT NULL
WINDOW w AS (PARTITION BY s.source, s.report_date, s.entity_code
             ORDER BY f.publisher_ts_ist DESC NULLS LAST, f.ingested_at_ist DESC, s.file_id);

-- Supporting gold views for analysis and forecasting: latest version per key wins.
CREATE OR REPLACE VIEW gold.allindia_daily AS
SELECT r.report_date AS date, r.energy_met_mu, r.energy_shortage_mu, r.max_demand_met_mw,
       r.evening_peak_demand_met_mw, r.solar_mu, r.wind_mu, r.hydro_mu, r.file_id, f.publisher_ts_ist
FROM silver.region_energy r JOIN bronze.files f USING (file_id)
WHERE r.source = 'nldc_psp' AND r.region = 'ALL'
QUALIFY row_number() OVER (PARTITION BY r.report_date ORDER BY f.publisher_ts_ist DESC NULLS LAST, f.ingested_at_ist DESC, r.file_id) = 1;

CREATE OR REPLACE VIEW gold.allindia_15min AS
SELECT a.report_date AS date, a.block, a.demand_met_mw, a.net_demand_met_mw, a.solar_mw, a.wind_mw,
       a.hydro_mw, a.thermal_mw, f.publisher_ts_ist
FROM silver.allindia_15min a JOIN bronze.files f USING (file_id)
QUALIFY row_number() OVER (PARTITION BY a.report_date, a.block ORDER BY f.publisher_ts_ist DESC NULLS LAST, f.ingested_at_ist DESC, a.file_id) = 1;

CREATE OR REPLACE VIEW gold.iex_dam_15min AS
SELECT d.delivery_date, d.block, d.mcp_rs_mwh, d.mcv_mw, d.purchase_bid_mw, d.sell_bid_mw, d.congestion,
       d.file_id, f.fetched_at_ist
FROM silver.iex_dam_15min d JOIN bronze.files f USING (file_id)
QUALIFY row_number() OVER (PARTITION BY d.delivery_date, d.block ORDER BY f.fetched_at_ist DESC NULLS LAST, f.ingested_at_ist DESC, d.file_id) = 1;

CREATE OR REPLACE VIEW gold.weather_forecast_hourly AS
SELECT w.location, w.ts_ist, w.temperature_c, w.ghi_wm2, w.cloud_cover_pct, w.wind_speed_100m_kmh
FROM silver.weather_hourly w JOIN bronze.files f USING (file_id)
QUALIFY row_number() OVER (PARTITION BY w.location, w.ts_ist ORDER BY f.fetched_at_ist DESC NULLS LAST, f.ingested_at_ist DESC, w.file_id) = 1;

CREATE OR REPLACE MACRO gold.state_daily_energy_as_of(ts) AS TABLE
SELECT * EXCLUDE (valid_from_ist, valid_to_ist) FROM gold.state_daily_energy_history
WHERE valid_from_ist <= ts AND (valid_to_ist IS NULL OR valid_to_ist > ts);
"""


def connect(warehouse_dir: Path) -> duckdb.DuckDBPyConnection:
    """Open (and migrate) a warehouse. DuckDB's file lock makes concurrent pipeline runs fail fast."""
    warehouse_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(warehouse_dir / "warehouse.duckdb"))
    con.execute(DDL)
    con.execute(VIEWS)
    return con
