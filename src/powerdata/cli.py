"""Command line: python -m powerdata <command>."""
from __future__ import annotations

import argparse
import sys
from datetime import timedelta
from pathlib import Path

from .config import SAMPLES_DIR, WAREHOUSE_DIR, load_config

DEFAULT_WAREHOUSE = WAREHOUSE_DIR / "main"


def cmd_fetch(args, cfg):
    from .acquire import grid_india, iex, nrldc, open_meteo
    landing = Path(args.landing)
    f = cfg.forecast
    print("NLDC daily PSP:", len(grid_india.fetch(min(f.history_start, cfg.start_date - timedelta(days=1)),
                                                  cfg.end_date, landing / "nldc_psp")))
    print("NRLDC daily PSP:", len(nrldc.fetch(cfg.start_date - timedelta(days=1), cfg.end_date, landing / "nrldc_psp")))
    print("IEX DAM:", len(iex.fetch(f.history_start, f.history_end, landing / "iex_dam")))
    # One extra day of weather forecasts so the next-day MCP forecast has its inputs.
    print("Open-Meteo:", len(open_meteo.fetch(f.history_start, f.history_end + timedelta(days=1), f.weather_locations,
                                              landing / "open_meteo")))


def cmd_run(args, cfg):
    from . import pipeline
    summary = pipeline.run([Path(p) for p in args.landing], Path(args.warehouse), cfg, retry_failed=args.retry_failed)
    print(summary.line())
    for e in summary.errors:
        print("  quarantined:", e)
    return 2 if summary.files_failed else 0


def cmd_status(args, cfg):
    from . import warehouse
    con = warehouse.connect(Path(args.warehouse))
    print(con.execute("""SELECT entity_code AS state, date, energy_required_mu AS required_mu,
                                energy_supplied_mu AS supplied_mu, energy_shortfall_mu AS shortfall_mu,
                                shortfall_pct, source, quality_status AS status, quality_flags AS flags
                         FROM gold.state_daily_energy ORDER BY state, date""").df().to_string(index=False))
    print()
    print(con.execute("""SELECT source, parse_status, count(*) AS files FROM bronze.files GROUP BY ALL
                         ORDER BY ALL""").df().to_string(index=False))


def cmd_demo(args, cfg):
    from . import demo
    print("\nWritten to", demo.run(cfg))


def cmd_analyze(args, cfg):
    from . import analysis
    print("Written to", analysis.run(Path(args.warehouse), cfg))


def cmd_forecast(args, cfg):
    from .forecast import report
    print("Written to", report.run(Path(args.warehouse), cfg))


def cmd_ask(args, cfg):
    from . import agent
    print(agent.answer(" ".join(args.question), Path(args.warehouse), cfg))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="powerdata", description=__doc__)
    parser.add_argument("--config", default=None, help="path to pipeline.toml")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("fetch", help="download raw files from the live websites into a landing folder")
    p.add_argument("--landing", default=str(SAMPLES_DIR))
    p.set_defaults(func=cmd_fetch)

    p = sub.add_parser("run", help="landing -> bronze -> silver -> gold (idempotent)")
    p.add_argument("--landing", nargs="+", default=[str(SAMPLES_DIR)])
    p.add_argument("--warehouse", default=str(DEFAULT_WAREHOUSE))
    p.add_argument("--retry-failed", action="store_true", help="re-attempt quarantined files")
    p.set_defaults(func=cmd_run)

    for name, func, text in (("status", cmd_status, "print the gold table and file status"),
                             ("analyze", cmd_analyze, "write example analysis to reports/"),
                             ("forecast", cmd_forecast, "backtest MCP models and forecast the next day")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--warehouse", default=str(DEFAULT_WAREHOUSE))
        p.set_defaults(func=func)

    p = sub.add_parser("demo", help="offline demonstration of rerun, late file, correction and failure handling")
    p.set_defaults(func=cmd_demo)

    p = sub.add_parser("ask", help="ask a question about the curated data")
    p.add_argument("question", nargs="+")
    p.add_argument("--warehouse", default=str(DEFAULT_WAREHOUSE))
    p.set_defaults(func=cmd_ask)

    args = parser.parse_args(argv)
    cfg = load_config(Path(args.config)) if args.config else load_config()
    return args.func(args, cfg) or 0


if __name__ == "__main__":
    sys.exit(main())
