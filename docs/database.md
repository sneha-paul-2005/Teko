# Teko database (Step 1)

| Table | Purpose |
|---|---|
| merchants | Business accounts: login, API key hash, encrypted gateway keys, recovery policy |
| customers | A merchant's customers, with an opt-out flag |
| payments | Payment attempts from the gateway (amounts in paise) |
| cases | One recovery effort per failure, with lifecycle status |
| actions | Retries, emails, payment links and escalations, scheduled or done |
| audit_logs | Append-only record of every decision and the reason |
| events_raw | Every incoming event as received; unique key prevents duplicates |

Lifecycle: received -> diagnosed -> decided -> acted -> resolved | escalated | closed

Money is stored as whole numbers in the smallest unit (paise), never decimals.

Create the tables: `cd backend` then `alembic upgrade head`.
