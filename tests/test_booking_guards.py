"""Negative and permission paths around the booking workflow."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select, update

from app.extensions import db
from app.models import Booking, Payment, Screening, ScreeningSeat
from app.services.booking import confirm_booking
from app.utils.time import utc_now
from tests.support import login, make_user


def _available_seats(screening_id: int, limit: int = 20) -> list[ScreeningSeat]:
    return (
        db.session.execute(
            select(ScreeningSeat)
            .where(
                ScreeningSeat.screening_id == screening_id,
                ScreeningSeat.status == "AVAILABLE",
            )
            .order_by(ScreeningSeat.id)
            .limit(limit)
        )
        .scalars()
        .all()
    )


def _make_booking(seeded, count: int = 2):
    seats = _available_seats(seeded["screening"].id, count)
    booking = confirm_booking(
        seeded["customer"].id,
        seeded["screening"].id,
        [seat.id for seat in seats],
    )
    db.session.commit()
    return booking, seats


def test_checkout_without_seats_is_rejected_without_a_booking(app, client, seeded):
    login(client, "customer")
    response = client.post(
        "/booking/checkout",
        data={"screening_id": str(seeded["screening"].id)},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Please select at least one seat" in response.get_data(as_text=True)
    assert db.session.execute(select(func.count(Booking.id))).scalar_one() == 0


def test_checkout_rejects_more_than_eight_seats(app, client, seeded):
    seats = _available_seats(seeded["screening"].id, 9)
    login(client, "customer")
    response = client.post(
        "/booking/checkout",
        data={
            "screening_id": str(seeded["screening"].id),
            "seat_ids": [str(seat.id) for seat in seats],
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "at most 8 seats" in response.get_data(as_text=True)
    assert db.session.execute(select(func.count(Booking.id))).scalar_one() == 0


def test_checkout_requires_login(app, client, seeded):
    seats = _available_seats(seeded["screening"].id, 1)
    response = client.post(
        "/booking/checkout",
        data={"screening_id": str(seeded["screening"].id), "seat_ids": [str(seats[0].id)]},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert "/auth/login" in response.headers["Location"]


def test_another_customer_cannot_cancel_someone_elses_booking(app, client, seeded):
    booking, seats = _make_booking(seeded)
    other = make_user("other-customer")
    db.session.commit()
    login(client, other.username)

    response = client.post(f"/booking/{booking.id}/cancel")
    assert response.status_code == 403
    db.session.expire_all()
    assert db.session.get(Booking, booking.id).status == "CONFIRMED"
    assert db.session.get(ScreeningSeat, seats[0].id).status == "SOLD"


def test_staff_can_cancel_and_refund_a_customer_booking(app, client, seeded):
    booking, seats = _make_booking(seeded)
    login(client, "staff")
    response = client.post(f"/booking/{booking.id}/cancel", follow_redirects=True)
    assert response.status_code == 200
    assert "Booking cancelled" in response.get_data(as_text=True)

    db.session.expire_all()
    refreshed = db.session.get(Booking, booking.id)
    assert refreshed.status == "CANCELLED"
    assert refreshed.cancelled_at is not None
    assert db.session.get(Payment, refreshed.payment.id).status == "REFUNDED"
    for seat in seats:
        assert db.session.get(ScreeningSeat, seat.id).status == "AVAILABLE"
    assert len(refreshed.items) == len(seats)


def test_booking_cannot_be_cancelled_after_the_screening_starts(app, client, seeded):
    booking, seats = _make_booking(seeded)
    db.session.execute(
        update(Screening)
        .where(Screening.id == seeded["screening"].id)
        .values(
            start_at=utc_now() - timedelta(hours=2),
            end_at=utc_now() - timedelta(hours=1),
        )
    )
    db.session.commit()
    db.session.expire_all()

    login(client, "customer")
    response = client.post(f"/booking/{booking.id}/cancel", follow_redirects=True)
    assert response.status_code == 200
    assert "already started" in response.get_data(as_text=True)

    refreshed = db.session.get(Booking, booking.id)
    assert refreshed.status == "CONFIRMED"
    assert refreshed.total_amount == Decimal("100.00")
    assert db.session.get(ScreeningSeat, seats[0].id).status == "SOLD"
