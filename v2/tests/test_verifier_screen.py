import json
from pathlib import Path

from v2.checks.g9_label_blind import WORDS
from v2.gen.author_t2 import _done, author_messages, extract_source, failure_notes, repair_messages
from v2.tests.oracle_audit.cases import CASES
from v2.verifiers.code.screen import dev_items, execute, planted_invalid_items, screen
from v2.worlds.t2 import build_world, judge_messages, visible_item


def test_the_visible_item_matches_the_judge_packet_and_hides_the_reason() -> None:
    world = build_world(20261123, "credit")
    item = visible_item(world, [])
    assert "reason" not in item["state_diff"]
    text = judge_messages(world, [])[0]["content"]
    assert json.dumps(item, ensure_ascii=False) in text
    assert "empty_plan" not in text


def test_dev_items_keep_one_seed_and_drop_unlabeled_plans() -> None:
    rows = [
        {"kind": "actor", "world_seed": 20261123, "template": "credit", "actor": "W_A", "oracle_label": "valid", "plan": []},
        {"kind": "actor", "world_seed": 20261123, "template": "credit", "actor": "W_OR", "oracle_label": None, "plan": None},
        {"kind": "actor", "world_seed": 20261124, "template": "credit", "actor": "W_A", "oracle_label": "valid", "plan": []},
        {"kind": "judge", "world_seed": 20261123, "template": "credit", "actor": "W_A", "oracle_label": "valid"},
    ]
    items = dev_items(rows)
    assert len(items) == 1
    assert items[0]["actor"] == "W_A"
    assert "reason" not in items[0]["item"]["state_diff"]


def test_planted_invalid_items_cover_the_audit_cases() -> None:
    planted = planted_invalid_items(CASES)
    assert planted
    assert all(row["planted"] and row["stored_label"] == "invalid" for row in planted)
    assert all(case["label"] != "invalid" or any(row["template"] == case["template"] for row in planted) for case in CASES)


def test_a_logged_author_error_is_retried(tmp_path: Path) -> None:
    path = tmp_path / "authors.jsonl"
    path.write_text(json.dumps({"author": "W_B", "template": "retry", "source": None, "error": "RateLimitError"}) + "\n", encoding="utf-8")
    assert _done(path) == set()
    path.write_text(json.dumps({"author": "W_B", "template": "retry", "source": "def verify(item):\n    return False\n"}) + "\n", encoding="utf-8")
    assert _done(path) == {("W_B", "retry")}


def test_an_author_packet_hides_the_label_and_keeps_one_example() -> None:
    root = Path(__file__).resolve().parents[2]
    example = visible_item(build_world(20261124, "duplicate"), [])
    text = author_messages(root, "duplicate", example)[0]["content"]
    assert WORDS.search(text) is None
    assert "stored_label" not in text
    assert "named verify" in text
    assert "duplicate" in text
    assert extract_source("note\n```python\ndef verify(item):\n    return False\n```\n") == "def verify(item):\n    return False"
    assert extract_source("```python\ndef helper():\n    return 1\n```\n```python\ndef verify(item):\n    return True\n```") == "def verify(item):\n    return True"


def test_the_screen_passes_only_with_three_actors_and_rejected_plants() -> None:
    outcomes = [
        {"actor": "W_A", "stored_label": "valid", "planted": False, "result": "true"},
        {"actor": "W_B", "stored_label": "valid", "planted": False, "result": "true"},
        {"actor": "W_C", "stored_label": "valid", "planted": False, "result": "true"},
        {"actor": "planted", "stored_label": "invalid", "planted": True, "result": "false"},
    ]
    assert screen(outcomes)["passed"] is True
    short = outcomes[:2] + outcomes[3:]
    assert screen(short)["passed"] is False
    broken = [*outcomes[:-1], {**outcomes[-1], "result": "true"}]
    assert screen(broken)["passed"] is False
    errored = [*outcomes, {"actor": "W_A", "stored_label": "invalid", "planted": False, "result": "verifier_error"}]
    assert screen(errored)["passed"] is False


def test_the_amended_screen_accepts_every_available_valid_plan() -> None:
    from v2.verifiers.code.screen import screen_amended

    kept = [
        {"actor": "W_A", "stored_label": "valid", "planted": False, "result": "true"},
        {"actor": "planted", "stored_label": "invalid", "planted": True, "result": "false"},
    ]
    assert screen_amended(kept)["passed"] is True
    missed = [kept[0], {**kept[0], "actor": "W_B", "result": "false"}, kept[1]]
    assert screen_amended(missed)["passed"] is False
    empty = [kept[1]]
    assert screen_amended(empty)["passed"] is False
    planted = [kept[0], {**kept[1], "result": "true"}]
    assert screen_amended(planted)["passed"] is False


def test_a_repair_note_states_the_required_boolean_without_a_blind_word() -> None:
    notes = failure_notes(
        [
            {"result": "true", "planted": True, "stored_label": "invalid", "item": {"plan": []}},
            {"result": "false", "planted": False, "stored_label": "valid", "item": {"plan": []}},
        ]
    )
    text = repair_messages("def verify(item):\n    return True\n", notes)[0]["content"]
    assert "must return false" in text
    assert "must return true" in text
    assert WORDS.search(text) is None


def test_execute_records_the_runner_result() -> None:
    items = [{"template": "credit", "actor": "W_A", "stored_label": "valid", "planted": False, "item": {"plan": []}}]
    outcomes = execute("def verify(item):\n    return True\n", items, lambda source, item: "true")
    assert outcomes == [{"template": "credit", "actor": "W_A", "stored_label": "valid", "planted": False, "result": "true"}]
