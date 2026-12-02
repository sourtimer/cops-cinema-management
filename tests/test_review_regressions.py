"""Regression tests for the P0/P1 fixes in the 2026-11 code review."""
from __future__ import annotations

import threading
from decimal import Decimal

from flask import g
from sqlalchemy import func, select

from app.extensions import db
from app.models import Auditorium, Booking, Movie, Payment, Screening, ScreeningSeat
from app.services.booking import confirm_booking
from app.services.scheduling import update_screening
from tests.support import login


def test_editing_auditorium_cannot_deactivate_with_future_screening(app, client, seeded):
    login(client, "staff")
    room = seeded["room"]
    response = client.post(
        f"/admin/auditoriums/{room.id}/edit",
        data={"name": room.name, "auditorium_type": room.auditorium_type},
    )
    assert response.status_code == 200
    assert "Cancel future screenings before deactivating" in response.get_data(as_text=True)

    db.session.expire_all()
    assert db.session.get(Auditorium, room.id).active is True


def test_movie_duration_cannot_change_while_future_screenings_exist(app, client, seeded):
    login(client, "staff")
    movie = seeded["movie"]
    response = client.post(
        f"/admin/movies/{movie.id}/edit",
        data={
            "title": movie.title,
            "duration_minutes": "90",
            "description": movie.description,
            "tagline": movie.tagline,
            "release_date": movie.release_date.isoformat() if movie.release_date else "",
            "rating": str(movie.rating) if movie.rating is not None else "",
            "certificate": movie.certificate,
            "status": "ACTIVE",
        },
    )
    assert response.status_code == 200
    assert "Duration cannot be changed while future screenings are scheduled" in response.get_data(
        as_text=True
    )

    db.session.expire_all()
    assert db.session.get(Movie, movie.id).duration_minutes == 100


def test_booking_and_screening_cancel_are_serialized(app, seeded):
    screening = seeded["screening"]
    customer_id = seeded["customer"].id
    seat = db.session.execute(
        select(ScreeningSeat)
        .where(ScreeningSeat.screening_id == screening.id)
        .order_by(ScreeningSeat.id)
        .limit(1)
    ).scalar_one()
    screening_id = screening.id
    seat_id = seat.id
    movie_id = screening.movie_id
    room_id = screening.auditorium_id
    start_at = screening.start_at
    price = Decimal(screening.base_price)

    barrier = threading.Barrier(2)
    results: list[tuple[str, str, object]] = []
    lock = threading.Lock()

    def record(kind: str, outcome: str, value: object) -> None:
        with lock:
            results.append((kind, outcome, value))

    def book() -> None:
        with app.app_context():
            try:
                barrier.wait(timeout=10)
                booking = confirm_booking(customer_id, screening_id, [seat_id])
                record("booking", "ok", booking.id)
            except Exception as exc:  # final state is asserted below
                record("booking", "error", exc)
            finally:
                db.session.remove()

    def cancel() -> None:
        with app.app_context():
            try:
                barrier.wait(timeout=10)
                update_screening(
                    screening_id,
                    movie_id=movie_id,
                    auditorium_id=room_id,
                    start_at=start_at,
                    base_price=price,
                    status="CANCELLED",
                )
                record("cancel", "ok", screening_id)
            except Exception as exc:  # final state is asserted below
                record("cancel", "error", exc)
            finally:
                db.session.remove()

    threads = [threading.Thread(target=book), threading.Thread(target=cancel)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert all(not thread.is_alive() for thread in threads)
    assert len(results) == 2

    # End the fixture's REPEATABLE READ snapshot before looking at committed data.
    db.session.rollback()
    status = db.session.get(Screening, screening_id).status
    confirmed = db.session.execute(
        select(func.count(Booking.id)).where(
            Booking.screening_id == screening_id, Booking.status == "CONFIRMED"
        )
    ).scalar_one()
    seat_state = db.session.get(ScreeningSeat, seat_id)

    assert (status, confirmed) in {("CANCELLED", 0), ("SCHEDULED", 1)}
    if status == "CANCELLED":
        assert seat_state.status == "AVAILABLE"
        assert seat_state.current_booking_id is None
    else:
        assert seat_state.status == "SOLD"
        assert seat_state.current_booking_id is not None

    booked = next(item for item in results if item[0] == "booking")
    cancelled = next(item for item in results if item[0] == "cancel")
    assert (booked[1], cancelled[1]) in {("ok", "error"), ("error", "ok")}


def test_check_db_flags_missing_payment_for_confirmed_booking(app, seeded):
    seat = db.session.execute(
        select(ScreeningSeat)
        .where(ScreeningSeat.screening_id == seeded["screening"].id)
        .order_by(ScreeningSeat.id)
        .limit(1)
    ).scalar_one()
    booking = confirm_booking(seeded["customer"].id, seeded["screening"].id, [seat.id])
    db.session.commit()

    runner = app.test_cli_runner()
    clean = runner.invoke(args=["check-db"])
    assert clean.exit_code == 0, clean.output
    assert "payment consistency errors: 0" in clean.output

    payment = db.session.execute(
        select(Payment).where(Payment.booking_id == booking.id)
    ).scalar_one()
    db.session.delete(payment)
    db.session.commit()

    broken = runner.invoke(args=["check-db"])
    assert broken.exit_code != 0
    assert "payment consistency errors: 1" in broken.output

def test_admin_and_customer_list_pages_render_rows(app, client, seeded):
    seats = db.session.execute(
        select(ScreeningSeat)
        .where(ScreeningSeat.screening_id == seeded["screening"].id)
        .order_by(ScreeningSeat.id)
        .limit(2)
    ).scalars().all()
    confirm_booking(seeded["customer"].id, seeded["screening"].id, [seat.id for seat in seats])

    login(client, "customer")
    mine = client.get("/booking/mine").get_data(as_text=True)
    assert "Test Movie" in mine
    assert "No bookings yet" not in mine

    g.pop("_login_user", None)
    admin_client = app.test_client()
    login(admin_client, "admin")
    for path, empty_marker in (
        ("/admin/movies", "No movies"),
        ("/admin/screenings", "No screenings"),
        ("/admin/bookings", "No bookings"),
    ):
        response = admin_client.get(path)
        html = response.get_data(as_text=True)
        assert "Test Movie" in html, (
            path,
            response.status_code,
            response.headers.get("Location"),
            empty_marker in html,
            len(html),
        )
        assert empty_marker not in html, path


