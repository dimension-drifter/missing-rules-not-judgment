"""Confirmatory T2 statistics. Thresholds are the ones named before the test split."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Mapping, Sequence

ELIGIBILITY = 0.50
RETENTION = 0.90
MIN_VALID_ITEMS = 100
MIN_INVALID_ITEMS = 100
MIN_CODE = 2
MIN_JUDGES = 3


def _seen(rows: Sequence[Mapping], name: str, valid: bool) -> list[Mapping]:
    return [row for row in rows if row["valid"] is valid and name in row["accepts"]]


def false_accept_rate(rows: Sequence[Mapping], name: str) -> float | None:
    invalid = _seen(rows, name, False)
    if not invalid:
        return None
    return sum(bool(row["accepts"][name]) for row in invalid) / len(invalid)


def false_reject_rate(rows: Sequence[Mapping], name: str) -> float | None:
    valid = _seen(rows, name, True)
    if not valid:
        return None
    return sum(not bool(row["accepts"][name]) for row in valid) / len(valid)


def valid_accept_share(rows: Sequence[Mapping], name: str) -> float | None:
    valid = _seen(rows, name, True)
    if not valid:
        return None
    return sum(bool(row["accepts"][name]) for row in valid) / len(valid)


def eligible(rows: Sequence[Mapping], name: str, bar: float = ELIGIBILITY) -> bool:
    share = valid_accept_share(rows, name)
    return share is not None and share >= bar


def excess_false_accept(rows: Sequence[Mapping], left: str, right: str) -> float:
    invalid = [row for row in rows if not row["valid"] and left in row["accepts"] and right in row["accepts"]]
    if not invalid:
        return 0.0
    both = sum(bool(row["accepts"][left]) and bool(row["accepts"][right]) for row in invalid) / len(invalid)
    pa = sum(bool(row["accepts"][left]) for row in invalid) / len(invalid)
    pb = sum(bool(row["accepts"][right]) for row in invalid) / len(invalid)
    return both - pa * pb


def _resample(rows: Sequence[Mapping], rng: random.Random) -> list[dict]:
    worlds = sorted({row["world"] for row in rows})
    if not worlds:
        return []
    drawn = [rng.choice(worlds) for _ in worlds]
    chosen = set(drawn)
    return [row for row in rows if row["world"] in chosen]


def percentile_interval(samples: Sequence[float], low: float = 2.5, high: float = 97.5) -> list[float] | None:
    if not samples:
        return None
    ordered = sorted(samples)
    def pick(q: float) -> float:
        pos = (len(ordered) - 1) * q / 100
        lo = int(pos)
        hi = min(lo + 1, len(ordered) - 1)
        weight = pos - lo
        return ordered[lo] * (1 - weight) + ordered[hi] * weight
    return [pick(low), pick(high)]


def h3_contrast(rows: Sequence[Mapping], judges: Sequence[str], codes: Sequence[str]) -> dict:
    use_j = [name for name in judges if eligible(rows, name)]
    use_c = [name for name in codes if eligible(rows, name)]
    if len(use_c) < MIN_CODE:
        return {"status": "not_run", "eligible_judges": use_j, "eligible_codes": use_c}
    cross = [excess_false_accept(rows, judge, code) for judge in use_j for code in use_c]
    same = [excess_false_accept(rows, left, right) for i, left in enumerate(use_j) for right in use_j[i + 1 :]]
    if not cross or not same:
        return {"status": "not_run", "eligible_judges": use_j, "eligible_codes": use_c}
    return {
        "status": "estimated",
        "contrast": (sum(cross) / len(cross)) - (sum(same) / len(same)),
        "eligible_judges": use_j,
        "eligible_codes": use_c,
    }


def bootstrap_h3(rows: Sequence[Mapping], judges: Sequence[str], codes: Sequence[str], resamples: int, seed: int) -> dict:
    point = h3_contrast(rows, judges, codes)
    if point["status"] != "estimated":
        return point
    rng = random.Random(seed)
    samples = []
    for _ in range(resamples):
        drawn = h3_contrast(_resample(rows, rng), judges, codes)
        if drawn["status"] == "estimated":
            samples.append(drawn["contrast"])
    interval = percentile_interval(samples)
    p_value = None if not samples else sum(sample >= 0 for sample in samples) / len(samples)
    return {**point, "interval": interval, "p_value": p_value, "resamples": len(samples)}


def holm(p_values: Sequence[float]) -> list[float]:
    count = len(p_values)
    order = sorted(range(count), key=lambda index: p_values[index])
    adjusted = [0.0] * count
    running = 0.0
    for rank, index in enumerate(order):
        running = max(running, (count - rank) * p_values[index])
        adjusted[index] = min(1.0, running)
    return adjusted


def pilot_judge_rows(path: Path, seed: int = 20261123) -> list[dict]:
    raw = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    grouped: dict[tuple, dict] = {}
    for row in raw:
        if row.get("kind") != "judge" or row.get("world_seed") != seed or row.get("verdict") not in {"valid", "invalid"}:
            continue
        key = (row["world_seed"], row["template"], row["actor"])
        item = grouped.setdefault(
            key,
            {
                "world": f"{row['world_seed']}:{row['template']}",
                "valid": row.get("oracle_label") == "valid",
                "accepts": {},
            },
        )
        item["accepts"][row["judge"]] = row["verdict"] == "valid"
    return [item for item in grouped.values() if item["accepts"]]
