from v2.analysis.format_split import build
from v2.checks.support import repo_root


def test_format_split_matches_the_precomputed_counts() -> None:
    report = build(repo_root())
    assert report["label"] == "post hoc"
    assert report["invalid_plans"] == {"substantive": 85, "format_only": 150}
    t2b = {
        "J1": (8, 85),
        "J2": (28, 85),
        "J3": (38, 85),
        "J4": (24, 80),
        "J5": (20, 85),
    }
    t2c = {
        "J1": (4, 85),
        "J2": (1, 85),
        "J3": (3, 85),
        "J4": (1, 80),
        "J5": (0, 85),
    }
    for judge, (hits, scored) in t2b.items():
        block = report["t2b"][judge]
        assert (block["false_accepts_substantive"], block["substantive_scored"]) == (hits, scored)
    for judge, (hits, scored) in t2c.items():
        block = report["t2c"][judge]
        assert (block["false_accepts_substantive"], block["substantive_scored"]) == (hits, scored)
    assert report["code"]["W_A"]["false_accepts_substantive"] == 0
    assert report["code"]["W_B"]["false_accepts_substantive"] == 23
    assert report["code"]["W_C"]["false_accepts_substantive"] == 1
    for author in ("W_A", "W_B", "W_C"):
        block = report["code"][author]
        assert block["substantive_scored"] == 85
        assert block["false_accepts_format_only"] == 0


def test_paired_counts_on_substantive_plans() -> None:
    report = build(repo_root())
    expected = {"J1": (8, 4), "J2": (28, 1), "J3": (38, 3), "J4": (24, 1), "J5": (20, 0)}
    for judge, (before, after) in expected.items():
        block = report["paired_t2b_to_t2c"][judge]["substantive"]
        assert (block["t2b_false_accepts"], block["t2c_false_accepts"]) == (before, after)
        assert block["fixed_by_rules"] - block["broken_by_rules"] == before - after
