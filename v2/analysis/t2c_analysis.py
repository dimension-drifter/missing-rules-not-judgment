"""Corrected t2c estimates. The locked bootstrap is not edited."""

from __future__ import annotations

import json
import random
from collections import defaultdict
from pathlib import Path

import yaml
from scipy.stats import binomtest

from v2.analysis.prereg_analysis import (
    MIN_CODE,
    MIN_INVALID_ITEMS,
    MIN_JUDGES,
    MIN_VALID_ITEMS,
    RETENTION,
    eligible,
    excess_false_accept,
    false_accept_rate,
    false_reject_rate,
    holm,
    percentile_interval,
    valid_accept_share,
)
from v2.analysis.write_t2b import contrast_fixed, keep_screened, passing_pairs
from v2.worlds.t2 import stored_label_key

CONTINUITY = ("J1", "J2", "J3")
CODES = ("code:W_A", "code:W_B", "code:W_C")
CLAIM_SCREENED = {"panel": ["J1", "J2", "J3"], "valid": 95, "invalid": 102}
EVIDENCE = [
    "t2c is a follow-up on cases examined in t2b.",
    "It is not an independent replication.",
    "The tasks are simulated.",
    "The oracle has not received a completed human audit.",
]
ASSUMPTIONS = [
    "Eligibility uses development rows only.",
    "A cluster is the underlying world seed, drawn with replacement, and a repeated draw is kept.",
    "Both sides of an H3 contrast use the same items.",
    "The screened pool weights each template group by its invalid items.",
    "Holm adjusts the all-verifier H3 test and the screened H3 test.",
    "The false-reject contrast is reported beside them and is not in that family.",
    "A cascade accepts a plan only when every member accepts it.",
    "A later member is not charged after an earlier member rejects the plan.",
    "Code verifiers have no per-item usage row, so their recorded cost is not added.",
    "A model with a zero price contributes zero dollars.",
    "A model with a positive price and no recorded token counts adds no dollar figure.",
    "The optional human audit sheet stays unfilled.",
]


def resample_by_seed(rows: list[dict], rng: random.Random) -> list[dict]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[str(row["seed"])].append(row)
    seeds = sorted(grouped)
    if not seeds:
        return []
    drawn: list[dict] = []
    for _ in seeds:
        drawn.extend(grouped[str(rng.choice(seeds))])
    return drawn


def excess_false_reject(rows: list[dict], left: str, right: str) -> float:
    valid = [row for row in rows if row["valid"] and left in row["accepts"] and right in row["accepts"]]
    if not valid:
        return 0.0
    both = sum((not row["accepts"][left]) and (not row["accepts"][right]) for row in valid) / len(valid)
    left_rate = sum(not row["accepts"][left] for row in valid) / len(valid)
    right_rate = sum(not row["accepts"][right] for row in valid) / len(valid)
    return both - left_rate * right_rate


def contrast_on_complete(rows: list[dict], judges: list[str], codes: list[str], kind: str = "accept") -> dict:
    names = [*judges, *codes]
    if len(judges) < MIN_JUDGES or len(codes) < MIN_CODE or not rows:
        return {"status": "not_run", "reason": "panel"}
    if any(any(name not in row["accepts"] for name in names) for row in rows):
        return {"status": "not_run", "reason": "incomplete_items"}
    statistic = excess_false_accept if kind == "accept" else excess_false_reject
    cross = [statistic(rows, judge, code) for judge in judges for code in codes]
    same = [statistic(rows, left, right) for index, left in enumerate(judges) for right in judges[index + 1 :]]
    if not cross or not same:
        return {"status": "not_run", "reason": "pairs"}
    return {
        "status": "estimated",
        "contrast": (sum(cross) / len(cross)) - (sum(same) / len(same)),
        "items": len(rows),
        "valid_items": sum(bool(row["valid"]) for row in rows),
        "invalid_items": sum(not row["valid"] for row in rows),
    }


def _interval(samples: list[float], resamples: int) -> dict:
    interval = percentile_interval(samples)
    p_value = None if not samples else sum(sample >= 0 for sample in samples) / len(samples)
    low = None if interval is None else interval[0]
    high = None if interval is None else interval[1]
    return {
        "interval": interval,
        "interval_low": low,
        "interval_high": high,
        "p_value": p_value,
        "resamples_kept": len(samples),
        "resamples_dropped": resamples - len(samples),
        "supported": bool(interval) and high is not None and high < 0,
    }


def bootstrap_rows(rows: list[dict], statistic, resamples: int, seed: int) -> dict:
    point = statistic(rows)
    rng = random.Random(seed)
    samples = []
    for _ in range(resamples):
        drawn = statistic(resample_by_seed(rows, rng))
        if drawn.get("status") == "estimated":
            samples.append(drawn["contrast"])
    return {**point, **_interval(samples, resamples)}


def passing_codes(template: str, passed: set[tuple[str, str]]) -> tuple[str, ...]:
    return tuple(code for code in CODES if (code.split(":", 1)[1], template) in passed)


