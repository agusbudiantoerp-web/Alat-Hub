# AlatHub Security Notes

## Controls implemented in development branch
- Passwords are stored as Werkzeug password hashes.
- Production startup requires SECRET_KEY; Render blueprint generates it.
- CSRF token is checked on every POST request.
- Logout is POST-only.
- Login attempts are throttled after repeated failures (per client IP, SQLite-backed); one trusted reverse-proxy hop is normalized with ProxyFix.
- Role-based route checks and object ownership checks protect buyer/supplier/admin actions.
- Admin account activation/deactivation requires a minimum-length reason, uses a conditional update to prevent stale concurrent decisions, records the reason in the audit log, and notifies the affected account.
- Public listings require approved status and an active supplier account.
- RFQs are visible to suppliers with an approved listing matching kind and category; buyer identity is not broadcast in the supplier RFQ dashboard.
- Buyer/supplier phone numbers are collected at registration and editable from profile, but are not automatically disclosed to counterparties after quotation acceptance. The buyer/supplier dashboard keeps personal phone numbers masked; transaction coordination is directed to AlatHub. Physical inspection and operational coordination remain possible, but personal contact exchange must not be treated as the platform transaction record.
- Quotation acceptance checks buyer ownership, RFQ state, and expiry date.
- Order transitions check the acting buyer/supplier and current state.
- In-app notifications are scoped to the recipient user; only that user can mark them as read.
- Browser headers include CSP, X-Frame-Options, X-Content-Type-Options, Referrer-Policy, and Permissions-Policy; HSTS is enabled when secure cookies are configured.
- Demo seeding is blocked when running on Render.

## Limitations and required production work
- Login throttling is IP-based and stored in SQLite; it is not a distributed limiter and may affect users sharing a public IP.
- Email verification, password reset, MFA, account recovery, and abuse monitoring are not implemented.
- Listing photos accept JPG/PNG/WEBP, are re-encoded/resized, limited to 5 MB and 25 MP, and are served only to authorized viewers while pending. Supplier company documents accept PDF/JPG/PNG up to 5 MB, validate basic file signatures/content, use random stored names, and are kept under a private upload subdirectory. Downloads require the owning supplier or admin role; admin review records reviewer, decision, timestamp, and rejection note. This is an internal document review workflow, not external verification of legal validity. Supplier-facing and admin-facing copy explicitly explains that an approved document is not a government registry check or a legal-validity guarantee.
- SQLite remains the default runtime. An opt-in PostgreSQL runtime is present on `development`, but route-level parity, full CI execution, concurrency, migration, backup/restore, and staging acceptance remain pending. Do not treat the adapter's presence as production approval.
- SQLite backup/restore CLI commands use the online backup API, integrity checks, explicit restore confirmation, and a pre-restore snapshot. The `db-status` command and `/health` endpoint also check foreign-key integrity and report violations. Off-site backup, encryption, retention, and scheduled drills are not configured.
- Uploads still use configured filesystem storage; shared object storage, malware scanning, retention/deletion controls, and encryption-at-rest validation remain pending.
- RC19 transaction evidence accepts only JPG/PNG/WEBP raster images, decodes and re-encodes pixels, strips EXIF/GPS and embedded metadata, assigns random private filenames, stores SHA-256/size metadata, and serves files only to active members of the buyer/supplier organizations on the linked order or AlatHub admins. Evidence is immutable in the database and downloads are private/no-store. Uploads are capped at 30 photos per order and 15 per member per 24 hours. PDF and office files are intentionally not accepted in this workflow. OCR is not implemented: users must not upload images containing phone numbers, emails, QR contact codes, or external links; visual contact leakage cannot be ruled out automatically. Private filesystem storage, off-host backup, encryption-at-rest verification, retention policy, and an independent security review remain release requirements.
- No independent penetration test, load test, or production deployment test has been completed.
- Terms and privacy pages are draft text and require legal review.
- External company registry verification, document authenticity checks, retention/deletion policy, malware scanning, and encryption at rest need further development.

Do not treat this document as a security certification or production-readiness declaration.


## Account suspension and reactivation

Admin account status changes are manual moderation actions, not an automated fraud finding. Every activation or deactivation requires a reason of at least 10 characters. The update checks the previous active state in the database so a stale admin screen cannot silently overwrite a newer decision. The action and reason are written to the audit log, and the affected account receives an in-app notification. Deactivation prevents login; reactivation does not erase the earlier history. Admins cannot deactivate their own account through this route.


## Request logging and correlation

HTTP access events are emitted as JSON to standard output with a server-generated request ID, method, Flask endpoint name, response status, and elapsed milliseconds. The logger deliberately excludes URL paths and query strings, client IP addresses, headers, request bodies, email addresses, phone numbers, passwords, CSRF tokens, and uploaded filenames. The response includes the generated `X-Request-ID` for support correlation. This is structured access logging only; centralized log retention, alerting, and an incident-response process remain deployment responsibilities.


## Listing and report moderation concurrency

Listing approval, rejection, and deactivation now validate the allowed prior status and use a conditional update against that exact status. Rejection and deactivation require a reason; the reason is retained in the listing moderation note, audit log, and supplier notification. Listing-report decisions also use a conditional status update so a stale admin screen cannot overwrite a newer decision or emit duplicate decision events. A report action only deactivates a listing that is still approved.


## Quotation revision and acceptance concurrency

Supplier revisions now update only quotations still in `submitted` state, and concurrent first submissions use the unique RFQ/supplier key as an idempotency boundary. Buyer acceptance/rejection/expiry uses conditional status updates. After acceptance, the order and commission snapshot are built from the accepted quotation row re-read after the status claim, preventing an earlier stale read from becoming the commercial snapshot. A rejected, expired, or accepted quotation cannot be overwritten by a later supplier revision.


Expired quotations are terminal: the runtime marks an expired submitted quote as `expired` and blocks supplier revisions from extending its validity. A buyer acceptance attempt and a supplier revision attempt both use conditional status updates to avoid reviving or overwriting a terminal quote.


## Moderation appeals and review fairness
Users can appeal a contact-filter event from their own account. The appeal stores the moderation event reference, reason category already recorded by the filter, the user's explanation, and the review decision; it never restores or stores the original blocked input. Admin decisions are conditional, append-only in the event history, and notify the appellant. An accepted appeal is case-specific and does not create a global allow-list. Explanations and decisions are filtered for contact details before storage. Human review remains necessary because pattern filters can produce false positives and false negatives.


## Company invitation email
Company invitations can be sent through optional SMTP configured with SMTP_HOST/PORT/SECURITY/USERNAME/PASSWORD/FROM environment secrets. Only STARTTLS or implicit SSL is supported; plaintext SMTP is rejected. Invitation links are sent only over HTTPS, and PUBLIC_BASE_URL is used as the canonical host when configured. If delivery is unavailable, the invitation remains valid and the one-time link is shown to the company owner/admin for private manual delivery. SMTP secrets and raw invitation tokens are never written to the repository or application logs. The sender must verify the configured mailbox and domain policy before production use.
