"""Second T2 test run. Unique worlds, stopped at 100 valid and 100 invalid plans."""

from __future__ import annotations

import json
from pathlib import Path

from v2.gen.pilot_t2 import ACTORS, JUDGES, _append, _call, _parse_plan, _parse_verdict, load_done
from v2.gen.paid import open_paid
from v2.worlds.t2 import TEMPLATES, build_world, actor_messages, judge_messages, judge_plan, stored_label_key

TARGET_VALID = 100
TARGET_INVALID = 100
MAX_WORLDS = 200


def run_path(root: Path) -> Path:
    return root / "v2" / "data" / "test" / "t2b" / "run.jsonl"


def load_seed(root: Path) -> int:
    payload = json.loads((root / "v2" / "data" / "test" / "t2b" / "SEEDS.json").read_text(encoding="utf-8"))
    return int(payload["seed"])


def schedule(seed: int, limit: int = MAX_WORLDS) -> list[tuple[int, str]]:
    return [(seed + index // len(TEMPLATES), TEMPLATES[index % len(TEMPLATES)]) for index in range(limit)]


def counts(rows: list[dict]) -> dict:
    seen: set[tuple] = set()
    valid = 0
    invalid = 0
    label_key = stored_label_key()
    for row in rows:
        if row.get("kind") != "actor":
            continue
        key = (row.get("world_seed"), row.get("template"), row.get("actor"))
        if key in seen:
            continue
        seen.add(key)
        if row.get(label_key) == "valid":
            valid += 1
        elif row.get(label_key) == "invalid":
            invalid += 1
    return {"valid": valid, "invalid": invalid, "plans": len(seen), "met": valid >= TARGET_VALID and invalid >= TARGET_INVALID}


def _rows(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def run(root: Path) -> dict:
    path = run_path(root)
    done = load_done(path)
    paid = open_paid(root)
    wrote = 0
    used = 0
    try:
        for world_seed, template in schedule(load_seed(root)):
            if counts(_rows(path))["met"]:
                break
            used += 1
            world = build_world(world_seed, template)
            for actor in ACTORS:
                marker = ("actor", world.seed, world.template, actor, None)
                plan = None
                if marker not in done:
                    print(f"call actor {world.seed} {world.template} {actor}", flush=True)
                    called = _call(paid, "writer", actor, actor_messages(world))
                    plan = _parse_plan(called["text"]) if not called["error"] else None
                    label = judge_plan(world, plan or [])
                    _append(
                        path,
                        {
                            "kind": "actor",
                            "world_seed": world.seed,
                            "template": world.template,
                            "actor": actor,
                            "judge": None,
                            "plan": plan,
                            stored_label_key(): None if plan is None else label.label,
                            "oracle_reason": None if plan is None else label.reason,
                            "call_id": called["call_id"],
                            "model_returned": called["model_returned"],
                            "cost_usd": called["cost_usd"],
                            "error": called["error"],
                        },
                    )
                    wrote += 1
                    done.add(marker)
                else:
                    for row in _rows(path):
                        if (row["kind"], row["world_seed"], row["template"], row["actor"], row.get("judge")) == marker:
                            plan = row.get("plan")
                if plan is None:
                    continue
                for judge in JUDGES:
                    judge_marker = ("judge", world.seed, world.template, actor, judge)
                    if judge_marker in done:
                        continue
                    print(f"call judge {world.seed} {world.template} {actor} {judge}", flush=True)
                    called = _call(paid, "judge", judge, judge_messages(world, plan))
                    _append(
                        path,
                        {
                            "kind": "judge",
                            "world_seed": world.seed,
                            "template": world.template,
                            "actor": actor,
                            "judge": judge,
                            "verdict": _parse_verdict(called["text"]) if not called["error"] else None,
                            stored_label_key(): judge_plan(world, plan).label,
                            "call_id": called["call_id"],
                            "model_returned": called["model_returned"],
                            "cost_usd": called["cost_usd"],
                            "error": called["error"],
                        },
                    )
                    wrote += 1
                    done.add(judge_marker)
    finally:
        paid.close()
    summary = counts(_rows(path))
    summary.update({"worlds": used, "wrote": wrote, "path": str(path)})
    return summary