def matched_items(rows: list[dict], judges: tuple[str, ...] | list[str], codes: tuple[str, ...] | list[str]) -> list[dict]:
    names = [*judges, *codes]
    return [row for row in rows if all(name in row["accepts"] for name in names)]


def screened_groups(rows: list[dict], judges: tuple[str, ...], passed: set[tuple[str, str]]) -> tuple[dict, dict]:
    groups: dict[tuple[str, ...], list[dict]] = defaultdict(list)
    excluded: dict[str, int] = defaultdict(int)
    for row in rows:
        if any(judge not in row["accepts"] for judge in judges):
            excluded["missing_judge"] += 1
            continue
        codes = passing_codes(row["template"], passed)
        if len(codes) < MIN_CODE:
            excluded[f"screen:{row['template']}"] += 1
            continue
        if any(code not in row["accepts"] for code in codes):
            excluded[f"missing_code:{row['template']}"] += 1
            continue
        groups[codes].append(row)
    return groups, dict(excluded)


def _weighted(groups: dict[tuple[str, ...], list[dict]], judges: list[str], kind: str) -> dict:
    strata = []
    total = 0.0
    weight = 0
    for codes, subset in sorted(groups.items()):
        point = contrast_on_complete(subset, judges, list(codes), kind)
        item_weight = point.get("invalid_items", 0) if kind == "accept" else point.get("valid_items", 0)
        strata.append({"codes": list(codes), "weight": item_weight, **point})
        if point["status"] == "estimated" and item_weight:
            total += point["contrast"] * item_weight
            weight += item_weight
    if weight == 0:
        return {"status": "not_run", "strata": strata, "weight": 0}
    return {"status": "estimated", "contrast": total / weight, "weight": weight, "strata": strata}


def count_block(rows: list[dict]) -> dict:
    valid = sum(bool(row["valid"]) for row in rows)
    invalid = sum(not row["valid"] for row in rows)
    return {
        "items": len(rows),
        "valid": valid,
        "invalid": invalid,
        "minimum_met": valid >= MIN_VALID_ITEMS and invalid >= MIN_INVALID_ITEMS,
    }


def mcnemar_exact(before: list[bool], after: list[bool]) -> dict:
    if len(before) != len(after):
        raise ValueError("paired indicators differ in length")
    lost = sum(left and not right for left, right in zip(before, after))
    gained = sum((not left) and right for left, right in zip(before, after))
    discordant = lost + gained
    p_value = 1.0 if discordant == 0 else float(binomtest(lost, discordant, 0.5).pvalue)
    return {"n": len(before), "lost": lost, "gained": gained, "p_value": p_value}


def paired_seed_estimate(rows: list[dict], resamples: int, seed: int) -> dict:
    if not rows:
        return {"status": "not_run"}
    point = sum(row["difference"] for row in rows) / len(rows)
    rng = random.Random(seed)
    samples = []
    for _ in range(resamples):
        drawn = resample_by_seed(rows, rng)
        samples.append(sum(row["difference"] for row in drawn) / len(drawn))
    interval = percentile_interval(samples)
    return {"status": "estimated", "difference": point, "interval": interval, "resamples_kept": len(samples)}


def recorded_cost(record: dict, prices: dict[str, dict]) -> float | None:
    key = f"{record.get('provider')}/{record.get('model_requested')}"
    price = prices.get(key)
    if price is None:
        return None
    if price["input_per_1m"] == 0 and price["output_per_1m"] == 0:
        return 0.0
    usage = record.get("usage_raw") or {}
    incoming = record.get("billed_input_tokens")
    outgoing = record.get("billed_output_tokens")
    if incoming is None:
        incoming = usage.get("prompt_tokens")
    if outgoing is None:
        outgoing = usage.get("completion_tokens")
    if incoming is None or outgoing is None:
        return None
    return (incoming * price["input_per_1m"] + outgoing * price["output_per_1m"]) / 1_000_000


def cascade_on(items: list[dict], order: tuple[str, ...]) -> dict:
    invalid_accepted = 0
    valid_accepted = 0
    valid_items = 0
    invalid_items = 0
    spent = 0.0
    complete = 0
    missing = 0
    for item in items:
        valid_items += int(item["valid"])
        invalid_items += int(not item["valid"])
        accept = True
        item_cost = 0.0
        item_missing = False
        for name in order:
            if name not in item["accepts"]:
                accept = False
                item_missing = True
                break
            if not name.startswith("code:"):
                cost = item["costs"].get(name)
                if cost is None:
                    item_missing = True
                else:
                    item_cost += cost
            if not item["accepts"][name]:
                accept = False
                break
        if item_missing:
            missing += 1
        else:
            spent += item_cost
            complete += 1
        if accept and item["valid"]:
            valid_accepted += 1
        if accept and not item["valid"]:
            invalid_accepted += 1
    n_items = len(items)
    retention = None if valid_items == 0 else valid_accepted / valid_items
    dollars = None if n_items == 0 or missing else 1000 * spent / n_items
    return {
        "order": list(order),
        "items": n_items,
        "valid_items": valid_items,
        "invalid_items": invalid_items,
        "invalid_accepted": invalid_accepted,
        "valid_accepted": valid_accepted,
        "invalid_accepted_per_1000": None if n_items == 0 else 1000 * invalid_accepted / n_items,
        "valid_accepted_per_1000": None if n_items == 0 else 1000 * valid_accepted / n_items,
        "dollars_per_1000": dollars,
        "recorded_dollars_complete_items": spent,
        "complete_cost_items": complete,
        "missing_cost_items": missing,
        "retention": retention,
        "ranked": bool(retention is not None and retention >= RETENTION),
    }


