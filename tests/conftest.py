import pytest
from reservation.db import initialize
from reservation.service import ReservationService

@pytest.fixture
def service(tmp_path):
    path = str(tmp_path / "test.db")
    initialize(path)
    return ReservationService(path, reservation_minutes=15)
