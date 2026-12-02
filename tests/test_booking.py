from __future__ import annotations

import threading
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError

from app.extensions import db
from app.models import Booking, BookingItem, Payment, ScreeningSeat, Seat
from app.services.booking import cancel_booking, confirm_booking
from app.services.errors import ConflictError, ValidationError
from tests.support import make_movie, make_room, make_screening, make_user


def _available(screening_id: int, limit: int = 2):
    return (
        db.session.execute(
            select(ScreeningSeat)
            .where(ScreeningSeat.screening_id == screening_id, ScreeningSeat.status == "AVAILABLE")
            .order_by(ScreeningSeat.seat_id)
            .limit(limit)
        )
        .scalars()
        .all()
    )


def test_multi_seat_booking_creates_items_and_one_payment(app, seeded):
    seats = _available(seeded["screening"].id, 3)
    booking = confirm_booking(seeded["customer"].id, seeded["screening"].id, [s.id for s in seats])
    db.session.commit()

    assert booking.status == "CONFIRMED"
    assert booking.total_amount == Decimal("150.00")
    assert len(booking.items) == 3
    assert booking.payment.status == "SUCCESS"
    assert booking.payment.amount == Decimal("150.00")
    for seat in seats:
        db.session.refresh(seat)
        assert seat.status == "SOLD"
        assert seat.current_booking_id == booking.id


def test_second_booking_of_same_seat_is_rejected_without_partial_booking(app, seeded):
    seats = _available(seeded["screening"].id, 2)
    first = confirm_booking(seeded["customer"].id, seeded["screening"].id, [seats[0].id])
    db.session.commit()
    count_before = db.session.execute(select(func.count(Booking.id))).scalar_one()

    with pytest.raises(ConflictError):
        confirm_booking(seeded["customer"].id, seeded["screening"].id, [seats[0].id, seats[1].id])

    assert db.session.execute(select(func.count(Booking.id))).scalar_one() == count_before
    db.session.refresh(seats[1])
    assert seats[1].status == "AVAILABLE"
    assert db.session.get(ScreeningSeat, seats[0].id).current_booking_id == first.id


def test_duplicate_and_over_limit_selections_are_rejected_before_writing(app, seeded):
    seats = _available(seeded["screening"].id, 9)
    with pytest.raises(ValidationError):
        confirm_booking(seeded["customer"].id, seeded["screening"].id, [seats[0].id, seats[0].id])
    with pytest.raises(ValidationError):
        confirm_booking(seeded["customer"].id, seeded["screening"].id, [s.id for s in seats])

    assert db.session.execute(select(func.count(Booking.id))).scalar_one() == 0


def test_cross_auditorium_snapshot_is_rejected(app, seeded):
    other_room = make_room("Other Hall", rows=2, per_row=3)
    other_seat = db.session.execute(
        select(Seat).where(Seat.auditorium_id == other_room.id).limit(1)
    ).scalar_one()
    tampered = ScreeningSeat(
        screening_id=seeded["screening"].id,
        seat_id=other_seat.id,
        status="AVAILABLE",
    )
    db.session.add(tampered)
    db.session.commit()

    with pytest.raises(ConflictError):
        confirm_booking(seeded["customer"].id, seeded["screening"].id, [tampered.id])
    assert db.session.execute(select(func.count(Booking.id))).scalar_one() == 0


def test_cancel_releases_seats_and_preserves_booking_history(app, seeded):
    seat = _available(seeded["screening"].id, 1)[0]
    booking = confirm_booking(seeded["customer"].id, seeded["screening"].id, [seat.id])
    db.session.commit()
    booking_id = booking.id
    item_count = len(booking.items)

    cancel_booking(booking_id, actor_id=seeded["customer"].id)
    db.session.expire_all()

    cancelled = db.session.get(Booking, booking_id)
    released = db.session.get(ScreeningSeat, seat.id)
    payment = db.session.execute(select(Payment).where(Payment.booking_id == booking_id)).scalar_one()
    assert cancelled.status == "CANCELLED"
    assert cancelled.cancelled_at is not None
    assert len(cancelled.items) == item_count
    assert payment.status == "REFUNDED"
    assert released.status == "AVAILABLE"
    assert released.current_booking_id is None

    with pytest.raises(ConflictError):
        cancel_booking(booking_id, actor_id=seeded["customer"].id)


def test_seat_trigger_rejects_sold_without_booking(app, seeded):
    seat = _available(seeded["screening"].id, 1)[0]
    with pytest.raises(OperationalError) as caught:
        db.session.execute(
            text("UPDATE screening_seats SET status = 'SOLD' WHERE id = :id"),
            {"id": seat.id},
        )
        db.session.flush()
    assert "SOLD seat requires a booking" in str(caught.value)
    db.session.rollback()


def test_concurrent_same_seat_booking_has_exactly_one_winner(app, seeded):
    seat = _available(seeded["screening"].id, 1)[0]
    screening_id = seeded["screening"].id
    seat_id = seat.id
    user_a = seeded["customer"].id
    user_b = make_user("customer_b")
    db.session.commit()
    user_b_id = user_b.id

    barrier = threading.Barrier(2)
    results: list[tuple[str, object]] = []
    lock = threading.Lock()

    def worker(customer_id: int):
        with app.app_context():
            try:
                barrier.wait(timeout=10)
                booking = confirm_booking(customer_id, screening_id, [seat_id])
                with lock:
                    results.append(("ok", booking.id))
            except Exception as exc:  # captured for assertion in the main thread
                with lock:
                    results.append(("error", exc))
            finally:
                db.session.remove()

    threads = [threading.Thread(target=worker, args=(uid,)) for uid in (user_a, user_b_id)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert len(results) == 2
    successes = [item for item in results if item[0] == "ok"]
    failures = [item for item in results if item[0] == "error"]
    assert len(successes) == 1
    assert len(failures) == 1
    assert isinstance(failures[0][1], ConflictError)
    # The main thread's session started a REPEATABLE READ transaction while
    # building the fixture, so end it before observing the workers' commits.
    db.session.rollback()
    assert db.session.execute(select(func.count(Booking.id))).scalar_one() == 1
    assert db.session.execute(
        select(func.count(BookingItem.id)).join(Booking).where(Booking.status == "CONFIRMED")
    ).scalar_one() == 1