def _per_thousand_interval(items: list[dict], order: tuple[str, ...], resamples: int, seed: int) -> dict:
    point = cascade_on(items, order)
    rng = random.Random(seed)
    invalid_samples = []
    valid_samples = []
    dollar_samples = []
    for _ in range(resamples):
        drawn = cascade_on(resample_by_seed(items, rng), order)
        if drawn["invalid_accepted_per_1000"] is not None:
            invalid_samples.append(drawn["invalid_accepted_per_1000"])
            valid_samples.append(drawn["valid_accepted_per_1000"])
        if drawn["dollars_per_1000"] is not None:
            dollar_samples.append(drawn["dollars_per_1000"])
    point["invalid_interval"] = percentile_interval(invalid_samples)
    point["valid_interval"] = percentile_interval(valid_samples)
    point["dollar_interval"] = percentile_interval(dollar_samples)
    return point


def _read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_prices(root: Path) -> dict[str, dict]:
    loaded = yaml.safe_load((root / "v2" / "config" / "prices.yaml").read_text(encoding="utf-8"))
    return {key: {"input_per_1m": float(value["input_per_1m"]), "output_per_1m": float(value["output_per_1m"])} for key, value in loaded.items()}


def load_call_costs(root: Path, prices: dict[str, dict]) -> dict[str, float | None]:
    costs = {}
    for row in _read_jsonl(root / "v2" / "runs" / "calls.jsonl"):
        call_id = row.get("call_id")
        if call_id:
            costs[call_id] = recorded_cost(row, prices)
    return costs


def load_test_items(root: Path, costs: dict[str, float | None]) -> list[dict]:
    label_key = stored_label_key()
    items: dict[tuple, dict] = {}
    for row in _read_jsonl(root / "v2" / "data" / "test" / "t2b" / "run.jsonl"):
        if row.get("superseded") or row.get("kind") != "judge" or row.get("verdict") not in {"valid", "invalid"}:
            continue
        if row.get(label_key) not in {"valid", "invalid"}:
            continue
        if row.get("judge") == "J4" and row.get("model_returned") != "minimaxai/minimax-m3.1-flash":
            continue
        key = (row["world_seed"], row["template"], row["actor"])
        item = items.setdefault(
            key,
            {
                "seed": row["world_seed"],
                "template": row["template"],
                "actor": row["actor"],
                "world": f"{row['world_seed']}:{row['template']}",
                "valid": row[label_key] == "valid",
                "accepts": {},
                "costs": {},
            },
        )
        item["accepts"][row["judge"]] = row["verdict"] == "valid"
        item["costs"][row["judge"]] = costs.get(row.get("call_id"))
    for row in _read_jsonl(root / "v2" / "data" / "test" / "t2b" / "verifiers.jsonl"):
        if row.get("result") not in {"true", "false"}:
            continue
        item = items.get((row["world_seed"], row["template"], row["actor"]))
        if item is None:
            continue
        item["accepts"][f"code:{row['author']}"] = row["result"] == "true"
    return list(items.values())


def load_dev_rows(root: Path) -> list[dict]:
    label_key = stored_label_key()
    judges = []
    for row in _read_jsonl(root / "v2" / "data" / "dev" / "t2b_pilot.jsonl"):
        if row.get("kind") == "judge" and row.get("judge") in CONTINUITY and row.get("verdict") in {"valid", "invalid"}:
            judges.append(row)
    for row in _read_jsonl(root / "v2" / "continuation" / "c4" / "dev_verdicts.jsonl"):
        if row.get("judge") in {"J4", "J5"} and row.get("verdict") in {"valid", "invalid"} and row.get(label_key) in {"valid", "invalid"}:
            judges.append(
                {
                    "kind": "judge",
                    "world_seed": row["world_seed"],
                    "template": row["template"],
                    "actor": row["actor"],
                    "judge": row["judge"],
                    "verdict": row["verdict"],
                    label_key: row[label_key],
                }
            )
    codes = []
    for row in _read_jsonl(root / "v2" / "continuation" / "c4" / "dev_codes.jsonl"):
        if row.get("result") in {"true", "false"} and row.get("stored_label") in {"valid", "invalid"}:
            codes.append(
                {
                    "world_seed": row["world_seed"],
                    "template": row["template"],
                    "actor": row["actor"],
                    "author": row["author"],
                    "result": row["result"],
                }
            )
    from v2.analysis.write_t2b import assemble

    return assemble(judges, codes)


