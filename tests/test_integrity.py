from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DataError, IntegrityError, OperationalError

from app.extensions import db
from app.models import ScreeningSeat
from app.services.booking import confirm_booking
from app.services.operations import assign_employee, create_shift
from app.services.scheduling import create_screening
from app.utils.time import utc_now
from tests.support import make_movie, make_room, make_screening, make_user


def test_duplicate_username_and_seat_position_are_rejected(app, seeded):
    with pytest.raises(IntegrityError):
        db.session.execute(
            text(
                "INSERT INTO users (username, email, password_hash, role, active, created_at) "
                "VALUES ('customer', 'other@example.com', 'x', 'CUSTOMER', 1, UTC_TIMESTAMP())"
            )
        )
        db.session.flush()
    db.session.rollback()

    seat = db.session.execute(select(ScreeningSeat)).scalars().first().seat
    with pytest.raises(IntegrityError):
        db.session.execute(
            text(
                "INSERT INTO seats (auditorium_id, row_label, seat_number, seat_type, active) "
                "VALUES (:room, :row, :number, 'STANDARD', 1)"
            ),
            {"room": seat.auditorium_id, "row": seat.row_label, "number": seat.seat_number},
        )
        db.session.flush()
    db.session.rollback()


def test_foreign_key_and_not_null_constraints_are_enforced(app, seeded):
    with pytest.raises(IntegrityError):
        db.session.execute(
            text(
                "INSERT INTO bookings (customer_id, screening_id, status, total_amount, created_at) "
                "VALUES (:customer, 999999, 'CONFIRMED', 50.00, UTC_TIMESTAMP())"
            ),
            {"customer": seeded["customer"].id},
        )
        db.session.flush()
    db.session.rollback()

    with pytest.raises(IntegrityError):
        db.session.execute(
            text(
                "INSERT INTO movies (title, duration_minutes, status, created_at) "
                "VALUES ('Broken Movie', NULL, 'ACTIVE', UTC_TIMESTAMP())"
            )
        )
        db.session.flush()
    db.session.rollback()


def test_enum_column_rejects_unknown_value(app, seeded):
    with pytest.raises(DataError):
        db.session.execute(
            text(
                "INSERT INTO users (username, email, password_hash, role, active, created_at) "
                "VALUES ('enumtest', 'enum@example.com', 'x', 'OWNER', 1, UTC_TIMESTAMP())"
            )
        )
        db.session.flush()
    db.session.rollback()


def test_trigger_rejects_screening_update_that_creates_overlap(app, seeded):
    other_room = make_room("Move Target")
    other = make_screening(
        movie=seeded["movie"],
        room=other_room,
        start_at=seeded["screening"].start_at + timedelta(hours=8),
    )
    db.session.commit()

    with pytest.raises(OperationalError) as caught:
        db.session.execute(
            text(
                "UPDATE screenings SET auditorium_id = :room, start_at = :start, end_at = :end "
                "WHERE id = :id"
            ),
            {
                "room": seeded["room"].id,
                "start": seeded["screening"].start_at,
                "end": seeded["screening"].end_at,
                "id": other.id,
            },
        )
        db.session.flush()
    assert "overlapping screening" in str(caught.value)
    db.session.rollback()


def test_trigger_rejects_booking_pointer_from_another_screening(app, seeded):
    other = make_screening(
        movie=seeded["movie"],
        room=seeded["room"],
        start_at=seeded["screening"].start_at + timedelta(hours=6),
    )
    db.session.commit()
    other_seats = db.session.execute(
        select(ScreeningSeat)
        .where(ScreeningSeat.screening_id == other.id)
        .order_by(ScreeningSeat.id)
        .limit(1)
    ).scalars().all()
    booking = confirm_booking(seeded["customer"].id, other.id, [other_seats[0].id])
    db.session.commit()

    victim = db.session.execute(
        select(ScreeningSeat)
        .where(
            ScreeningSeat.screening_id == seeded["screening"].id,
            ScreeningSeat.status == "AVAILABLE",
        )
        .limit(1)
    ).scalar_one()
    with pytest.raises(OperationalError) as caught:
        db.session.execute(
            text(
                "UPDATE screening_seats SET status = 'SOLD', current_booking_id = :booking "
                "WHERE id = :seat"
            ),
            {"booking": booking.id, "seat": victim.id},
        )
        db.session.flush()
    assert "belong to this screening" in str(caught.value)
    db.session.rollback()


def test_trigger_rejects_shift_assignment_update_into_overlap(app):
    from app.models import Employee

    employee = Employee(full_name="Trigger Tester", job_role="Usher", contact="555-0101")
    db.session.add(employee)
    db.session.flush()
    start = (utc_now() + timedelta(days=4)).replace(microsecond=0)
    first = create_shift(
        name="First", start_at=start, end_at=start + timedelta(hours=8), role_required="Usher"
    )
    second = create_shift(
        name="Second",
        start_at=start + timedelta(hours=4),
        end_at=start + timedelta(hours=12),
        role_required="Usher",
    )
    later = create_shift(
        name="Later",
        start_at=start + timedelta(hours=20),
        end_at=start + timedelta(hours=28),
        role_required="Usher",
    )
    db.session.commit()
    assign_employee(employee.id, first.id)
    moved = assign_employee(employee.id, later.id)
    db.session.commit()

    # Moving the later assignment onto ``second`` would overlap ``first``,
    # so the UPDATE trigger must reject it.  (A single assignment can safely
    # be moved because the old interval disappears in the same statement.)
    with pytest.raises(OperationalError) as caught:
        db.session.execute(
            text("UPDATE shift_assignments SET shift_id = :shift WHERE id = :id"),
            {"shift": second.id, "id": moved.id},
        )
        db.session.flush()
    assert "overlapping shift" in str(caught.value)
    db.session.rollback()
