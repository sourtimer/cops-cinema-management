"""Seat booking, simulated payment and cancellation services.

The two critical invariants live here:

* a ``screening_seats`` row can be sold to at most one active booking, enforced
  by a row lock plus the database unique key;
* cancelling releases the locked inventory rows but keeps booking history.
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from flask import current_app
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Booking, BookingItem, Payment, Screening, ScreeningSeat, Seat
from app.services.errors import ConflictError, DomainError, NotFoundError, ValidationError
from app.services.transaction import run_in_transaction
from app.utils.time import utc_now


def _normalise_seat_ids(raw_ids) -> list[int]:
    result: list[int] = []
    for value in raw_ids:
        try:
            seat_id = int(value)
        except (TypeError, ValueError) as exc:
            raise ValidationError("Seat selection contains an invalid id.") from exc
        if seat_id <= 0:
            raise ValidationError("Seat selection contains an invalid id.")
        result.append(seat_id)
    if not result:
        raise ValidationError("Please select at least one seat.")
    if len(result) != len(set(result)):
        raise ValidationError("The same seat was selected more than once.")
    limit = int(current_app.config.get("MAX_SEATS_PER_BOOKING", 8))
    if len(result) > limit:
        raise ValidationError(f"You can buy at most {limit} seats per booking.")
    return result


def confirm_booking(customer_id: int, screening_id: int, seat_ids: list[int]) -> Booking:
    normalised = _normalise_seat_ids(seat_ids)

    def operation() -> Booking:
        screening_row = db.session.execute(
            select(Screening)
            .where(Screening.id == screening_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if screening_row is None:
            raise NotFoundError("Screening not found.")
        if screening_row.status != "SCHEDULED":
            raise ConflictError("This screening is not open for booking.")
        cutoff = int(current_app.config.get("BOOKING_CUTOFF_MINUTES", 0))
        if screening_row.start_at <= utc_now() + timedelta(minutes=cutoff):
            raise ConflictError("Online sales for this screening have closed.")
        if not screening_row.movie or screening_row.movie.status != "ACTIVE":
            raise ValidationError("This movie is not currently on sale.")
        if not screening_row.auditorium or not screening_row.auditorium.active:
            raise ValidationError("This auditorium is unavailable.")

        inventory = (
            db.session.execute(
                select(ScreeningSeat)
                .where(
                    ScreeningSeat.screening_id == screening_row.id,
                    ScreeningSeat.id.in_(normalised),
                )
                .order_by(ScreeningSeat.id.asc())
                .with_for_update()
            )
            .scalars()
            .all()
        )
        if len(inventory) != len(normalised):
            raise ConflictError("One or more selected seats do not belong to this screening.")

        for row in inventory:
            if row.status != "AVAILABLE" or row.current_booking_id is not None:
                label = row.seat.label if row.seat else f"#{row.seat_id}"
                raise ConflictError(f"Seat {label} is no longer available. No seats were booked.")
            if row.seat.auditorium_id != screening_row.auditorium_id:
                raise ConflictError(
                    "A selected seat belongs to a different auditorium than the screening."
                )
            if not row.seat.active:
                raise ConflictError(f"Seat {row.seat.label} is inactive.")

        unit_price = Decimal(screening_row.base_price).quantize(Decimal("0.01"))
        total = (unit_price * len(inventory)).quantize(Decimal("0.01"))
        booking = Booking(
            customer_id=customer_id,
            screening_id=screening_row.id,
            status="CONFIRMED",
            total_amount=total,
        )
        db.session.add(booking)
        db.session.flush()

        for row in inventory:
            db.session.add(
                BookingItem(
                    booking_id=booking.id,
                    screening_seat_id=row.id,
                    ticket_price=unit_price,
                )
            )
            row.status = "SOLD"
            row.current_booking_id = booking.id

        db.session.add(
            Payment(
                booking_id=booking.id,
                amount=total,
                method="DEMO",
                status="SUCCESS",
            )
        )
        return booking

    try:
        return run_in_transaction(operation)
    except IntegrityError as exc:
        db.session.rollback()
        raise ConflictError(
            "A selected seat was taken by another order. No seats were booked."
        ) from exc


def cancel_booking(booking_id: int, *, actor_id: int, staff_override: bool = False) -> Booking:
    def operation() -> Booking:
        booking = db.session.execute(
            select(Booking)
            .where(Booking.id == booking_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if booking is None:
            raise NotFoundError("Booking not found.")
        if booking.customer_id != actor_id and not staff_override:
            raise DomainError("You cannot cancel a booking that belongs to another customer.")
        if booking.status == "CANCELLED":
            raise ConflictError("This booking has already been cancelled.")
        if booking.status != "CONFIRMED":
            raise ConflictError("Only confirmed bookings can be cancelled.")
        if booking.screening.start_at <= utc_now():
            raise ConflictError("This screening has already started; the booking cannot be cancelled online.")

        seats = (
            db.session.execute(
                select(ScreeningSeat)
                .where(ScreeningSeat.current_booking_id == booking.id)
                .order_by(ScreeningSeat.seat_id.asc())
                .with_for_update()
            )
            .scalars()
            .all()
        )
        item_count = db.session.execute(
            select(func.count(BookingItem.id)).where(BookingItem.booking_id == booking.id)
        ).scalar_one()
        if item_count != len(seats) or not seats:
            raise ConflictError(
                "Seat inventory is inconsistent with this booking; cancellation was rolled back."
            )
        for row in seats:
            if row.status != "SOLD":
                raise ConflictError(
                    "Seat inventory is inconsistent with this booking; cancellation was rolled back."
                )

        for row in seats:
            row.status = "AVAILABLE"
            row.current_booking_id = None
        booking.status = "CANCELLED"
        booking.cancelled_at = utc_now()
        if booking.payment:
            booking.payment.status = "REFUNDED"
        return booking

    return run_in_transaction(operation)