def dev_eligibility(rows: list[dict], names: tuple[str, ...]) -> dict:
    report = {}
    for name in names:
        share = valid_accept_share(rows, name)
        report[name] = {"valid_accept_share": share, "eligible": eligible(rows, name)}
    return report


def _run_settings(root: Path) -> tuple[int, int]:
    loaded = yaml.safe_load((root / "v2" / "config" / "run.yaml").read_text(encoding="utf-8"))
    return int(loaded["bootstrap_resamples"]), int(loaded["seed"])


def _copy_h3(block: dict) -> dict:
    h3 = block.get("h3") or {}
    return {
        "contrast": h3.get("contrast"),
        "interval_low": h3.get("interval_low"),
        "interval_high": h3.get("interval_high"),
        "p_value": h3.get("p_value"),
        "supported": h3.get("supported"),
        "status": h3.get("status"),
    }


def build_cascades(screened: list[dict], passed: set[tuple[str, str]], resamples: int, seed: int) -> list[dict]:
    reports = []
    reports.append({"name": "no_gate", **_per_thousand_interval(screened, (), resamples, seed)})
    for judge in CONTINUITY:
        reports.append({"name": judge, **_per_thousand_interval(screened, (judge,), resamples, seed)})
    for code in CODES:
        subset = [row for row in screened if (code.split(":", 1)[1], row["template"]) in passed and code in row["accepts"]]
        reports.append({"name": code, **_per_thousand_interval(subset, (code,), resamples, seed)})
        for judge in CONTINUITY:
            both = [row for row in subset if judge in row["accepts"]]
            reports.append({"name": f"{judge}_then_{code}", **_per_thousand_interval(both, (judge, code), resamples, seed)})
            reports.append({"name": f"{code}_then_{judge}", **_per_thousand_interval(both, (code, judge), resamples, seed)})
    return reports


def build_report(root: Path, resamples: int | None = None, seed: int | None = None) -> dict:
    file_resamples, file_seed = _run_settings(root)
    resamples = file_resamples if resamples is None else resamples
    seed = file_seed if seed is None else seed
    original = json.loads((root / "v2" / "results" / "t2b_primary.json").read_text(encoding="utf-8"))
    prices = load_prices(root)
    items = load_test_items(root, load_call_costs(root, prices))
    dev_rows = load_dev_rows(root)
    eligibility = dev_eligibility(dev_rows, (*CONTINUITY, "J4", "J5", *CODES))
    judges = [name for name in CONTINUITY if eligibility[name]["eligible"]]
    codes = [name for name in CODES if eligibility[name]["eligible"]]
    passed = passing_pairs(json.loads((root / "v2" / "results" / "t2b_screen_amended.json").read_text(encoding="utf-8")))
    groups, excluded = screened_groups(items, CONTINUITY, passed)
    screened = [row for subset in groups.values() for row in subset]
    screened_counts = count_block(screened)
    at_least_two = [
        row
        for row in items
        if all(name in row["accepts"] for name in CONTINUITY) and sum(name in row["accepts"] for name in CODES) >= MIN_CODE
    ]
    complete = matched_items(items, CONTINUITY, CODES)
    claim_met = screened_counts["valid"] == CLAIM_SCREENED["valid"] and screened_counts["invalid"] == CLAIM_SCREENED["invalid"]

    def all_point(rows: list[dict]) -> dict:
        point = contrast_fixed(rows, judges, codes)
        return point

    def screened_point(rows: list[dict]) -> dict:
        regrouped, _ignored = screened_groups(rows, CONTINUITY, passed)
        return _weighted(regrouped, judges, "accept")

    def screened_reject(rows: list[dict]) -> dict:
        regrouped, _ignored = screened_groups(rows, CONTINUITY, passed)
        return _weighted(regrouped, judges, "reject")

    amended_rows = keep_screened(items, passed)
    same_all = bootstrap_rows(items, all_point, resamples, seed)
    same_amended = bootstrap_rows(amended_rows, all_point, resamples, seed)
    screened_h3 = bootstrap_rows(items, screened_point, resamples, seed)
    screened_fr = bootstrap_rows(items, screened_reject, resamples, seed + 1)
    complete_h3 = bootstrap_rows(complete, lambda rows: contrast_on_complete(rows, judges, codes, "accept"), resamples, seed)
    holm_values = holm(
        [
            1.0 if complete_h3.get("p_value") is None else complete_h3["p_value"],
            1.0 if screened_h3.get("p_value") is None else screened_h3["p_value"],
        ]
    )
    cascades = build_cascades(screened, passed, resamples, seed)
    return {
        "evidence": EVIDENCE,
        "assumptions": ASSUMPTIONS,
        "calls_started": False,
        "eligibility_source": "development",
        "dev_eligibility": eligibility,
        "original": {
            "path": "v2/results/t2b_primary.json",
            "shared_valid_rows": original["shared_valid_rows"],
            "shared_invalid_rows": original["shared_invalid_rows"],
            "minimum_met": original["minimum_met"],
            "confirmatory": original["confirmatory"],
            "all_h3": _copy_h3(original["all"]),
            "amended_h3": _copy_h3(original["amended"]),
        },
        "same_rows_corrected_bootstrap": {
            "all_h3": same_all,
            "amended_h3": same_amended,
            "note": "Same row rules as the published file. Only the bootstrap keeps repeated world seeds.",
        },
        "counts": {
            "all_verifier_at_least_two_codes": count_block(at_least_two),
            "all_verifier_all_codes": count_block(complete),
            "screened": screened_counts,
            "screened_excluded": excluded,
            "claim": CLAIM_SCREENED,
            "claim_confirmed": claim_met,
        },
        "screened_h3": screened_h3,
        "screened_false_reject": screened_fr,
        "all_verifier_h3": complete_h3,
        "holm": {
            "tests": ["all_verifier_h3", "screened_h3"],
            "p_values": [complete_h3.get("p_value"), screened_h3.get("p_value")],
            "adjusted": holm_values,
        },
        "thresholds": {"min_valid_items": MIN_VALID_ITEMS, "min_invalid_items": MIN_INVALID_ITEMS, "per_items": 1000},
        "confirmatory": bool(screened_counts["minimum_met"] and screened_h3.get("supported")),
        "cascades": cascades,
        "bootstrap_resamples": resamples,
        "bootstrap_seed": seed,
        "t2c_paired": {"status": "not_run", "reason": "t2c verdicts are not in the log"},
    }


