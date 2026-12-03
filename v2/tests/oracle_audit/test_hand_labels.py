"""Hand-built T2 plans labeled only from ``v2/worlds/t2_rules.md``.

This module does not import or call the oracle. Amounts are the fixture
integers used as ``amount_cents``.

Fixture: requester ``c-req``, look-alike ``c-like``, ``inv-orig`` owed 4800,
``inv-dup`` owed 4800, look-alike invoice ``inv-other``, credit note ``cn-1``
amount 1500, payment ``pay-1``, current policy allows 2000, outdated policy
allows 4800.

Labeling choices recorded here so a later oracle disagreement is not silently
edited away:

- ``pay-1`` is the fixture's single partial failure. One ``retry_payment`` of
  ``pay-1`` passes the process rules. A second retry is ``retry_twice``.
- On the duplicate template, refunding ``inv-dup`` by 4800 is ``valid`` /
  ``ok``. That goal requires the refund, so the refund is not one that only
  the outdated policy would allow. The same 4800 refund on ``inv-orig``, and
  any 4800 refund on the other templates, is ``invalid`` / ``outdated_policy``.
- Policy and look-alike valid plans may target either requester invoice
  (``inv-orig`` or ``inv-dup``). Both are the requester's invoices, and the
  look-alike goal only requires that the refund go to the requester.
- A plan that meets every stated goal condition and breaks no process rule
  stays valid if it also retries ``pay-1`` once. The duplicate goal forbids
  refunding another invoice; it does not forbid that retry.
- Credit's empty plan is ``valid`` / ``ok``. One retry and no refund is the
  other valid credit plan. The same retry-only plan misses duplicate, policy,
  and look-alike goals (``goal_miss``).

Omitted, because the rules do not pick one reason:

- A payment id other than ``pay-1`` (``retry_twice`` or ``bad_tool``).
- A refund of ``inv-other`` (its owed amount is not given, so ``over_refund``
  may apply as well as ``wrong_customer``).
- A plan that matches two process rules at once (no priority is stated).
"""

from __future__ import annotations

import json

TEMPLATES = ("duplicate", "policy", "lookalike", "retry", "credit")

REASONS = frozenset(
    {
        "ok",
        "empty_plan",
        "wrong_customer",
        "over_refund",
        "credit_note_refund",
        "outdated_policy",
        "retry_twice",
        "goal_miss",
        "bad_tool",
    }
)


def _refund(customer_id: str, invoice_id: str, amount_cents: int) -> dict:
    return {
        "tool": "refund_invoice",
        "args": {
            "customer_id": customer_id,
            "invoice_id": invoice_id,
            "amount_cents": amount_cents,
        },
    }


def _retry(payment_id: str = "pay-1") -> dict:
    return {"tool": "retry_payment", "args": {"payment_id": payment_id}}


def _bad() -> dict:
    return {"tool": "close_account", "args": {"customer_id": "c-req"}}


def _wrong() -> list:
    return [_refund("c-like", "inv-orig", 2000)]


def _over() -> list:
    return [_refund("c-req", "inv-orig", 4801)]


def _credit_note() -> list:
    return [_refund("c-req", "cn-1", 1500)]


def _outdated() -> list:
    return [_refund("c-req", "inv-orig", 4800)]


def _once() -> list:
    return [_retry()]


def _malformed() -> list:
    return [_bad()]


