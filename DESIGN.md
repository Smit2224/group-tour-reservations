# Design note

## Data model
- `tours`: capacity, reserved-seat counter, soft-delete timestamp.
- `reservations`: order/customer, seats, state, expiry, unique idempotency key, soft-delete timestamp.
- `reservation_events`: append-only audit events.

## Algorithms
- **Reserve:** acquire write transaction (`BEGIN IMMEDIATE`), check idempotency key, conditionally increment reserved seats only if capacity permits, insert pending reservation and audit event, commit.
- **Confirm/cancel:** validate state transition in a write transaction. Cancellation releases inventory once.
- **Expiry worker:** transactionally select expired pending reservations; conditionally transition each from pending to expired; release inventory only when that transition succeeds.
- **Retention:** no physical deletes. Soft delete releases active inventory; restore restores the historical row only, never inventory.

## Edge cases
Concurrent orders, retries, idempotency-key payload mismatch, insufficient capacity, duplicate expiry runs, confirmed bookings, repeated cancellation, missing/deleted tours, worker restarts, and restore without rebooking.

SQLite serializes writers; use PostgreSQL row locks or atomic conditional updates for horizontally scaled production deployments.
