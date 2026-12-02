"""Analytics dashboard built on the native SQL in :mod:`app.analytics.queries`."""
from __future__ import annotations

from datetime import date, timedelta

from flask import Blueprint, render_template, request

from app.analytics.queries import (
    auditorium_utilization,
    booking_summary,
    daily_sales,
    movie_box_office,
    occupancy_by_screening,
    occupancy_summary,
    peak_hours,
)
from app.auth import staff_required
from app.utils.misc import parse_int
from app.utils.time import (
    local_date_range_utc,
    local_utc_offset_minutes,
    parse_local_date,
    utc_to_local,
    utc_now,
)

bp = Blueprint("analytics", __name__, url_prefix="/analytics")

OPERATING_HOURS_PER_DAY = 14
MAX_RANGE_DAYS = 92


@bp.get("/")
@staff_required
def dashboard():
    today = utc_to_local(utc_now()).date()
    default_start = today - timedelta(days=6)
    start_day = parse_local_date(request.args.get("start"), fallback=default_start)
    end_day = parse_local_date(request.args.get("end"), fallback=today)
    if end_day < start_day:
        start_day, end_day = end_day, start_day
    if (end_day - start_day).days + 1 > MAX_RANGE_DAYS:
        start_day = end_day - timedelta(days=MAX_RANGE_DAYS - 1)

    start_at, end_at = local_date_range_utc(start_day, end_day)
    offset = local_utc_offset_minutes()
    days = (end_day - start_day).days + 1
    operating_minutes = days * OPERATING_HOURS_PER_DAY * 60

    sales = booking_summary(start_at, end_at)
    seats = occupancy_summary(start_at, end_at)
    daily = daily_sales(start_at, end_at, offset)
    movies = movie_box_office(start_at, end_at, limit=10)
    screenings = occupancy_by_screening(start_at, end_at, limit=10)
    utilisation = auditorium_utilization(start_at, end_at, operating_minutes)
    peaks = peak_hours(start_at, end_at, offset)

    # Fill missing calendar days so the sales chart has a continuous x-axis.
    by_day = {row["sales_date"]: row for row in daily}
    series = []
    cursor = start_day
    while cursor <= end_day:
        row = by_day.get(cursor)
        series.append(
            {
                "date": cursor.isoformat(),
                "revenue": float(row["revenue"]) if row else 0.0,
                "bookings": int(row["booking_count"]) if row else 0,
                "tickets": int(row["tickets"]) if row else 0,
            }
        )
        cursor += timedelta(days=1)

    total_seats = int(seats["total_seats"] or 0)
    sold_seats = int(seats["sold_seats"] or 0)
    occupancy_pct = round(100 * sold_seats / total_seats, 1) if total_seats else 0.0

    return render_template(
        "analytics/dashboard.html",
        start_day=start_day,
        end_day=end_day,
        days=days,
        sales=sales,
        seats=seats,
        occupancy_pct=occupancy_pct,
        daily=daily,
        series=series,
        movies=movies,
        screenings=screenings,
        utilisation=utilisation,
        peaks=peaks,
        operating_hours=OPERATING_HOURS_PER_DAY,
    )
