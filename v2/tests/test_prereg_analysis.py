from pathlib import Path

from v2.analysis.prereg_analysis import (
    ELIGIBILITY,
    bootstrap_h3,
    eligible,
    excess_false_accept,
    holm,
    pilot_judge_rows,
)


def _row(world: str, valid: bool, accepts: dict) -> dict:
    return {"world": world, "valid": valid, "accepts": accepts}


def test_excess_false_accept_is_zero_when_the_pair_is_independent() -> None:
    rows = [
        _row("w1", False, {"J1": True, "J2": True}),
        _row("w1", False, {"J1": True, "J2": False}),
        _row("w2", False, {"J1": False, "J2": True}),
        _row("w2", False, {"J1": False, "J2": False}),
    ]
    assert excess_false_accept(rows, "J1", "J2") == 0.0


def test_h3_contrast_is_negative_when_cross_kind_pairs_share_fewer_false_accepts() -> None:
    rows = []
    for world, invalid_flag in (("w1", True), ("w2", False), ("w3", True)):
        rows.append(_row(world, True, {"J1": True, "J2": True, "C1": True, "C2": True}))
        rows.append(_row(world, False, {"J1": invalid_flag, "J2": invalid_flag, "C1": not invalid_flag, "C2": not invalid_flag}))
    assert eligible(rows, "C1", ELIGIBILITY)
    point = bootstrap_h3(rows, ["J1", "J2"], ["C1", "C2"], 40, 20261123)
    assert point["status"] == "estimated"
    assert point["contrast"] < 0
    assert point["interval"] is not None


def test_h3_is_not_run_without_two_eligible_code_verifiers() -> None:
    rows = [_row("w1", True, {"J1": True, "C1": False}), _row("w1", False, {"J1": True, "C1": False})]
    assert bootstrap_h3(rows, ["J1"], ["C1"], 10, 1)["status"] == "not_run"


def test_holm_does_not_lower_a_larger_p_value() -> None:
    adjusted = holm([0.01, 0.04])
    assert adjusted[0] <= adjusted[1]
    assert adjusted[1] <= 1


def test_the_pilot_judge_table_loads_and_does_not_estimate_h3() -> None:
    path = Path(__file__).resolve().parents[1] / "data" / "dev" / "t2b_pilot.jsonl"
    rows = pilot_judge_rows(path, 20261124)
    assert rows
    assert bootstrap_h3(rows, ["J1", "J2", "J3", "J4"], [], 20, 20261123)["status"] == "not_run"
