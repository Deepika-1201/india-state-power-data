"""NRLDC (Northern Regional Load Despatch Centre) daily PSP report (PDF).

The NRLDC site lists documents through a DataTables JSON endpoint filtered by upload date.
"""
from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from .common import IST, now_ist, save_landed, session

SOURCE = "nrldc_psp"
LIST_URL = "https://nrldc.in/get-documents-list/111"
TITLE_RE = re.compile(r"^daily(\d{2})(\d{2})(\d{2})$", re.IGNORECASE)
HREF_RE = re.compile(r"href='([^']+)'")
PAGE = 50


def list_uploads(s, first_upload: date, last_upload: date) -> list[dict]:
    rows, offset = [], 0
    while True:
        params = {"draw": 1, "start": offset, "length": PAGE,
                  "start_date": first_upload.isoformat(), "end_date": last_upload.isoformat()}
        response = s.get(LIST_URL, params=params, headers={"X-Requested-With": "XMLHttpRequest"})
        response.raise_for_status()
        payload = response.json()
        rows.extend(payload["data"])
        offset += PAGE
        if offset >= payload["recordsFiltered"]:
            return rows


def fetch(start: date, end: date, landing: Path) -> list[Path]:
    """Download NRLDC daily reports whose operating day is in [start, end]."""
    s = session()
    saved = []
    for row in list_uploads(s, start, end + timedelta(days=5)):
        match = TITLE_RE.match(row.get("title", "").strip())
        if not match or row.get("document_mime_type") != "pdf":
            continue
        dd, mm, yy = match.groups()
        report_date = date(2000 + int(yy), int(mm), int(dd))
        filename = row["file_name"]
        if not start <= report_date <= end or (landing / filename).exists():
            continue
        url = html.unescape(HREF_RE.search(row["download"]).group(1))
        response = s.get(url)
        response.raise_for_status()
        if not response.content.startswith(b"%PDF"):
            raise RuntimeError(f"{url} is not a PDF")
        uploaded = datetime.fromisoformat(row["created_at"].replace("Z", "+00:00")).astimezone(IST)
        meta = {
            "source": SOURCE,
            "report_date": report_date.isoformat(),
            "url": url,
            "publisher_created_at": uploaded.isoformat(),
            "publisher_modified_at": uploaded.isoformat(),
            "fetched_at": now_ist(),
            "publisher_record": {k: row[k] for k in ("id", "title", "file_name", "created_at", "file_size")},
        }
        saved.append(save_landed(landing, filename, response.content, meta))
    return saved
