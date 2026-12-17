# AlatHub Streamlit development preview

This isolated branch provides an interactive Streamlit preview for product review and workflow simulation. It is not the production AlatHub backend.

## Demo features

- Marketplace navigation: heavy equipment, spare parts, rental, commodities, and professional/operational services.
- Search and filters for equipment listings, including business type, category, brand, year, and location.
- Commodity categories include coal, nickel, fill material, river sand, mountain sand, sugarcane, paddy, grain, rice, corn, coconut, and extensible supplier-defined categories.
- Services include survey and mapping, design and engineering calculations, construction, hauling, and freight/expedition.
- Demo registration and login with buyer and supplier roles.
- Suppliers can add temporary demo listings.
- Buyers can create temporary requests for quotation against listings.
- All demo accounts, listings, and RFQ activity are held in Streamlit session state and are not durable.

## Demo accounts

- Buyer: `buyer@alathub.demo` / `BuyerDemo123!`
- Supplier: `supplier@alathub.demo` / `SupplierDemo123!`

Users can also register a new account inside the demo session. Do not reuse real passwords.

## Important limitations

Demo authentication is separate from Flask authentication. It does not create a real AlatHub account, verify a company, send email, persist a listing, submit a real RFQ, create an order, or process a payment. Session data may be lost when the app restarts or the session expires.

When a test database is configured, the preview additionally displays published listings from verified companies. Static sample commodity and service listings remain clearly marked DEMO. It does not modify database records or run migrations.

## Deploy to Streamlit Community Cloud

1. Select repository `agusbudiantoerp-web/Alat-Hub`.
2. Select branch `streamlit-dev`.
3. Set main file path to `streamlit_app.py`.
4. For a database-backed preview, add a dedicated test database URL and a long random secret in Streamlit Secrets. For demo-only mode, no secrets are required.
5. Never use production credentials or real customer/payment data.
