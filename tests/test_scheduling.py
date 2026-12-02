from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError

from app.extensions import db
from app.models import Screening, ScreeningSeat, Seat
from app.services.errors import ConflictError, ValidationError
from app.services.scheduling import (
    bulk_create_seats,
    create_screening,
    deactivate_auditorium,
    deactivate_seat,
    update_screening,
)
from app.utils.time import utc_now
from tests.support import make_movie, make_room, make_screening


def test_same_room_overlap_is_rejected_but_adjacent_and_other_room_are_allowed(app):
    movie = make_movie(duration=100)
    room = make_room("Hall A")
    other = make_room("Hall B")
    start = (utc_now() + timedelta(days=2)).replace(microsecond=0)
    first = make_screening(movie=movie, room=room, start_at=start)
    db.session.commit()

    with pytest.raises(ConflictError):
        create_screening(
            movie_id=movie.id,
            auditorium_id=room.id,
            start_at=start + timedelta(minutes=60),
            base_price="50.00",
        )

    adjacent = create_screening(
        movie_id=movie.id,
        auditorium_id=room.id,
        start_at=first.end_at,
        base_price="50.00",
    )
    elsewhere = create_screening(
        movie_id=movie.id,
        auditorium_id=other.id,
        start_at=start + timedelta(minutes=60),
        base_price="50.00",
    )
    db.session.commit()

    assert adjacent.id and elsewhere.id
    assert first.end_at == start + timedelta(minutes=115)


def test_database_trigger_rejects_direct_overlapping_insert(app):
    movie = make_movie()
    room = make_room()
    first = make_screening(movie=movie, room=room)
    db.session.commit()
    overlap_start = first.start_at + timedelta(minutes=30)
    overlap_end = overlap_start + timedelta(minutes=100)

    with pytest.raises(OperationalError) as caught:
        db.session.execute(
            text(
                "INSERT INTO screenings "
                "(movie_id, auditorium_id, start_at, end_at, base_price, status, created_at) "
                "VALUES (:movie, :room, :start, :end, 50.00, 'SCHEDULED', UTC_TIMESTAMP())"
            ),
            {
                "movie": movie.id,
                "room": room.id,
                "start": overlap_start,
                "end": overlap_end,
            },
        )
        db.session.flush()
    assert "overlapping screening" in str(caught.value)
    db.session.rollback()


def test_screening_seat_snapshot_matches_active_seats_and_new_seat_is_not_retroactive(app):
    movie = make_movie()
    room = make_room(rows=4, per_row=5)
    screening = make_screening(movie=movie, room=room)
    db.session.commit()

    seats = db.session.execute(
        select(ScreeningSeat).where(ScreeningSeat.screening_id == screening.id)
    ).scalars().all()
    assert len(seats) == 20

    # A later physical seat does not appear in an existing screening snapshot.
    db.session.add(
        Seat(
            auditorium_id=room.id,
            row_label="Z",
            seat_number=1,
            seat_type="STANDARD",
            active=True,
        )
    )
    db.session.commit()
    refreshed = db.session.get(Screening, screening.id)
    assert len(refreshed.screening_seats) == 20
    assert len(db.session.execute(select(Seat).where(Seat.auditorium_id == room.id)).scalars().all()) == 21


def test_seat_layout_cannot_be_replaced_after_snapshot_and_seat_cannot_be_deactivated(app):
    movie = make_movie()
    room = make_room()
    screening = make_screening(movie=movie, room=room)
    db.session.commit()
    seat_id = screening.screening_seats[0].seat_id

    with pytest.raises(ConflictError):
        bulk_create_seats(room.id, row_count=2, seats_per_row=2, replace_existing=True)
    with pytest.raises(ConflictError):
        deactivate_seat(seat_id)
    with pytest.raises(ConflictError):
        deactivate_auditorium(room.id)


def test_past_screening_cannot_be_created_or_reactivated(app):
    movie = make_movie()
    room = make_room()
    with pytest.raises(ValidationError):
        create_screening(
            movie_id=movie.id,
            auditorium_id=room.id,
            start_at=utc_now() - timedelta(hours=1),
            base_price="50.00",
        )

    screening = make_screening(movie=movie, room=room)
    db.session.commit()
    with pytest.raises(ValidationError):
        update_screening(
            screening.id,
            movie_id=movie.id,
            auditorium_id=room.id,
            start_at=utc_now() - timedelta(hours=1),
            base_price="50.00",
            status="SCHEDULED",
        )
