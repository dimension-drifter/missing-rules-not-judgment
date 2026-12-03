import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from study.clients import TransportError

from v2.checks.support import repo_root
from v2.harness.run_t2c import (
    JUDGES,
    MINUTE_BACKOFF_S,
    NVIDIA_BACKOFF_S,
    daily_limit,
    minute_limit,
    plans,
    run,
    scrub,
    write_pause,
)
from v2.verifiers.judges.t2c_packet import RulesDigestError, packet, rules_text
from v2.worlds.t2 import build_world, visible_item


def test_every_saved_plan_changes_only_the_rules_field() -> None:
    root = repo_root()
    rules = rules_text(root)
    seen = {"dev": 0, "test": 0}
    for split in ("dev", "test"):
        for item in plans(root, split):
            world = build_world(int(item["world_seed"]), item["template"])
            before = visible_item(world, item["plan"])
            after = packet(root, world, item["plan"])
            assert set(before) == set(after)
            for key, value in before.items():
                if key == "rules":
                    assert value == item["template"]
                    assert after[key] == rules
                else:
                    assert after[key] == value
            seen[split] += 1
    assert seen == {"dev": 30, "test": 335}
    assert sum(item["plan"] == [] for item in plans(root, "test")) == 38


def test_rules_digest_mismatch_refuses_the_packet(tmp_path: Path) -> None:
    rules = tmp_path / "v2" / "worlds" / "t2_rules.md"
    rules.parent.mkdir(parents=True)
    rules.write_text("rules\n", encoding="utf-8")
    lock = tmp_path / "v2" / "prereg" / "LOCK.json"
    lock.parent.mkdir(parents=True)
    lock.write_text(json.dumps({"t2b": {"files": {"v2/worlds/t2_rules.md": "deadbeef"}}}), encoding="utf-8")
    with pytest.raises(RulesDigestError):
        rules_text(tmp_path)


class _Result:
    def __init__(self, text: str = "", error: str | None = None) -> None:
        self.text = text
        self.error = error
        self.call_id = "c1"
        self.model_returned = "model"
        self.cost_usd = 0.0


class _Paid:
    def __init__(self, events: list) -> None:
        self.events = list(events)
        self.calls = []
        self.closed = False

    def call(self, role, key, messages, json_mode, purpose, step):
        self.calls.append(key)
        event = self.events.pop(0)
        if isinstance(event, Exception):
            raise event
        return event

    def close(self) -> None:
        self.closed = True


class _Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 11, 23, tzinfo=timezone.utc)
        self.slept = []

    def __call__(self):
        return self.moment

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.moment += timedelta(seconds=seconds)


def _root(tmp_path: Path) -> Path:
    config = tmp_path / "v2" / "config"
    config.mkdir(parents=True)
    (config / "models.yaml").write_text(
        "judges:\n  J1: {provider: groq}\n  J2: {provider: groq}\n  J3: {provider: gemini}\n  J4: {provider: nvidia}\n  J5: {provider: nvidia}\n",
        encoding="utf-8",
    )
    return tmp_path


def _item(actor: str = "W_A") -> dict:
    return {"world_seed": 1, "template": "credit", "actor": actor, "plan": []}


def test_calls_follow_item_then_judge_order_and_skip_a_real_verdict(tmp_path: Path) -> None:
    root = _root(tmp_path)
    paid = _Paid([_Result('{"verdict": "valid"}') for _ in range(9)])
    path = root / "v2" / "data" / "dev" / "t2c_dev.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps({"world_seed": 1, "template": "credit", "actor": "W_A", "judge": "J1", "verdict": "valid", "call_id": "done", "error": None}) + "\n",
        encoding="utf-8",
    )
    result = run(root, "dev", items=[_item("W_A"), _item("W_B")], paid_factory=lambda _root: paid, message_fn=lambda _root, _item: [{"role": "user", "content": "x"}])
    assert result["status"] == "ok"
    assert paid.calls == ["J2", "J3", "J4", "J5", "J1", "J2", "J3", "J4", "J5"]
    assert paid.closed is True


def test_daily_groq_tries_the_next_configured_keys_before_pausing(tmp_path: Path) -> None:
    root = _root(tmp_path)
    slots = ("GROQ_API_KEY", "GROQ_API_KEY_2", "GROQ_API_KEY_3")
    used = []
    paid = _Paid([_Result(error="HTTP 429 tokens per day"), _Result('{"verdict": "valid"}'), *[_Result('{"verdict": "valid"}') for _ in range(4)]])
    result = run(
        root,
        "dev",
        items=[_item()],
        limit=1,
        paid_factory=lambda _root: paid,
        message_fn=lambda _root, _item: [{"role": "user", "content": "x"}],
        groq_slots=slots,
        apply_groq_slot=lambda _paid, slot: used.append(slot),
    )
    assert result["status"] == "ok"
    assert used == ["GROQ_API_KEY_2"]
    assert paid.calls[0:2] == ["J1", "J1"]
    exhausted = _Paid([_Result(error="HTTP 429 tokens per day") for _ in range(3)])
    tried = []
    paused = run(
        root,
        "test",
        items=[_item("W_B")],
        paid_factory=lambda _root: exhausted,
        message_fn=lambda _root, _item: [{"role": "user", "content": "x"}],
        groq_slots=slots,
        apply_groq_slot=lambda _paid, slot: tried.append(slot),
    )
    assert paused["provider"] == "GROQ"
    assert exhausted.calls == ["J1", "J1", "J1"]
    assert tried == ["GROQ_API_KEY_2", "GROQ_API_KEY_3"]


