"""Registry of grid entities reported in PSP reports and their source-specific labels.

PSP reports list *control areas*, not geographic states: J&K and Ladakh are reported together,
DVC is a utility area spanning Jharkhand/West Bengal, and ISTS bulk consumers are separate rows.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Entity:
    code: str
    name: str
    region: str
    kind: str  # state | union_territory | combined_ut | utility_area | bulk_consumers
    iso_3166_2: tuple[str, ...]
    aliases: tuple[str, ...]


ENTITIES: tuple[Entity, ...] = (
    # Northern Region
    Entity("PB", "Punjab", "NR", "state", ("IN-PB",), ("PUNJAB",)),
    Entity("HR", "Haryana", "NR", "state", ("IN-HR",), ("HARYANA",)),
    Entity("RJ", "Rajasthan", "NR", "state", ("IN-RJ",), ("RAJASTHAN",)),
    Entity("DL", "Delhi", "NR", "union_territory", ("IN-DL",), ("DELHI",)),
    Entity("UP", "Uttar Pradesh", "NR", "state", ("IN-UP",), ("UP", "UTTARPRADESH")),
    Entity("UK", "Uttarakhand", "NR", "state", ("IN-UK",), ("UTTARAKHAND", "UTTRAKHAND")),
    Entity("HP", "Himachal Pradesh", "NR", "state", ("IN-HP",), ("HP", "HIMACHALPRADESH")),
    Entity("JK", "Jammu & Kashmir and Ladakh", "NR", "combined_ut", ("IN-JK", "IN-LA"),
           ("JKUTLADAKHUT", "JKANDLADAKH", "JK")),
    Entity("CH", "Chandigarh", "NR", "union_territory", ("IN-CH",), ("CHANDIGARH",)),
    Entity("NR_BULK", "NR ISTS bulk consumers", "NR", "bulk_consumers", (),
           ("BULKCONSUMERNRISTS", "NRISTSBULKCONSUMERS")),
    # Western Region
    Entity("CT", "Chhattisgarh", "WR", "state", ("IN-CT",), ("CHHATTISGARH", "CHATTISGARH")),
    Entity("GJ", "Gujarat", "WR", "state", ("IN-GJ",), ("GUJARAT",)),
    Entity("MP", "Madhya Pradesh", "WR", "state", ("IN-MP",), ("MP", "MADHYAPRADESH")),
    Entity("MH", "Maharashtra", "WR", "state", ("IN-MH",), ("MAHARASHTRA",)),
    Entity("GA", "Goa", "WR", "state", ("IN-GA",), ("GOA",)),
    Entity("DH", "Dadra & Nagar Haveli and Daman & Diu", "WR", "union_territory", ("IN-DH",),
           ("DNHDDPDCL", "DNHDD")),
    Entity("WR_BULK", "WR ISTS bulk consumers", "WR", "bulk_consumers", (), ("BULKCONSUMERWRISTS",)),
    # Southern Region
    Entity("AP", "Andhra Pradesh", "SR", "state", ("IN-AP",), ("ANDHRAPRADESH",)),
    Entity("TG", "Telangana", "SR", "state", ("IN-TG",), ("TELANGANA",)),
    Entity("KA", "Karnataka", "SR", "state", ("IN-KA",), ("KARNATAKA",)),
    Entity("KL", "Kerala", "SR", "state", ("IN-KL",), ("KERALA",)),
    Entity("TN", "Tamil Nadu", "SR", "state", ("IN-TN",), ("TAMILNADU",)),
    Entity("PY", "Puducherry", "SR", "union_territory", ("IN-PY",), ("PUDUCHERRY", "PONDICHERRY")),
    Entity("SR_BULK", "SR ISTS bulk consumers", "SR", "bulk_consumers", (), ("BULKCONSUMERSRISTS",)),
    # Eastern Region
    Entity("BR", "Bihar", "ER", "state", ("IN-BR",), ("BIHAR",)),
    Entity("DVC", "Damodar Valley Corporation", "ER", "utility_area", (), ("DVC",)),
    Entity("JH", "Jharkhand", "ER", "state", ("IN-JH",), ("JHARKHAND",)),
    Entity("OR", "Odisha", "ER", "state", ("IN-OR",), ("ODISHA", "ORISSA")),
    Entity("WB", "West Bengal", "ER", "state", ("IN-WB",), ("WESTBENGAL",)),
    Entity("SK", "Sikkim", "ER", "state", ("IN-SK",), ("SIKKIM",)),
    Entity("ER_BULK", "ER ISTS bulk consumers", "ER", "bulk_consumers", (), ("BULKCONSUMERERISTS",)),
    # North-Eastern Region
    Entity("AR", "Arunachal Pradesh", "NER", "state", ("IN-AR",), ("ARUNACHALPRADESH",)),
    Entity("AS", "Assam", "NER", "state", ("IN-AS",), ("ASSAM",)),
    Entity("MN", "Manipur", "NER", "state", ("IN-MN",), ("MANIPUR",)),
    Entity("ML", "Meghalaya", "NER", "state", ("IN-ML",), ("MEGHALAYA",)),
    Entity("MZ", "Mizoram", "NER", "state", ("IN-MZ",), ("MIZORAM",)),
    Entity("NL", "Nagaland", "NER", "state", ("IN-NL",), ("NAGALAND",)),
    Entity("TR", "Tripura", "NER", "state", ("IN-TR",), ("TRIPURA",)),
    Entity("NER_BULK", "NER ISTS bulk consumers", "NER", "bulk_consumers", (), ("BULKCONSUMERNERISTS",)),
    # Individual ISTS bulk consumers listed in the state table of some reports (Sep 2026)
    Entity("NR_RAIL", "Railways (NR ISTS)", "NR", "bulk_consumers", (), ("RAILWAYSNRISTS",)),
    Entity("ER_RAIL", "Railways (ER ISTS)", "ER", "bulk_consumers", (), ("RAILWAYSERISTS",)),
    Entity("AMNSIL", "ArcelorMittal Nippon Steel India", "WR", "bulk_consumers", (), ("AMNSIL",)),
    Entity("BALCO", "Bharat Aluminium Co.", "WR", "bulk_consumers", (), ("BALCO",)),
    Entity("RIL_JAM", "RIL Jamnagar", "WR", "bulk_consumers", (), ("RILJAMNAGAR",)),
)

BY_CODE = {e.code: e for e in ENTITIES}
_BY_ALIAS = {alias: e for e in ENTITIES for alias in e.aliases}
REGIONS = ("NR", "WR", "SR", "ER", "NER")


def normalise_label(label: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", label.upper())


def resolve(label: str) -> Entity | None:
    """Map a raw report label (any spacing/case/punctuation) to an entity, or None if unknown."""
    return _BY_ALIAS.get(normalise_label(label))
