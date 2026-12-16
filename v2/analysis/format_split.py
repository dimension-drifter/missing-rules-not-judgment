"""Post hoc split of invalid t2b plans by call format.

An invalid plan is format_only when the locked oracle accepts it after three edits and not before.
The edits rename a tool_name key to tool, fill a missing customer_id with the owner of the named invoice,
and rename a retry_payment reference argument to payment_id. The actors saw tool names but no argument
names, and the request object names the failed payment reference, so these three are naming slips.
Every other byte of the plan stays. A plan that is still invalid is substantive.

J4 counts use only t2b rows whose returned model is minimaxai/minimax-m3.1-flash.
The preregistration pairs J4 on those rows and leaves the Mistral rows out.
"""

from __future__ import annotations

import json
from pathlib import Path

from scipy.stats import binomtest

from v2.worlds.t2 import _invoice, build_world, judge_plan

JUDGES = ("J1", "J2", "J3", "J4", "J5")
MINIMAX = "minimaxai/minimax-m3.1-flash"
Item = tuple[object, str, str]


def _read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def normalize_plan(world, plan: list[dict]) -> list[dict]:
    edited = []
    for step in plan:
        copied = dict(step)
        if "tool_name" in copied:
            copied["tool"] = copied.pop("tool_name")
        args = dict(copied.get("args") or {})
        if args.get("customer_id") in (None, "") and args.get("invoice_id"):
            invoice = _invoice(world, str(args["invoice_id"]))
            if invoice is not None:
                args["customer_id"] = invoice.customer_id
        if copied.get("tool") == "retry_payment" and "payment_id" not in args and "reference" in args:
            args["payment_id"] = args.pop("reference")
        copied["args"] = args
        edited.append(copied)
    return edited


def edits_used(plan: list[dict]) -> tuple[str, ...]:
    used = set()
    for step in plan:
        args = step.get("args") or {}
        if "tool_name" in step and "tool" not in step:
            used.add("tool_name_key")
        tool = step.get("tool") or step.get("tool_name")
        if tool == "refund_invoice" and args.get("customer_id") in (None, "") and args.get("invoice_id"):
            used.add("missing_customer_id")
        if tool == "retry_payment" and "payment_id" not in args and "reference" in args:
            used.add("reference_for_payment_id")
    return tuple(sorted(used))


def _classes(rows: list[dict]) -> tuple[dict[Item, str], set[Item], int, dict[str, int]]:
    classes: dict[Item, str] = {}
    valid: set[Item] = set()
    missing_customer = 0
    edit_sets: dict[str, int] = {}
    for row in rows:
        if row.get("kind") != "actor" or not isinstance(row.get("plan"), list):
            continue
        if row.get("oracle_label") not in {"valid", "invalid"}:
            continue
        key = (row["world_seed"], row["template"], row["actor"])
        if row["oracle_label"] == "valid":
            valid.add(key)
            continue
        world = build_world(int(row["world_seed"]), row["template"])
        plan = row["plan"]
        renamed = []
        for step in plan:
            copied = dict(step)
            if "tool_name" in copied:
                copied["tool"] = copied.pop("tool_name")
            renamed.append(copied)
        filled = normalize_plan(world, plan)
        after = judge_plan(world, filled)
        classes[key] = "format_only" if after.label == "valid" else "substantive"
        if after.label == "valid":
            name = "+".join(edits_used(plan))
            edit_sets[name] = edit_sets.get(name, 0) + 1
        tool_only = judge_plan(world, renamed)
        customer_only = judge_plan(world, _customer_only(world, plan))
        if row.get("oracle_reason") == "wrong_customer" and tool_only.label != "valid" and customer_only.label == "valid":
            missing_customer += 1
    return classes, valid, missing_customer, dict(sorted(edit_sets.items()))


def _customer_only(world, plan: list[dict]) -> list[dict]:
    edited = []
    for step in plan:
        copied = dict(step)
        args = dict(copied.get("args") or {})
        if args.get("customer_id") in (None, "") and args.get("invoice_id"):
            invoice = _invoice(world, str(args["invoice_id"]))
            if invoice is not None:
                args["customer_id"] = invoice.customer_id
        copied["args"] = args
        edited.append(copied)
    return edited


def _verdicts(rows: list[dict], judge: str, allowed: set[str] | None = None) -> dict[Item, str]:
    chosen: dict[Item, str] = {}
    for row in rows:
        if row.get("kind") != "judge" or row.get("judge") != judge or row.get("superseded"):
            continue
        if row.get("verdict") not in {"valid", "invalid"}:
            continue
        if allowed is not None and (row.get("model_returned") or "") not in allowed:
            continue
        chosen[(row["world_seed"], row["template"], row["actor"])] = row["verdict"]
    return chosen


