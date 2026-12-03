from v2.harness.score_t2 import latest_sources, score_rows
from v2.worlds.t2 import stored_label_key


def test_each_labeled_plan_is_scored_by_every_author_for_its_template() -> None:
    key = stored_label_key()
    actors = [
        {"kind": "actor", "world_seed": 1, "template": "credit", "actor": "W_A", "plan": [], key: "valid"},
        {"kind": "actor", "world_seed": 1, "template": "credit", "actor": "W_OR", "plan": None, key: None},
    ]
    sources = {("W_A", "credit"): "def verify(item):\n    return True\n", ("W_B", "duplicate"): "def verify(item):\n    return False\n"}
    seen = []
    outcomes = score_rows(actors, sources, lambda source, item: seen.append(source) or "true")
    assert len(outcomes) == 1
    assert outcomes[0]["author"] == "W_A"
    assert outcomes[0]["result"] == "true"
    assert len(seen) == 1


def test_a_later_source_replaces_an_earlier_one() -> None:
    rows = [
        {"author": "W_A", "template": "credit", "source": "first"},
        {"author": "W_A", "template": "credit", "source": "second"},
    ]
    assert latest_sources(rows)[("W_A", "credit")] == "second"
