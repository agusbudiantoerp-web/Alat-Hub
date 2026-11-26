# Commercial Model — Commission, Supplier Plans, and Billing

Date: 2026-11-25
Status: Product and engineering specification; selected internal workflows implemented, live commercial collection not enabled

## 1. Commercial principles

AlatHub is a B2B marketplace and RFQ platform for heavy equipment and spare parts. The MVP must not imply that AlatHub guarantees goods, equipment condition, delivery, or payment. AlatHub does not hold customer funds and does not provide escrow.

Commercial charges must be disclosed before a party accepts a quotation or purchases a paid platform service. No fee may be silently deducted from supplier proceeds.

## 2. Revenue streams

1. Supplier subscriptions: Starter, Growth, and Enterprise entitlements. Current plan assignment is manual and does not prove payment.
2. Success commission: a configurable fee may apply to a completed, platform-attributed transaction only after the commercial policy, legal terms, and collection mechanism are approved.
3. Verification services: optional paid document review or assisted verification, clearly separated from government registry verification.
4. Promoted listings / advertising: future optional service; paid placement must be visibly labelled.

## 3. Commission rule requirements

The commission engine must be configurable by:
- effective start/end date;
- transaction category (equipment / spare parts);
- transaction type (sale / rental);
- payer (supplier / buyer / shared);
- percentage and/or fixed fee;
- minimum and maximum fee;
- taxable/non-taxable treatment as approved by finance and legal;
- currency (initially IDR);
- status (draft / active / retired);
- admin author and approval audit trail.

Do not invent a commission percentage in application code. Rates and payer responsibility require explicit business approval. Existing and accepted quotations must retain the fee policy version disclosed at acceptance; later rule changes must not rewrite historical orders.

## 4. Fee calculation basis

Before implementation, define for each transaction type:
- Sale: whether commission base is goods value only or includes separately itemized delivery/mobilization, taxes, and deposits.
- Rental: whether base is rental value per billing period, full committed rental value, or actual paid rental installments.
- Spare parts: treatment of shipping, discounts, returns, and partial fulfilment.
- Cancellation, dispute, refund, and non-payment: when a fee is voided, reversed, or remains due.

Deposits and refundable security amounts must not automatically be treated as revenue or commission base.

## 5. Billing and invoice records

A later billing module should create immutable invoice snapshots containing:
- invoice number and issue/due dates;
- legal seller/buyer identity and tax identifiers where required;
- line items, quantity, unit price, discounts, tax, and total;
- referenced order / supplier plan / verification service;
- commission rule version and calculation breakdown;
- payment status and external payment reference;
- credit note / reversal linkage.

Do not store card credentials or collect/hold buyer transaction funds in the MVP. Payment integrations must use a compliant external provider and store only provider references and status callbacks. Webhook signatures, replay protection, idempotency, and reconciliation are mandatory.

## 6. Required workflow and controls

- Admin drafts a rule; a second authorized approver activates it.
- Supplier and buyer see applicable fees before binding acceptance.
- The accepted order stores an immutable fee snapshot.
- Changes to active rules apply only to future eligible transactions.
- Invoice creation is idempotent.
- Payment status changes are append-only events with actor/source and timestamp.
- Refunds, credit notes, disputes, and cancellation are auditable.
- Finance reports reconcile order value, commission earned, invoiced amount, cash received, tax, and outstanding receivables separately.

## 7. Release gates

No live commission charging until:
- rates, payer, basis, cancellation and refund treatment are approved by business owners;
- Indonesian tax and invoicing requirements are reviewed by qualified advisers;
- supplier/buyer terms and fee disclosures are published;
- calculation, rounding, versioning, idempotency, and reconciliation tests pass;
- external payment provider and webhook security are reviewed if online collection is enabled.

## 8. Current status

The current application supports manual supplier plan assignment and listing caps. The development runtime also contains internal invoice, manual-payment-ledger, payment-reversal, commission-policy, accrual-review, and commission-draft workflows as summarized in the runtime implementation section below. It does not implement payment-provider collection, bank settlement, automatic subscription collection, tax-compliant invoicing, or reconciled financial reporting. This document is a specification and status record, not evidence of a live commercial service.

## Implementation note — invoice data foundation

The runtime schema now includes `billing_invoices` and `billing_invoice_events` (migration version 9). Invoice rows carry an IDR amount breakdown, immutable JSON snapshot field, order/supplier/buyer references, invoice type, status, due/issue timestamps, and an external payment reference. Billing event rows record status transitions and source metadata. SQLite triggers reject update/delete operations on billing event history.

This schema is the foundation for the internal invoice workflows described below. The runtime includes draft invoice creation and issuance, manual payment ledger entries, and reversal records. It still has no tax calculation or tax-compliant invoice issuance, payment-provider collection, signed webhook, supplier subscription billing automation, or bank/finance reconciliation. A manually recorded payment is not proof that funds were received.

## Draft invoice workflow — implementation status

The application now exposes an admin-only `/admin/billing` screen to create draft invoices for active suppliers for supplier-plan or verification-service charges. The form validates supplier role, positive total, non-negative subtotal/tax, and description length; it writes a draft invoice and an initial billing event, creates an audit record, and notifies the supplier.

Suppliers can view only their own invoice rows at `/billing/invoices`. The supplier notification links to that scoped page. The admin dashboard links to invoice administration.