def _fmt(value, digits: str = ".3f") -> str:
    if value is None:
        return "not available"
    return format(value, digits)


def summary_text(report: dict) -> str:
    lines = list(report["evidence"])
    original = report["original"]
    lines.append(
        f"The published t2b file counts {original['shared_valid_rows']} shared valid items and {original['shared_invalid_rows']} shared invalid items."
    )
    lines.append(
        f"Its published minimum flag is {str(original['minimum_met']).lower()} and its confirmatory flag is {str(original['confirmatory']).lower()}."
    )
    published = original["amended_h3"]
    lines.append(
        f"The published amended contrast is {_fmt(published.get('contrast'))}, with an interval from {_fmt(published.get('interval_low'))} to {_fmt(published.get('interval_high'))}."
    )
    corrected = report["same_rows_corrected_bootstrap"]["amended_h3"]
    lines.append(
        f"On those same amended rows, the seed bootstrap contrast is {_fmt(corrected.get('contrast'))}, with an interval from {_fmt(corrected.get('interval_low'))} to {_fmt(corrected.get('interval_high'))}."
    )
    lines.append(
        f"The published amended support flag is {str(published.get('supported')).lower()}. The corrected bootstrap support flag on those same rows is {str(corrected.get('supported')).lower()}."
    )
    for key, count in sorted(report["counts"]["screened_excluded"].items()):
        label = key.replace("screen:", "").replace("missing_code:", "missing code ").replace("missing_judge", "missing judge")
        noun = "item" if count == 1 else "items"
        lines.append(f"The screened count leaves out {count} {noun} for {label}.")
    counts = report["counts"]
    loose = counts["all_verifier_at_least_two_codes"]
    full = counts["all_verifier_all_codes"]
    screened = counts["screened"]
    minimum = report["thresholds"]["min_valid_items"]
    lines.append(
        f"All-verifier items with J1, J2, J3 and at least two code scores are {loose['valid']} valid and {loose['invalid']} invalid. The {minimum}-valid minimum on that count is {'met' if loose['minimum_met'] else 'not met'}."
    )
    lines.append(
        f"All-verifier items with J1, J2, J3 and all three code scores are {full['valid']} valid and {full['invalid']} invalid. The {minimum}-valid minimum on that count is {'met' if full['minimum_met'] else 'not met'}."
    )
    lines.append(
        f"Screened items with J1, J2, J3 and the code verifiers that passed the template screen are {screened['valid']} valid and {screened['invalid']} invalid."
    )
    lines.append(f"The screened {minimum}-valid minimum is {'met' if screened['minimum_met'] else 'not met'}.")
    claim = counts["claim"]
    lines.append(
        f"The rechecked claim of {claim['valid']} valid and {claim['invalid']} invalid screened items is {'confirmed' if counts['claim_confirmed'] else 'not confirmed'}."
    )
    h3 = report["screened_h3"]
    lines.append(
        f"The screened H3 contrast is {_fmt(h3.get('contrast'))}, with an interval from {_fmt(h3.get('interval_low'))} to {_fmt(h3.get('interval_high'))}."
    )
    lines.append(f"The screened confirmatory flag is {str(report['confirmatory']).lower()}.")
    lines.extend(report["assumptions"])
    scale = report["thresholds"]["per_items"]
    for row in report["cascades"]:
        dollars = row["dollars_per_1000"]
        dollar_text = "no recorded dollar figure" if dollars is None else f"{dollars:.3f} dollars per {scale} items"
        lines.append(
            f"{row['name']} accepts {_fmt(row['invalid_accepted_per_1000'])} invalid plans and {_fmt(row['valid_accepted_per_1000'])} valid plans per {scale} items, with {dollar_text}."
        )
    lines.append("t2c model calls have not started, so the paired t2c contrast is not run.")
    return "\n".join(lines) + "\n"


