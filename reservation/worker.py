"""Run with: python -m reservation.worker [database path]"""
import sys, time
from .db import initialize
from .service import ReservationService

def run(db_path="reservations.db", interval_seconds=30):
    initialize(db_path)
    service = ReservationService(db_path)
    while True:
        count = service.release_expired()
        if count:
            print(f"Released {count} expired reservation(s)", flush=True)
        time.sleep(interval_seconds)

if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "reservations.db")
