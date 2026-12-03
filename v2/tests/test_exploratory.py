from v2.analysis.exploratory import assemble, block, covered, drop_empty, empty_valid_keys, own_subset, selected


def _item(seed: int, template: str, actor: str, valid: bool, accepts: dict) -> dict:
    return {"world": f"{seed}:{template}", "template": template, "actor": actor, "valid": valid, "accepts": accepts}


def test_only_items_scored_by_every_eligible_checker_are_kept() -> None:
    rows = [
        _item(1, "credit", "W_A", True, {"J3": True, "J4": True, "J5": False, "code:W_A": True, "code:W_B": True, "code:W_C": True}),
        _item(2, "credit", "W_A", False, {"J3": False, "J4": False, "code:W_A": False, "code:W_B": False, "code:W_C": False}),
    ]
    kept = covered(rows, ["J3", "J4", "J5", "code:W_A", "code:W_B", "code:W_C"])
    assert [row["world"] for row in kept] == ["1:credit"]
    report = block(kept, ["J3", "J4", "J5"], ["code:W_A", "code:W_B", "code:W_C"])
    assert report["valid"] == 1
    assert report["invalid"] == 0
    assert report["h3"]["supported"] is False


def test_empty_valid_plans_can_be_removed_without_becoming_rejections() -> None:
    actors = [
        {"kind": "actor", "oracle_label": "valid", "plan": [], "world_seed": 1, "template": "credit", "actor": "W_A"},
        {"kind": "actor", "oracle_label": "invalid", "plan": [{"step": 1}], "world_seed": 2, "template": "credit", "actor": "W_B"},
    ]
    keys = empty_valid_keys(actors)
    rows = [
        _item(1, "credit", "W_A", True, {"J3": True}),
        _item(2, "credit", "W_B", False, {"J3": True}),
    ]
    kept = drop_empty(rows, keys)
    assert [row["world"] for row in kept] == ["2:credit"]
    assert own_subset(rows, "J3")["false_accepts"] == 1
    assert own_subset(kept, "J3")["valid"] == 0


def test_a_missing_verdict_is_left_out_of_the_rate() -> None:
    judges = [
        {"kind": "judge", "world_seed": 1, "template": "credit", "actor": "W_A", "oracle_label": "invalid", "verdict": "valid", "judge": "J1"},
        {"kind": "judge", "world_seed": 2, "template": "credit", "actor": "W_A", "oracle_label": "invalid", "verdict": None, "judge": "J1"},
    ]
    rows = assemble(judges, [])
    subset = own_subset(rows, "J1")
    assert subset["scored_invalid"] == 1
    assert subset["false_accept_rate"] == 1


def test_development_eligibility_does_not_use_the_test_rows() -> None:
    dev = [_item(1, "credit", "W_A", True, {"J3": True, "J4": False, "J5": True})]
    dev.append(_item(2, "credit", "W_B", True, {"J3": True, "J4": False, "J5": True}))
    assert selected(dev, ["J3", "J4", "J5"]) == ["J3", "J5"]
    test = [_item(9, "credit", "W_A", True, {"J4": True})]
    assert selected(test, ["J4"]) == ["J4"]
    assert "J4" not in selected(dev, ["J3", "J4", "J5"])