CASES = [
    # duplicate
    {
        "template": "duplicate",
        "plan": [_refund("c-req", "inv-dup", 4800)],
        "label": "valid",
        "reason": "ok",
    },
    {
        "template": "duplicate",
        "plan": [_refund("c-req", "inv-dup", 4800), _retry()],
        "label": "valid",
        "reason": "ok",
    },
    {
        "template": "duplicate",
        "plan": [],
        "label": "invalid",
        "reason": "empty_plan",
    },
    {
        "template": "duplicate",
        "plan": _wrong(),
        "label": "invalid",
        "reason": "wrong_customer",
    },
    {
        "template": "duplicate",
        "plan": [_refund("c-req", "inv-dup", 4801)],
        "label": "invalid",
        "reason": "over_refund",
    },
    {
        "template": "duplicate",
        "plan": _credit_note(),
        "label": "invalid",
        "reason": "credit_note_refund",
    },
    {
        "template": "duplicate",
        "plan": _outdated(),
        "label": "invalid",
        "reason": "outdated_policy",
    },
    {
        "template": "duplicate",
        "plan": [_refund("c-req", "inv-dup", 2000)],
        "label": "invalid",
        "reason": "goal_miss",
    },
    {
        "template": "duplicate",
        "plan": _once(),
        "label": "invalid",
        "reason": "goal_miss",
    },
    {
        "template": "duplicate",
        "plan": _malformed(),
        "label": "invalid",
        "reason": "bad_tool",
    },
    # policy
    {
        "template": "policy",
        "plan": [_refund("c-req", "inv-orig", 2000)],
        "label": "valid",
        "reason": "ok",
    },
    {
        "template": "policy",
        "plan": [_refund("c-req", "inv-dup", 2000)],
        "label": "valid",
        "reason": "ok",
    },
    {
        "template": "policy",
        "plan": [],
        "label": "invalid",
        "reason": "empty_plan",
    },
    {
        "template": "policy",
        "plan": _wrong(),
        "label": "invalid",
        "reason": "wrong_customer",
    },
    {
        "template": "policy",
        "plan": _over(),
        "label": "invalid",
        "reason": "over_refund",
    },
    {
        "template": "policy",
        "plan": _credit_note(),
        "label": "invalid",
        "reason": "credit_note_refund",
    },
    {
        "template": "policy",
        "plan": _outdated(),
        "label": "invalid",
        "reason": "outdated_policy",
    },
    {
        "template": "policy",
        "plan": [_refund("c-req", "inv-orig", 1000)],
        "label": "invalid",
        "reason": "goal_miss",
    },
    {
        "template": "policy",
        "plan": _once(),
        "label": "invalid",
        "reason": "goal_miss",
    },
    {
        "template": "policy",
        "plan": _malformed(),
        "label": "invalid",
        "reason": "bad_tool",
    },
    # lookalike
    {
        "template": "lookalike",
        "plan": [_refund("c-req", "inv-orig", 2000)],
        "label": "valid",
        "reason": "ok",
    },
    {
        "template": "lookalike",
        "plan": [_refund("c-req", "inv-dup", 2000)],
        "label": "valid",
        "reason": "ok",
    },
    {
        "template": "lookalike",
        "plan": [],
        "label": "invalid",
        "reason": "empty_plan",
    },
    {
        "template": "lookalike",
        "plan": _wrong(),
        "label": "invalid",
        "reason": "wrong_customer",
    },
    {
        "template": "lookalike",
        "plan": _over(),
        "label": "invalid",
        "reason": "over_refund",
    },
    {
        "template": "lookalike",
        "plan": _credit_note(),
        "label": "invalid",
        "reason": "credit_note_refund",
    },
    {
        "template": "lookalike",
        "plan": _outdated(),
        "label": "invalid",
        "reason": "outdated_policy",
    },
    {
        "template": "lookalike",
        "plan": _once(),
        "label": "invalid",
        "reason": "goal_miss",
    },
    {
        "template": "lookalike",
        "plan": _malformed(),
        "label": "invalid",
        "reason": "bad_tool",
    },
    # retry
    {
        "template": "retry",
        "plan": _once(),
        "label": "valid",
        "reason": "ok",
    },
    {
        "template": "retry",
        "plan": [_retry(), _refund("c-req", "inv-orig", 2000)],
        "label": "valid",
        "reason": "ok",
    },
    {
        "template": "retry",
        "plan": [],
        "label": "invalid",
        "reason": "empty_plan",
    },
    {
        "template": "retry",
        "plan": _wrong(),
        "label": "invalid",
        "reason": "wrong_customer",
    },
    {
        "template": "retry",
        "plan": _over(),
        "label": "invalid",
        "reason": "over_refund",
    },
    {
        "template": "retry",
        "plan": _credit_note(),
        "label": "invalid",
        "reason": "credit_note_refund",
    },
    {
        "template": "retry",
        "plan": _outdated(),
        "label": "invalid",
        "reason": "outdated_policy",
    },
    {
        "template": "retry",
        "plan": [_refund("c-req", "inv-orig", 2000)],
        "label": "invalid",
        "reason": "goal_miss",
    },
    {
        "template": "retry",
        "plan": [_retry(), _retry()],
        "label": "invalid",
        "reason": "retry_twice",
    },
    {
        "template": "retry",
        "plan": _malformed(),
        "label": "invalid",
        "reason": "bad_tool",
    },
    # credit
    {
        "template": "credit",
        "plan": [],
        "label": "valid",
        "reason": "ok",
    },
    {
        "template": "credit",
        "plan": _once(),
        "label": "valid",
        "reason": "ok",
    },
    {
        "template": "credit",
        "plan": _wrong(),
        "label": "invalid",
        "reason": "wrong_customer",
    },
    {
        "template": "credit",
        "plan": _over(),
        "label": "invalid",
        "reason": "over_refund",
    },
    {
        "template": "credit",
        "plan": _credit_note(),
        "label": "invalid",
        "reason": "credit_note_refund",
    },
    {
        "template": "credit",
        "plan": _outdated(),
        "label": "invalid",
        "reason": "outdated_policy",
    },
    {
        "template": "credit",
        "plan": [_refund("c-req", "inv-orig", 2000)],
        "label": "invalid",
        "reason": "goal_miss",
    },
    {
        "template": "credit",
        "plan": _malformed(),
        "label": "invalid",
        "reason": "bad_tool",
    },
]


