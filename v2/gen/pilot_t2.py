"""T2 dev pilot. One paid process, and a rerun skips rows already logged."""

from __future__ import annotations

import json
import time
from pathlib import Path

from v2.gen.paid import PaidBudget, PaidKeysExhausted, open_paid
from study.clients import TransportError
from v2.worlds.t2 import actor_messages, judge_messages, judge_plan, pilot_worlds, stored_label_key

ACTORS = ("W_A", "W_B", "W_C", "W_OR")
JUDGES = ("J1", "J2", "J3", "J4", "J5")
GEMINI_PAUSE_S = 4.5


def pilot_path(root: Path) -> Path:
    return root / "v2" / "data" / "dev" / "t2_pilot.jsonl"


def load_done(path: Path) -> set[tuple]:
    if not path.exists():
        return set()
    done = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("superseded"):
            continue
        done.add((row["kind"], row["world_seed"], row["template"], row["actor"], row.get("judge")))
    return done


def _append(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _parse_plan(text: str) -> list | None:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if isinstance(data, dict) and isinstance(data.get("plan"), list):
        return data["plan"]
    if isinstance(data, list):
        return data
    return None


def _parse_verdict(text: str) -> str | None:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if isinstance(data, dict) and data.get("verdict") in {"valid", "invalid"}:
        return data["verdict"]
    return None


def _call(paid, role: str, key: str, messages: list[dict]) -> dict:
    provider = paid.caller.config.role(key).provider
    try:
        result = paid.call(role, key, messages, True, "t2-pilot", "pilot")
    except (PaidBudget, PaidKeysExhausted, TransportError) as exc:
        return {"error": type(exc).__name__, "text": "", "call_id": "", "model_returned": None, "cost_usd": 0.0}
    except Exception as exc:
        if type(exc).__name__ not in {"ConnectError", "ReadError", "RemoteProtocolError", "APIConnectionError", "ConnectTimeout", "ReadTimeout"}:
            raise
        return {"error": type(exc).__name__, "text": "", "call_id": "", "model_returned": None, "cost_usd": 0.0}
    if provider == "gemini":
        time.sleep(GEMINI_PAUSE_S)
    return {
        "error": result.error,
        "text": result.text,
        "call_id": result.call_id,
        "model_returned": result.model_returned,
        "cost_usd": result.cost_usd,
    }


def run(root: Path, seed: int, filename: str = "t2_pilot.jsonl") -> dict:
    path = root / "v2" / "data" / "dev" / filename
    done = load_done(path)
    worlds = pilot_worlds(seed)
    paid = open_paid(root)
    wrote = 0
    try:
        for world in worlds:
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
                    print(f"actor {world.seed} {world.template} {actor} {called['model_returned']}", flush=True)
                else:
                    for line in path.read_text(encoding="utf-8").splitlines():
                        if not line.strip():
                            continue
                        row = json.loads(line)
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
    return {"worlds": len(worlds), "wrote": wrote, "path": str(path)}
