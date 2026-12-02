"""Factories and helpers shared by the test modules."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from app.extensions import db
from app.models import Auditorium, Movie, User
from app.services.scheduling import bulk_create_seats, create_screening
from app.utils.time import utc_now


def make_user(username: str, role: str = "CUSTOMER", password: str = "Passw0rd!") -> User:
    user = User(username=username, email=f"{username}@example.com", role=role, active=True)
    user.set_password(password)
    db.session.add(user)
    db.session.flush()
    return user


def make_movie(title: str = "Test Movie", duration: int = 100) -> Movie:
    movie = Movie(
        title=title,
        duration_minutes=duration,
        description="A deterministic fixture movie.",
        status="ACTIVE",
    )
    db.session.add(movie)
    db.session.flush()
    return movie


def make_room(name: str = "Test Hall", rows: int = 4, per_row: int = 5) -> Auditorium:
    room = Auditorium(name=name, auditorium_type="STANDARD", active=True)
    db.session.add(room)
    db.session.flush()
    bulk_create_seats(room.id, row_count=rows, seats_per_row=per_row, seat_type="STANDARD")
    return room


def make_screening(*, movie=None, room=None, start_at=None, price="50.00"):
    movie = movie or make_movie()
    room = room or make_room()
    start_at = start_at or (utc_now() + timedelta(days=1)).replace(microsecond=0)
    return create_screening(
        movie_id=movie.id,
        auditorium_id=room.id,
        start_at=start_at,
        base_price=Decimal(price),
    )


def login(client, username: str, password: str = "Passw0rd!"):
    return client.post(
        "/auth/login",
        data={"identifier": username, "password": password},
        follow_redirects=True,
    )
