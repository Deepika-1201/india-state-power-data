"""IEX Day-Ahead Market (DAM) market snapshot, 15-minute blocks.

The IEX page is server-rendered; the 15-minute records are embedded in the HTML. We store the
raw page gzip-compressed (deterministic, mtime=0) and parse it later in the pipeline.
"""
from __future__ import annotations

import gzip
from datetime import date, timedelta
from pathlib import Path

from .common import now_ist, save_landed, session

SOURCE = "iex_dam"
URL = "https://www.iexindia.com/market-data/day-ahead-market/market-snapshot"


def month_chunks(start: date, end: date):
    a = start
    while a <= end:
        next_month = date(a.year + (a.month == 12), a.month % 12 + 1, 1)
        b = min(end, next_month - timedelta(days=1))
        yield a, b
        a = b + timedelta(days=1)


def fetch(start: date, end: date, landing: Path) -> list[Path]:
    s = session()
    saved = []
    for a, b in month_chunks(start, end):
        filename = f"iex_dam_{a:%Y%m%d}_{b:%Y%m%d}.html.gz"
        if (landing / filename).exists():
            continue
        params = {"interval": "ONE_FOURTH_HOUR", "dp": "SELECT_RANGE", "showGraph": "false",
                  "fromDate": f"{a:%d-%m-%Y}", "toDate": f"{b:%d-%m-%Y}"}
        response = s.get(URL, params=params)
        response.raise_for_status()
        meta = {
            "source": SOURCE,
            "period_start": a.isoformat(),
            "period_end": b.isoformat(),
            "url": response.url,
            "fetched_at": now_ist(),
        }
        saved.append(save_landed(landing, filename, gzip.compress(response.content, mtime=0), meta))
    return saved
