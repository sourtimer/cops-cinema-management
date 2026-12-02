from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select

from app.analytics.queries import (
    auditorium_utilization,
    booking_summary,
    daily_sales,
    movie_box_office,
    occupancy_by_screening,
    occupancy_summary,
    peak_hours,
    screenings_browse,
)
from app.extensions import db
from app.models import ScreeningSeat
from app.services.booking import confirm_booking
from app.utils.time import local_utc_offset_minutes, utc_now, utc_to_local
from tests.support import login, make_room


def test_native_analytics_queries_match_booked_data(app, seeded):
    seats = db.session.execute(
        select(ScreeningSeat)
        .where(ScreeningSeat.screening_id == seeded["screening"].id)
        .order_by(ScreeningSeat.id)
        .limit(3)
    ).scalars().all()
    booking = confirm_booking(
        seeded["customer"].id, seeded["screening"].id, [seat.id for seat in seats]
    )
    db.session.commit()

    now = utc_now()
    start = now - timedelta(hours=12)
    end = now + timedelta(days=7)
    summary = booking_summary(start, end)
    assert summary["booking_count"] == 1
    assert summary["tickets"] == 3
    assert summary["revenue"] == Decimal("150.00")

    daily = daily_sales(start, end, local_utc_offset_minutes())
    assert sum(row["revenue"] for row in daily) == Decimal("150.00")
    assert sum(row["tickets"] for row in daily) == 3

    films = movie_box_office(now, end)
    assert len(films) == 1
    assert films[0]["title"] == "Test Movie"
    assert films[0]["tickets"] == 3
    assert films[0]["revenue"] == Decimal("150.00")

    occupancy = occupancy_by_screening(now, end)
    assert occupancy[0]["screening_id"] == booking.screening_id
    assert occupancy[0]["sold_seats"] == 3
    assert occupancy[0]["total_seats"] == 20

    room_summary = occupancy_summary(now, end)
    assert room_summary["screenings"] == 1
    assert room_summary["sold_seats"] == 3

    utilization = auditorium_utilization(now, end, 7 * 14 * 60)
    room_row = next(r for r in utilization if r["auditorium_id"] == seeded["room"].id)
    assert room_row["screenings"] == 1
    assert room_row["scheduled_minutes"] == 115

    hours = peak_hours(now, end, local_utc_offset_minutes())
    assert sum(row["tickets_sold"] for row in hours) == 3

    browse = screenings_browse(start_at=now, end_at=end, search="Test")
    assert len(browse) == 1
    assert browse[0]["sold_seats"] == 3
    assert browse[0]["seats_remaining"] == 17


def test_dashboard_renders_real_totals_for_staff(app, client, seeded):
    seats = db.session.execute(
        select(ScreeningSeat)
        .where(ScreeningSeat.screening_id == seeded["screening"].id)
        .limit(2)
    ).scalars().all()
    confirm_booking(seeded["customer"].id, seeded["screening"].id, [seat.id for seat in seats])
    db.session.commit()

    login(client, "staff")
    response = client.get("/analytics/")
    body = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "sales-chart" in body
    assert "__salesSeries" in body
    assert "100.00" in body


def test_reports_default_to_the_last_seven_days(client, seeded):
    login(client, "staff")
    body = client.get("/analytics/").get_data(as_text=True)
    today = utc_to_local(utc_now()).date()
    start = today - timedelta(days=6)

    assert f'value="{start.isoformat()}"' in body
    assert f'value="{today.isoformat()}"' in body
    assert "7 days" in body


def test_public_seat_map_lists_available_seats_and_respects_room(app, client, seeded):
    make_room("Second Hall", rows=2, per_row=2)
    db.session.commit()
    response = client.get(f"/screenings/{seeded['screening'].id}/seats")
    body = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "SCREEN" in body
    assert body.count('name="seat_ids"') == 20
    assert "A1" in body