def test_gemini_quota_tries_the_next_configured_keys_before_pausing(tmp_path: Path) -> None:
    root = _root(tmp_path)
    slots = ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3")
    used = []
    paid = _Paid(
        [
            _Result('{"verdict": "valid"}'),
            _Result('{"verdict": "valid"}'),
            _Result(error="429 RESOURCE_EXHAUSTED Quota exceeded per day"),
            *[_Result('{"verdict": "valid"}') for _ in range(3)],
        ]
    )
    result = run(
        root,
        "dev",
        items=[_item()],
        limit=1,
        paid_factory=lambda _root: paid,
        message_fn=lambda _root, _item: [{"role": "user", "content": "x"}],
        gemini_slots=slots,
        apply_gemini_slot=lambda _paid, slot: used.append(slot),
    )
    assert result["status"] == "ok"
    assert used == ["GEMINI_API_KEY_2"]
    assert paid.calls == ["J1", "J2", "J3", "J3", "J4", "J5"]
    exhausted = _Paid(
        [
            _Result('{"verdict": "valid"}'),
            _Result('{"verdict": "valid"}'),
            *[_Result(error="429 RESOURCE_EXHAUSTED Quota exceeded") for _ in range(3)],
        ]
    )
    tried = []
    paused = run(
        root,
        "test",
        items=[_item("W_B")],
        paid_factory=lambda _root: exhausted,
        message_fn=lambda _root, _item: [{"role": "user", "content": "x"}],
        gemini_slots=slots,
        apply_gemini_slot=lambda _paid, slot: tried.append(slot),
    )
    assert paused["provider"] == "GEMINI"
    assert exhausted.calls == ["J1", "J2", "J3", "J3", "J3"]
    assert tried == ["GEMINI_API_KEY_2", "GEMINI_API_KEY_3"]


def test_per_minute_limit_waits_and_continues(tmp_path: Path) -> None:
    root = _root(tmp_path)
    clock = _Clock()
    paid = _Paid([_Result(error="429 per minute"), *[_Result('{"verdict": "valid"}') for _ in range(5)]])
    result = run(
        root,
        "dev",
        items=[_item()],
        limit=1,
        paid_factory=lambda _root: paid,
        sleep=clock.sleep,
        now=clock,
        message_fn=lambda _root, _item: [{"role": "user", "content": "x"}],
    )
    assert result["status"] == "ok"
    assert clock.slept == [MINUTE_BACKOFF_S]
    assert paid.calls == ["J1", "J1", "J2", "J3", "J4", "J5"]


def test_nvidia_quota_pauses_and_repeated_429_waits_ten_minutes(tmp_path: Path) -> None:
    root = _root(tmp_path)
    paid = _Paid([*[_Result('{"verdict": "valid"}') for _ in range(3)], TransportError(402, "payment required")])
    result = run(root, "dev", items=[_item()], paid_factory=lambda _root: paid, message_fn=lambda _root, _item: [{"role": "user", "content": "x"}])
    assert result["provider"] == "NVIDIA"
    assert paid.calls == ["J1", "J2", "J3", "J4"]
    clock = _Clock()
    slow = _Paid([*[_Result('{"verdict": "valid"}') for _ in range(3)], *[TransportError(429, "later") for _ in range(3)]])
    waited = run(
        root,
        "test",
        items=[_item("W_B")],
        paid_factory=lambda _root: slow,
        sleep=clock.sleep,
        now=clock,
        message_fn=lambda _root, _item: [{"role": "user", "content": "x"}],
    )
    assert waited["provider"] == "NVIDIA"
    assert clock.slept == [NVIDIA_BACKOFF_S, NVIDIA_BACKOFF_S]
    assert slow.calls == ["J1", "J2", "J3", "J4", "J4", "J4"]


def test_pause_record_omits_the_secret(tmp_path: Path) -> None:
    root = _root(tmp_path)
    secret = "gsk_" + ("a" * 24)
    payload = {
        "provider": "GROQ",
        "error": f"tokens per day {secret}",
        "last_item": {"world_seed": 1, "template": "credit", "actor": "W_A"},
    }
    coverage = {
        "dev": {judge: {"done": 0, "remaining": 30} for judge in JUDGES},
        "test": {judge: {"done": 0, "remaining": 335} for judge in JUDGES},
    }
    when = datetime(2026, 11, 23, 18, tzinfo=timezone.utc)
    try:
        write_pause(root, payload, coverage, when)
    except FileNotFoundError as exc:
        Path(exc.filename).parent.mkdir(parents=True, exist_ok=True)
        write_pause(root, payload, coverage, when)
    written = [path.read_text(encoding="utf-8") for path in root.rglob("*") if path.is_file()]
    assert written
    assert all(secret not in text for text in written)
    assert any("[removed]" in text for text in written)
    assert secret not in scrub("Authorization: Bearer " + secret)
    assert "bearer" not in scrub("Authorization: Bearer " + secret)
    assert daily_limit("requests per day") is True
    assert minute_limit("per minute") is True
    assert minute_limit("per day") is False
