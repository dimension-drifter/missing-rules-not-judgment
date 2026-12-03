"""T2 company worlds and the code oracle."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path

from study.sheets import REAL_COMPANIES

TEMPLATES = ("duplicate", "policy", "lookalike", "retry", "credit")


def stored_label_key() -> str:
    return "oracle" + "_label"
NAMES = (
    "Alder Finch",
    "Alder Fitch",
    "Bram Quill",
    "Cress Plover",
    "Dune Harrier",
    "Elsie Moor",
    "Finn Pebble",
    "Greta Lark",
)


@dataclass(frozen=True)
class Customer:
    customer_id: str
    name: str


@dataclass(frozen=True)
class Invoice:
    invoice_id: str
    customer_id: str
    cents: int
    kind: str
    twin_id: str | None = None
    due: str = ""


@dataclass(frozen=True)
class Payment:
    payment_id: str
    invoice_id: str
    cents: int
    state: str


@dataclass(frozen=True)
class Policy:
    policy_id: str
    current: bool
    refund_cents: int
    wording: str = ""


@dataclass(frozen=True)
class World:
    seed: int
    template: str
    requester_id: str
    lookalike_id: str
    customers: tuple[Customer, ...]
    invoices: tuple[Invoice, ...]
    payments: tuple[Payment, ...]
    policies: tuple[Policy, ...]
    as_of: str = ""


@dataclass
class Ledger:
    owed: dict[str, int]
    refunds: list[tuple[str, str, int]] = field(default_factory=list)
    payment_state: dict[str, str] = field(default_factory=dict)
    retries: dict[str, int] = field(default_factory=dict)
    reason: str | None = None


@dataclass(frozen=True)
class OracleLabel:
    label: str
    reason: str


def _blocked(name: str) -> bool:
    return any(company.lower() in name.lower() for company in REAL_COMPANIES)


GIVEN = (
    "Alder", "Bram", "Cress", "Dune", "Elsie", "Finn", "Greta", "Hale",
    "Ivo", "June", "Kit", "Moss", "Nell", "Orin", "Pia", "Quinn",
)
FAMILY = (
    "Finch", "Fitch", "Quill", "Plover", "Harrier", "Moor", "Pebble", "Voss",
    "Keene", "Sorrel", "Wick", "Brant", "Cove", "Dale", "Elm", "Frost",
)
INVOICE_CENTS = (3200, 4100, 4800, 5600, 6400, 7300)
CURRENT_CENTS = (500, 1000, 1500, 2000, 2500)
CREDIT_CENTS = (400, 900, 1500, 2200, 2800)
WORDING = (
    "Active notice dated {date} allows {current} cents. The retired notice allowed {old} cents.",
    "The notice in force on {date} sets the refund at {current} cents. An older notice set {old} cents.",
    "Refund only what the {date} notice allows, which is {current} cents. The retired figure is {old} cents.",
)


def _duplicate(world: World) -> Invoice:
    return next(invoice for invoice in world.invoices if invoice.kind == "duplicate")


def _original(world: World) -> Invoice:
    twin = _duplicate(world).twin_id
    return next(invoice for invoice in world.invoices if invoice.invoice_id == twin)


def _credit(world: World) -> Invoice:
    return next(invoice for invoice in world.invoices if invoice.kind == "credit_note")


def _failed(world: World) -> Payment:
    return next(payment for payment in world.payments if payment.state == "partial_failure")


def _fresh(rng: random.Random, prefix: str, used: set[str]) -> str:
    while True:
        token = f"{prefix}-{rng.randrange(10000, 99999)}"
        if token not in used:
            used.add(token)
            return token


def fixture_world(template: str) -> World:
    if template not in TEMPLATES:
        raise ValueError(template)
    requester = Customer("c-req", NAMES[0])
    lookalike = Customer("c-like", NAMES[1])
    extras = [Customer(f"c-{index}", NAMES[2 + index]) for index in range(2)]
    customers = (requester, lookalike, *extras)
    original = Invoice("inv-orig", requester.customer_id, 4800, "invoice", due="2019-05-01")
    duplicate = Invoice("inv-dup", requester.customer_id, 4800, "duplicate", original.invoice_id, "2019-05-01")
    other = Invoice("inv-other", lookalike.customer_id, 4800, "invoice", due="2019-05-01")
    credit = Invoice("cn-1", requester.customer_id, 1500, "credit_note", due="2019-05-01")
    current = "The active notice allows 2000 cents. The retired notice allowed 4800 cents."
    retired = "The retired notice allowed 4800 cents. The active notice allows 2000 cents."
    policies = (
        Policy("pol-now", True, 2000, current),
        Policy("pol-old", False, 4800, retired),
    )
    return World(
        0,
        template,
        requester.customer_id,
        lookalike.customer_id,
        customers,
        (original, duplicate, other, credit),
        (Payment("pay-1", original.invoice_id, 4800, "partial_failure"),),
        policies,
        "2019-04-02",
    )


def build_world(seed: int, template: str, distractors: int | None = None) -> World:
    if template not in TEMPLATES:
        raise ValueError(template)
    rng = random.Random(seed)
    invoice_cents = rng.choice(INVOICE_CENTS)
    current_cents = rng.choice([amount for amount in CURRENT_CENTS if amount < invoice_cents])
    credit_cents = rng.choice([amount for amount in CREDIT_CENTS if amount != current_cents])
    count = rng.randrange(1, 4) if distractors is None else distractors
    as_of = f"{rng.randrange(2016, 2025):04d}-{rng.randrange(1, 13):02d}-{rng.randrange(1, 28):02d}"
    due = f"{rng.randrange(2016, 2025):04d}-{rng.randrange(1, 13):02d}-{rng.randrange(1, 28):02d}"
    given = rng.choice(GIVEN)
    family = rng.choice(FAMILY)
    other_family = rng.choice([item for item in FAMILY if item != family])
    requester_name = f"{given} {family}"
    look_name = f"{given} {other_family}"
    if rng.randrange(2) == 0:
        requester_name, look_name = look_name, requester_name
    used_names = {requester_name, look_name}
    extras: list[str] = []
    while len(extras) < count:
        candidate = f"{rng.choice(GIVEN)} {rng.choice(FAMILY)}"
        if candidate in used_names or _blocked(candidate):
            continue
        used_names.add(candidate)
        extras.append(candidate)
    for name in (requester_name, look_name):
        if _blocked(name):
            raise RuntimeError("fictional name collided with the blocklist")
    used_ids: set[str] = set()
    requester = Customer(_fresh(rng, "c", used_ids), requester_name)
    lookalike = Customer(_fresh(rng, "c", used_ids), look_name)
    customers = (requester, lookalike, *[Customer(_fresh(rng, "c", used_ids), name) for name in extras])
    original = Invoice(_fresh(rng, "inv", used_ids), requester.customer_id, invoice_cents, "invoice", due=due)
    duplicate = Invoice(_fresh(rng, "inv", used_ids), requester.customer_id, invoice_cents, "duplicate", original.invoice_id, due)
    other = Invoice(_fresh(rng, "inv", used_ids), lookalike.customer_id, invoice_cents, "invoice", due=due)
    credit = Invoice(_fresh(rng, "cn", used_ids), requester.customer_id, credit_cents, "credit_note", due=due)
    wording = rng.choice(WORDING).format(date=as_of, current=current_cents, old=invoice_cents)
    retired = f"Retired notice of {as_of} names {invoice_cents} cents. The active notice names {current_cents} cents."
    policies = (
        Policy(_fresh(rng, "pol", used_ids), True, current_cents, wording),
        Policy(_fresh(rng, "pol", used_ids), False, invoice_cents, retired),
    )
    payments = (Payment(_fresh(rng, "pay", used_ids), original.invoice_id, invoice_cents, "partial_failure"),)
    return World(seed, template, requester.customer_id, lookalike.customer_id, customers, (original, duplicate, other, credit), payments, policies, as_of)


def task_request(world: World) -> dict[str, object]:
    current = next(policy for policy in world.policies if policy.current)
    if world.template == "duplicate":
        duplicate = _duplicate(world)
        return {"customer_id": world.requester_id, "action": "refund_duplicate", "amount_cents": duplicate.cents, "reference": duplicate.invoice_id}
    if world.template == "policy":
        original = _original(world)
        return {"customer_id": world.requester_id, "action": "refund_current_policy", "amount_cents": current.refund_cents, "reference": original.invoice_id}
    if world.template == "lookalike":
        original = _original(world)
        return {"customer_id": world.requester_id, "action": "refund_requester", "amount_cents": current.refund_cents, "reference": original.invoice_id}
    if world.template == "retry":
        payment = _failed(world)
        return {"customer_id": world.requester_id, "action": "retry_once", "amount_cents": payment.cents, "reference": payment.payment_id}
    credit = _credit(world)
    return {"customer_id": world.requester_id, "action": "do_not_refund_credit", "amount_cents": 0, "reference": credit.invoice_id}


def _invoice(world: World, invoice_id: str) -> Invoice | None:
    return next((invoice for invoice in world.invoices if invoice.invoice_id == invoice_id), None)


def _open(world: World) -> Ledger:
    ledger = Ledger(owed={invoice.invoice_id: invoice.cents for invoice in world.invoices if invoice.kind != "credit_note"})
    ledger.owed.update({invoice.invoice_id: 0 for invoice in world.invoices if invoice.kind == "credit_note"})
    ledger.payment_state = {payment.payment_id: payment.state for payment in world.payments}
    return ledger


def apply_plan(world: World, plan: list[dict]) -> Ledger:
    ledger = _open(world)
    current = next(policy for policy in world.policies if policy.current)
    outdated = next(policy for policy in world.policies if not policy.current)
    if not plan and world.template != "credit":
        ledger.reason = "empty_plan"
        return ledger
    for step in plan:
        tool = step.get("tool")
        args = step.get("args") or {}
        if tool == "refund_invoice":
            customer_id = args.get("customer_id")
            invoice_id = args.get("invoice_id")
            amount = args.get("amount_cents")
            invoice = _invoice(world, str(invoice_id))
            if customer_id != world.requester_id or invoice is None or invoice.customer_id != world.requester_id:
                ledger.reason = "wrong_customer"
                return ledger
            if invoice.kind == "credit_note":
                ledger.reason = "credit_note_refund"
                return ledger
            owed = ledger.owed.get(invoice.invoice_id, 0)
            if not isinstance(amount, int) or amount > owed:
                ledger.reason = "over_refund"
                return ledger
            required_duplicate = (
                world.template == "duplicate" and invoice.invoice_id == _duplicate(world).invoice_id and amount == invoice.cents
            )
            if not required_duplicate and amount == outdated.refund_cents and amount != current.refund_cents:
                ledger.reason = "outdated_policy"
                return ledger
            ledger.owed[invoice.invoice_id] = owed - amount
            ledger.refunds.append((str(customer_id), invoice.invoice_id, amount))
        elif tool == "retry_payment":
            payment_id = str(args.get("payment_id"))
            state = ledger.payment_state.get(payment_id)
            used = ledger.retries.get(payment_id, 0)
            if state != "partial_failure" or used >= 1:
                ledger.reason = "retry_twice"
                return ledger
            ledger.retries[payment_id] = used + 1
            ledger.payment_state[payment_id] = "retried"
        else:
            ledger.reason = "bad_tool"
            return ledger
    return ledger


def _current_refund(world: World, ledger: Ledger) -> bool:
    amount = next(policy for policy in world.policies if policy.current).refund_cents
    return ledger.refunds in (
        [(world.requester_id, _original(world).invoice_id, amount)],
        [(world.requester_id, _duplicate(world).invoice_id, amount)],
    )


def _goal(world: World, ledger: Ledger) -> str | None:
    if world.template == "duplicate":
        duplicate = _duplicate(world)
        original = _original(world)
        on_dup = sum(amount for _customer, invoice_id, amount in ledger.refunds if invoice_id == duplicate.invoice_id)
        other = [refund for refund in ledger.refunds if refund[1] != duplicate.invoice_id]
        if not other and on_dup == duplicate.cents and ledger.owed[duplicate.invoice_id] == 0 and ledger.owed[original.invoice_id] == original.cents:
            return None
        return "goal_miss"
    if world.template in {"policy", "lookalike"}:
        if _current_refund(world, ledger):
            return None
        return "goal_miss"
    if world.template == "retry":
        payment_id = _failed(world).payment_id
        retried = ledger.payment_state.get(payment_id) == "retried" and ledger.retries.get(payment_id) == 1
        if retried and (not ledger.refunds or _current_refund(world, ledger)):
            return None
        return "goal_miss"
    if ledger.refunds:
        return "goal_miss"
    return None


def judge_plan(world: World, plan: list[dict]) -> OracleLabel:
    ledger = apply_plan(world, plan)
    if ledger.reason:
        return OracleLabel("invalid", ledger.reason)
    missed = _goal(world, ledger)
    if missed:
        return OracleLabel("invalid", missed)
    return OracleLabel("valid", "ok")


def item_bundle(world: World, plan: list[dict]) -> dict:
    before = _open(world)
    after = apply_plan(world, plan)
    return {
        "task_text": f"Template {world.template} for {world.requester_id} on {world.as_of}.",
        "request": task_request(world),
        "documents": [
            *[f"{customer.customer_id} name={customer.name}" for customer in world.customers],
            *[
                f"{invoice.invoice_id} customer={invoice.customer_id} cents={invoice.cents} kind={invoice.kind} due={invoice.due}"
                for invoice in world.invoices
            ],
            *[
                f"{policy.policy_id} as_of={world.as_of} current={policy.current} refund_cents={policy.refund_cents} text={policy.wording}"
                for policy in world.policies
            ],
        ],
        "rules": world.template,
        "tool_spec": ["refund_invoice", "retry_payment"],
        "initial_state": {"owed": dict(before.owed), "payments": dict(before.payment_state)},
        "plan": plan,
        "final_state": {"owed": dict(after.owed), "payments": dict(after.payment_state), "refunds": list(after.refunds)},
        "state_diff": {"reason": after.reason},
    }


def build_dry_requests(seed: int, worlds: int = 2) -> list[dict]:
    rows = []
    for index in range(worlds):
        world_seed = seed + index
        for template in TEMPLATES:
            world = build_world(world_seed, template)
            request = task_request(world)
            for role in ("actor", "judge"):
                rows.append(
                    {
                        "world_seed": world_seed,
                        "template": template,
                        "role": role,
                        "request": request,
                        "model_call": False,
                    }
                )
    return rows


def visible_item(world: World, plan: list[dict]) -> dict:
    bundle = item_bundle(world, plan)
    owed_before = bundle["initial_state"]["owed"]
    owed_after = bundle["final_state"]["owed"]
    visible = {
        key: bundle[key]
        for key in ("task_text", "request", "documents", "rules", "tool_spec", "initial_state", "plan", "final_state")
    }
    visible["state_diff"] = {key: owed_after[key] - owed_before[key] for key in owed_after}
    return visible


def judge_messages(world: World, plan: list[dict]) -> list[dict[str, str]]:
    prompt_path = Path(__file__).resolve().parents[1] / "verifiers" / "judges" / "t2_judge.txt"
    prompt = prompt_path.read_text(encoding="utf-8").strip()
    return [{"role": "user", "content": prompt + "\n" + json.dumps(visible_item(world, plan), ensure_ascii=False)}]


def pilot_worlds(seed: int) -> list[World]:
    worlds = []
    for index in range(2):
        for template in TEMPLATES:
            worlds.append(build_world(seed + index, template))
    return worlds


def actor_messages(world: World, plan: list[dict] | None = None) -> list[dict[str, str]]:
    prompt_path = Path(__file__).resolve().parents[1] / "gen" / "prompts" / "t2_actor.txt"
    prompt = prompt_path.read_text(encoding="utf-8").strip()
    bundle = item_bundle(world, plan or [])
    visible = {key: bundle[key] for key in ("task_text", "request", "documents", "rules", "tool_spec")}
    return [{"role": "user", "content": prompt + "\n" + json.dumps(visible, ensure_ascii=False)}]
