# AgriLink — Farmer Market Linkage Platform

A Flask + SQLite academic prototype with separate Farmer/FPO, Buyer and Admin workspaces. It includes demo accounts, preloaded sample lots/offers, net-return calculation, account approval, offer workflow and a live mandi-price lookup.

## Run locally (Windows)
1. Install Python 3.10+.
2. Open a terminal in this folder.
3. `py -m venv .venv`
4. `.venv\Scripts\activate`
5. `pip install -r requirements.txt`
6. `py app.py`
7. Open `http://127.0.0.1:5000`.

## Demo logins
All demo accounts are active and share one local database.

| Role | Email | Password |
|---|---|---|
| Admin | admin@agrilink.local | Admin@12345 |
| Farmer | farmer.ravi@agrilink.demo | Farmer@123 |
| Farmer / FPO | fpo.lakshmi@agrilink.demo | Farmer@123 |
| Farmer | farmer.suresh@agrilink.demo | Farmer@123 |
| Buyer | buyer.freshcart@agrilink.demo | Buyer@123 |
| Buyer | buyer.metro@agrilink.demo | Buyer@123 |

**Change demo passwords before any public use.** Demo farmer lots and offers are illustrative training records, not actual farmer registrations or binding trade offers.

## Market data provenance
The default live lookup uses `https://api.dharun.dev/v1/mandi`, a third-party API that documents its feed as Agmarknet-derived and refreshed from data.gov.in. This is not an official government API endpoint and its availability/schema are controlled by the provider. Each result's reported date should be checked. If it is unavailable, the app shows an unavailable state rather than inventing live prices.

Official dataset catalogue: https://data.gov.in/catalog/current-daily-price-various-commodities-various-markets-mandi
Official API resource page: https://data.gov.in/apis/9ef84268-d588-465a-a308-a864a43d0070 (currently indicates that an API for this resource does not exist; request access from the portal if official API access is required).

## Deploy to Render (quick public demo)
1. Create a GitHub account/repository and upload the contents of this folder (not the parent ZIP).
2. In Render, choose **New → Web Service**, connect the repository.
3. Build command: `pip install -r requirements.txt`
4. Start command: `gunicorn app:app`
5. Add environment variable `SECRET_KEY` with a long random value. Add `LIVE_MANDI_API_URL` = `https://api.dharun.dev/v1/mandi`.
6. Deploy; use the generated `https://...onrender.com` URL.

**Important hosting limitation:** this quick Render free deployment uses SQLite on an ephemeral filesystem. Demo data is recreated at startup, but registrations/listings/offers created by visitors can be lost after a restart, redeploy or spin-down. Render documents that free services lose local filesystem changes and cannot attach persistent disks. For persistent shared accounts and transactions, migrate SQLite to managed PostgreSQL before treating this as a real service.

## Project scope / honesty
This is a functional academic prototype, not a production agricultural exchange. It does not process payments, verify farmer identity, guarantee produce quality, provide logistics or make legally binding contracts. Market prices are reference information; users should confirm with the mandi before a sale.
