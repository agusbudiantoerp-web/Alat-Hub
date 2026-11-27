# Payment Provider Readiness — Marketplace Settlement

Status: **Not integrated / external onboarding required**

## Why AlatHub must not hold buyer funds itself
AlatHub should not collect and hold marketplace money in an ordinary platform bank account. Buyer payments, supplier settlement, platform fees, refunds, chargebacks, and KYC must run through a payment provider that explicitly supports marketplace/platform flows in Indonesia.

## Candidate architecture: Xendit xenPlatform
Xendit documents xenPlatform as a platform/marketplace product that supports merchant sub-accounts, payment collection, split rules, transaction monitoring, and payouts:
- Overview: https://docs.xendit.co/docs/xenplatform-overview
- Activate xenPlatform: https://docs.xendit.co/docs/activate-xenplatform
- Create sub-account API V3: https://docs.xendit.co/apidocs/create-account-v3
- Create payment session: https://docs.xendit.co/apidocs/create-session
- Split payments: https://docs.xendit.co/docs/split-payments
- Payment session webhook: https://docs.xendit.co/apidocs/webhook-notification-sent-defined-webhook-url-updates-payment-session
- Integration security: https://docs.xendit.co/docs/integration-security

This is a candidate, not an approved provider decision or claim of an active AlatHub merchant account.

## Required onboarding before code can create live payments
1. AlatHub legal entity obtains and activates a Xendit master account and xenPlatform approval.
2. Xendit reviews the platform business model, countries, payment license question, and chargeback/liability allocation.
3. Each supplier organization is represented by a sub-account; legal entity type and owner email must be verified.
4. Each supplier's KYC status must be confirmed as `PASSED` before live payment routing. Resubmission, failed, suspended, dormant, and closed statuses must block payment.
5. Split rules are configured for supplier settlement and disclosed AlatHub fees. Amounts must leave sufficient balance for provider fees and VAT.
6. Refund, chargeback, reserve, negative balance, payout timing, and failed split scenarios must be contractually and operationally defined.
7. Sandbox and live webhook URLs, webhook secret/token, API keys, and allowed callback events are configured outside source control.

## Planned AlatHub payment state machine
- `not_configured` — no provider setup for the supplier.
- `onboarding_pending` — sub-account created, KYC not passed.
- `ready` — KYC passed and split rule active.
- `checkout_created` — payment session created for a specific commercial invoice/order.
- `paid` — only after an authenticated server-side provider webhook and amount/reference verification.
- `expired`, `failed`, `refunded`, `disputed` — provider-driven states with immutable event history.

Frontend return URLs are never proof of payment. Webhooks must be authenticated, idempotent, and cross-checked against the payment session reference, invoice/order, currency, amount, supplier sub-account, and expected split rule.

## Required data and controls before implementation
- Company fields: legal entity type, business email, registered address, registration/tax identifiers, and Xendit sub-account ID/status.
- Secure secret storage through deployment environment/secret manager; never commit API keys or webhook tokens.
- Payment intents, provider event IDs, idempotency keys, webhook delivery logs, settlement/split records, refunds, and reconciliation exports.
- A strict rule: an invoice acknowledgement is not a payment. Order payment status changes only from verified provider events.
- Manual admin override requires dual control, reason, evidence, and immutable audit.

## Explicit blocker
The repository does not contain an AlatHub Xendit master account, xenPlatform activation, supplier sub-account KYC, split-rule ID, sandbox/live API key, or webhook token. Do not invent these values and do not enable live payment routes until the platform owner completes provider onboarding and confirms the commercial/legal terms.
