from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.extensions import db
from app.models import Booking, Employee, Equipment, ScreeningSeat, User
from app.services.booking import confirm_booking
from app.services.operations import assign_employee, create_shift, record_maintenance
from app.utils.time import utc_now
from tests.support import login, make_user


def test_registration_creates_customer_and_logs_in(app, client):
    response = client.post(
        "/auth/register",
        data={
            "username": "newcustomer",
            "email": "new@example.com",
            "password": "StrongPass1!",
            "confirm_password": "StrongPass1!",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    user = db.session.execute(select(User).where(User.username == "newcustomer")).scalar_one()
    assert user.role == "CUSTOMER"
    assert user.check_password("StrongPass1!")
    assert "Account created" in response.get_data(as_text=True)


def test_login_rejects_bad_password_and_accepts_username_or_email(app, client, seeded):
    bad = client.post(
        "/auth/login",
        data={"identifier": "customer", "password": "wrong-password"},
        follow_redirects=True,
    )
    assert "Invalid username/email or password" in bad.get_data(as_text=True)

    by_email = login(client, "customer@example.com", "Passw0rd!")
    assert by_email.status_code == 200
    assert "My bookings" in by_email.get_data(as_text=True)


def test_customer_is_forbidden_from_staff_areas(app, client, seeded):
    login(client, "customer")
    assert client.get("/admin/").status_code == 403
    assert client.get("/operations/").status_code == 403
    assert client.get("/analytics/").status_code == 403


def test_staff_can_open_admin_operations_and_analytics(app, client, seeded):
    login(client, "staff")
    for path in ("/admin/", "/admin/movies", "/admin/auditoriums", "/operations/", "/analytics/"):
        assert client.get(path).status_code == 200, path


def test_staff_can_open_operations_subpages(app, client, seeded):
    start = (utc_now() + timedelta(days=2)).replace(microsecond=0)
    employee = Employee(full_name="Roster Tester", job_role="Usher", contact="555-0199")
    equipment = Equipment(
        asset_code="SMOKE-001",
        equipment_type="PROJECTOR",
        status="MAINTENANCE",
        next_maintenance_date=date.today() + timedelta(days=5),
    )
    db.session.add_all([employee, equipment])
    db.session.commit()
    shift = create_shift(
        name="Smoke shift", start_at=start, end_at=start + timedelta(hours=8), role_required="Usher"
    )
    db.session.commit()
    assign_employee(employee.id, shift.id)
    record_maintenance(
        equipment.id,
        maintenance_date=date.today(),
        description="Smoke check",
        performed_by=employee.id,
        result="OK",
        next_maintenance_date=date.today() + timedelta(days=30),
    )
    db.session.commit()

    login(client, "staff")
    for path in (
        "/operations/",
        "/operations/employees",
        f"/operations/employees/{employee.id}/edit",
        "/operations/shifts",
        f"/operations/shifts/{shift.id}",
        "/operations/equipment",
        f"/operations/equipment/{equipment.id}",
        f"/operations/equipment/{equipment.id}/edit",
    ):
        assert client.get(path).status_code == 200, path


def test_booking_detail_is_private_but_staff_can_review(app, client, seeded):
    seats = db.session.execute(
        select(ScreeningSeat)
        .where(ScreeningSeat.screening_id == seeded["screening"].id)
        .order_by(ScreeningSeat.id)
        .limit(2)
    ).scalars().all()
    booking = confirm_booking(seeded["customer"].id, seeded["screening"].id, [s.id for s in seats])
    db.session.commit()

    login(client, "customer")
    own = client.get(f"/booking/{booking.id}")
    assert own.status_code == 200
    assert "CONFIRMED" in own.get_data(as_text=True)

    other = make_user("othercustomer")
    db.session.commit()
    client.post("/auth/logout")
    login(client, other.username)
    assert client.get(f"/booking/{booking.id}").status_code == 403

    client.post("/auth/logout")
    login(client, "staff")
    assert client.get(f"/booking/{booking.id}").status_code == 200


def test_checkout_endpoint_books_selected_seats(app, client, seeded):
    seats = db.session.execute(
        select(ScreeningSeat)
        .where(ScreeningSeat.screening_id == seeded["screening"].id)
        .order_by(ScreeningSeat.id)
        .limit(2)
    ).scalars().all()
    login(client, "customer")
    response = client.post(
        "/booking/checkout",
        data={"screening_id": str(seeded["screening"].id), "seat_ids": [str(s.id) for s in seats]},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert "/booking/" in response.headers["Location"]
    booking = db.session.execute(select(Booking)).scalar_one()
    assert booking.total_amount == 100

    client.get(f"/booking/{booking.id}")
    assert db.session.get(ScreeningSeat, seats[0].id).status == "SOLD"


def test_public_screening_browse_filters(app, client, seeded):
    text_body = seeded["screening"].start_at.strftime("%Y-%m-%dT%H:%M")
    assert text_body  # sanity: a real screening exists in the fixture
    page = client.get("/")
    assert page.status_code == 200
    assert "Test Movie" in page.get_data(as_text=True)
    genre = client.get("/?q=Test")
    assert genre.status_code == 200

    no_match = client.get("/?q=definitely-not-a-movie")
    assert no_match.status_code == 200
    assert "No screenings match" in no_match.get_data(as_text=True)


def test_health_endpoint_checks_database(app, client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"
