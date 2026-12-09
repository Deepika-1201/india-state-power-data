"""Parsers turn one raw file into typed records. They never touch the warehouse."""
from __future__ import annotations

import re


class LayoutError(Exception):
    """The file does not have the layout this parser was written for (fail loudly, never guess)."""


_DASHES = {"", "-", "--", "NA", "N/A", "NIL"}


def num(value) -> float | None:
    """Parse a report cell into a float: handles thousands separators and dash placeholders."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "")
    if text.upper() in _DASHES:
        return None
    if not re.fullmatch(r"[-+]?\d+(\.\d+)?", text):
        raise ValueError(f"not a number: {value!r}")
    return float(text)


def squash(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def compact(text) -> str:
    """Upper-case alphanumerics only, for comparing headers that drift in spacing/punctuation."""
    return re.sub(r"[^A-Z0-9]", "", str(text or "").upper())
