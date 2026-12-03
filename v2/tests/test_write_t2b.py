from v2.analysis.write_t2b import assemble, contrast_fixed, keep_screened, shared_counts


def test_unique_seeds_stay_separate_and_a_superseded_judge_is_left_out() -> None:
    judges = [
        {"kind": "judge", "world_seed": 1, "template": "credit", "actor": "W_A", "judge": "J1", "verdict": "valid", "oracle_label": "valid"},
        {"kind": "judge", "world_seed": 2, "template": "credit", "actor": "W_A", "judge": "J1", "verdict": "invalid", "oracle_label": "invalid", "superseded": True},
        {"kind": "judge", "world_seed": 2, "template": "credit", "actor": "W_A", "judge": "J1", "verdict": "valid", "oracle_label": "invalid"},
    ]
    rows = assemble(judges, [])
    assert {row["world"] for row in rows} == {"1:credit", "2:credit"}
    second = next(row for row in rows if row["world"] == "2:credit")
    assert second["accepts"]["J1"] is True


def test_the_screen_filter_drops_a_template_the_author_failed() -> None:
    rows = [
        {"world": "1:credit", "valid": True, "accepts": {"J1": True, "code:W_A": True}},
        {"world": "1:retry", "valid": False, "accepts": {"J1": False, "code:W_A": True}},
    ]
    kept = keep_screened(rows, {("W_A", "credit")})
    assert "code:W_A" in kept[0]["accepts"]
    assert "code:W_A" not in kept[1]["accepts"]
    assert kept[1]["accepts"]["J1"] is False


def test_an_empty_screen_does_not_estimate() -> None:
    rows = keep_screened(
        [{"world": "1:credit", "valid": False, "accepts": {"J1": True, "J2": False, "J3": True, "code:W_A": True, "code:W_B": False}}],
        set(),
    )
    assert contrast_fixed(rows, ["J1", "J2", "J3"], ["code:W_A", "code:W_B"])["status"] == "not_run"


def test_the_shared_minimum_ignores_a_plan_missing_one_eligible_judge() -> None:
    rows = [
        {"world": "1:credit", "valid": True, "accepts": {"J1": True, "J2": True, "J3": True, "code:W_A": True, "code:W_B": True}},
        {"world": "2:credit", "valid": True, "accepts": {"J1": True, "code:W_A": True, "code:W_B": True, "code:W_C": True}},
        {"world": "3:credit", "valid": False, "accepts": {"J1": False, "J2": False, "J3": False, "code:W_A": False}},
    ]
    assert shared_counts(rows, ["J1", "J2", "J3"], ["code:W_A", "code:W_B", "code:W_C"]) == (1, 0)
