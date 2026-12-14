# Group Tour Reservation & Inventory Service

A small FastAPI backend for a boutique group-tour operator. It reserves seats safely under concurrent orders, expires pending holds in a background worker, and retains records using soft deletes plus a restore path.

## Design note

- **Tours** store capacity and the number of seats currently held by pending or confirmed reservations.
- **Reservations** store customer/order data, status, expiry, and a unique idempotency key.
- **Reservation events** provide an append-only audit trail.
- All business records use soft deletion; there are no `DELETE` statements in the application. Retention/backup policy must preserve the database and backups for at least seven years.
- Reservation and expiry operations use explicit write transactions. SQLite `BEGIN IMMEDIATE` serializes writers; the conditional inventory update (`reserved_seats + requested <= capacity`) is a second guard. For a multi-instance production deployment, use PostgreSQL and `SELECT ... FOR UPDATE` (or an atomic conditional `UPDATE ... RETURNING`) with migrations and connection pooling.

### Important restore policy

Restoring a soft-deleted reservation restores its historical record only. It does **not** recreate a seat hold, because doing so could oversell a tour or revive an expired booking. A new reservation is required to acquire stock again.

## Requirements

- Python 3.10+
- pip

## Setup

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

## Run the API

```bash
uvicorn reservation.api:app --reload
```

Open `http://127.0.0.1:8000/docs`.

Example:
1. `POST /tours` with `{"name":"Swiss Alps","capacity":12}`
2. `POST /reservations` with `{"tour_id":1,"customer_name":"Asha","seats":3,"idempotency_key":"web-order-001"}`
3. `GET /tours/1/inventory`

A successful reservation returns `pending` with a 15-minute expiry. Confirm/cancel endpoints are also available.

## Run the expiry worker

In a second terminal:

```bash
python -m reservation.worker reservations.db
```

The worker checks every 30 seconds. The expiry operation is transactional and idempotent, so repeated runs or a worker restart do not release the same seats twice.

## Run tests

```bash
pytest -v
```

The parallel-order test starts 30 concurrent requests for a tour with 10 seats, each requesting 2 seats. Exactly five succeed; the remaining 25 receive `SoldOut`, and inventory remains exactly 10 reserved.

## Retention and operations

- Keep the production database, audit events, and backups for **at least seven years** under the agency's retention schedule.
- Do not use physical deletion or cascading deletes for retained business records.
- Restrict restore operations to authorized staff and log each restore.
- Configure encrypted backups, restore drills, access controls, and monitoring.
- Define jurisdiction-specific privacy/legal holds and retention exceptions before production use.

## Scope / production hardening

This is a runnable reference implementation, not a fully deployed production service. Before production: move to PostgreSQL for multi-host concurrency, add authentication/authorization, migrations, structured logging, rate limiting, payment integration, monitoring, and a durable scheduler (e.g. a managed job runner). Configure a durable database location rather than the default local file.
