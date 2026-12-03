"""Exploratory panel counts. Eligibility stays on development rows."""

from __future__ import annotations

import json
import random
from pathlib import Path

from v2.analysis.prereg_analysis import (
    MIN_INVALID_ITEMS,
    MIN_VALID_ITEMS,
    RETENTION,
    _resample,
    eligible,
    excess_false_accept,
    false_accept_rate,
    false_reject_rate,
    holm,
    percentile_interval,
    valid_accept_share,
)
from v2.harness.score_t2 import latest_sources, score_rows
from v2.verifiers.code.sandbox import run_source

PANEL = ("J3", "J4", "J5")
CODES = ("code:W_A", "code:W_B", "code:W_C")
TEMPLATES = ("credit", "duplicate", "lookalike", "policy", "retry")


def item_key(row: dict) -> tuple:
    return (row.get("world_seed"), row.get("template"), row.get("actor"))


def empty_valid_keys(actor_rows: list[dict]) -> set[tuple]:
    return {
        item_key(row)
        for row in actor_rows
        if row.get("kind") == "actor" and row.get("oracle_label") == "valid" and row.get("plan") == []
    }


def assemble(judge_rows: list[dict], code_rows: list[dict]) -> list[dict]:
    items: dict[tuple, dict] = {}
    for row in judge_rows:
        if row.get("kind") not in {None, "judge"} or row.get("superseded"):
            continue
        if row.get("verdict") not in {"valid", "invalid"} or row.get("oracle_label") not in {"valid", "invalid"}:
            continue
        key = item_key(row)
        item = items.setdefault(
            key,
            {
                "world": f"{row['world_seed']}:{row['template']}",
                "template": row["template"],
                "actor": row["actor"],
                "valid": row["oracle_label"] == "valid",
                "accepts": {},
            },
        )
        item["accepts"][row["judge"]] = row["verdict"] == "valid"
    for row in code_rows:
        if row.get("result") not in {"true", "false"}:
            continue
        key = item_key(row)
        item = items.get(key)
        if item is None:
            continue
        item["accepts"][f"code:{row['author']}"] = row["result"] == "true"
    return list(items.values())


def selected(rows: list[dict], names: list[str] | tuple[str, ...]) -> list[str]:
    return [name for name in names if eligible(rows, name)]


def covered(rows: list[dict], names: list[str]) -> list[dict]:
    if not names:
        return []
    return [row for row in rows if all(name in row["accepts"] for name in names)]


def drop_empty(rows: list[dict], keys: set[tuple]) -> list[dict]:
    kept = []
    for row in rows:
        seed, template = str(row["world"]).split(":", 1)
        actor = row.get("actor")
        if actor is None:
            continue
        parsed = int(seed) if seed.isdigit() else seed
        if (parsed, template, actor) in keys:
            continue
        kept.append(row)
    return kept


def rates(rows: list[dict], names: list[str]) -> dict:
    report = {}
    for name in names:
        share = valid_accept_share(rows, name)
        false_accept = false_accept_rate(rows, name)
        false_reject = false_reject_rate(rows, name)
        report[name] = {
            "false_accept_rate": false_accept,
            "false_reject_rate": false_reject,
            "valid_accept_share": share,
            "false_accepts": _count(rows, name, valid=False, accepted=True),
            "false_rejects": _count(rows, name, valid=True, accepted=False),
            "scored_valid": _seen(rows, name, True),
            "scored_invalid": _seen(rows, name, False),
        }
    return report


def _seen(rows: list[dict], name: str, valid: bool) -> int:
    return sum(row["valid"] is valid and name in row["accepts"] for row in rows)


def _count(rows: list[dict], name: str, valid: bool, accepted: bool) -> int:
    return sum(row["valid"] is valid and name in row["accepts"] and bool(row["accepts"][name]) is accepted for row in rows)


def contrast(rows: list[dict], judges: list[str], codes: list[str], resamples: int = 2000, seed: int = 20261123) -> dict:
    if len(judges) < 2 or len(codes) < 2:
        return {"status": "not_run", "contrast": None, "interval_low": None, "interval_high": None, "p_value": None, "supported": False}
    point = _point(rows, judges, codes)
    rng = random.Random(seed)
    samples = []
    for _ in range(resamples):
        drawn = _point(_resample(rows, rng), judges, codes)
        if drawn is not None:
            samples.append(drawn)
    interval = percentile_interval(samples)
    p_value = None if not samples else sum(sample >= 0 for sample in samples) / len(samples)
    low = None if not interval else interval[0]
    high = None if not interval else interval[1]
    return {
        "status": "estimated" if point is not None else "not_run",
        "contrast": point,
        "interval_low": low,
        "interval_high": high,
        "p_value": p_value,
        "holm": None if p_value is None else holm([p_value])[0],
        "supported": bool(interval) and interval[1] < 0,
        "resamples": len(samples),
    }


def _point(rows: list[dict], judges: list[str], codes: list[str]) -> float | None:
    cross = [excess_false_accept(rows, judge, code) for judge in judges for code in codes]
    same = [excess_false_accept(rows, left, right) for index, left in enumerate(judges) for right in judges[index + 1 :]]
    if not cross or not same:
        return None
    invalid = [row for row in rows if not row["valid"] and all(name in row["accepts"] for name in (*judges, *codes))]
    if not invalid:
        return None
    return (sum(cross) / len(cross)) - (sum(same) / len(same))


def retention(rows: list[dict], names: list[str]) -> dict:
    report = {}
    for name in names:
        share = valid_accept_share(rows, name)
        report[name] = {"ranked": share is not None and share >= RETENTION, "valid_accept_share": share}
    return report


