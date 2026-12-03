from v2.harness.finish_j12 import missing_work, remaining


def test_existing_verdicts_are_not_sent_again() -> None:
    rows = [
        {"kind": "actor", "world_seed": 1, "template": "credit", "actor": "W_A", "oracle_label": "valid", "plan": []},
        {"kind": "actor", "world_seed": 2, "template": "credit", "actor": "W_B", "oracle_label": "invalid", "plan": [{"step": 1}]},
        {"kind": "judge", "world_seed": 1, "template": "credit", "actor": "W_A", "judge": "J1", "verdict": "valid"},
        {"kind": "judge", "world_seed": 1, "template": "credit", "actor": "W_A", "judge": "J2", "verdict": None, "error": "429"},
        {"kind": "judge", "world_seed": 2, "template": "credit", "actor": "W_B", "judge": "J1", "verdict": "invalid", "superseded": True},
    ]
    work = [(row["world_seed"], row["actor"], judge) for row, judge in missing_work(rows)]
    assert work == [(1, "W_A", "J2"), (2, "W_B", "J1"), (2, "W_B", "J2")]
    assert remaining(rows) == {"J1": 1, "J2": 2}