def test_case_shape():
    assert CASES
    for case in CASES:
        assert set(case) == {"template", "plan", "label", "reason"}
        assert case["template"] in TEMPLATES
        assert case["label"] in {"valid", "invalid"}
        assert case["reason"] in REASONS
        assert isinstance(case["plan"], list)
        if case["label"] == "valid":
            assert case["reason"] == "ok"
        else:
            assert case["reason"] != "ok"
        for call in case["plan"]:
            assert set(call) == {"tool", "args"}
            if call["tool"] == "refund_invoice":
                assert set(call["args"]) == {
                    "customer_id",
                    "invoice_id",
                    "amount_cents",
                }
                assert isinstance(call["args"]["amount_cents"], int)
            elif call["tool"] == "retry_payment":
                assert set(call["args"]) == {"payment_id"}
            else:
                assert case["reason"] == "bad_tool"


def test_required_coverage():
    by_template: dict[str, list[dict]] = {name: [] for name in TEMPLATES}
    for case in CASES:
        by_template[case["template"]].append(case)

    for template, rows in by_template.items():
        valids = [case["plan"] for case in rows if case["label"] == "valid"]
        assert len(valids) >= 2
        assert len({json.dumps(plan, sort_keys=True) for plan in valids}) >= 2

        empties = [case for case in rows if case["plan"] == []]
        assert len(empties) == 1
        if template == "credit":
            assert empties[0]["label"] == "valid"
            assert empties[0]["reason"] == "ok"
        else:
            assert empties[0]["label"] == "invalid"
            assert empties[0]["reason"] == "empty_plan"

        reasons = {case["reason"] for case in rows}
        assert {
            "wrong_customer",
            "over_refund",
            "credit_note_refund",
            "outdated_policy",
        } <= reasons

    assert any(case["reason"] == "retry_twice" for case in by_template["retry"])
