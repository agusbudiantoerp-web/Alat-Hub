# Stock Reservation — Implementation Contract

Status: **specification only; no reservation or stock decrement is implemented yet**.
Target branch: `development`. This document must not be interpreted as a release approval.

## Goal and invariants

When a buyer accepts a quotation, AlatHub must prevent the same physical inventory from being promised to another order. The system is a marketplace order workflow, not a payment escrow.

1. A stock declaration or quote availability value is not a reservation.
2. A successful acceptance either reserves every required line or reserves none.
3. Available stock must never become negative.
4. A repeated request, retry, or concurrent buyer acceptance must not create a second reservation.
5. The accepted order snapshot and reservation ledger are immutable evidence of what was committed.
6. Decline/cancel releases reservations exactly once; completion does not restore stock.
7. A supplier's manual stock correction must not erase active reservations.
8. Multi-item RFQs are all-or-nothing in the first release. Partial/split awards require a separate product decision.

## Data model (migration required)

Add an inventory balance per supplier listing, retaining the supplier-entered quantity as the physical/on-hand quantity. Store quantities as integer units; prohibit fractional units in the initial release.

Suggested tables:

- `inventory_balances(listing_id PRIMARY KEY, supplier_id, on_hand_qty CHECK >= 0, updated_at)`
- `stock_reservations(id, order_id, rfq_item_key, listing_id, supplier_id, quantity CHECK > 0, status, created_at, released_at)`
- `stock_reservation_events(id, reservation_id, actor_id, event_type, quantity, reason, created_at)`

Database constraints:
- unique active reservation key for an order line/listing (or a stable idempotency key);
- foreign keys to order, listing, supplier and actor;
- status limited to `active`, `released`, `consumed`;
- append-only reservation events;
- never rely on application-only checks for non-negative inventory.

Available-to-promise is derived as on-hand minus active reservations. Do not persist a second mutable available quantity unless reconciliation proves it is safe.

## Acceptance transaction

Implement and test as one database transaction:

1. Lock the RFQ and selected quotation/order using the database's concurrency primitive (PostgreSQL row lock; SQLite write transaction).
2. Re-check RFQ/quote/order states and quote expiry inside the transaction.
3. Resolve every quote line to a supplier-owned approved listing and stable listing ID. Reject missing, inactive, mismatched or ambiguous catalog mapping.
4. Validate each requested quantity against available-to-promise.
5. Insert all reservation rows using a unique idempotency key and write append-only events.
6. Conditionally transition RFQ and quotation; create the accepted commercial snapshot/order.
7. Commit once. Any failed line or conditional update rolls back the entire operation and returns a conflict with a safe reload message.

Do not use a read-then-write sequence outside a transaction. Do not trust supplier-entered quote stock alone; compare it with current listing inventory at commit time.

## Order state effects

| Transition | Inventory effect |
|---|---|
| Accepted / awaiting supplier confirmation | Reserve all lines |
| Supplier confirms / in progress | Keep reservation |
| Supplier declines | Release once; RFQ may reopen |
| Buyer cancels before fulfillment | Release once, subject to dispute guard |
| Completed / fulfilled | Mark reserved quantity consumed; reduce on-hand quantity once |
| Disputed | Keep stock state unchanged pending an explicit resolution |

A decline/reopen must not retain an old reservation. A completed order must not be restocked by a retry of the completion endpoint.

## Supplier stock updates

Supplier stock edits must be conditional and audited. Reject a new on-hand quantity below active reservations. A separate adjustment event should record previous quantity, new quantity, reason and actor. No silent overwrites.

## Required tests before merge

- Buyer acceptance reserves inventory exactly once.
- Two concurrent acceptances for the same RFQ: one succeeds, the other receives conflict.
- Two orders competing for the last unit: never both succeed; stock never negative.
- Multi-line acceptance with one insufficient line: no line reservation/order award remains.
- Quote/listing supplier mismatch and inactive listing are rejected.
- Decline and cancellation release exactly once.
- Completion consumes exactly once and is idempotent.
- Repeated HTTP request and retry after client timeout do not duplicate reservation.
- Supplier stock edit below reserved quantity is rejected.
- Append-only event protections work on SQLite and PostgreSQL.
- Full migration, rollback and PostgreSQL integration tests pass on a functioning CI runner.

## Rollout

Keep the feature disabled until schema migration, backfill/reconciliation and acceptance tests are complete. Existing listing stock is supplier-declared; reconcile with suppliers before treating it as verified physical inventory. Deploy to staging first, inspect reservation/inventory reconciliation reports, and only then enable for a pilot category.

Do not advertise stock as real-time or guaranteed until supplier inventory accuracy, reservation expiry policy, fulfillment confirmation and operational reconciliation are implemented.