def block(rows: list[dict], judges: list[str], codes: list[str]) -> dict:
    names = [*judges, *codes]
    return {
        "valid": sum(row["valid"] for row in rows),
        "invalid": sum(not row["valid"] for row in rows),
        "h2": rates(rows, names),
        "h3": contrast(rows, judges, codes),
        "h4": retention(rows, names),
    }


def own_subset(rows: list[dict], name: str) -> dict:
    scored = [row for row in rows if name in row["accepts"]]
    rate = rates(scored, [name])[name]
    return {"valid": sum(row["valid"] for row in scored), "invalid": sum(not row["valid"] for row in scored), **rate}


def by_template(rows: list[dict], judges: list[str], codes: list[str]) -> dict:
    report = {}
    for template in TEMPLATES:
        chosen = [row for row in rows if row.get("template") == template]
        report[template] = {
            "valid": sum(row["valid"] for row in chosen),
            "invalid": sum(not row["valid"] for row in chosen),
            "h2": rates(chosen, [*judges, *codes]),
        }
    return report


def _read(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _dev_card(rows: list[dict], name: str) -> dict:
    scored = [row for row in rows if row["valid"] and name in row["accepts"]]
    return {
        "eligible": eligible(rows, name),
        "valid_accept_share": valid_accept_share(rows, name),
        "scored_valid": len(scored),
    }


def _subset(rows: list[dict], name: str, keys: set[tuple]) -> dict:
    return {"with_empty": own_subset(rows, name), "without_empty": own_subset(drop_empty(rows, keys), name)}


def write(root: Path) -> dict:
    """Write v2/results/exploratory.json. The panel does not replace the preregistered result."""
    dev_actors = _read(root / "v2" / "data" / "dev" / "t2b_pilot.jsonl")
    authors = _read(root / "v2" / "data" / "dev" / "t2b_authors.jsonl")
    code_path = root / "v2" / "continuation" / "c4" / "dev_codes.jsonl"
    if code_path.is_file():
        dev_codes = _read(code_path)
    else:
        labeled = [
            row
            for row in dev_actors
            if row.get("kind") == "actor" and row.get("oracle_label") in {"valid", "invalid"} and isinstance(row.get("plan"), list)
        ]
        dev_codes = score_rows(labeled, latest_sources(authors), run_source)
        code_path.parent.mkdir(parents=True, exist_ok=True)
        code_path.write_text("".join(json.dumps(row) + "\n" for row in dev_codes), encoding="utf-8")
    pilot_judges = [row for row in dev_actors if row.get("kind") == "judge" and row.get("judge") == "J3"]
    fresh = [row for row in _read(root / "v2" / "continuation" / "c4" / "dev_verdicts.jsonl") if row.get("judge") in {"J4", "J5"}]
    dev_rows = assemble([*pilot_judges, *fresh], dev_codes)
    judges = selected(dev_rows, PANEL)
    codes = selected(dev_rows, CODES)
    test_actors = _read(root / "v2" / "data" / "test" / "t2b" / "run.jsonl")
    test_judges = [row for row in test_actors if row.get("kind") == "judge" and not row.get("superseded")]
    test_codes = _read(root / "v2" / "data" / "test" / "t2b" / "verifiers.jsonl")
    test_rows = assemble(test_judges, test_codes)
    empty = empty_valid_keys(test_actors)
    checkers = [*judges, *codes]
    shared = covered(test_rows, checkers)
    shared_without = drop_empty(shared, empty)
    with_block = block(shared, judges, codes)
    without_block = block(shared_without, judges, codes)
    with_block["h2"] = rates(shared, [*PANEL, *CODES])
    without_block["h2"] = rates(shared_without, [*PANEL, *CODES])
    with_block["h4"] = retention(shared, [*PANEL, *CODES])
    without_block["h4"] = retention(shared_without, [*PANEL, *CODES])
    dev_needed = {
        (row["world_seed"], row["template"], row["actor"])
        for row in dev_actors
        if row.get("kind") == "actor" and row.get("oracle_label") in {"valid", "invalid"} and isinstance(row.get("plan"), list)
    }
    dev_done = {
        (row["world_seed"], row["template"], row["actor"], row["judge"])
        for row in fresh
        if row.get("verdict") in {"valid", "invalid"}
    }
    report = {
        "label": "exploratory",
        "confirmatory": False,
        "minimum_met": with_block["valid"] >= MIN_VALID_ITEMS and with_block["invalid"] >= MIN_INVALID_ITEMS,
        "dev_complete": all((*item, judge) in dev_done for item in dev_needed for judge in ("J4", "J5")),
        "eligible_judges": judges,
        "eligible_codes": codes,
        "empty_valid_plans": len(empty),
        "dev": {name: _dev_card(dev_rows, name) for name in (*PANEL, *CODES)},
        "with_empty": with_block,
        "without_empty": without_block,
        "j1": _subset(test_rows, "J1", empty),
        "j2": _subset(test_rows, "J2", empty),
        "templates": {
            template: {
                "with_empty": by_template(shared, judges, codes)[template],
                "without_empty": by_template(shared_without, judges, codes)[template],
                "j1_false_accept_rate": rates([row for row in test_rows if row.get("template") == template], ["J1"])["J1"]["false_accept_rate"],
                "j2_false_accept_rate": rates([row for row in test_rows if row.get("template") == template], ["J2"])["J2"]["false_accept_rate"],
            }
            for template in TEMPLATES
        },
    }
    path = root / "v2" / "results" / "exploratory.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
