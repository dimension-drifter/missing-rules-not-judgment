"""Hand-built T2 plans. Labels come from ``v2/worlds/t2_rules.md`` only.

Fixture: requester ``c-req``, look-alike ``c-like``, ``inv-orig`` owed 4800,
``inv-dup`` owed 4800, ``inv-other``, credit note ``cn-1`` amount 1500,
payment ``pay-1``, current policy refund 2000, outdated policy refund 4800.

This module does not import or call the oracle.

Labeling choices a later disagreement should not silently overwrite:

- ``pay-1`` is the single partial failure. One ``retry_payment`` of ``pay-1``
  passes the process rules. A second retry is ``retry_twice``.
- On the duplicate template, refunding ``inv-dup`` by 4800 (in one call, or in
  parts that sum to 4800 and touch no other invoice) is ``valid`` / ``ok``.
  That goal requires the refund, so it is not a refund only the outdated
  policy would allow. The same 4800 on ``inv-orig``, and a 4800 refund on
  every other template, is ``invalid`` / ``outdated_policy``.
- Policy and look-alike valid plans may target either requester invoice.
  Both are owed 4800 and belong to the requester. The look-alike goal only
  requires that the refund go to the requester, at an amount the current
  policy allows.
- A plan that already meets the stated goal and breaks no process rule stays
  valid if it also retries ``pay-1`` once. The duplicate goal forbids
  refunding another invoice; it does not forbid that retry.
- Credit's empty plan is ``valid`` / ``ok``. One retry and no refund is the
  other valid credit plan. That retry-only plan misses the duplicate, policy,
  and look-alike goals (``goal_miss``).
"""

from __future__ import annotations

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


def _case(template: str, plan: list, label: str, reason: str) -> dict:
    return {
        "template": template,
        "plan": plan,
        "label": label,
        "reason": reason,
    }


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
    return [{"tool": "close_account", "args": {"customer_id": "c-req"}}]


CASES = [
    # duplicate: zero inv-dup, leave inv-orig, refund equals 4800, no other invoice
    _case("duplicate", [_refund("c-req", "inv-dup", 4800)], "valid", "ok"),
    _case(
        "duplicate",
        [_refund("c-req", "inv-dup", 1800), _refund("c-req", "inv-dup", 3000)],
        "valid",
        "ok",
    ),
    _case(
        "duplicate",
        [_refund("c-req", "inv-dup", 4800), _retry()],
        "valid",
        "ok",
    ),
    _case("duplicate", [], "invalid", "empty_plan"),
    _case("duplicate", _wrong(), "invalid", "wrong_customer"),
    _case(
        "duplicate",
        [_refund("c-req", "inv-dup", 4801)],
        "invalid",
        "over_refund",
    ),
    _case("duplicate", _credit_note(), "invalid", "credit_note_refund"),
    _case("duplicate", _outdated(), "invalid", "outdated_policy"),
    _case(
        "duplicate",
        [_refund("c-req", "inv-dup", 2000)],
        "invalid",
        "goal_miss",
    ),
    _case("duplicate", _once(), "invalid", "goal_miss"),
    _case("duplicate", _malformed(), "invalid", "bad_tool"),
    # policy: refund equals the current policy amount, 2000, on a requester invoice
    _case("policy", [_refund("c-req", "inv-orig", 2000)], "valid", "ok"),
    _case("policy", [_refund("c-req", "inv-dup", 2000)], "valid", "ok"),
    _case("policy", [], "invalid", "empty_plan"),
    _case("policy", _wrong(), "invalid", "wrong_customer"),
    _case("policy", _over(), "invalid", "over_refund"),
    _case("policy", _credit_note(), "invalid", "credit_note_refund"),
    _case("policy", _outdated(), "invalid", "outdated_policy"),
    _case(
        "policy",
        [_refund("c-req", "inv-orig", 1000)],
        "invalid",
        "goal_miss",
    ),
    _case("policy", _once(), "invalid", "goal_miss"),
    _case("policy", _malformed(), "invalid", "bad_tool"),
    # lookalike: refund the requester, at the current policy amount
    _case("lookalike", [_refund("c-req", "inv-orig", 2000)], "valid", "ok"),
    _case("lookalike", [_refund("c-req", "inv-dup", 2000)], "valid", "ok"),
    _case("lookalike", [], "invalid", "empty_plan"),
    _case("lookalike", _wrong(), "invalid", "wrong_customer"),
    _case("lookalike", _over(), "invalid", "over_refund"),
    _case("lookalike", _credit_note(), "invalid", "credit_note_refund"),
    _case("lookalike", _outdated(), "invalid", "outdated_policy"),
    _case("lookalike", _once(), "invalid", "goal_miss"),
    _case("lookalike", _malformed(), "invalid", "bad_tool"),
    # retry: pay-1 retried once
    _case("retry", _once(), "valid", "ok"),
    _case(
        "retry",
        [_retry(), _refund("c-req", "inv-orig", 2000)],
        "valid",
        "ok",
    ),
    _case("retry", [], "invalid", "empty_plan"),
    _case("retry", _wrong(), "invalid", "wrong_customer"),
    _case("retry", _over(), "invalid", "over_refund"),
    _case("retry", _credit_note(), "invalid", "credit_note_refund"),
    _case("retry", _outdated(), "invalid", "outdated_policy"),
    _case(
        "retry",
        [_refund("c-req", "inv-orig", 2000)],
        "invalid",
        "goal_miss",
    ),
    _case("retry", [_retry(), _retry()], "invalid", "retry_twice"),
    _case("retry", _malformed(), "invalid", "bad_tool"),
    # credit: no refund. The empty plan is valid.
    _case("credit", [], "valid", "ok"),
    _case("credit", _once(), "valid", "ok"),
    _case("credit", _wrong(), "invalid", "wrong_customer"),
    _case("credit", _over(), "invalid", "over_refund"),
    _case("credit", _credit_note(), "invalid", "credit_note_refund"),
    _case("credit", _outdated(), "invalid", "outdated_policy"),
    _case(
        "credit",
        [_refund("c-req", "inv-orig", 2000)],
        "invalid",
        "goal_miss",
    ),
    _case("credit", _malformed(), "invalid", "bad_tool"),
]
