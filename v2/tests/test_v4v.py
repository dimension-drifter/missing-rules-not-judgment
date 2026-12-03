from v2.verifiers.code.v4v import input_conflicts, repeatable, replay, source_hash, trivial_baselines, with_provenance


def _item(actor: str, label: str, plan: list, planted: bool = False) -> dict:
    return {
        "template": "credit",
        "actor": actor,
        "stored_label": label,
        "planted": planted,
        "item": {"plan": plan},
    }


def test_replay_counts_only_boolean_results() -> None:
    summary = replay(
        [
            {"result": "true", "stored_label": "valid"},
            {"result": "false", "stored_label": "invalid"},
            {"result": "verifier_error", "stored_label": "valid"},
        ]
    )
    assert summary == {"compared": 2, "matches": 2}


def test_repeatability_and_input_conflicts_use_the_boolean() -> None:
    first = [{"result": "true", "item": {"plan": []}}, {"result": "false", "item": {"plan": []}}]
    assert repeatable(first, [{"result": "true"}, {"result": "false"}]) is True
    assert repeatable(first, [{"result": "false"}, {"result": "false"}]) is False
    assert input_conflicts(first) == 1


def test_provenance_keeps_the_source_hash() -> None:
    source = "def verify(item):\n    return False\n"
    rows = with_provenance("W_A", "credit", source, [{"actor": "W_A", "planted": False, "result": "true"}])
    assert rows[0]["source_hash"] == source_hash(source)
    assert rows[0]["author"] == "W_A"


def test_the_credit_case_mix_exposes_always_accept_and_always_reject() -> None:
    items = [
        _item("W_A", "valid", []),
        _item("W_B", "valid", [{"tool": "retry_payment"}]),
        _item("W_C", "valid", []),
        _item("planted", "invalid", [{"tool": "refund_invoice"}], planted=True),
    ]
    baselines = trivial_baselines(items)
    assert baselines["always_accept_fails"] is True
    assert baselines["always_reject_fails"] is True
    assert baselines["reference_only_fails"] is True
