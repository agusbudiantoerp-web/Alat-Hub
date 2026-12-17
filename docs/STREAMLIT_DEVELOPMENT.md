# AlatHub Streamlit development console

This branch adds an isolated Streamlit Community Cloud entry point for development and testing.

## Current scope

- Read-only marketplace view backed by the existing Flask SQLAlchemy models.
- Filters for keyword, business type (sale/rental), unit category, brand, province, and unit year.
- Only published listings from verified companies are visible.
- Does not create tables, run migrations, or mutate business data.

## Not yet implemented

Registration/login, company profile editing, supplier listing submission, RFQ, orders,
admin verification, notifications, private uploads, and Midtrans are intentionally
not exposed through this first Streamlit slice. They must be implemented through
reviewed service/API adapters and tested against the existing Flask authorization
rules before being enabled.

## Deploy to Streamlit Community Cloud

1. Select repository `agusbudiantoerp-web/Alat-Hub`.
2. Select branch `streamlit-dev`.
3. Set the main file path to `streamlit_app.py`.
4. Add the secrets below, using a dedicated test database:

```toml
DATABASE_URL = "postgresql://USER:PASSWORD@HOST:5432/DBNAME"
SECRET_KEY = "replace-with-a-long-random-secret"
FLASK_ENV = "development"
```

5. Apply the repository's reviewed Alembic migrations to that test database before
   opening the app.

Never use production credentials or real customer/payment data. Streamlit Cloud's
local filesystem is not a durable database. Keep credentials in Streamlit Secrets,
not in Git.
