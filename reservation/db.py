import sqlite3
from pathlib import Path

def connect(db_path: str):
    conn = sqlite3.connect(db_path, timeout=30, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn

def initialize(db_path: str):
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    try:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS tours (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            capacity INTEGER NOT NULL CHECK(capacity >= 0),
            reserved_seats INTEGER NOT NULL DEFAULT 0 CHECK(reserved_seats >= 0),
            deleted_at TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CHECK(reserved_seats <= capacity)
        );
        CREATE TABLE IF NOT EXISTS reservations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tour_id INTEGER NOT NULL REFERENCES tours(id),
            customer_name TEXT NOT NULL,
            seats INTEGER NOT NULL CHECK(seats > 0),
            status TEXT NOT NULL CHECK(status IN ('pending','confirmed','cancelled','expired')),
            idempotency_key TEXT NOT NULL UNIQUE,
            expires_at TEXT,
            deleted_at TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_reservations_expiry
            ON reservations(status, expires_at, deleted_at);
        CREATE TABLE IF NOT EXISTS reservation_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reservation_id INTEGER NOT NULL REFERENCES reservations(id),
            event_type TEXT NOT NULL,
            details TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """)
    finally:
        conn.close()
