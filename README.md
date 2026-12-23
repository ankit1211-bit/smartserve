# SmartServe – Cloud Restaurant Management System

A Flask + SQLite academic demonstration project inspired by the uploaded restaurant SaaS concept.

## Included features
- Staff login with Admin, Kitchen and Waiter roles
- Unique QR menu URL and downloadable QR image per table
- Customer menu, category filter, cart and order placement
- Live order status tracking (polling)
- Kitchen order status workflow: Pending → Preparing → Ready → Completed
- Call waiter / request bill service queue
- Split-bill per-guest calculator and demo payment record (does NOT charge money)
- Customer ratings and reviews
- Admin menu item create/availability controls
- Dashboard statistics and table links
- Responsive HTML/CSS/JavaScript UI

## Requirements
- Python 3.10+
- Windows, macOS or Linux
- Internet only needed to install packages / use hosted deployment

## Run locally (Windows PowerShell)
1. Extract the ZIP.
2. Open the extracted `SmartServe_Cloud_Restaurant` folder in VS Code.
3. Open Terminal → New Terminal.
4. Create a virtual environment:
   `py -m venv .venv`
5. Activate it:
   `.venv\Scripts\Activate.ps1`
   If PowerShell blocks activation, use Command Prompt:
   `.venv\Scripts\activate.bat`
6. Install dependencies:
   `py -m pip install -r requirements.txt`
7. Start:
   `py app.py`
8. Open `http://127.0.0.1:5000`
9. Staff login: `admin / Admin123!`
   Kitchen: `kitchen / Kitchen123!`
   Waiter: `waiter / Waiter123!`

Change demo passwords before sharing publicly. Set `SECRET_KEY` and `ADMIN_PASSWORD` environment variables for hosted use.

## Demo workflow
1. Login as admin.
2. In Table QR Links, open Table 1 customer menu in a new tab.
3. Add menu items and place an order.
4. Return to dashboard. Order appears in Live orders.
5. Login as kitchen (or use a separate browser/incognito window) and mark Preparing, Ready, Completed.
6. On customer tab press Refresh status.
7. Use Call waiter / Request bill; resolve the request in the waiter/admin dashboard.
8. Use Record demo payment and submit a review.
9. Admin can add menu items and toggle availability.

## Free deployment using Render + GitHub
This setup is for a presentation / prototype, not a production restaurant.

1. Create a GitHub account and a new **public or private** repository named `smartserve`.
2. Upload the extracted project files to the repository root (the folder contents, not an extra nested folder).
3. Sign in to Render and choose **New → Web Service**.
4. Connect GitHub and select the `smartserve` repository.
5. Runtime: Python. Build command: `pip install -r requirements.txt`.
6. Start command: `gunicorn app:app`.
7. Choose Free instance, then create the service.
8. In Render → Environment, set `SECRET_KEY` to a long random value and `ADMIN_PASSWORD` to a new strong password. Redeploy.
9. Open the generated `https://....onrender.com` URL and test `/health`, `/login`, and one table menu.

### Important free-hosting limitation
Render Free web services sleep after 15 minutes without traffic and may take about a minute to wake. Their local filesystem is ephemeral: the SQLite database can be reset when the service restarts, spins down or redeploys. Therefore use the hosted version for a temporary presentation/demo only. Do not store real customer data or rely on its order history. For persistent data, connect a managed PostgreSQL database and update the app's database adapter; free database tiers also have limits and may pause/expire. Check current provider terms before deployment.

## Troubleshooting
- `No module named flask`: activate `.venv`, then run `py -m pip install -r requirements.txt`.
- `requirements.txt not found`: terminal must be in the project root; run `dir` and confirm `app.py` and `requirements.txt` appear.
- `py is not recognized`: try `python --version` and use `python` instead of `py`.
- Port in use: close the other Flask process or set `PORT=5001`.
- `Forbidden`: use the correct staff role. Kitchen can update orders; waiter can resolve requests; admin can do both and manage menu.
- Hosted app sleeps: open the URL and wait for Render to wake it.
- Data disappeared on free host: expected with ephemeral SQLite; seed/demo data is recreated on app restart.

## Security / project scope
- This is a college project starter, not a production payment system.
- Payments are simulated; no card, UPI or bank credentials are collected.
- For real deployment add CSRF protection, rate limiting, secure cookie settings, database migrations, PostgreSQL, backups, audit logs, stronger role permissions and a compliant payment gateway.
- Change all demo credentials before publishing.
