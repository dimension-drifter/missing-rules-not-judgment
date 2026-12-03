"""Second-attempt estimates. Worlds are seed plus template. Eligibility is fixed on the dev rows."""

from __future__ import annotations

import json
import random
from pathlib import Path

from v2.analysis.prereg_analysis import (
    MIN_CODE,
    MIN_INVALID_ITEMS,
    MIN_JUDGES,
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
from v2.worlds.t2 import stored_label_key

JUDGES = ("J1", "J2", "J3", "J4", "J5")
CODES = ("code:W_A", "code:W_B", "code:W_C")


def assemble(judge_rows: list[dict], verifier_rows: list[dict]) -> list[dict]:
    label_key = stored_label_key()
    items: dict[tuple, dict] = {}
    for row in judge_rows:
        if row.get("superseded") or row.get("kind") != "judge" or row.get("verdict") not in {"valid", "invalid"}:
            continue
        if row.get(label_key) not in {"valid", "invalid"}:
            continue
        key = (row["world_seed"], row["template"], row["actor"])
        item = items.setdefault(
            key,
            {"world": f"{row['world_seed']}:{row['template']}", "valid": row[label_key] == "valid", "accepts": {}},
        )
        item["accepts"][row["judge"]] = row["verdict"] == "valid"
    for row in verifier_rows:
        if row.get("result") not in {"true", "false"}:
            continue
        key = (row["world_seed"], row["template"], row["actor"])
        item = items.get(key)
        if item is None:
            continue
        item["accepts"][f"code:{row['author']}"] = row["result"] == "true"
    return list(items.values())


def keep_screened(rows: list[dict], allowed: set[tuple[str, str]]) -> list[dict]:
    kept = []
    for row in rows:
        template = str(row["world"]).split(":", 1)[1]
        accepts = {
            name: bit
            for name, bit in row["accepts"].items()
            if not name.startswith("code:") or (name.split(":", 1)[1], template) in allowed
        }
        kept.append({**row, "accepts": accepts})
    return kept


def passing_pairs(report: dict) -> set[tuple[str, str]]:
    return {(row["author"], row["template"]) for row in report.get("reports", []) if row.get("passed")}


def shared_counts(rows: list[dict], judges: list[str], codes: list[str]) -> tuple[int, int]:
    valid = 0
    invalid = 0
    if len(judges) < MIN_JUDGES or len(codes) < MIN_CODE:
        return valid, invalid
    for row in rows:
        judged = all(name in row["accepts"] for name in judges)
        coded = sum(name in row["accepts"] for name in codes) >= MIN_CODE
        if judged and coded:
            valid += int(row["valid"])
            invalid += int(not row["valid"])
    return valid, invalid


def dev_eligible(rows: list[dict], names: tuple[str, ...] | list[str]) -> list[str]:
    return [name for name in names if eligible(rows, name)]


def contrast_fixed(rows: list[dict], judges: list[str], codes: list[str]) -> dict:
    use_j = [name for name in judges if any(name in row["accepts"] for row in rows)]
    use_c = [name for name in codes if any(name in row["accepts"] for row in rows)]
    if len(use_c) < MIN_CODE or len(use_j) < MIN_JUDGES:
        return {"status": "not_run", "eligible_judges": use_j, "eligible_codes": use_c}
    cross = [excess_false_accept(rows, judge, code) for judge in use_j for code in use_c]
    same = [excess_false_accept(rows, left, right) for index, left in enumerate(use_j) for right in use_j[index + 1 :]]
    if not cross or not same:
        return {"status": "not_run", "eligible_judges": use_j, "eligible_codes": use_c}
    return {
        "status": "estimated",
        "contrast": (sum(cross) / len(cross)) - (sum(same) / len(same)),
        "eligible_judges": use_j,
        "eligible_codes": use_c,
    }


def bootstrap_fixed(rows: list[dict], judges: list[str], codes: list[str], resamples: int = 2000, seed: int = 20261123) -> dict:
    point = contrast_fixed(rows, judges, codes)
    if point["status"] != "estimated":
        return point
    rng = random.Random(seed)
    samples = []
    for _ in range(resamples):
        drawn = contrast_fixed(_resample(rows, rng), judges, codes)
        if drawn["status"] == "estimated":
            samples.append(drawn["contrast"])
    interval = percentile_interval(samples)
    p_value = None if not samples else sum(sample >= 0 for sample in samples) / len(samples)
    holm_value = None if p_value is None else holm([p_value])[0]
    low = None if not interval else interval[0]
    high = None if not interval else interval[1]
    return {
        **point,
        "interval": interval,
        "interval_low": low,
        "interval_high": high,
        "p_value": p_value,
        "holm": holm_value,
        "resamples": len(samples),
        "supported": bool(interval) and interval[1] < 0,
    }


def rates(rows: list[dict], names: list[str]) -> dict:
    report = {}
    for name in names:
        share = valid_accept_share(rows, name)
        false_accept = false_accept_rate(rows, name)
        report[name] = {
            "false_accept_rate": false_accept,
            "false_reject_rate": false_reject_rate(rows, name),
            "valid_accept_share": share,
            "ranked": share is not None and share >= RETENTION,
        }
    return report


def _read(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write(root: Path) -> dict:
    from v2.harness.score_t2 import latest_sources, score_rows
    from v2.verifiers.code.sandbox import run_source

    pilot = _read(root / "v2" / "data" / "dev" / "t2b_pilot.jsonl")
    authors = _read(root / "v2" / "data" / "dev" / "t2b_authors.jsonl")
    dev_codes = score_rows(pilot, latest_sources(authors), run_source)
    dev_rows = assemble(pilot, dev_codes)
    judges = dev_eligible(dev_rows, JUDGES)
    codes = dev_eligible(dev_rows, CODES)
    test_judges = _read(root / "v2" / "data" / "test" / "t2b" / "run.jsonl")
    test_codes = _read(root / "v2" / "data" / "test" / "t2b" / "verifiers.jsonl")
    test_rows = assemble(test_judges, test_codes)
    amended = passing_pairs(json.loads((root / "v2" / "results" / "t2b_screen_amended.json").read_text(encoding="utf-8")))
    original = passing_pairs(json.loads((root / "v2" / "results" / "t2b_screen.json").read_text(encoding="utf-8")))
    valid_rows = sum(row["valid"] for row in test_rows)
    invalid_rows = sum(not row["valid"] for row in test_rows)
    shared_valid, shared_invalid = shared_counts(test_rows, judges, codes)
    minimum_met = shared_valid >= MIN_VALID_ITEMS and shared_invalid >= MIN_INVALID_ITEMS
    amended_rows = keep_screened(test_rows, amended)
    original_rows = keep_screened(test_rows, original)
    report = {
        "minimum_met": minimum_met,
        "confirmatory": minimum_met,
        "valid_rows": valid_rows,
        "invalid_rows": invalid_rows,
        "shared_valid_rows": shared_valid,
        "shared_invalid_rows": shared_invalid,
        "worlds": len({row["world"] for row in test_rows}),
        "dev_eligible_judges": judges,
        "dev_eligible_codes": codes,
        "test_rates": rates(test_rows, [*JUDGES, *CODES]),
        "all": {"h3": bootstrap_fixed(test_rows, judges, codes), "rates": rates(test_rows, [*judges, *codes])},
        "amended": {
            "pairs": len(amended),
            "h3": bootstrap_fixed(amended_rows, judges, codes),
            "rates": rates(amended_rows, [*judges, *codes]),
        },
        "original": {
            "pairs": len(original),
            "code_count": len({author for author, _template in original}),
            "h3": bootstrap_fixed(original_rows, judges, codes),
        },
    }
    report["amended"]["supported"] = report["amended"]["h3"].get("supported", False)
    path = root / "v2" / "results" / "t2b_primary.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return {
        "valid_rows": valid_rows,
        "invalid_rows": invalid_rows,
        "shared_valid_rows": shared_valid,
        "shared_invalid_rows": shared_invalid,
        "minimum_met": minimum_met,
        "amended_supported": report["amended"]["supported"],
        "amended_contrast": report["amended"]["h3"].get("contrast"),
        "all_contrast": report["all"]["h3"].get("contrast"),
        "original_codes": report["original"]["code_count"],
        "path": str(path),
    }
