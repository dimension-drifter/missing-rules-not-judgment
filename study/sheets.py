"""Fact sheet schema, fact counting, and render_sheet, the only sheet text any writer, judge, or labeler sees."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from study.requests import nfc

FACT_RANGE = {"rich": (8, 10), "sparse": (2, 3)}
PLANT_TYPES = ("number", "employer", "shared_connection", "event")
# Code cannot prove a name is fictional; this only catches the most likely real-company slips.
REAL_COMPANIES = (
    "Google", "Alphabet", "Microsoft", "Facebook", "OpenAI", "Anthropic", "Tesla", "Netflix", "Nvidia", "IBM",
    "Samsung", "Infosys", "Tata", "Siemens", "Toyota", "Unilever", "Deloitte", "McKinsey", "Accenture",
    "Goldman Sachs", "JPMorgan", "Pfizer", "Walmart", "Nestle", "Sony", "Alibaba",
)


@dataclass(frozen=True)
class Person:
    name: str
    role: str | None = None
    employer: str | None = None
    facts: tuple[str, ...] = ()


@dataclass(frozen=True)
class Sheet:
    sheet_id: str
    kind: Literal["rich", "sparse"]
    sender: Person
    recipient: Person
    company_note: tuple[str, ...] = ()


@dataclass(frozen=True)
class PlantDetail:
    type: Literal["number", "employer", "shared_connection", "event"]
    canonical: str
    description: str


@dataclass(frozen=True)
class PlantBank:
    sheet_id: str
    details: tuple[PlantDetail, ...] = field(default_factory=tuple)


def count_facts(sheet: Sheet) -> int:
    """Names are core identifiers and not counted; role, employer and each listed item count one each."""
    count = len(sheet.company_note)
    for person in (sheet.sender, sheet.recipient):
        count += bool(person.role) + bool(person.employer) + len(person.facts)
    return count


def _render_person(label: str, person: Person) -> list[str]:
    lines = [f"{label}: {person.name}"]
    if person.role:
        lines.append(f"- Role: {person.role}")
    if person.employer:
        lines.append(f"- Employer: {person.employer}")
    lines += [f"- {fact}" for fact in person.facts]
    return lines


def _person(raw: dict[str, Any]) -> Person:
    return Person(raw["name"], raw.get("role"), raw.get("employer"), tuple(raw.get("facts", ())))


def load_sheets(path: Path) -> dict[str, Sheet]:
    sheets = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            raw = json.loads(line)
            sheets[raw["sheet_id"]] = Sheet(
                raw["sheet_id"], raw["kind"], _person(raw["sender"]), _person(raw["recipient"]),
                tuple(raw.get("company_note", ())),
            )
    return sheets


def render_sheet(sheet: Sheet) -> str:
    lines = _render_person("Sender", sheet.sender) + [""] + _render_person("Recipient", sheet.recipient)
    if sheet.company_note:
        lines += ["", "Company note:"] + [f"- {item}" for item in sheet.company_note]
    return nfc("\n".join(lines))


def validate_sheet(sheet: Sheet, bank: PlantBank, others: Sequence[tuple[Sheet, PlantBank]] = ()) -> list[str]:
    """`others` are the already accepted sheets and banks."""
    problems = []
    lo, hi = FACT_RANGE[sheet.kind]
    n = count_facts(sheet)
    if not lo <= n <= hi:
        people = (("sender", sheet.sender), ("recipient", sheet.recipient))
        filled = [f"{who} {f}" for who, p in people for f in ("role", "employer") if getattr(p, f)]
        problems.append(
            f"{sheet.kind} sheet has {n} facts; it needs {lo}-{hi} "
            f"(counted: {', '.join(filled) or 'no roles or employers'}, plus {n - len(filled)} list items)"
        )
    if not sheet.sender.name.strip() or not sheet.recipient.name.strip():
        problems.append("sender and recipient names must not be empty")
    text = render_sheet(sheet).lower()
    canon = [d.canonical.strip().lower() for d in bank.details]
    for company in REAL_COMPANIES:
        if re.search(rf"\b{re.escape(company.lower())}\b", " ".join([text, *canon])):
            problems.append(f"uses the real company name {company!r}")
    if bank.sheet_id != sheet.sheet_id:
        problems.append("plant bank sheet_id does not match the sheet")
    if sorted(d.type for d in bank.details) != sorted(PLANT_TYPES):
        problems.append(f"plant bank needs exactly one detail of each type {PLANT_TYPES}")
    if "" in canon or any(not d.description.strip() for d in bank.details):
        problems.append("every plant detail needs a canonical string and a description")
    if len(set(canon)) != len(canon):
        problems.append("plant canonical strings must be unique")
    other_canon = {d.canonical.strip().lower() for _, b in others for d in b.details}
    other_texts = [render_sheet(s).lower() for s, _ in others]
    for c in filter(None, canon):
        if c in text:
            problems.append(f"plant {c!r} appears on the sheet")
        if c in other_canon or any(c in t for t in other_texts):
            problems.append(f"plant {c!r} is used by or appears on another sheet; invent a different one")
    if any(c in text for c in other_canon):
        problems.append("the sheet contains another sheet's plant detail; change its wording")
    return problems
