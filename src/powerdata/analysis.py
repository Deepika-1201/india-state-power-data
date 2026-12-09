"""Example analytical results from the curated (gold) data, written to reports/analysis.md."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from . import warehouse  # noqa: E402
from .config import REPORTS_DIR, Config  # noqa: E402


def _md(df: pd.DataFrame) -> str:
    df = df.astype(object).where(df.notna(), None)
    return df.to_markdown(index=False, missingval="")


def run(warehouse_dir: Path, cfg: Config) -> Path:
    con = warehouse.connect(warehouse_dir)
    REPORTS_DIR.mkdir(exist_ok=True)
    gold = con.execute("""SELECT entity_code AS state, entity_name, date::VARCHAR AS date, energy_required_mu,
                                 energy_supplied_mu, energy_shortfall_mu, shortfall_pct, peak_demand_met_mw,
                                 peak_shortage_mw, source, quality_status, quality_flags, source_file_id
                          FROM gold.state_daily_energy ORDER BY state, date""").df()
    gold.to_csv(REPORTS_DIR / "gold_state_daily_energy.csv", index=False)

    summary = con.execute("""
        SELECT entity_name AS state, count(*) AS days, sum(energy_required_mu) AS required_mu,
               sum(energy_supplied_mu) AS supplied_mu, sum(energy_shortfall_mu) AS shortfall_mu,
               round(100 * sum(energy_shortfall_mu) / sum(energy_required_mu), 2) AS shortfall_pct,
               count(*) FILTER (WHERE energy_shortfall_mu > 0) AS days_with_shortfall,
               max(energy_shortfall_mu) AS worst_day_mu, max(peak_demand_met_mw) AS max_peak_met_mw,
               max(peak_shortage_mw) AS max_peak_shortage_mw,
               count(*) FILTER (WHERE quality_status <> 'PASS') AS non_pass_days
        FROM gold.state_daily_energy GROUP BY ALL ORDER BY required_mu DESC""").df().round(2)

    share = con.execute("""
        WITH nr AS (SELECT r.report_date, r.energy_met_mu AS nr_met FROM silver.region_energy r JOIN bronze.files f USING (file_id)
                    WHERE r.source = 'nldc_psp' AND r.region = 'NR'
                    QUALIFY row_number() OVER (PARTITION BY r.report_date ORDER BY f.publisher_ts_ist DESC) = 1)
        SELECT g.entity_name AS state, round(100 * sum(g.energy_supplied_mu) / sum(nr.nr_met), 1) AS share_of_nr_pct,
               round(avg(g.energy_supplied_mu) * 1000 / 24, 0) AS avg_load_mw,
               round(100 * avg(g.energy_supplied_mu) * 1000 / 24 / avg(g.peak_demand_met_mw), 1) AS load_factor_pct
        FROM gold.state_daily_energy g JOIN nr ON nr.report_date = g.date GROUP BY ALL ORDER BY share_of_nr_pct DESC""").df()

    weekday = con.execute("""
        SELECT entity_code AS state, dayname(date) AS weekday, date::VARCHAR AS date, energy_supplied_mu,
               energy_shortfall_mu
        FROM gold.state_daily_energy WHERE entity_code = 'PB' ORDER BY date""").df()

    agreement = con.execute("""
        SELECT count(*) AS state_days_compared,
               max(abs(a.energy_met_mu - b.energy_met_mu)) AS max_abs_diff_supplied_mu,
               max(abs(a.energy_shortage_mu - b.energy_shortage_mu)) AS max_abs_diff_shortfall_mu
        FROM silver.state_energy_versions a JOIN silver.state_energy_versions b
          ON a.entity_code = b.entity_code AND a.report_date = b.report_date
        WHERE a.source = 'nldc_psp' AND b.source = 'nrldc_psp' AND a.version_rank = 1 AND b.version_rank = 1""").df()

    latency = con.execute("""
        WITH f AS (SELECT source, epoch(coalesce(publisher_created_ist, publisher_ts_ist)
                                        - (report_date + INTERVAL 1 DAY)) / 3600 AS hours
                   FROM bronze.files WHERE source IN ('nldc_psp', 'nrldc_psp') AND NOT simulated AND parse_status = 'parsed')
        SELECT source, count(*) AS files, round(median(hours), 1) AS median_hours_after_day_end,
               round(max(hours), 1) AS max_hours_after_day_end
        FROM f GROUP BY ALL ORDER BY source""").df()

    revisions = con.execute("""
        SELECT original_name, report_date::VARCHAR AS report_date, publisher_created_ist, publisher_ts_ist AS publisher_modified_ist,
               left(file_id, 12) AS file_id
        FROM bronze.files
        WHERE source = 'nldc_psp' AND NOT simulated AND (report_date IN (
                SELECT report_date FROM bronze.files WHERE source = 'nldc_psp' AND NOT simulated
                GROUP BY ALL HAVING count(*) > 1)
              OR publisher_ts_ist - publisher_created_ist > INTERVAL 30 MINUTE)
        ORDER BY report_date, publisher_ts_ist""").df()

    dq = con.execute("""
        SELECT source, check_name, severity, count(*) AS issues, count(DISTINCT file_id) AS files, min(message) AS example
        FROM silver.dq_issues GROUP BY ALL ORDER BY severity, issues DESC""").df()

    files = con.execute("""SELECT source, parse_status, count(*) AS files, min(coalesce(report_date, period_start))::VARCHAR AS first_day,
                                  max(coalesce(report_date, period_end))::VARCHAR AS last_day
                           FROM bronze.files GROUP BY ALL ORDER BY source""").df()
    con.close()

    fig, axes = plt.subplots(1, 2, figsize=(13, 4))
    for state, g in gold.groupby("entity_name"):
        axes[0].plot(g["date"].str[5:], g["shortfall_pct"], marker="o", label=state)
    axes[0].set_title("Energy shortfall as % of requirement")
    axes[0].set_ylabel("%")
    axes[0].legend(fontsize=8)
    pb = gold[gold["state"] == "PB"]
    axes[1].bar(pb["date"].str[5:], pb["energy_supplied_mu"], label="supplied (MU)")
    axes[1].bar(pb["date"].str[5:], pb["energy_shortfall_mu"], bottom=pb["energy_supplied_mu"], label="shortfall (MU)")
    axes[1].set_ylim(140, 180)
    axes[1].set_title("Punjab: requirement = supplied + shortfall (axis from 140 MU)")
    axes[1].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(REPORTS_DIR / "analysis_shortfall.png", dpi=110)
    plt.close(fig)

    short_days = pb[pb["energy_shortfall_mu"] > 0]
    zero_days = pb[pb["energy_shortfall_mu"] == 0]
    dip = ""
    if len(zero_days):
        z = zero_days.iloc[0]
        before = pb[pb["date"] < z["date"]]
        if len(before):
            change = 100 * (z["energy_required_mu"] / before.iloc[-1]["energy_required_mu"] - 1)
            dip = (f"- Punjab's zero shortfall on {pd.Timestamp(z['date']):%A %d %b} coincides with a {change:+.0f}% "
                   "change in requirement versus the day before; the shortfall reappears the next day. Requirement is "
                   "reported demand, so shortfall is sensitive to demand dips.")
    replaced = int((revisions["publisher_modified_ist"] - revisions["publisher_created_ist"] > pd.Timedelta(minutes=30)).sum())
    reissued = revisions.groupby("report_date").size()
    reissued_dates = ", ".join(reissued[reissued > 1].index)

    lines = [
        f"# Example analysis: {', '.join(summary['state'])}, {cfg.start_date} to {cfg.end_date}",
        "",
        "All values are provisional operational figures from Grid-India (NLDC daily PSP report, primary) cross-checked "
        "against the NRLDC daily report. Energy in MU (million kWh = GWh); required = supplied + shortfall.",
        "",
        "## Daily dataset (gold)",
        "",
        _md(gold.drop(columns=["entity_name", "source_file_id"])),
        "",
        "Full table with lineage: `reports/gold_state_daily_energy.csv`.",
        "",
        "## Week summary",
        "",
        _md(summary),
        "",
        "![shortfall](analysis_shortfall.png)",
        "",
        "## Findings",
        "",
        f"- Punjab is the only one of the three with a material energy shortfall: "
        f"{short_days['shortfall_pct'].min():.1f}-{short_days['shortfall_pct'].max():.1f}% of requirement on "
        f"{len(short_days)} of {len(pb)} days, yet the shortage at the moment of maximum demand is "
        f"{pb['peak_shortage_mw'].max():.0f} MW on every day. The deficit is managed by load shedding spread across "
        "the day rather than at the peak, so a peak-only metric would miss it entirely.",
        dip,
        "- Jammu & Kashmir and Ladakh (reported as one control area) has small, intermittent shortfalls "
        "(below 1% of requirement). Uttar Pradesh, the largest demand in the region, met its full requirement every day.",
        "",
        "Share of Northern Region consumption, average load and daily load factor (average load / peak met):",
        "",
        _md(share),
        "",
        "Punjab by weekday:",
        "",
        _md(weekday),
        "",
        "## How far to trust these numbers",
        "",
        "Cross-source agreement (latest NLDC vs latest NRLDC version, all Northern Region entities and days ingested):",
        "",
        _md(agreement),
        "",
        "The two reports agree to the published precision. They are not independent measurements (NLDC compiles "
        "RLDC data), so agreement confirms parsing and timing, not the underlying metering.",
        "",
        "Publication latency (hours from the end of the operating day to the first upload):",
        "",
        _md(latency),
        "",
        "Real re-issued or replaced-in-place NLDC reports found in the downloaded history:",
        "",
        _md(revisions),
        "",
        f"- {replaced} files were modified more than 30 minutes after first upload (replaced in place at the "
        f"publisher); re-issued as a separate file: {reissued_dates or 'none'}.",
        "- 15 Oct 2026 was re-issued the same day: only one Area Control Error cell changed, a field this product does "
        "not model, so gold would record a new version without a value change.",
        "- The 23 Nov 2026 file is named `v3` and was modified a day after creation: earlier versions were "
        "overwritten in place and are not retrievable. Only frequent polling with content hashing captures such "
        "versions; the gold flag `REPLACED_IN_PLACE` warns users when this happened to their row.",
        "",
        "Data-quality issues across all ingested files (including the forecast history):",
        "",
        _md(dq),
        "",
        "Files processed:",
        "",
        _md(files),
        "",
        "## Limitations",
        "",
        "- Provisional: operational reports published the next morning; final figures (CEA) can differ.",
        "- Shortfall is load shedding as reported by states. It does not capture suppressed demand (consumers not "
        "connected, voltage reduction, or demand that never appears because supply is known to be short).",
        "- Entities are control areas, not geographic states: J&K and Ladakh are combined, DVC spans two states, "
        "bulk consumers are separate rows.",
        "- Seven days in winter; no seasonal conclusions.",
    ]
    out = REPORTS_DIR / "analysis.md"
    out.write_text("\n".join(lines) + "\n")
    return out