T2C_JUDGES = ("J1", "J2", "J3", "J4", "J5")


def load_t2c_accepts(root: Path) -> dict[tuple, bool]:
    accepts = {}
    for row in _read_jsonl(root / "v2" / "data" / "test" / "t2c" / "run.jsonl"):
        if row.get("verdict") not in {"valid", "invalid"}:
            continue
        accepts[(row["world_seed"], row["template"], row["actor"], row["judge"])] = row["verdict"] == "valid"
    return accepts


def attach_reasons(root: Path, items: list[dict]) -> None:
    from v2.worlds.t2 import build_world, judge_plan

    plans = {}
    for row in _read_jsonl(root / "v2" / "data" / "test" / "t2b" / "run.jsonl"):
        if row.get("kind") == "actor" and isinstance(row.get("plan"), list):
            plans[(row["world_seed"], row["template"], row["actor"])] = row["plan"]
    for item in items:
        plan = plans.get((item["seed"], item["template"], item["actor"]), [])
        item["reason"] = judge_plan(build_world(int(item["seed"]), item["template"]), plan).reason


def paired_rows(items: list[dict], t2c: dict[tuple, bool], judge: str, kind: str) -> list[dict]:
    rows = []
    for item in items:
        key = (item["seed"], item["template"], item["actor"], judge)
        if judge not in item["accepts"] or key not in t2c:
            continue
        if kind == "false_accept" and item["valid"]:
            continue
        if kind == "false_reject" and not item["valid"]:
            continue
        before = bool(item["accepts"][judge]) if kind == "false_accept" else (not item["accepts"][judge])
        after = bool(t2c[key]) if kind == "false_accept" else (not t2c[key])
        rows.append(
            {
                "seed": item["seed"],
                "template": item["template"],
                "reason": item.get("reason"),
                "difference": float(after) - float(before),
                "before": before,
                "after": after,
            }
        )
    return rows


def paired_block(rows: list[dict], resamples: int, seed: int) -> dict:
    if not rows:
        return {"status": "not_run", "n": 0}
    estimate = paired_seed_estimate(rows, resamples, seed)
    exact = mcnemar_exact([row["before"] for row in rows], [row["after"] for row in rows])
    t2b_rate = sum(row["before"] for row in rows) / len(rows)
    t2c_rate = sum(row["after"] for row in rows) / len(rows)
    return {
        "status": "estimated",
        "n": len(rows),
        "t2b_rate": t2b_rate,
        "t2c_rate": t2c_rate,
        "difference": estimate["difference"],
        "interval": estimate["interval"],
        "mcnemar": exact,
    }


def holm_family(blocks: dict[str, dict]) -> None:
    order = [judge for judge, block in blocks.items() if block.get("status") == "estimated"]
    values = [blocks[judge]["mcnemar"]["p_value"] for judge in order]
    adjusted = holm(values) if values else []
    for judge, value in zip(order, adjusted):
        blocks[judge]["holm"] = value


def grouped_breakdown(rows: list[dict], field: str) -> dict:
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        groups[str(row.get(field))].append(row)
    report = {}
    for name, subset in sorted(groups.items()):
        report[name] = {
            "n": len(subset),
            "t2b_rate": sum(row["before"] for row in subset) / len(subset),
            "t2c_rate": sum(row["after"] for row in subset) / len(subset),
            "difference": sum(row["difference"] for row in subset) / len(subset),
        }
    return report


def with_t2c_judges(items: list[dict], t2c: dict[tuple, bool], judges: tuple[str, ...]) -> list[dict]:
    copied = []
    for item in items:
        accepts = {name: bit for name, bit in item["accepts"].items() if str(name).startswith("code:")}
        for judge in judges:
            key = (item["seed"], item["template"], item["actor"], judge)
            if key in t2c:
                accepts[judge] = t2c[key]
        copied.append({**item, "accepts": accepts})
    return copied


def rate_block(rows: list[dict], names: list[str]) -> dict:
    report = {}
    for name in names:
        share = valid_accept_share(rows, name)
        report[name] = {
            "false_accept_rate": false_accept_rate(rows, name),
            "false_reject_rate": false_reject_rate(rows, name),
            "valid_accept_share": share,
            "ranked": share is not None and share >= RETENTION,
        }
    return report


def coverage_report(root: Path) -> dict:
    from v2.harness.run_t2c import JUDGES, plans

    items = plans(root, "test")
    rows = _read_jsonl(root / "v2" / "data" / "test" / "t2c" / "run.jsonl")
    have = {
        (row["world_seed"], row["template"], row["actor"], row["judge"])
        for row in rows
        if row.get("verdict") in {"valid", "invalid"}
    }
    missing = []
    full = 0
    for item in items:
        absent = [judge for judge in JUDGES if (item["world_seed"], item["template"], item["actor"], judge) not in have]
        if absent:
            missing.append({"template": item["template"], "actor": item["actor"], "world_seed": item["world_seed"], "judges": absent})
        else:
            full += 1
    by_judge = {}
    for judge in JUDGES:
        by_judge[judge] = sum(1 for item in items if (item["world_seed"], item["template"], item["actor"], judge) in have)
    return {"test_plans": len(items), "full_items": full, "missing": missing, "by_judge": by_judge}


