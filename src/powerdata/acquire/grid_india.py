"""Grid-India (NLDC) daily Power Supply Position report.

Grid-India's website is backed by a JSON file API: listing a month returns every uploaded
file with its path and upload/modification timestamps, which we keep as publication metadata.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path, PurePosixPath

from .common import IST, now_ist, save_landed, session

SOURCE = "nldc_psp"
API_FILES = "https://webapi.grid-india.in/api/v1/file"
CDN = "https://webcdn.grid-india.in/"
FILE_TYPE = "DAILY_PSP_REPORT"
TITLE_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{2})_NLDC_PSP$")
XLS_MAGIC = b"\xd0\xcf\x11\xe0"


def fiscal_year(d: date) -> str:
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def _publisher_ts(value: str | None) -> str | None:
    if not value:
        return None
    return datetime.strptime(value, "%d-%m-%Y %H:%M").replace(tzinfo=IST).isoformat()


def list_month(s, month: date) -> list[dict]:
    body = {"_source": "GRDW", "_type": FILE_TYPE, "_fileDate": fiscal_year(month), "_month": f"{month.month:02d}"}
    response = s.post(API_FILES, json=body)
    response.raise_for_status()
    payload = response.json()
    if payload.get("flagType") != 0:
        raise RuntimeError(f"Grid-India API error for {month:%Y-%m}: {payload.get('retMessage')}")
    return payload.get("retData") or []


def fetch(start: date, end: date, landing: Path, extensions: tuple[str, ...] = (".xls",)) -> list[Path]:
    """Download daily PSP reports whose operating day is in [start, end]."""
    s = session()
    months, m = [], date(start.year, start.month, 1)
    # A report is uploaded the day after its operating day, so also list the following month.
    last = date(end.year + (end.month == 12), end.month % 12 + 1, 1)
    while m <= last:
        months.append(m)
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)

    saved = []
    for month in months:
        for record in list_month(s, month):
            match = TITLE_RE.match(record.get("Title_", ""))
            path = PurePosixPath(record.get("FilePath", ""))
            if not match or path.suffix.lower() not in extensions:
                continue
            dd, mm, yy = match.groups()
            report_date = date(2000 + int(yy), int(mm), int(dd))
            if not start <= report_date <= end or (landing / path.name).exists():
                continue
            url = CDN + record["FilePath"]
            response = s.get(url)
            response.raise_for_status()
            if not response.content.startswith(XLS_MAGIC):
                raise RuntimeError(f"{url} is not an XLS file (got {response.headers.get('content-type')})")
            meta = {
                "source": SOURCE,
                "report_date": report_date.isoformat(),
                "url": url,
                "publisher_created_at": _publisher_ts(record.get("CreatedOn")),
                "publisher_modified_at": _publisher_ts(record.get("ModifiedOn")),
                "fetched_at": now_ist(),
                "publisher_record": record,
            }
            saved.append(save_landed(landing, path.name, response.content, meta))
    return saved
