"""Screening scheduling, seat-map generation and conflict invariants."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from flask import current_app
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import (
    Auditorium,
    Booking,
    BookingItem,
    Movie,
    Screening,
    ScreeningSeat,
    Seat,
)
from app.services.errors import ConflictError, NotFoundError, ValidationError
from app.services.transaction import run_in_transaction
from app.utils.time import fmt_local, utc_now


def _utc_naive(value: datetime) -> datetime:
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _price(value) -> Decimal:
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValidationError("Ticket price must be a valid amount.") from exc
    if amount <= 0 or amount > Decimal("10000.00"):
        raise ValidationError("Ticket price must be greater than 0 and at most 10000.00.")
    return amount


def _cleanup_minutes() -> int:
    return int(current_app.config.get("SCREENING_CLEANUP_MINUTES", 15))


def _assert_auditorium_free(
    auditorium_id: int, start_at: datetime, end_at: datetime, exclude_id: int | None = None
) -> None:
    stmt = select(Screening).where(
        Screening.auditorium_id == auditorium_id,
        Screening.status != "CANCELLED",
        Screening.start_at < end_at,
        Screening.end_at > start_at,
    )
    if exclude_id is not None:
        stmt = stmt.where(Screening.id != exclude_id)
    clash = db.session.execute(stmt.order_by(Screening.start_at).limit(1)).scalar_one_or_none()
    if clash:
        raise ConflictError(
            "Scheduling conflict: this auditorium already has "
            f"'{clash.movie.title}' from {fmt_local(clash.start_at)} to {fmt_local(clash.end_at)} "
            "(times include the cleaning buffer)."
        )


def _lock_auditoriums(ids: set[int]) -> dict[int, Auditorium]:
    rows = (
        db.session.execute(
            select(Auditorium)
            .where(Auditorium.id.in_(sorted(ids)))
            .order_by(Auditorium.id)
            .with_for_update()
        )
        .scalars()
        .all()
    )
    found = {row.id: row for row in rows}
    if len(found) != len(ids):
        raise NotFoundError("Auditorium not found.")
    return found


def _seed_screening_seats(screening: Screening, auditorium: Auditorium) -> int:
    seats = (
        db.session.execute(
            select(Seat)
            .where(Seat.auditorium_id == auditorium.id, Seat.active.is_(True))
            .order_by(Seat.row_label, Seat.seat_number)
        )
        .scalars()
        .all()
    )
    if not seats:
        raise ValidationError("This auditorium has no active seats; configure seats before scheduling.")
    for seat in seats:
        db.session.add(
            ScreeningSeat(screening_id=screening.id, seat_id=seat.id, status="AVAILABLE")
        )
    return len(seats)


def create_screening(
    *, movie_id: int, auditorium_id: int, start_at: datetime, base_price
) -> Screening:
    """Create a screening and its seat snapshot atomically.

    The auditorium row is locked before the overlap query so two concurrent
    requests for the same room cannot both pass the conflict check.
    """
    start_utc = _utc_naive(start_at)
    price = _price(base_price)

    def operation() -> Screening:
        if start_utc <= utc_now():
            raise ValidationError("A new screening must start in the future.")
        movie = db.session.get(Movie, movie_id)
        if movie is None:
            raise NotFoundError("Movie not found.")
        if movie.status != "ACTIVE":
            raise ValidationError("Only active movies can be scheduled.")
        if movie.duration_minutes <= 0 or movie.duration_minutes > 600:
            raise ValidationError("Movie duration must be between 1 and 600 minutes.")

        auditorium = _lock_auditoriums({auditorium_id})[auditorium_id]
        if not auditorium.active:
            raise ValidationError("This auditorium is inactive.")

        end_utc = start_utc + timedelta(minutes=movie.duration_minutes + _cleanup_minutes())
        _assert_auditorium_free(auditorium.id, start_utc, end_utc)

        screening = Screening(
            movie_id=movie.id,
            auditorium_id=auditorium.id,
            start_at=start_utc,
            end_at=end_utc,
            base_price=price,
            status="SCHEDULED",
        )
        db.session.add(screening)
        db.session.flush()
        _seed_screening_seats(screening, auditorium)
        return screening

    try:
        return run_in_transaction(operation)
    except IntegrityError as exc:
        db.session.rollback()
        raise ConflictError("The screening could not be created due to a data conflict.") from exc


def update_screening(
    screening_id: int,
    *,
    movie_id: int,
    auditorium_id: int,
    start_at: datetime,
    base_price,
    status: str = "SCHEDULED",
) -> Screening:
    start_utc = _utc_naive(start_at)
    price = _price(base_price)
    if status not in {"SCHEDULED", "CANCELLED", "COMPLETED"}:
        raise ValidationError("Invalid screening status.")

    existing = db.session.get(Screening, screening_id)
    if existing is None:
        raise NotFoundError("Screening not found.")
    old_auditorium_id = existing.auditorium_id

    def operation() -> Screening:
        _lock_auditoriums({old_auditorium_id, auditorium_id})
        screening = db.session.execute(
            select(Screening)
            .where(Screening.id == screening_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if screening is None:
            raise NotFoundError("Screening not found.")

        movie = db.session.get(Movie, movie_id)
        if movie is None:
            raise NotFoundError("Movie not found.")
        if movie.status != "ACTIVE" and movie_id != screening.movie_id:
            raise ValidationError("Only active movies can be scheduled.")
        new_auditorium = db.session.get(Auditorium, auditorium_id)
        if new_auditorium is None:
            raise NotFoundError("Auditorium not found.")
        if not new_auditorium.active and auditorium_id != screening.auditorium_id:
            raise ValidationError("This auditorium is inactive.")

        # Locking read: include bookings committed after the wait.
        confirmed_rows = db.session.execute(
            select(Booking.id)
            .where(Booking.screening_id == screening.id, Booking.status == "CONFIRMED")
            .with_for_update()
        ).scalars().all()
        confirmed = len(confirmed_rows)
        schedule_changed = (
            movie_id != screening.movie_id
            or auditorium_id != screening.auditorium_id
            or start_utc != screening.start_at
        )
        if status == "CANCELLED" and confirmed:
            raise ConflictError("Cancel the confirmed bookings before cancelling this screening.")
        if schedule_changed and confirmed:
            raise ConflictError(
                "This screening already has confirmed bookings. Only the price can be edited."
            )
        if schedule_changed and start_utc <= utc_now():
            raise ValidationError("A modified screening must still start in the future.")
        if status == "SCHEDULED" and start_utc <= utc_now():
            raise ValidationError("Only a future screening can be marked as scheduled.")

        end_utc = start_utc + timedelta(minutes=movie.duration_minutes + _cleanup_minutes())
        if status != "CANCELLED":
            _assert_auditorium_free(auditorium_id, start_utc, end_utc, exclude_id=screening.id)

        if auditorium_id != screening.auditorium_id:
            history = db.session.execute(
                select(func.count(BookingItem.id))
                .join(ScreeningSeat, BookingItem.screening_seat_id == ScreeningSeat.id)
                .where(ScreeningSeat.screening_id == screening.id)
            ).scalar_one()
            if history:
                raise ConflictError(
                    "This screening has booking history, so its auditorium cannot be changed."
                )
            db.session.execute(
                delete(ScreeningSeat).where(ScreeningSeat.screening_id == screening.id)
            )
            screening.auditorium_id = auditorium_id
            db.session.flush()
            _seed_screening_seats(screening, new_auditorium)

        screening.movie_id = movie.id
        screening.start_at = start_utc
        screening.end_at = end_utc
        screening.base_price = price
        screening.status = status
        return screening

    try:
        return run_in_transaction(operation)
    except IntegrityError as exc:
        db.session.rollback()
        raise ConflictError("The screening update conflicts with existing data.") from exc


def bulk_create_seats(
    auditorium_id: int,
    *,
    row_count: int,
    seats_per_row: int,
    seat_type: str = "STANDARD",
    replace_existing: bool = False,
) -> int:
    """Create a rectangular A1.. seat layout.

    Existing seat rows are never silently deleted.  Replacing is only allowed
    when the auditorium has no screening history at all.
    """
    if seat_type not in {"STANDARD", "PREMIUM", "ACCESSIBLE"}:
        raise ValidationError("Invalid seat type.")
    if not 1 <= row_count <= 26:
        raise ValidationError("Row count must be between 1 and 26.")
    if not 1 <= seats_per_row <= 30:
        raise ValidationError("Seats per row must be between 1 and 30.")
    if row_count * seats_per_row > 520:
        raise ValidationError("A single auditorium cannot exceed 520 seats.")

    def operation() -> int:
        auditorium = db.session.execute(
            select(Auditorium).where(Auditorium.id == auditorium_id).with_for_update()
        ).scalar_one_or_none()
        if auditorium is None:
            raise NotFoundError("Auditorium not found.")

        existing_rows = (
            db.session.execute(select(func.count(Seat.id)).where(Seat.auditorium_id == auditorium_id))
            .scalar_one()
        )
        if existing_rows and not replace_existing:
            raise ConflictError("This auditorium already has seats; enable replace to regenerate.")
        if existing_rows:
            history = db.session.execute(
                select(func.count(ScreeningSeat.id))
                .join(Seat, ScreeningSeat.seat_id == Seat.id)
                .where(Seat.auditorium_id == auditorium_id)
            ).scalar_one()
            if history:
                raise ConflictError(
                    "Seat layout cannot be replaced because screening history references these seats."
                )
            db.session.execute(delete(Seat).where(Seat.auditorium_id == auditorium_id))
            db.session.flush()

        for row_index in range(row_count):
            row_label = chr(ord("A") + row_index)
            for number in range(1, seats_per_row + 1):
                db.session.add(
                    Seat(
                        auditorium_id=auditorium.id,
                        row_label=row_label,
                        seat_number=number,
                        seat_type=seat_type,
                        active=True,
                    )
                )
        return row_count * seats_per_row

    try:
        return run_in_transaction(operation)
    except IntegrityError as exc:
        db.session.rollback()
        raise ConflictError("Seat positions conflict with the existing layout.") from exc


def deactivate_seat(seat_id: int) -> Seat:
    def operation() -> Seat:
        seat = db.session.execute(
            select(Seat).where(Seat.id == seat_id).with_for_update()
        ).scalar_one_or_none()
        if seat is None:
            raise NotFoundError("Seat not found.")
        used = db.session.execute(
            select(func.count(ScreeningSeat.id)).where(ScreeningSeat.seat_id == seat.id)
        ).scalar_one()
        if used:
            raise ConflictError(
                "This seat belongs to an existing screening snapshot and cannot be deactivated."
            )
        seat.active = False
        return seat

    return run_in_transaction(operation)


def _assert_no_future_screenings(auditorium_id: int) -> None:
    # Current read after waiting for the auditorium lock.
    future = db.session.execute(
        select(Screening.id)
        .where(
            Screening.auditorium_id == auditorium_id,
            Screening.status == "SCHEDULED",
            Screening.start_at > utc_now(),
        )
        .with_for_update()
    ).scalars().all()
    if future:
        raise ConflictError("Cancel future screenings before deactivating this auditorium.")


def update_auditorium(
    auditorium_id: int, *, name: str, auditorium_type: str, active: bool
) -> Auditorium:
    """Update room metadata and enforce the deactivation invariant atomically.

    Editing an existing room through the back office used to write ``active``
    directly, which let staff deactivate a room with future screenings.  All
    edit paths now go through this service.
    """
    clean_name = (name or "").strip()
    clean_type = (auditorium_type or "").strip()
    if not clean_name:
        raise ValidationError("Auditorium name is required.")
    if not clean_type:
        raise ValidationError("Auditorium type is required.")

    def operation() -> Auditorium:
        auditorium = db.session.execute(
            select(Auditorium).where(Auditorium.id == auditorium_id).with_for_update()
        ).scalar_one_or_none()
        if auditorium is None:
            raise NotFoundError("Auditorium not found.")
        if auditorium.active and not active:
            _assert_no_future_screenings(auditorium.id)
        auditorium.name = clean_name
        auditorium.auditorium_type = clean_type
        auditorium.active = bool(active)
        return auditorium

    return run_in_transaction(operation)


def deactivate_auditorium(auditorium_id: int) -> Auditorium:
    def operation() -> Auditorium:
        auditorium = db.session.execute(
            select(Auditorium).where(Auditorium.id == auditorium_id).with_for_update()
        ).scalar_one_or_none()
        if auditorium is None:
            raise NotFoundError("Auditorium not found.")
        if auditorium.active:
            _assert_no_future_screenings(auditorium.id)
        auditorium.active = False
        return auditorium

    return run_in_transaction(operation)