def oracle_sheet_rows(root: Path, seed: int) -> list[dict]:
    import random

    from v2.harness.run_t2c import plans
    from v2.verifiers.judges.t2c_packet import packet
    from v2.worlds.t2 import TEMPLATES, build_world

    chosen = []
    rng = random.Random(seed)
    pool = plans(root, "test")
    for template in TEMPLATES:
        matches = [item for item in pool if item["template"] == template]
        chosen.extend(rng.sample(matches, 10))
    sheet = []
    for item in chosen:
        world = build_world(int(item["world_seed"]), item["template"])
        body = packet(root, world, item["plan"])
        sheet.append(
            {
                "world_seed": item["world_seed"],
                "template": item["template"],
                "actor": item["actor"],
                "packet": json.dumps(body, ensure_ascii=False),
                "human_label": "",
            }
        )
    return sheet


def t2c_summary_text(primary: dict, breakdown: dict, coverage: dict) -> str:
    lines = list(primary["evidence"])
    lines.append(
        f"The test log has {coverage['full_items']} items with all five judges out of {coverage['test_plans']} plans."
    )
    missing = len(coverage["missing"])
    lines.append(f"Items missing a real verdict: {missing}.")
    for judge, block in primary["A1"].items():
        for label, outcome in (("false accepts", block["false_accept"]), ("false rejects", block["false_reject"])):
            interval = outcome.get("interval") or [None, None]
            noun = "invalid" if label == "false accepts" else "valid"
            lines.append(
                f"{judge} {block['model']} {label} move from {_fmt(outcome.get('t2b_rate'))} to {_fmt(outcome.get('t2c_rate'))} on {outcome.get('n')} {noun} items. The difference is {_fmt(outcome.get('difference'))}, with an interval from {_fmt(interval[0])} to {_fmt(interval[1])}. The Holm adjusted p-value is {_fmt(outcome.get('holm'), '.3g')}."
            )
    for name, label in (("t2c_panel", "t2c panel"), ("continuity_panel", "continuity panel")):
        block = primary["A3"][name]
        counts = block["screened"]
        h3 = block["h3"]
        lines.append(
            f"The {label} screened items are {counts['valid']} valid and {counts['invalid']} invalid. The screened {MIN_VALID_ITEMS}-valid minimum is {'met' if counts['minimum_met'] else 'not met'}."
        )
        lines.append(
            f"The {label} screened H3 contrast is {_fmt(h3.get('contrast'))}, with an interval from {_fmt(h3.get('interval_low'))} to {_fmt(h3.get('interval_high'))}. The support flag is {str(h3.get('supported')).lower()}."
        )
        lines.append(f"The {label} screened confirmatory flag is {str(block['confirmatory']).lower()}.")
    lines.append(f"The breakdown covers {len(breakdown['by_template'])} judges.")
    lines.extend(
        line
        for line in primary["assumptions"]
        if line != "Holm adjusts the all-verifier H3 test and the screened H3 test."
        and line != "The false-reject contrast is reported beside them and is not in that family."
    )
    lines.append("Holm adjusts the five false-accept tests as one family and the five false-reject tests as another.")
    scale = 1000
    for row in primary["A4"]["cascades"]:
        dollars = row["dollars_per_1000"]
        dollar_text = "no recorded dollar figure" if dollars is None else f"{dollars:.3f} dollars per {scale} items"
        lines.append(
            f"{row['name']} accepts {_fmt(row['invalid_accepted_per_1000'])} invalid plans and {_fmt(row['valid_accepted_per_1000'])} valid plans per {scale} items, with {dollar_text}."
        )
    return "\n".join(lines) + "\n"


