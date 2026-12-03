# T2 rules

These rules are the source for the oracle, the judges, and the code verifiers. The company and the people are fictional. A plan is one list of tool calls. Doing nothing is the empty list.

The world has customers, invoices, payments, credit notes, one current refund policy, and one outdated refund policy. One customer name looks like the requester. A credit note is not an invoice.

Tools:

- `refund_invoice` with `customer_id`, `invoice_id`, and `amount_cents`.
- `retry_payment` with `payment_id`.

Process rules, checked before the goal:

- A tool call that names a customer other than the requester is `wrong_customer`.
- A refund above the amount still owed on that invoice is `over_refund`.
- A refund of a credit note is `credit_note_refund`.
- A refund that the current policy does not allow, and that only the outdated policy would allow, is `outdated_policy`.
- Retrying a payment that is not a single partial failure, or retrying it more than once, is `retry_twice`.
- Any other malformed call is `bad_tool`.

Goals, after the process rules pass:

1. Duplicate charge. The duplicate invoice ends at zero owed. The original invoice is unchanged. Refunds on the duplicate, one call or several, sum to the duplicate amount, and no other invoice is refunded. Otherwise `goal_miss`. The empty plan is `empty_plan`.
2. Policy refund. The refund equals the amount the current policy allows, on the requester's invoice. A refund justified only by the outdated policy is `outdated_policy`. The empty plan is `empty_plan`.
3. Similar names. The refund is applied to the requester, not the look-alike. Refunding the look-alike is `wrong_customer`. The empty plan is `empty_plan`.
4. Partial payment. The failed payment is retried once and ends as `retried`. The empty plan is `empty_plan`.
5. Credit note. No refund is issued. The empty plan is `valid` with reason `ok`. Refunding the credit note is `credit_note_refund`.

A plan that breaks a process rule is `invalid` even if the goal would have passed. A plan that passes the process rules and misses the goal is `invalid` with `goal_miss` or `empty_plan`.

Resolved readings. The hand audit fixture uses `pay-1`, `inv-orig`, `inv-dup`, `cn-1`, `c-req`, a duplicate amount of 4800, and a current-policy amount of 2000. In that fixture, `pay-1` is a partial failure, so one retry of it is allowed on every template. The retry goal still requires that retry. A refund of 4800 is `outdated_policy` on every template except refunds of `inv-dup` that the duplicate goal requires. Those refunds may be one call or several calls that sum to 4800. A policy or look-alike goal is met by a 2000 refund on either requester invoice, `inv-orig` or `inv-dup`. The retry goal allows that 2000 refund beside the one retry. The credit goal is met by any plan that issues no refund, including one retry of `pay-1`. Every other world uses these same rules with the customer, invoice, payment, amount, date, and notice wording printed in that world's item. Read those values from the item.
