"""Fixed T2 verifier screen. It reads labels that were already stored. It does not call a model."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping, Sequence

from v2.worlds.t2 import build_world, fixture_world, stored_label_key, visible_item

DEV_SEED = 20261123


def dev_items(rows: Sequence[Mapping], seed: int = DEV_SEED, seeds: set[int] | None = None) -> list[dict]:
    allowed = {seed} if seeds is None else seeds
    items = []
    for row in rows:
        if row.get("kind") != "actor" or row.get("world_seed") not in allowed:
            continue
        if row.get(stored_label_key()) not in {"valid", "invalid"}:
            continue
        world = build_world(int(row["world_seed"]), row["template"])
        items.append(
            {
                "world_seed": row["world_seed"],
                "template": row["template"],
                "actor": row["actor"],
                "stored_label": row[stored_label_key()],
                "planted": False,
                "item": visible_item(world, row.get("plan") or []),
            }
        )
    return items


def planted_invalid_items(cases: Sequence[Mapping], seed: int = DEV_SEED) -> list[dict]:
    items = []
    for case in cases:
        if case["label"] != "invalid":
            continue
        world = fixture_world(case["template"])
        items.append(
            {
                "world_seed": seed,
                "template": case["template"],
                "actor": "planted",
                "stored_label": "invalid",
                "planted": True,
                "item": visible_item(world, case["plan"]),
            }
        )
    return items


def screen(outcomes: Sequence[Mapping]) -> dict:
    errors = [row for row in outcomes if row.get("result") == "verifier_error"]
    accepted = {
        row.get("actor")
        for row in outcomes
        if row.get("stored_label") == "valid" and row.get("result") == "true" and row.get("actor") not in {None, "planted"}
    }
    planted_misses = [
        row
        for row in outcomes
        if row.get("planted") and row.get("stored_label") == "invalid" and row.get("result") != "false"
    ]
    return {
        "verifier_errors": len(errors),
        "valid_actors_accepted": sorted(actor for actor in accepted if actor),
        "planted_invalid_misses": len(planted_misses),
        "passed": not errors and len(accepted) >= 3 and not planted_misses,
    }


def screen_amended(outcomes: Sequence[Mapping]) -> dict:
    errors = [row for row in outcomes if row.get("result") == "verifier_error"]
    valid = [
        row
        for row in outcomes
        if row.get("stored_label") == "valid" and not row.get("planted") and row.get("actor") not in {None, "planted"}
    ]
    accepted = [row for row in valid if row.get("result") == "true"]
    planted_misses = [
        row
        for row in outcomes
        if row.get("planted") and row.get("stored_label") == "invalid" and row.get("result") != "false"
    ]
    return {
        "verifier_errors": len(errors),
        "valid_plans": len(valid),
        "valid_plans_accepted": len(accepted),
        "planted_invalid_misses": len(planted_misses),
        "passed": not errors and len(valid) >= 1 and len(accepted) == len(valid) and not planted_misses,
    }


def screen_logged(
    root: Path,
    run,
    report_name: str = "t2_screen.json",
    pilot_name: str = "t2_pilot.jsonl",
    author_name: str = "t2_authors.jsonl",
    seed: int = DEV_SEED,
    seeds: set[int] | None = None,
    rule=screen,
) -> dict:
    pilot_path = root / "v2" / "data" / "dev" / pilot_name
    author_path = root / "v2" / "data" / "dev" / author_name
    pilot_rows = [json.loads(line) for line in pilot_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    from v2.tests.oracle_audit.cases import CASES

    items = [*dev_items(pilot_rows, seed, seeds), *planted_invalid_items(CASES)]
    chosen: dict[tuple[str, str], dict] = {}
    for line in author_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("source"):
            chosen[(row["author"], row["template"])] = row
    reports = []
    for (author, template), row in sorted(chosen.items()):
        print(f"screen {author} {template}", flush=True)
        report = rule(execute(row["source"], [item for item in items if item["template"] == template], run))
        report["author"] = author
        report["template"] = template
        reports.append(report)
        print(f"result {author} {template} {report['passed']}", flush=True)
    report_path = root / "v2" / "results" / report_name
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps({"reports": reports}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"reports": reports}


def execute(source: str, items: Sequence[Mapping], run) -> list[dict]:
    outcomes = []
    for row in items:
        outcomes.append(
            {
                "template": row["template"],
                "actor": row["actor"],
                "stored_label": row["stored_label"],
                "planted": row["planted"],
                "result": run(source, row["item"]),
            }
        )
    return outcomes
