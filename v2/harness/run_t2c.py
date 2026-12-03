"""t2c judge calls. A rerun skips pairs that already have a real verdict."""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from v2.gen.paid import PaidBudget, PaidKeysExhausted
from v2.gen.pilot_t2 import _parse_verdict
from v2.verifiers.judges.t2c_packet import packet
from v2.worlds.t2 import build_world, judge_plan, stored_label_key
from study.clients import TransportError

JUDGES = ("J1", "J2", "J3", "J4", "J5")
SPLITS = {"dev": "v2/data/dev/t2c_dev.jsonl", "test": "v2/data/test/t2c/run.jsonl"}
SOURCES = {"dev": "v2/data/dev/t2b_pilot.jsonl", "test": "v2/data/test/t2b/run.jsonl"}
DAILY_MARKS = ("tokens per day", "requests per day", "tpd", "rpd", "per day", "daily")
MINUTE_MARKS = ("per minute", "tpm", "rpm")
NVIDIA_HARD = ("credit", "quota", "balance", "payment")
NVIDIA_BACKOFF_S = 300
MINUTE_BACKOFF_S = 60
NVIDIA_SPAN = timedelta(minutes=10)


def _read(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _append(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def scrub(text: str) -> str:
    import re

    cleaned = re.sub(r"(?i)(authorization|api[_ -]?key|bearer)\S*", "[removed]", text or "")
    cleaned = re.sub(r"\b[A-Za-z0-9_\-]{24,}\b", "[removed]", cleaned)
    return " ".join(cleaned.split())[:400]


def daily_limit(text: str) -> bool:
    low = (text or "").lower()
    return any(mark in low for mark in DAILY_MARKS)


def minute_limit(text: str) -> bool:
    low = (text or "").lower()
    return any(mark in low for mark in MINUTE_MARKS) and not daily_limit(text)


def gemini_key_exhausted(text: str) -> bool:
    if minute_limit(text):
        return False
    low = (text or "").lower()
    return daily_limit(text) or "quota" in low or "resource_exhausted" in low or "resource exhausted" in low


def plans(root: Path, split: str) -> list[dict]:
    label_key = stored_label_key()
    chosen = []
    seen = set()
    for row in _read(root / SOURCES[split]):
        if row.get("kind") != "actor" or row.get("superseded") or not isinstance(row.get("plan"), list):
            continue
        if row.get(label_key) not in {"valid", "invalid"}:
            continue
        key = (row["world_seed"], row["template"], row["actor"])
        if key in seen:
            continue
        seen.add(key)
        chosen.append({"world_seed": row["world_seed"], "template": row["template"], "actor": row["actor"], "plan": row["plan"]})
    return chosen


def judge_messages(root: Path, item: dict) -> list[dict]:
    world = build_world(int(item["world_seed"]), item["template"])
    prompt = (root / "v2" / "verifiers" / "judges" / "t2_judge.txt").read_text(encoding="utf-8").strip()
    body = packet(root, world, item["plan"])
    return [{"role": "user", "content": prompt + "\n" + json.dumps(body, ensure_ascii=False)}]


def providers(root: Path) -> dict[str, str]:
    loaded = yaml.safe_load((root / "v2" / "config" / "models.yaml").read_text(encoding="utf-8"))
    return {name: block["provider"] for name, block in loaded["judges"].items()}


def _pair(item: dict, judge: str) -> tuple:
    return (item["world_seed"], item["template"], item["actor"], judge)


def _state(rows: list[dict]) -> tuple[set, set]:
    done = set()
    answered = set()
    for row in rows:
        key = (row.get("world_seed"), row.get("template"), row.get("actor"), row.get("judge"))
        if row.get("verdict") in {"valid", "invalid"}:
            done.add(key)
        elif row.get("call_id") and not row.get("error"):
            answered.add(key)
    return done, answered


def coverage(root: Path) -> dict:
    report = {}
    for split in ("dev", "test"):
        rows = _read(root / SPLITS[split])
        done, _answered = _state(rows)
        total = len(plans(root, split))
        report[split] = {}
        for judge in JUDGES:
            have = sum(1 for key in done if key[3] == judge)
            report[split][judge] = {"done": have, "remaining": total - have}
    return report


def _chain(exc: BaseException) -> tuple[int | None, str]:
    parts = []
    status = None
    seen = set()
    current = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        parts.append(str(current))
        found = getattr(current, "status", None) or getattr(current, "status_code", None)
        if found is not None and status is None:
            status = int(found)
        current = current.__cause__ or current.__context__
    return status, scrub(" ".join(parts))


def _pause(provider: str, error: str, item: dict | None) -> dict:
    return {"status": "paused", "provider": provider, "error": scrub(error), "last_item": None if item is None else {key: item[key] for key in ("world_seed", "template", "actor")}}


def _nvidia_exhausted(rows: list[dict], item: dict, judge: str, moment: datetime) -> bool:
    times = []
    for row in rows:
        if (row.get("world_seed"), row.get("template"), row.get("actor"), row.get("judge")) != _pair(item, judge):
            continue
        if row.get("error_status") not in {429, 403}:
            continue
        times.append(datetime.fromisoformat(row["called_at"]))
    if len(times) < 3:
        return False
    return max(times) - min(times) >= NVIDIA_SPAN


def _row(item: dict, judge: str, verdict: str | None, result, error: str | None, status: int | None, moment: datetime) -> dict:
    world = build_world(int(item["world_seed"]), item["template"])
    label = judge_plan(world, item["plan"])
    return {
        "kind": "judge",
        "world_seed": item["world_seed"],
        "template": item["template"],
        "actor": item["actor"],
        "judge": judge,
        "verdict": verdict,
        stored_label_key(): label.label,
        "call_id": "" if result is None else (getattr(result, "call_id", "") or ""),
        "model_returned": None if result is None else getattr(result, "model_returned", None),
        "cost_usd": 0.0 if result is None else float(getattr(result, "cost_usd", 0.0) or 0.0),
        "error": error,
        "error_status": status,
        "called_at": moment.isoformat(),
    }


def run(
    root: Path,
    split: str,
    *,
    limit: int | None = None,
    items: list[dict] | None = None,
    paid_factory=None,
    sleep=time.sleep,
    now=None,
    message_fn=None,
    groq_slots: tuple[str, ...] | None = None,
    apply_groq_slot=None,
    gemini_slots: tuple[str, ...] | None = None,
    apply_gemini_slot=None,
) -> dict:
    if split not in SPLITS:
        raise ValueError(split)
    moment = now or (lambda: datetime.now(timezone.utc))
    message_fn = message_fn or judge_messages
    path = root / SPLITS[split]
    rows = _read(path)
    done, answered = _state(rows)
    finished = 0
    paid = None
    provider_of = providers(root)
    slots = configured_groq_slots() if groq_slots is None else groq_slots
    slot_index = 0
    gemini = configured_gemini_slots() if gemini_slots is None else gemini_slots
    gemini_index = 0

    def next_groq_slot() -> bool:
        nonlocal slot_index
        if slot_index + 1 >= len(slots):
            return False
        slot_index += 1
        print(f"t2c groq key {slot_index + 1} of {len(slots)}", flush=True)
        if apply_groq_slot is None:
            use_groq_slot(paid, slots[slot_index])
        else:
            apply_groq_slot(paid, slots[slot_index])
        return True

    def next_gemini_slot() -> bool:
        nonlocal gemini_index
        if gemini_index + 1 >= len(gemini):
            return False
        gemini_index += 1
        print(f"t2c gemini key {gemini_index + 1} of {len(gemini)}", flush=True)
        if apply_gemini_slot is None:
            use_gemini_slot(paid, gemini[gemini_index])
        else:
            apply_gemini_slot(paid, gemini[gemini_index])
        return True
    outcome = {"status": "ok", "finished_items": 0, "split": split}
    try:
        for item in (plans(root, split) if items is None else items):
            pending = [judge for judge in JUDGES if _pair(item, judge) not in done and _pair(item, judge) not in answered]
            if not pending:
                continue
            if paid is None:
                paid = (paid_factory or _open)(root)
            for judge in pending:
                while True:
                    print(f"t2c {split} {item['template']} {item['actor']} {judge}", flush=True)
                    try:
                        result = paid.call("judge", judge, message_fn(root, item), True, "t2c", split)
                    except PaidBudget as exc:
                        return {**_pause("BUDGET", str(exc), item), "finished_items": finished}
                    except (PaidKeysExhausted, TransportError) as exc:
                        status, text = _chain(exc)
                        provider = provider_of[judge]
                        if provider == "nvidia" and (status == 402 or any(mark in text.lower() for mark in NVIDIA_HARD)):
                            return {**_pause("NVIDIA", text, item), "finished_items": finished}
                        if provider == "nvidia" and status in {429, 403}:
                            stamp = moment()
                            _append(path, _row(item, judge, None, None, text, status, stamp))
                            rows = _read(path)
                            if _nvidia_exhausted(rows, item, judge, stamp):
                                return {**_pause("NVIDIA", text, item), "finished_items": finished}
                            sleep(NVIDIA_BACKOFF_S)
                            continue
                        if provider == "groq" and daily_limit(text):
                            if next_groq_slot():
                                continue
                            return {**_pause("GROQ", text, item), "finished_items": finished}
                        if provider == "gemini" and gemini_key_exhausted(text):
                            if next_gemini_slot():
                                continue
                            return {**_pause("GEMINI", text, item), "finished_items": finished}
                        if minute_limit(text) or status == 429:
                            sleep(MINUTE_BACKOFF_S)
                            continue
                        _append(path, _row(item, judge, None, None, text, status, moment()))
                        break
                    error = getattr(result, "error", None)
                    provider = provider_of[judge]
                    if error and provider == "groq" and daily_limit(error):
                        if next_groq_slot():
                            continue
                        return {**_pause("GROQ", error, item), "finished_items": finished}
                    if error and provider == "gemini" and gemini_key_exhausted(error):
                        if next_gemini_slot():
                            continue
                        return {**_pause("GEMINI", error, item), "finished_items": finished}
                    if error and (minute_limit(error) or "429" in error) and not daily_limit(error):
                        sleep(MINUTE_BACKOFF_S)
                        continue
                    verdict = None if error else _parse_verdict(getattr(result, "text", "") or "")
                    _append(path, _row(item, judge, verdict, result, scrub(error) if error else None, None, moment()))
                    if verdict in {"valid", "invalid"}:
                        done.add(_pair(item, judge))
                    else:
                        answered.add(_pair(item, judge))
                    break
            if all(_pair(item, judge) in done for judge in JUDGES):
                finished += 1
                if limit is not None and finished >= limit:
                    break
    finally:
        if paid is not None:
            paid.close()
    outcome["finished_items"] = finished
    if items is None:
        outcome["coverage"] = coverage(root)
    return outcome


def _open(root: Path):
    from v2.gen.paid import open_paid

    return open_paid(root)


def configured_groq_slots() -> tuple[str, ...]:
    from v2.gen.paid import _runtime_env, key_names

    return key_names(_runtime_env(), "GROQ")


def configured_gemini_slots() -> tuple[str, ...]:
    from v2.gen.paid import _runtime_env, key_names

    return key_names(_runtime_env(), "GEMINI")


def use_gemini_slot(paid, slot: str) -> None:
    from dataclasses import replace

    from v2.gen.paid import _runtime_env

    env = _runtime_env()
    secrets = replace(paid.caller.config.secrets, gemini_api_key=env[slot])
    paid.caller.config = replace(paid.caller.config, secrets=secrets)
    paid.caller._providers.pop("gemini", None)


def use_groq_slot(paid, slot: str) -> None:
    from dataclasses import replace

    from v2.gen.paid import _runtime_env

    env = _runtime_env()
    secrets = replace(paid.caller.config.secrets, groq_api_key=env[slot])
    paid.caller.config = replace(paid.caller.config, secrets=secrets)
    paid.caller._providers.pop("groq", None)


def write_pause(root: Path, pause: dict, coverage_report: dict, when: datetime) -> None:
    names = {
        "GROQ": ("PAUSE_GROQ.md", "STUDY_PAUSED: GROQ_EXHAUSTED"),
        "NVIDIA": ("PAUSE_NVIDIA.md", "STUDY_PAUSED: NVIDIA_EXHAUSTED"),
        "GEMINI": ("PAUSE_GEMINI.md", "STUDY_PAUSED: GEMINI_EXHAUSTED"),
        "BUDGET": ("PAUSE_BUDGET.md", "STUDY_PAUSED: BUDGET"),
    }
    filename, marker = names[pause["provider"]]
    lines = [
        f"time_utc: {when.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        f"last_item: {json.dumps(pause.get('last_item'), ensure_ascii=False)}",
        f"error: {scrub(pause.get('error') or '')}",
        "",
    ]
    for split, judges in coverage_report.items():
        for judge, counts in judges.items():
            lines.append(f"{split} {judge} done {counts['done']} remaining {counts['remaining']}")
    target = root / "v2" / "ledger" / filename
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    status = root / "v2" / "ledger" / "status.md"
    body = status.read_text(encoding="utf-8") if status.is_file() else ""
    kept = [line for line in body.splitlines() if not line.startswith("STUDY_PAUSED:")]
    status.write_text("\n".join([*kept, marker]) + "\n", encoding="utf-8")
