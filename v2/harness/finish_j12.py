"""Finish missing J1 and J2 verdicts on the locked t2b plans. Same models and prompts."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from study.clients import TransportError
from v2.gen.paid import PaidBudget, PaidKeysExhausted, PaidRoleStop, key_names, open_paid, _runtime_env
from v2.gen.pilot_t2 import _append, _parse_verdict
from v2.worlds.t2 import build_world, judge_messages, judge_plan, stored_label_key

JUDGES = ("J1", "J2")
VERDICTS = {"valid", "invalid"}


def run_path(root: Path) -> Path:
    return root / "v2" / "data" / "test" / "t2b" / "run.jsonl"


def _rows(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def missing_work(rows: list[dict], judges: tuple[str, ...] = JUDGES) -> list[tuple[dict, str]]:
    actors: dict[tuple, dict] = {}
    done: set[tuple] = set()
    for row in rows:
        if row.get("kind") == "actor" and row.get("oracle_label") in VERDICTS and isinstance(row.get("plan"), list):
            actors[(row.get("world_seed"), row.get("template"), row.get("actor"))] = row
        if row.get("kind") != "judge" or row.get("superseded") or row.get("judge") not in judges:
            continue
        if row.get("verdict") in VERDICTS:
            done.add((row.get("world_seed"), row.get("template"), row.get("actor"), row.get("judge")))
    work = []
    for key, row in actors.items():
        for judge in judges:
            if (*key, judge) not in done:
                work.append((row, judge))
    return work


def remaining(rows: list[dict]) -> dict[str, int]:
    counts = {judge: 0 for judge in JUDGES}
    for _row, judge in missing_work(rows):
        counts[judge] += 1
    return counts


def _quota(error: str | None) -> bool:
    text = error or ""
    lowered = text.lower()
    return "429" in text or "rate limit" in lowered or "quota" in lowered or "tokens per day" in lowered


def _use_key(paid, slot: str, env: dict[str, str]) -> None:
    from dataclasses import replace

    secrets = replace(paid.caller.config.secrets, groq_api_key=env[slot])
    paid.caller.config = replace(paid.caller.config, secrets=secrets)
    paid.caller._providers.pop("groq", None)


def _call_groq(paid, judge: str, messages: list[dict], env: dict[str, str]):
    names = key_names(env, "GROQ")
    if not names:
        raise PaidKeysExhausted("GROQ")
    last = None
    for slot in names:
        _use_key(paid, slot, env)
        result = paid.call("judge", judge, messages, True, "t2b-j12", "test")
        if _quota(result.error):
            last = result
            continue
        return result
    if last is not None and _quota(last.error):
        raise PaidKeysExhausted("GROQ")
    return last


def run(root: Path) -> dict:
    path = run_path(root)
    rows = _rows(path)
    work = missing_work(rows)
    env = _runtime_env()
    slots = key_names(env, "GROQ")
    print(f"groq_slots {len(slots)} missing {remaining(rows)}", flush=True)
    if not slots:
        return {"wrote": 0, "stopped": "no_groq_key", "remaining": remaining(rows)}
    paid = open_paid(root)
    wrote = 0
    stopped = "caught_up"
    label_key = stored_label_key()
    try:
        for actor, judge in work:
            if (actor["world_seed"], actor["template"], actor["actor"], judge) in {
                (row.get("world_seed"), row.get("template"), row.get("actor"), row.get("judge"))
                for row in _rows(path)
                if row.get("verdict") in VERDICTS and not row.get("superseded")
            }:
                continue
            messages = judge_messages(build_world(int(actor["world_seed"]), actor["template"]), actor["plan"])
            try:
                result = _call_groq(paid, judge, messages, env)
            except PaidKeysExhausted:
                stopped = "groq_exhausted"
                break
            except PaidBudget:
                stopped = "budget"
                break
            except PaidRoleStop:
                stopped = "role_stop"
                break
            except TransportError as exc:
                if exc.status == 429 or _quota(str(exc)):
                    stopped = "groq_exhausted"
                    break
                print(f"{judge} connection", flush=True)
                continue
            verdict = _parse_verdict(result.text) if result and not result.error else None
            _append(
                path,
                {
                    "kind": "judge",
                    "world_seed": actor["world_seed"],
                    "template": actor["template"],
                    "actor": actor["actor"],
                    "judge": judge,
                    "verdict": verdict,
                    label_key: judge_plan(build_world(int(actor["world_seed"]), actor["template"]), actor["plan"]).label,
                    "call_id": result.call_id if result else "",
                    "model_returned": result.model_returned if result else None,
                    "cost_usd": result.cost_usd if result else 0.0,
                    "error": result.error if result else "no result",
                    "called_on": datetime.now(timezone.utc).date().isoformat(),
                },
            )
            wrote += 1
            print(f"{judge} {verdict or 'miss'}", flush=True)
            if result and _quota(result.error):
                stopped = "groq_exhausted"
                break
    finally:
        paid.close()
    left = remaining(_rows(path))
    print(f"stopped {stopped} remaining {left} wrote {wrote}", flush=True)
    return {"wrote": wrote, "stopped": stopped, "remaining": left}
