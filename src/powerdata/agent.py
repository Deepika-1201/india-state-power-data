"""A small question-answering assistant over the gold table that always states its caveats.

Deliberately rule-based (no LLM, no API key): questions are mapped to a few query intents, answers
are computed in SQL, and every answer lists the quality flags of the rows it used plus the
standing limitations. An LLM could replace `_parse` without touching the query/caveat layer.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from . import warehouse
from .config import Config
from .states import BY_CODE, ENTITIES

# Full names for every registry entity (so out-of-scope states are recognised and refused), plus short forms.
STATE_WORDS = {e.code: (e.name.lower(),) for e in ENTITIES}
STATE_WORDS.update({"PB": ("punjab", "pb"), "UP": ("uttar pradesh", "up", "u.p."),
                    "JK": ("jammu", "kashmir", "j&k", "ladakh", "jk")})
METRICS = {
    "peak_demand_met_mw": ("peak", "max demand", "maximum demand"),
    "energy_shortfall_mu": ("shortfall", "shortage", "deficit", "load shedding", "unserved"),
    "energy_required_mu": ("required", "requirement", "demand"),
    "energy_supplied_mu": ("supplied", "supply", "met", "consumption", "consumed"),
}
LABELS = {"energy_shortfall_mu": "energy shortfall", "energy_required_mu": "energy required",
          "energy_supplied_mu": "energy supplied", "peak_demand_met_mw": "peak demand met"}
UNITS = {"peak_demand_met_mw": "MW"}
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
FLAG_TEXT = {
    "FALLBACK_SOURCE": "taken from the secondary NRLDC report because the NLDC value was missing or failed checks",
    "NOT_CROSS_CHECKED": "not confirmed by a second source",
    "CROSS_SOURCE_MISMATCH": "NLDC and NRLDC disagree beyond tolerance",
    "REVISED": "the publisher re-issued this report; the latest version is used",
    "REPLACED_IN_PLACE": "the publisher replaced the file in place; earlier versions may be unknown",
    "NEWER_FILE_QUARANTINED": "a newer version exists but could not be read, so an older value is shown",
    "UNUSUAL_DAY_OVER_DAY": "unusually large change from the previous day",
    "SOURCE_ROW_WARN": "the source row failed a consistency check (see silver.dq_issues)",
    "SIMULATED_INPUT": "based on a simulated demo file",
    "NO_USABLE_SOURCE": "no usable value from any source",
}
STANDING_CAVEATS = ("Figures are provisional next-day operational data (Grid-India); final figures may differ.",
                    "Shortfall is load shedding reported by the state; suppressed or latent demand is not included.")


@dataclass
class Question:
    states: list[str] = field(default_factory=list)
    metric: str = "energy_shortfall_mu"
    day: date | None = None
    intent: str = "summary"   # point | rank | total | quality | summary


def _parse(text: str, cfg: Config) -> Question:
    t = f" {text.lower()} "
    q = Question()
    q.states = [code for code, words in STATE_WORDS.items()
                if any(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", t) for w in words)]
    q.metric = next((m for m, words in METRICS.items() if any(w in t for w in words)), q.metric)
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", t)
    if m:
        q.day = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    else:
        m = (re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3})[a-z]*", t)
             or re.search(r"([a-z]{3})[a-z]*\s+(\d{1,2})(?!\d)", t))
        if m:
            day_s, mon_s = (m.group(1), m.group(2)) if m.group(1).isdigit() else (m.group(2), m.group(1))
            if mon_s in MONTHS:
                q.day = date(cfg.start_date.year, MONTHS[mon_s], int(day_s))
    if any(w in t for w in ("trust", "reliab", "quality", "caveat", "accurate", "confiden")):
        q.intent = "quality"
    elif any(w in t for w in ("highest", "most", "worst", "rank", "which state", "lowest", "least")):
        q.intent = "rank"
    elif any(w in t for w in ("total", "sum", "overall", "whole week", "in total")):
        q.intent = "total"
    elif q.day:
        q.intent = "point"
    return q


def _caveats(rows) -> list[str]:
    notes = []
    for code, day, flags in rows:
        for flag in filter(None, (flags or "").split(",")):
            text = FLAG_TEXT.get(flag, flag.lower().replace("_", " "))
            notes.append(f"{BY_CODE[code].name} {day}: {text}.")
    return notes


def answer(text: str, warehouse_dir: Path, cfg: Config) -> str:
    q = _parse(text, cfg)
    con = warehouse.connect(warehouse_dir)
    scope_states = list(cfg.states)
    states = q.states or scope_states
    unit = UNITS.get(q.metric, "MU")
    label = LABELS[q.metric]
    out, used = [], []
    out_of_scope = [s for s in q.states if s not in scope_states]
    if out_of_scope or (q.day and not cfg.start_date <= q.day <= cfg.end_date):
        con.close()
        return (f"Out of scope: the curated data covers {', '.join(BY_CODE[s].name for s in scope_states)} from "
                f"{cfg.start_date} to {cfg.end_date}. I won't guess beyond it; extend `config/pipeline.toml` and rerun "
                "the pipeline to add states or days.")

    rows = con.execute(f"""SELECT entity_code, date::VARCHAR, {q.metric}, energy_required_mu, energy_shortfall_mu,
                                  shortfall_pct, quality_status, quality_flags, source
                           FROM gold.state_daily_energy WHERE list_contains(?, entity_code)
                           {"AND date = ?" if q.intent == "point" else ""} ORDER BY entity_code, date""",
                       [states] + ([q.day] if q.intent == "point" else [])).fetchall()
    con.close()
    if not rows:
        return "No curated rows match that question."

    if q.intent == "point":
        for code, day, value, req, short, pct, status, flags, source in rows:
            used.append((code, day, flags))
            if value is None:
                out.append(f"{BY_CODE[code].name} on {day}: no value ({status}).")
            else:
                extra = f" ({pct:.2f}% of requirement {req:.2f} MU)" if q.metric == "energy_shortfall_mu" and req else ""
                out.append(f"{BY_CODE[code].name} on {day}: {label} {value:,.2f} {unit}{extra}. "
                           f"Source: {source}, quality {status}.")
    elif q.intent == "quality":
        for code in states:
            mine = [r for r in rows if r[0] == code]
            used += [(r[0], r[1], r[7]) for r in mine]
            counts = {s: sum(1 for r in mine if r[6] == s) for s in ("PASS", "WARN", "MISSING")}
            out.append(f"{BY_CODE[code].name}: {counts['PASS']} PASS, {counts['WARN']} WARN, {counts['MISSING']} MISSING "
                       f"of {len(mine)} days; every value is cross-checked against NRLDC unless flagged.")
    else:
        totals = {}
        for code, day, value, req, short, pct, status, flags, source in rows:
            used.append((code, day, flags))
            if value is not None:
                agg = totals.setdefault(code, [0.0, 0.0, 0.0, 0])
                agg[0] += value
                agg[1] += req or 0
                agg[2] += short or 0
                agg[3] += 1
        if q.intent == "rank":
            reverse = not any(w in text.lower() for w in ("lowest", "least"))
            key = (lambda c: totals[c][2] / totals[c][1]) if q.metric == "energy_shortfall_mu" else (lambda c: totals[c][0])
            ranked = sorted(totals, key=key, reverse=reverse)
            out.append(f"Ranking by {label} ({cfg.start_date} to {cfg.end_date}):")
            for i, code in enumerate(ranked, 1):
                v, req, short, n = totals[code]
                pct = f", {100 * short / req:.2f}% of requirement" if q.metric == "energy_shortfall_mu" and req else ""
                out.append(f"{i}. {BY_CODE[code].name}: {v:,.2f} {unit}{pct} over {n} days")
        else:
            verb = "max" if q.metric == "peak_demand_met_mw" else "total"
            for code, (v, req, short, n) in totals.items():
                if q.metric == "peak_demand_met_mw":
                    v = max(r[2] for r in rows if r[0] == code and r[2] is not None)
                pct = f" ({100 * short / req:.2f}% of requirement)" if q.metric == "energy_shortfall_mu" and req else ""
                out.append(f"{BY_CODE[code].name}: {verb} {label} {v:,.2f} {unit}{pct} over {n} days "
                           f"({cfg.start_date} to {cfg.end_date}).")
        missing = [r for r in rows if r[2] is None]
        if missing:
            out.append(f"{len(missing)} day(s) have no usable value and are excluded from the figures above.")

    notes = _caveats(used)
    out.append("")
    out.append("Caveats:")
    out += [f"- {n}" for n in (notes + list(STANDING_CAVEATS))]
    return "\n".join(out)
