from datetime import datetime, timedelta, timezone
from .db import connect

class ReservationError(Exception): pass
class NotFound(ReservationError): pass
class SoldOut(ReservationError): pass
class InvalidTransition(ReservationError): pass

def _now():
    return datetime.now(timezone.utc)

def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat()

class ReservationService:
    def __init__(self, db_path: str, reservation_minutes: int = 15):
        self.db_path = db_path
        self.reservation_minutes = reservation_minutes

    def create_tour(self, name: str, capacity: int) -> int:
        if capacity < 0:
            raise ValueError("capacity cannot be negative")
        conn = connect(self.db_path)
        try:
            cur = conn.execute("INSERT INTO tours(name, capacity) VALUES (?, ?)", (name, capacity))
            return cur.lastrowid
        finally:
            conn.close()

    def reserve(self, tour_id: int, customer_name: str, seats: int, idempotency_key: str):
        if seats <= 0:
            raise ValueError("seats must be greater than zero")
        if not idempotency_key:
            raise ValueError("idempotency_key is required")
        conn = connect(self.db_path)
        try:
            # SQLite's BEGIN IMMEDIATE obtains the write reservation before reading stock.
            # This serializes competing writers; the conditional UPDATE is an additional
            # invariant guard. On PostgreSQL, use SELECT ... FOR UPDATE instead.
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT * FROM reservations WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            if existing:
                if existing["tour_id"] != tour_id or existing["seats"] != seats:
                    raise ReservationError("idempotency key reused with different request")
                conn.commit()
                return dict(existing)

            tour = conn.execute(
                "SELECT * FROM tours WHERE id = ? AND deleted_at IS NULL", (tour_id,)
            ).fetchone()
            if not tour:
                raise NotFound("tour not found")
            updated = conn.execute(
                """UPDATE tours SET reserved_seats = reserved_seats + ?
                   WHERE id = ? AND deleted_at IS NULL
                   AND reserved_seats + ? <= capacity""",
                (seats, tour_id, seats)
            )
            if updated.rowcount != 1:
                raise SoldOut("not enough seats available")
            expiry = _iso(_now() + timedelta(minutes=self.reservation_minutes))
            cur = conn.execute(
                """INSERT INTO reservations
                   (tour_id, customer_name, seats, status, idempotency_key, expires_at)
                   VALUES (?, ?, ?, 'pending', ?, ?)""",
                (tour_id, customer_name, seats, idempotency_key, expiry)
            )
            reservation_id = cur.lastrowid
            conn.execute(
                "INSERT INTO reservation_events(reservation_id,event_type) VALUES (?, 'reserved')",
                (reservation_id,)
            )
            row = conn.execute("SELECT * FROM reservations WHERE id = ?", (reservation_id,)).fetchone()
            conn.commit()
            return dict(row)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def confirm(self, reservation_id: int):
        return self._transition(reservation_id, "confirmed", allowed=("pending",), release=False)

    def cancel(self, reservation_id: int):
        return self._transition(reservation_id, "cancelled", allowed=("pending", "confirmed"), release=True)

    def _transition(self, reservation_id, target, allowed, release):
        conn = connect(self.db_path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM reservations WHERE id=? AND deleted_at IS NULL", (reservation_id,)
            ).fetchone()
            if not row:
                raise NotFound("reservation not found")
            if row["status"] not in allowed:
                raise InvalidTransition(f"cannot change {row['status']} to {target}")
            if release:
                conn.execute("UPDATE tours SET reserved_seats=reserved_seats-? WHERE id=?",
                             (row["seats"], row["tour_id"]))
            conn.execute("UPDATE reservations SET status=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                         (target, reservation_id))
            conn.execute("INSERT INTO reservation_events(reservation_id,event_type) VALUES (?,?)",
                         (reservation_id, target))
            result = conn.execute("SELECT * FROM reservations WHERE id=?", (reservation_id,)).fetchone()
            conn.commit()
            return dict(result)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def release_expired(self, now=None) -> int:
        """Release all expired pending holds. Safe to run repeatedly and after worker restarts."""
        cutoff = _iso(now or _now())
        conn = connect(self.db_path)
        released = 0
        try:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                """SELECT id, tour_id, seats FROM reservations
                   WHERE status='pending' AND expires_at <= ? AND deleted_at IS NULL""",
                (cutoff,)
            ).fetchall()
            for row in rows:
                changed = conn.execute(
                    """UPDATE reservations SET status='expired', updated_at=CURRENT_TIMESTAMP
                       WHERE id=? AND status='pending' AND deleted_at IS NULL""", (row["id"],)
                ).rowcount
                if changed:
                    conn.execute("UPDATE tours SET reserved_seats=reserved_seats-? WHERE id=?",
                                 (row["seats"], row["tour_id"]))
                    conn.execute(
                        "INSERT INTO reservation_events(reservation_id,event_type) VALUES (?, 'expired')",
                        (row["id"],)
                    )
                    released += 1
            conn.commit()
            return released
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def soft_delete_reservation(self, reservation_id: int):
        conn = connect(self.db_path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM reservations WHERE id=? AND deleted_at IS NULL",
                               (reservation_id,)).fetchone()
            if not row:
                raise NotFound("active reservation not found")
            # A soft delete must not silently hold inventory forever.
            if row["status"] in ("pending", "confirmed"):
                conn.execute("UPDATE tours SET reserved_seats=reserved_seats-? WHERE id=?",
                             (row["seats"], row["tour_id"]))
            conn.execute("UPDATE reservations SET deleted_at=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                         (_iso(_now()), reservation_id))
            conn.execute("INSERT INTO reservation_events(reservation_id,event_type) VALUES (?, 'soft_deleted')",
                         (reservation_id,))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def restore_reservation(self, reservation_id: int):
        conn = connect(self.db_path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM reservations WHERE id=? AND deleted_at IS NOT NULL",
                               (reservation_id,)).fetchone()
            if not row:
                raise NotFound("deleted reservation not found")
            # Restore history without rebooking stock; restoration never resurrects a hold.
            conn.execute("UPDATE reservations SET deleted_at=NULL, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                         (reservation_id,))
            conn.execute("INSERT INTO reservation_events(reservation_id,event_type,details) VALUES (?, 'restored', 'historical restore; inventory unchanged')",
                         (reservation_id,))
            conn.commit()
            return dict(conn.execute("SELECT * FROM reservations WHERE id=?", (reservation_id,)).fetchone())
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def inventory(self, tour_id: int):
        conn = connect(self.db_path)
        try:
            row = conn.execute("SELECT capacity, reserved_seats FROM tours WHERE id=? AND deleted_at IS NULL",
                               (tour_id,)).fetchone()
            if not row:
                raise NotFound("tour not found")
            return {"capacity": row["capacity"], "reserved": row["reserved_seats"],
                    "available": row["capacity"] - row["reserved_seats"]}
        finally:
            conn.close()
