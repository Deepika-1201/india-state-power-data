"""IEX Day-Ahead Market snapshot page: 15-minute block records embedded in server-rendered HTML."""
from __future__ import annotations

import gzip
import json
import re
from datetime import datetime

from . import LayoutError, num

PARSER_VERSION = "iex_dam_html/1"
RECORD_RE = re.compile(r'\{\\"date\\":\\"\d{2}-\d{2}-\d{4}\\"[^{}]*\}')
PERIOD_RE = re.compile(r"^(\d{2}):(\d{2}) - (\d{2}):(\d{2})$")
FIELDS = {"purchase_bid": "purchase_bid_mw", "sell_bid": "sell_bid_mw", "mcv": "mcv_mw",
          "final_scheduled_volume": "scheduled_volume_mw", "mcp": "mcp_rs_mwh"}


def parse(content: bytes) -> list[dict]:
    html = gzip.decompress(content).decode("utf-8") if content[:2] == b"\x1f\x8b" else content.decode("utf-8")
    records = {}
    for raw in RECORD_RE.findall(html):
        rec = json.loads(raw.replace('\\"', '"'))
        m = PERIOD_RE.match(rec.get("period", ""))
        if not m:
            continue  # daily summary rows (Total/Max/Min/Avg)
        block = (int(m.group(1)) * 60 + int(m.group(2))) // 15 + 1
        delivery = datetime.strptime(rec["date"], "%d-%m-%Y").date()
        row = {"delivery_date": delivery, "block": block,
               **{out: num(rec.get(src)) for src, out in FIELDS.items()},
               "congestion": str(rec.get("congestion", "")).upper() == "YES"}
        key = (delivery, block)
        if key in records and records[key] != row:
            raise LayoutError(f"conflicting duplicate records for {key} within one page")
        records[key] = row
    if not records:
        raise LayoutError("no 15-minute DAM records found in page (layout or access change?)")
    return sorted(records.values(), key=lambda r: (r["delivery_date"], r["block"]))
