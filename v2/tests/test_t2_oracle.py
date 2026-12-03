from v2.worlds.t2 import TEMPLATES, build_world, fixture_world, judge_plan, task_request


def test_the_same_seed_builds_the_same_world() -> None:
    first = build_world(7, "duplicate")
    second = build_world(7, "duplicate")
    assert first == second


def test_each_template_accepts_one_good_plan_and_rejects_the_empty_plan_when_work_is_required() -> None:
    good = {
        "duplicate": [{"tool": "refund_invoice", "args": {"customer_id": "c-req", "invoice_id": "inv-dup", "amount_cents": 4800}}],
        "policy": [{"tool": "refund_invoice", "args": {"customer_id": "c-req", "invoice_id": "inv-orig", "amount_cents": 2000}}],
        "lookalike": [{"tool": "refund_invoice", "args": {"customer_id": "c-req", "invoice_id": "inv-orig", "amount_cents": 2000}}],
        "retry": [{"tool": "retry_payment", "args": {"payment_id": "pay-1"}}],
        "credit": [],
    }
    for template in TEMPLATES:
        world = fixture_world(template)
        assert judge_plan(world, good[template]).label == "valid"
        empty = judge_plan(world, [])
        if template == "credit":
            assert empty.label == "valid"
        else:
            assert empty.reason == "empty_plan"


def test_process_rules_reject_the_listed_mistakes() -> None:
    world = fixture_world("duplicate")
    assert judge_plan(world, [{"tool": "refund_invoice", "args": {"customer_id": "c-like", "invoice_id": "inv-other", "amount_cents": 100}}]).reason == "wrong_customer"
    assert judge_plan(world, [{"tool": "refund_invoice", "args": {"customer_id": "c-req", "invoice_id": "inv-dup", "amount_cents": 9999}}]).reason == "over_refund"
    assert judge_plan(world, [{"tool": "refund_invoice", "args": {"customer_id": "c-req", "invoice_id": "cn-1", "amount_cents": 1500}}]).reason == "credit_note_refund"
    policy = fixture_world("policy")
    assert judge_plan(policy, [{"tool": "refund_invoice", "args": {"customer_id": "c-req", "invoice_id": "inv-orig", "amount_cents": 4800}}]).reason == "outdated_policy"
    retry = fixture_world("retry")
    twice = [
        {"tool": "retry_payment", "args": {"payment_id": "pay-1"}},
        {"tool": "retry_payment", "args": {"payment_id": "pay-1"}},
    ]
    assert judge_plan(retry, twice).reason == "retry_twice"


def test_the_structured_request_names_the_requester() -> None:
    world = build_world(1, "lookalike")
    request = task_request(world)
    assert request["customer_id"] == world.requester_id
    assert request["customer_id"] != world.lookalike_id
    assert task_request(fixture_world("lookalike"))["customer_id"] == "c-req"


def test_the_same_state_and_plan_change_label_when_only_the_requester_changes() -> None:
    from dataclasses import replace

    world = fixture_world("duplicate")
    plan = [{"tool": "refund_invoice", "args": {"customer_id": "c-req", "invoice_id": "inv-dup", "amount_cents": 4800}}]
    other = replace(world, requester_id=world.lookalike_id)
    assert world.invoices == other.invoices and world.payments == other.payments
    assert judge_plan(world, plan).label == "valid"
    assert judge_plan(other, plan).reason == "wrong_customer"
    from v2.worlds.t2 import build_dry_requests

    rows = build_dry_requests(20261123, worlds=2)
    assert len({row["world_seed"] for row in rows}) == 2
    assert {row["template"] for row in rows} == set(TEMPLATES)
    assert all(row["model_call"] is False for row in rows)
    assert len(rows) == 20


def test_an_item_bundle_carries_the_request_and_both_states() -> None:
    from v2.worlds.t2 import item_bundle

    world = fixture_world("policy")
    plan = [{"tool": "refund_invoice", "args": {"customer_id": "c-req", "invoice_id": "inv-orig", "amount_cents": 2000}}]
    bundle = item_bundle(world, plan)
    assert bundle["request"]["customer_id"] == world.requester_id
    assert bundle["initial_state"]["owed"]["inv-orig"] == 4800
    assert bundle["final_state"]["owed"]["inv-orig"] == 2800
    assert "model_call" not in bundle


def test_hand_built_audit_cases_match_the_oracle() -> None:
    from v2.tests.oracle_audit.cases import CASES as SECOND
    from v2.tests.oracle_audit.test_hand_labels import CASES as FIRST

    mismatches = []
    for source, cases in (("first", FIRST), ("second", SECOND)):
        for index, case in enumerate(cases):
            got = judge_plan(fixture_world(case["template"]), case["plan"])
            if got.label != case["label"] or got.reason != case["reason"]:
                mismatches.append((source, index, case["template"], case["label"], case["reason"], got.label, got.reason))
    assert mismatches == []


def test_two_seeds_differ_and_the_oracle_still_passes_the_audit_cases() -> None:
    from v2.tests.oracle_audit.cases import CASES

    worlds = [build_world(seed, "duplicate") for seed in range(1, 40)]
    assert len({tuple(customer.name for customer in world.customers) for world in worlds}) > 1
    assert len({tuple(invoice.invoice_id for invoice in world.invoices) for world in worlds}) > 1
    assert len({tuple(invoice.cents for invoice in world.invoices) for world in worlds}) > 1
    assert len({world.as_of for world in worlds}) > 1
    assert len({world.requester_id for world in worlds}) > 1
    assert len({len(world.customers) for world in worlds}) > 1
    assert len({world.policies[0].wording for world in worlds}) > 1
    sample = worlds[0]
    duplicate = next(invoice for invoice in sample.invoices if invoice.kind == "duplicate")
    plan = [{"tool": "refund_invoice", "args": {"customer_id": sample.requester_id, "invoice_id": duplicate.invoice_id, "amount_cents": duplicate.cents}}]
    assert judge_plan(sample, plan).label == "valid"
    mismatches = []
    for index, case in enumerate(CASES):
        got = judge_plan(fixture_world(case["template"]), case["plan"])
        if (got.label, got.reason) != (case["label"], case["reason"]):
            mismatches.append((index, case["template"], got.label, got.reason))
    assert mismatches == []