Important limitations remain:
- Draft invoices are not issued invoices and do not create a payable obligation.
- There is no invoice numbering policy approved for tax/legal use; draft identifiers are explicitly prefixed `DRAFT-`.
- Draft cancellation is supported; controlled credit-note/reversal handling for issued invoices is not.
- There is no tax computation, tax invoice issuance, payment gateway, signed webhook, or reconciliation.
- SQLite remains the default backend. An opt-in PostgreSQL runtime is present on `development`; invoice and commission workflows have not yet passed the complete PostgreSQL acceptance suite.

## Draft cancellation control

Admin billing now supports cancelling a draft invoice only. The cancellation changes the invoice status to `void`, appends a billing event, writes an audit record, and notifies the supplier. Issued/paid/partially-paid invoices are not voided through this action; they require a future controlled credit-note/reversal workflow. The UI labels this action as draft cancellation, not payment cancellation.


## Runtime implementation status — development branch review (2026-11-26)

A source review of the current `development` branch confirms the following internal SQLite workflows are present in `app.py`:

- Admin-only draft invoice creation for supplier-plan and verification-service charges.
- Admin draft invoice issuance with due-date validation and invoice snapshot.
- Supplier-scoped invoice view.
- Admin manual payment recording, including partial/full payment status updates.
- Full payment reversal as an append-only record, with one reversal per payment and recalculated net balance.
- Versioned commission policy, order-acceptance snapshot, completion-triggered indicative accrual, admin review, and a route to create a draft commission invoice from an approved accrual.

These are application-level bookkeeping workflows only. Manual payment entry is not confirmation from a bank or payment provider. An issued internal invoice is not asserted to be a compliant Indonesian tax invoice. A commission draft is not an issued commission demand. No payment gateway, signed webhook, bank reconciliation, credit note, refund workflow, or settlement proof is established by this review.

The current test file contains regression tests for invoice, manual payment, reversal, commission policy, and accrual workflows. The source-level presence of tests does not prove they pass: the GitHub Actions runner issue remains unresolved, and no green CI result is recorded in this review.

SQLite remains the default runtime and uploads use the configured filesystem. An opt-in PostgreSQL runtime exists on `development`, but billing/commission route parity and full acceptance on PostgreSQL remain unverified. Shared production object storage is not implemented. Keep live collection and production deployment disabled until the commercial/legal basis, tax review, runtime migration, security review, backup/restore drill, and full acceptance suite are complete.


## Quotation disclosure controls — implementation update

Supplier quotations now require explicit text for delivery/mobilization, warranty, return or equipment hand-back, and exclusions. If a term does not apply, the supplier must state that explicitly (for example, "Tidak berlaku" or "Tidak ada garansi"). The same values are stored in the quotation and copied into the accepted-order snapshot. This improves disclosure but does not replace a signed contract, legal review, or transaction-specific negotiation.


## Supplier plan assignment behavior

Supplier plan changes are manual admin entitlement changes, not paid subscription events. The admin must provide a reason of at least 10 characters. A change takes effect immediately for future listing creation. Downgrading below the current listing count does not delete, unpublish, or block management of existing listings; it only prevents creation of additional listings until the count is below the new cap. No future-dated activation, recurring billing, automatic renewal, or payment confirmation is implemented.


## Outstanding quotation history limitation

Supplier revisions are allowed only while a quotation is still submitted, and acceptance uses the accepted row to create the immutable order snapshot. The current runtime does not retain each earlier submitted revision as a separate immutable record; revisions overwrite the current quote row. An append-only quotation revision archive and buyer-visible revision comparison remain future work.


## Structured quotation commercial breakdown — development update (2026-11-26)

Supplier quotations now capture a base amount plus mobilization, freight/shipping, tax amount, and discount. The server calculates the final quotation amount as base + mobilization + freight + tax - discount, rejects negative/non-finite amounts, unreasonable values, zero/negative totals, and discounts exceeding the pre-discount amount. Deposit is recorded separately and is not added to the payable quotation total. Existing quote comparison, acceptance, commission basis, and order creation continue to use the final amount stored in `quotes.price`.

For spare-part quotations, the form also records availability status, available quantity, part number, and item condition. The buyer/supplier dashboard displays the breakdown, and the complete terms JSON is copied into immutable quote revision history and the accepted-order snapshot.

This is an amount breakdown, not a tax engine: suppliers remain responsible for entering the correct tax amount and treatment. The multi-item workflow supports up to 20 line items within one RFQ category. Independent supplier matching per line, automatic stock reservation/decrement, tax invoice generation, and contract validation remain future work. Legacy quotations remain readable; missing breakdown fields fall back to zero or the stored quote amount.


## Multi-item RFQ and per-item quotation — development update (2026-11-26)

Buyer RFQs can contain up to 20 line items, each with a name, specification, quantity, and unit. The current RFQ header category, equipment/parts kind, and sale/rent type apply to every line; this iteration does not support mixed-category RFQs. Existing single-item RFQs remain readable without a database migration.

For multi-item RFQs, suppliers must enter one unit price per line in the displayed order. The server validates that the number of prices matches the requested lines, validates positive finite values and bounds, calculates each line subtotal (quantity × unit price), and sums these subtotals as the base quotation amount before mobilization, freight, tax, and discount. Line items are stored in quotation commercial terms and travel with immutable revisions and accepted-order snapshots. The legacy single base-price field remains available for single-item workflows.

Independent supplier matching per line, mixed-category sourcing, inventory reservation/decrement, partial fulfilment, multi-supplier split awards, and PO/invoice line-level reconciliation are not yet implemented.
