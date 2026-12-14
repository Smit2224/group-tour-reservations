
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from .db import initialize
from .service import ReservationService, ReservationError, SoldOut, NotFound

DB_PATH = "reservations.db"
initialize(DB_PATH)
service = ReservationService(DB_PATH)

# Create FastAPI application first
app = FastAPI(title="Group Tour Reservations", version="1.0.0")


# Homepage
@app.get("/")
def home():
    return {
        "message": "Welcome to Group Tour Reservation System",
        "status": "running",
        "docs": "/docs",
        "features": [
            "Tour Management",
            "Seat Reservation",
            "Inventory Management",
            "Reservation Confirmation",
            "Reservation Cancellation"
        ]
    }


class TourIn(BaseModel):
    name: str
    capacity: int = Field(ge=0)


class ReservationIn(BaseModel):
    tour_id: int
    customer_name: str
    seats: int = Field(gt=0)
    idempotency_key: str


@app.post("/tours")
def create_tour(body: TourIn):
    return {"tour_id": service.create_tour(body.name, body.capacity)}


@app.post("/reservations")
def reserve(body: ReservationIn):
    try:
        return service.reserve(
            body.tour_id,
            body.customer_name,
            body.seats,
            body.idempotency_key
        )
    except SoldOut as exc:
        raise HTTPException(409, str(exc))
    except NotFound as exc:
        raise HTTPException(404, str(exc))
    except ReservationError as exc:
        raise HTTPException(400, str(exc))


@app.post("/reservations/{reservation_id}/confirm")
def confirm(reservation_id: int):
    try:
        return service.confirm(reservation_id)
    except ReservationError as exc:
        raise HTTPException(400, str(exc))


@app.post("/reservations/{reservation_id}/cancel")
def cancel(reservation_id: int):
    try:
        return service.cancel(reservation_id)
    except ReservationError as exc:
        raise HTTPException(400, str(exc))


@app.get("/tours/{tour_id}/inventory")
def inventory(tour_id: int):
    try:
        return service.inventory(tour_id)
    except NotFound as exc:
        raise HTTPException(404, str(exc))