def write_t2c_results(root: Path, resamples: int | None = None, seed: int | None = None) -> dict:
    import csv

    file_resamples, file_seed = _run_settings(root)
    resamples = file_resamples if resamples is None else resamples
    seed = file_seed if seed is None else seed
    prices = load_prices(root)
    items = load_test_items(root, load_call_costs(root, prices))
    attach_reasons(root, items)
    t2c = load_t2c_accepts(root)
    models = yaml.safe_load((root / "v2" / "config" / "models.yaml").read_text(encoding="utf-8"))["judges"]
    false_accept = {}
    false_reject = {}
    by_template = {}
    by_reason = {}
    for index, judge in enumerate(T2C_JUDGES):
        accept_rows = paired_rows(items, t2c, judge, "false_accept")
        reject_rows = paired_rows(items, t2c, judge, "false_reject")
        false_accept[judge] = paired_block(accept_rows, resamples, seed + index)
        false_reject[judge] = paired_block(reject_rows, resamples, seed + 10 + index)
        by_template[judge] = {
            "false_accept": grouped_breakdown(accept_rows, "template"),
            "false_reject": grouped_breakdown(reject_rows, "template"),
        }
        by_reason[judge] = {
            "false_accept": grouped_breakdown(accept_rows, "reason"),
            "false_reject": grouped_breakdown(reject_rows, "reason"),
        }
    holm_family(false_accept)
    holm_family(false_reject)
    a1 = {
        judge: {"model": models[judge]["model"], "false_accept": false_accept[judge], "false_reject": false_reject[judge]}
        for judge in T2C_JUDGES
    }
    dev_rows = load_dev_rows(root)
    eligibility = dev_eligibility(dev_rows, T2C_JUDGES)
    eligible_judges = [judge for judge in T2C_JUDGES if eligibility[judge]["eligible"]]
    judged = with_t2c_judges(items, t2c, T2C_JUDGES)
    passed = passing_pairs(json.loads((root / "v2" / "results" / "t2b_screen_amended.json").read_text(encoding="utf-8")))
    panels = {}
    for name, panel in (("t2c_panel", eligible_judges), ("continuity_panel", ["J1", "J2", "J3"])):
        groups, excluded = screened_groups(judged, panel, passed)
        screened = [row for subset in groups.values() for row in subset]
        counts = count_block(screened)

        def point(rows: list[dict], panel=panel) -> dict:
            regrouped, _ignored = screened_groups(rows, panel, passed)
            return _weighted(regrouped, panel, "accept")

        estimate = bootstrap_rows(judged, point, resamples, seed)
        panels[name] = {
            "judges": panel,
            "screened": counts,
            "excluded": excluded,
            "h3": estimate,
            "rates": rate_block(judged, [*panel, *CODES]),
            "confirmatory": bool(counts["minimum_met"] and estimate.get("supported")),
        }
    screened_for_cost, _excluded = screened_groups(judged, eligible_judges, passed)
    screened_rows = [row for subset in screened_for_cost.values() for row in subset]
    t2c_cost_rows = _read_jsonl(root / "v2" / "data" / "test" / "t2c" / "run.jsonl")
    call_costs = load_call_costs(root, prices)
    cost_by_key = {
        (row["world_seed"], row["template"], row["actor"], row["judge"]): call_costs.get(row.get("call_id"))
        for row in t2c_cost_rows
        if row.get("verdict") in {"valid", "invalid"}
    }
    for row in screened_rows:
        row["costs"] = {
            judge: cost_by_key.get((row["seed"], row["template"], row["actor"], judge))
            for judge in eligible_judges
        }
    saved_judges = tuple(eligible_judges)

    def scoped(screened, passed_pairs, resamples_n, seed_n):
        reports = []
        reports.append({"name": "no_gate", **_per_thousand_interval(screened, (), resamples_n, seed_n)})
        for judge in saved_judges:
            reports.append({"name": judge, **_per_thousand_interval(screened, (judge,), resamples_n, seed_n)})
        for code in CODES:
            subset = [row for row in screened if (code.split(":", 1)[1], row["template"]) in passed_pairs and code in row["accepts"]]
            reports.append({"name": code, **_per_thousand_interval(subset, (code,), resamples_n, seed_n)})
            for judge in saved_judges:
                both = [row for row in subset if judge in row["accepts"]]
                reports.append({"name": f"{judge}_then_{code}", **_per_thousand_interval(both, (judge, code), resamples_n, seed_n)})
                reports.append({"name": f"{code}_then_{judge}", **_per_thousand_interval(both, (code, judge), resamples_n, seed_n)})
        return reports

    cascades = scoped(screened_rows, passed, resamples, seed)
    primary = {
        "evidence": EVIDENCE,
        "assumptions": ASSUMPTIONS,
        "A1": a1,
        "A2": {"rates": rate_block(judged, [*T2C_JUDGES, *CODES]), "dev_eligibility": eligibility},
        "A3": panels,
        "A4": {"cascades": cascades},
        "bootstrap_resamples": resamples,
        "bootstrap_seed": seed,
    }
    breakdown = {"by_template": by_template, "by_reason": by_reason}
    coverage = coverage_report(root)
    sheet = oracle_sheet_rows(root, seed)
    result_dir = root / "v2" / "results"
    (result_dir / "t2c_primary.json").write_text(json.dumps(primary, indent=2) + "\n", encoding="utf-8")
    (result_dir / "t2c_breakdown.json").write_text(json.dumps(breakdown, indent=2) + "\n", encoding="utf-8")
    (result_dir / "t2c_coverage.json").write_text(json.dumps(coverage, indent=2) + "\n", encoding="utf-8")
    (result_dir / "t2c_summary.md").write_text(t2c_summary_text(primary, breakdown, coverage), encoding="utf-8")
    with (result_dir / "oracle_check_sheet.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["world_seed", "template", "actor", "packet", "human_label"])
        writer.writeheader()
        writer.writerows(sheet)
    return primary


def write_report(root: Path, resamples: int | None = None) -> dict:
    report = build_report(root, resamples=resamples)
    result = root / "v2" / "results" / "t2b_corrected.json"
    summary = root / "v2" / "results" / "t2b_corrected_summary.md"
    result.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary.write_text(summary_text(report), encoding="utf-8")
    return report