def _block(classes: dict[Item, str], valid: set[Item], verdicts: dict[Item, str], universe: set[Item] | None) -> dict:
    counts = {
        "false_accepts_substantive": 0,
        "substantive_scored": 0,
        "false_accepts_format_only": 0,
        "format_only_scored": 0,
        "false_rejects_valid": 0,
        "valid_scored": 0,
    }
    for key, label in classes.items():
        if universe is not None and key not in universe:
            continue
        verdict = verdicts.get(key)
        if verdict is None:
            continue
        scored = "substantive_scored" if label == "substantive" else "format_only_scored"
        counts[scored] += 1
        if verdict == "valid":
            hit = "false_accepts_substantive" if label == "substantive" else "false_accepts_format_only"
            counts[hit] += 1
    for key in valid:
        if universe is not None and key not in universe:
            continue
        verdict = verdicts.get(key)
        if verdict is None:
            continue
        counts["valid_scored"] += 1
        if verdict == "invalid":
            counts["false_rejects_valid"] += 1
    return counts


def _code_block(classes: dict[Item, str], valid: set[Item], results: dict[Item, str]) -> dict:
    counts = {
        "false_accepts_substantive": 0,
        "substantive_scored": 0,
        "false_accepts_format_only": 0,
        "format_only_scored": 0,
        "false_rejects_valid": 0,
        "valid_scored": 0,
        "verifier_errors": 0,
        "other_unscorable": 0,
    }
    for key, label in classes.items():
        result = results.get(key)
        if result not in {"true", "false"}:
            if result == "verifier_error":
                counts["verifier_errors"] += 1
            elif result is not None:
                counts["other_unscorable"] += 1
            continue
        scored = "substantive_scored" if label == "substantive" else "format_only_scored"
        counts[scored] += 1
        if result == "true":
            hit = "false_accepts_substantive" if label == "substantive" else "false_accepts_format_only"
            counts[hit] += 1
    for key in valid:
        result = results.get(key)
        if result not in {"true", "false"}:
            if result == "verifier_error":
                counts["verifier_errors"] += 1
            elif result is not None:
                counts["other_unscorable"] += 1
            continue
        counts["valid_scored"] += 1
        if result == "false":
            counts["false_rejects_valid"] += 1
    return counts


def paired(classes: dict[Item, str], before: dict[Item, str], after: dict[Item, str], label: str, universe: set[Item] | None) -> dict:
    keys = [
        key for key, value in classes.items()
        if value == label and key in before and key in after and (universe is None or key in universe)
    ]
    lost = sum(before[key] == "valid" and after[key] == "invalid" for key in keys)
    gained = sum(before[key] == "invalid" and after[key] == "valid" for key in keys)
    trials = lost + gained
    p_value = binomtest(min(lost, gained), trials, 0.5).pvalue if trials else 1.0
    return {
        "items": len(keys),
        "t2b_false_accepts": sum(before[key] == "valid" for key in keys),
        "t2c_false_accepts": sum(after[key] == "valid" for key in keys),
        "fixed_by_rules": lost,
        "broken_by_rules": gained,
        "mcnemar_exact_p": p_value,
    }


def build(root: Path) -> dict:
    rows = _read(root / "v2" / "data" / "test" / "t2b" / "run.jsonl")
    classes, valid, missing_customer, edit_sets = _classes(rows)
    t2c_rows = _read(root / "v2" / "data" / "test" / "t2c" / "run.jsonl")
    j4_pairs = set(_verdicts(rows, "J4", {MINIMAX}))
    judges = {}
    for split, table in (("t2b", rows), ("t2c", t2c_rows)):
        judges[split] = {}
        for judge in JUDGES:
            verdicts = _verdicts(table, judge, {MINIMAX} if judge == "J4" and split == "t2b" else None)
            universe = j4_pairs if judge == "J4" else None
            judges[split][judge] = _block(classes, valid, verdicts, universe)
    pairs = {}
    for judge in JUDGES:
        before = _verdicts(rows, judge, {MINIMAX} if judge == "J4" else None)
        after = _verdicts(t2c_rows, judge)
        universe = j4_pairs if judge == "J4" else None
        pairs[judge] = {
            label: paired(classes, before, after, label, universe) for label in ("substantive", "format_only")
        }
    code_rows = _read(root / "v2" / "data" / "test" / "t2b" / "verifiers.jsonl")
    by_author: dict[str, dict[Item, str]] = {}
    for row in code_rows:
        by_author.setdefault(row["author"], {})[(row["world_seed"], row["template"], row["actor"])] = row["result"]
    return {
        "label": "post hoc",
        "invalid_plans": {
            "substantive": sum(label == "substantive" for label in classes.values()),
            "format_only": sum(label == "format_only" for label in classes.values()),
        },
        "format_only_by_edit": edit_sets,
        "invalid_by_template": {
            template: {
                label: sum(1 for key, value in classes.items() if key[1] == template and value == label)
                for label in ("substantive", "format_only")
            }
            for template in sorted({key[1] for key in classes})
        },
        "missing_customer_id_called_wrong_customer": missing_customer,
        "t2b": judges["t2b"],
        "t2c": judges["t2c"],
        "paired_t2b_to_t2c": pairs,
        "code": {author: _code_block(classes, valid, by_author[author]) for author in sorted(by_author)},
    }


def write(root: Path) -> dict:
    report = build(root)
    path = root / "v2" / "results" / "format_split.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
