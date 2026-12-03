from v2.harness.run_t2b import TARGET_INVALID, TARGET_VALID, counts, schedule
from v2.worlds.t2 import TEMPLATES, build_world


def test_the_schedule_is_unique_worlds_from_the_locked_seed() -> None:
    rows = schedule(50, 10)
    assert rows == [(50, template) for template in TEMPLATES] + [(51, template) for template in TEMPLATES]
    assert len(set(rows)) == 10
    assert build_world(*rows[0]) != build_world(*rows[5])


def test_counts_stop_at_one_hundred_unique_labeled_plans() -> None:
    rows = []
    for index in range(TARGET_VALID):
        rows.append({"kind": "actor", "world_seed": index, "template": "credit", "actor": "W_A", "oracle_label": "valid"})
    for index in range(TARGET_INVALID):
        rows.append({"kind": "actor", "world_seed": index, "template": "policy", "actor": "W_A", "oracle_label": "invalid"})
    rows.append({"kind": "actor", "world_seed": 0, "template": "credit", "actor": "W_A", "oracle_label": "valid"})
    rows.append({"kind": "judge", "world_seed": 0, "template": "credit", "actor": "W_A", "oracle_label": "valid"})
    got = counts(rows)
    assert got["valid"] == TARGET_VALID
    assert got["invalid"] == TARGET_INVALID
    assert got["met"] is True
