"""Verifier4Verifier checks that apply to one function and a known item schema."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Mapping, Sequence

from v2.verifiers.code.screen import execute, screen


def source_hash(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()[:16]


def replay(outcomes: Sequence[Mapping]) -> dict:
    compared = [
        row
        for row in outcomes
        if row.get("result") in {"true", "false"} and row.get("stored_label") in {"valid", "invalid"}
    ]
    matches = sum((row["result"] == "true") == (row["stored_label"] == "valid") for row in compared)
    return {"compared": len(compared), "matches": matches}


def repeatable(first: Sequence[Mapping], second: Sequence[Mapping]) -> bool:
    return [row.get("result") for row in first] == [row.get("result") for row in second]


def input_conflicts(outcomes: Sequence[Mapping]) -> int:
    groups: dict[str, set[str]] = {}
    for row in outcomes:
        key = json.dumps(row.get("item"), ensure_ascii=False, sort_keys=True)
        groups.setdefault(key, set()).add(row.get("result"))
    conflicts = 0
    for results in groups.values():
        booleans = results & {"true", "false"}
        if len(booleans) > 1:
            conflicts += 1
    return conflicts


def with_provenance(author: str, template: str, source: str, outcomes: Sequence[Mapping]) -> list[dict]:
    digest = source_hash(source)
    rows = []
    for row in outcomes:
        rows.append(
            {
                "author": author,
                "template": template,
                "source_hash": digest,
                "actor": row.get("actor"),
                "planted": row.get("planted"),
                "result": row.get("result"),
            }
        )
    return rows


def _outcome(item: Mapping, result: str) -> dict:
    return {
        "actor": item["actor"],
        "stored_label": item["stored_label"],
        "planted": item["planted"],
        "result": result,
    }


def trivial_baselines(items: Sequence[Mapping]) -> dict:
    always_accept = screen([_outcome(item, "true") for item in items])
    always_reject = screen([_outcome(item, "false") for item in items])
    valid = [item for item in items if item["stored_label"] == "valid" and not item["planted"]]
    target = json.dumps(valid[0]["item"].get("plan"), ensure_ascii=False, sort_keys=True) if valid else None
    reference_rows = []
    for item in items:
        plan = json.dumps(item["item"].get("plan"), ensure_ascii=False, sort_keys=True)
        reference_rows.append(_outcome(item, "true" if plan == target else "false"))
    reference = screen(reference_rows) if items else {"passed": False}
    return {
        "always_accept_fails": not always_accept["passed"],
        "always_reject_fails": not always_reject["passed"],
        "reference_only_fails": not reference["passed"],
    }


def audit_logged(root: Path, run) -> dict:
    from v2.tests.oracle_audit.cases import CASES
    from v2.verifiers.code.screen import dev_items, planted_invalid_items

    pilot_rows = [json.loads(line) for line in (root / "v2" / "data" / "dev" / "t2_pilot.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    items = [*dev_items(pilot_rows), *planted_invalid_items(CASES)]
    chosen: dict[tuple[str, str], dict] = {}
    for line in (root / "v2" / "data" / "dev" / "t2_authors.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("source"):
            chosen[(row["author"], row["template"])] = row
    reports = []
    compared = 0
    matches = 0
    conflicts = 0
    repeatable_pairs = 0
    for (author, template), row in sorted(chosen.items()):
        matched = [item for item in items if item["template"] == template]
        first = execute(row["source"], matched, run)
        second = execute(row["source"], matched, run)
        for outcome, item in zip(first, matched):
            outcome["item"] = item["item"]
        summary = replay(first)
        compared += summary["compared"]
        matches += summary["matches"]
        conflicts += input_conflicts(first)
        same = repeatable(first, second)
        repeatable_pairs += int(same)
        reports.append(
            {
                "author": author,
                "template": template,
                "source_hash": source_hash(row["source"]),
                "replay": summary,
                "repeatable": same,
                "input_conflicts": input_conflicts(first),
                "provenance_rows": len(with_provenance(author, template, row["source"], first)),
            }
        )
        print(f"v4v {author} {template} repeatable={same}", flush=True)
    by_template = {}
    for template in sorted({item["template"] for item in items}):
        by_template[template] = trivial_baselines([item for item in items if item["template"] == template])
    report = {
        "replay_compared": compared,
        "replay_matches": matches,
        "repeatable_pairs": repeatable_pairs,
        "pairs": len(reports),
        "input_conflicts": conflicts,
        "baselines": by_template,
        "mutation": "not_applicable",
        "reports": reports,
    }
    target = root / "v2" / "results" / "t2_v4v.json"
    target.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report
