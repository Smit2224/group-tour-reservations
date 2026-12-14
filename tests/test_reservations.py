from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import pytest
from reservation.service import SoldOut, ReservationError, NotFound

def test_reserve_and_inventory(service):
    tour = service.create_tour("Alpine Escape", 10)
    r = service.reserve(tour, "Asha", 4, "order-1")
    assert r["status"] == "pending"
    assert service.inventory(tour) == {"capacity": 10, "reserved": 4, "available": 6}

def test_parallel_orders_never_oversell(service):
    tour = service.create_tour("Island Group", 10)
    def attempt(i):
        try:
            service.reserve(tour, f"Customer {i}", 2, f"parallel-{i}")
            return "accepted"
        except SoldOut:
            return "rejected"
    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(attempt, range(30)))
    stock = service.inventory(tour)
    assert results.count("accepted") == 5
    assert results.count("rejected") == 25
    assert stock == {"capacity": 10, "reserved": 10, "available": 0}

def test_expiry_releases_inventory_once(service):
    tour = service.create_tour("Desert Trail", 5)
    reservation = service.reserve(tour, "Ravi", 3, "expire-1")
    old_time = datetime.now(timezone.utc) + timedelta(days=1)
    assert service.release_expired(now=old_time) == 1
    assert service.release_expired(now=old_time) == 0
    assert service.inventory(tour)["available"] == 5

def test_confirmed_reservation_is_not_expired(service):
    tour = service.create_tour("City Break", 4)
    r = service.reserve(tour, "Mina", 2, "confirm-1")
    service.confirm(r["id"])
    assert service.release_expired(now=datetime.now(timezone.utc) + timedelta(days=2)) == 0
    assert service.inventory(tour)["reserved"] == 2

def test_idempotency_returns_same_order(service):
    tour = service.create_tour("Coastal Tour", 3)
    first = service.reserve(tour, "Lee", 1, "same-key")
    second = service.reserve(tour, "Lee", 1, "same-key")
    assert first["id"] == second["id"]
    assert service.inventory(tour)["reserved"] == 1

def test_idempotency_key_cannot_change_payload(service):
    tour = service.create_tour("Forest Tour", 5)
    service.reserve(tour, "Lee", 1, "fixed-key")
    with pytest.raises(ReservationError):
        service.reserve(tour, "Lee", 2, "fixed-key")

def test_soft_delete_and_restore_preserve_history(service):
    tour = service.create_tour("Heritage Tour", 4)
    r = service.reserve(tour, "Noor", 2, "restore-1")
    service.soft_delete_reservation(r["id"])
    assert service.inventory(tour)["available"] == 4
    restored = service.restore_reservation(r["id"])
    assert restored["deleted_at"] is None
    assert restored["status"] == "pending"
    # Restore is historical only; it must not recreate an expired/removed stock hold.
    assert service.inventory(tour)["available"] == 4

def test_cancel_releases_stock_once(service):
    tour = service.create_tour("Valley Tour", 4)
    r = service.reserve(tour, "Kai", 3, "cancel-1")
    service.cancel(r["id"])
    assert service.inventory(tour)["available"] == 4
    with pytest.raises(Exception):
        service.cancel(r["id"])
