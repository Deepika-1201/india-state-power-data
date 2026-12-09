"""Shared HTTP and landing-zone helpers for acquisition.

Acquisition only writes to a landing directory (raw bytes + a `.meta.json` sidecar).
Everything after that (hashing, versioning, parsing) is the pipeline's job, so manually
downloaded files dropped into the same layout are processed identically.
"""
from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

IST = timezone(timedelta(hours=5, minutes=30))
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120 Safari/537.36"
)
POLITE_DELAY_S = 1.0


class PoliteSession(requests.Session):
    """Waits between requests so public sites are not hammered."""

    def request(self, *args, **kwargs):
        kwargs.setdefault("timeout", 60)
        response = super().request(*args, **kwargs)
        time.sleep(POLITE_DELAY_S)
        return response


def session() -> requests.Session:
    retry = Retry(total=4, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504),
                  allowed_methods=("GET", "POST"))
    s = PoliteSession()
    s.headers["User-Agent"] = USER_AGENT
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


def now_ist() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


def daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def save_landed(directory: Path, filename: str, content: bytes, meta: dict) -> Path:
    """Write a raw file and its sidecar. Landing is append-only: an existing name is never overwritten."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / filename
    if path.exists():
        return path
    path.write_bytes(content)
    (directory / f"{filename}.meta.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")
    return path
