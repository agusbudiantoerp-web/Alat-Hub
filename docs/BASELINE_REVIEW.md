> **Catatan:** Dokumen ini adalah catatan historis atas arsip MVP awal yang diperiksa sebelum pengembangan lanjutan. Temuan di bawah tidak menggambarkan seluruh kondisi repository saat ini; banyak kontrol dan alur yang disebut belum tersedia telah dibangun setelah baseline tersebut. Gunakan README.md, docs/ROADMAP.md, dan pengujian terkini untuk status implementasi sekarang.

# Local MVP Baseline Review

Source inspected: AlatHub_Marketplace_MVP_Deploy ZIP archive supplied in this conversation.

## Files found in the archive

- app.py
- requirements.txt
- Procfile
- render.yaml
- .env.example
- run_windows.bat
- README.md
- tests/test_smoke.py
- templates: base, home, marketplace, listing detail/form, auth, dashboard, RFQ form, 403, listing card
- static/style.css

No SQLite database file was included in this ZIP archive. The local database used during the manual browser test is therefore not part of this source archive.

## Manually demonstrated behavior (reported from local browser testing)

- Home page and marketplace render.
- Buyer, Supplier, and Admin demo accounts can access their respective dashboards.
- Supplier dashboard displays its demo listings.
- Buyer can submit an RFQ and see it on the Buyer dashboard.
- Supplier dashboard displays that RFQ.
- Supplier can submit an offer.
- Buyer dashboard displays the submitted offer.
- Admin dashboard displays listings and RFQs.

These are user-observed manual results. They are not automated test results.

## Source-level findings

### Authorization and data visibility

- The marketplace query filters by active=True but does not require verified=True.
- The home-page equipment and parts queries also filter only by active=True.
- The public listing detail route checks active but does not check verified.
- The Supplier dashboard query currently loads all RFQs, not only RFQs matched to that supplier.
- The new_rfq route requires login but does not restrict creation to Buyer role.
- The make_offer route permits Supplier and Admin roles; it does not prevent duplicate offers by the same supplier for the same RFQ.
- The RFQ submission route accepts a category string without validating it against the supported categories.
- The listing creation route converts price and stock directly; malformed values can raise exceptions instead of returning a validation message.

### Quotation semantics

- Offer stores price, lead_time, and notes.
- There is no explicit unit price basis, currency, quantity, tax, delivery/mobilization charge, or valid-until timestamp.
- The dashboard displays lead_time; it must not be interpreted as quotation validity.
- There is no buyer accept/decline workflow, quotation comparison workflow, or order creation workflow.

### Security and operations

- The application has a development fallback SECRET_KEY. Production must require a strong secret from environment configuration.
- Browser forms do not currently show CSRF protection.
- Authentication rate limiting is not present in the inspected source.
- The current data model has no company verification/document workflow or append-only audit history.
- The seed-demo command creates accounts with published demo credentials. It must never be run in production, and production setup instructions must not instruct operators to seed those credentials.
- Database setup uses create_all; a migration framework is needed for controlled schema upgrades.
- The current smoke test is minimal and does not cover the core business workflow or security boundaries.

## Important interpretation

The local MVP is a useful proof of concept and a baseline for continued development. It is not production-ready. Do not deploy it publicly with the current default secret, demo seed accounts, or current authorization and listing-visibility behavior.

## Next action

Import the source files into this repository after excluding local secrets, virtual environments, caches, and any database containing private or personal data. Then add isolated automated tests before changing business logic.
