"""Parameterised native SQL for public pages and the reports dashboard."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import text

from app.extensions import db


def screenings_browse(
    *,
    start_at: datetime,
    end_at: datetime,
    search: str | None = None,
    genre_id: int | None = None,
    movie_id: int | None = None,
    limit: int = 100,
):
    sql = """
        SELECT s.id, s.movie_id, s.auditorium_id, m.title, m.duration_minutes,
               a.name AS auditorium_name, s.start_at, s.end_at, s.base_price,
               COUNT(ss.id) AS total_seats,
               COALESCE(SUM(ss.status = 'SOLD'), 0) AS sold_seats,
               COUNT(ss.id) - COALESCE(SUM(ss.status = 'SOLD'), 0) AS seats_remaining
          FROM screenings s
          JOIN movies m ON m.id = s.movie_id
          JOIN auditoriums a ON a.id = s.auditorium_id
          LEFT JOIN screening_seats ss ON ss.screening_id = s.id
         WHERE s.status = 'SCHEDULED'
           AND s.start_at >= :start_at
           AND s.start_at < :end_at
           AND m.status = 'ACTIVE'
    """
    params: dict = {"start_at": start_at, "end_at": end_at, "limit": limit}
    if search:
        sql += " AND (m.title LIKE :term OR m.description LIKE :term)"
        params["term"] = f"%{search.strip()}%"
    if genre_id:
        sql += """
           AND EXISTS (
               SELECT 1 FROM movie_genres mg
                WHERE mg.movie_id = m.id AND mg.genre_id = :genre_id
           )
        """
        params["genre_id"] = genre_id
    if movie_id:
        sql += " AND s.movie_id = :movie_id"
        params["movie_id"] = movie_id
    sql += """
         GROUP BY s.id, s.movie_id, s.auditorium_id, m.title, m.duration_minutes,
                  a.name, s.start_at, s.end_at, s.base_price
         ORDER BY s.start_at, m.title
         LIMIT :limit
    """
    return db.session.execute(text(sql), params).mappings().all()


def available_seats(screening_id: int):
    sql = """
        SELECT st.id AS seat_id, st.row_label, st.seat_number, st.seat_type
          FROM screening_seats ss
          JOIN seats st ON st.id = ss.seat_id
         WHERE ss.screening_id = :screening_id
           AND ss.status = 'AVAILABLE'
           AND st.active = 1
         ORDER BY st.row_label, st.seat_number
    """
    return db.session.execute(text(sql), {"screening_id": screening_id}).mappings().all()


def movie_box_office(start_at: datetime, end_at: datetime, limit: int = 20):
    sql = """
        SELECT m.id AS movie_id, m.title,
               COUNT(DISTINCT b.id) AS bookings,
               COUNT(bi.id) AS tickets,
               COALESCE(SUM(bi.ticket_price), 0) AS revenue
          FROM booking_items bi
          JOIN bookings b ON b.id = bi.booking_id AND b.status = 'CONFIRMED'
          JOIN screenings s ON s.id = b.screening_id
          JOIN movies m ON m.id = s.movie_id
         WHERE s.start_at >= :start_at AND s.start_at < :end_at
         GROUP BY m.id, m.title
         ORDER BY revenue DESC, tickets DESC
         LIMIT :limit
    """
    return (
        db.session.execute(
            text(sql), {"start_at": start_at, "end_at": end_at, "limit": limit}
        )
        .mappings()
        .all()
    )


def occupancy_by_screening(start_at: datetime, end_at: datetime, limit: int = 50):
    sql = """
        SELECT s.id AS screening_id, m.title, a.name AS auditorium_name, s.start_at,
               COUNT(ss.id) AS total_seats,
               COALESCE(SUM(ss.status = 'SOLD'), 0) AS sold_seats,
               ROUND(100 * COALESCE(SUM(ss.status = 'SOLD'), 0) / NULLIF(COUNT(ss.id), 0), 1)
                   AS occupancy_pct
          FROM screenings s
          JOIN movies m ON m.id = s.movie_id
          JOIN auditoriums a ON a.id = s.auditorium_id
          LEFT JOIN screening_seats ss ON ss.screening_id = s.id
         WHERE s.start_at >= :start_at AND s.start_at < :end_at
           AND s.status <> 'CANCELLED'
         GROUP BY s.id, m.title, a.name, s.start_at
         ORDER BY s.start_at DESC
         LIMIT :limit
    """
    return (
        db.session.execute(
            text(sql), {"start_at": start_at, "end_at": end_at, "limit": limit}
        )
        .mappings()
        .all()
    )


def daily_sales(start_at: datetime, end_at: datetime, offset_minutes: int = 0):
    """Booking revenue grouped by local calendar day.

    MySQL 5.7 DATETIME is timezone-naive UTC, so the configured zone offset is
    added before DATE(). This metric uses booking creation time (sales date),
    not the screening date, and excludes cancelled/refunded bookings.
    """
    sql = """
        SELECT DATE(DATE_ADD(b.created_at, INTERVAL :offset_minutes MINUTE)) AS sales_date,
               COUNT(*) AS booking_count,
               COALESCE(SUM(b.total_amount), 0) AS revenue,
               COALESCE(SUM(items.ticket_count), 0) AS tickets
          FROM bookings b
          LEFT JOIN (
              SELECT booking_id, COUNT(*) AS ticket_count
                FROM booking_items
               GROUP BY booking_id
          ) items ON items.booking_id = b.id
         WHERE b.status = 'CONFIRMED'
           AND b.created_at >= :start_at
           AND b.created_at < :end_at
         GROUP BY sales_date
         ORDER BY sales_date
    """
    return (
        db.session.execute(
            text(sql),
            {
                "start_at": start_at,
                "end_at": end_at,
                "offset_minutes": offset_minutes,
            },
        )
        .mappings()
        .all()
    )


def shifts_on_date(start_at: datetime, end_at: datetime):
    sql = """
        SELECT sh.id AS shift_id, sh.name, sh.start_at, sh.end_at, sh.role_required,
               e.id AS employee_id, e.full_name, e.job_role
          FROM shifts sh
          JOIN shift_assignments sa ON sa.shift_id = sh.id
          JOIN employees e ON e.id = sa.employee_id
         WHERE sh.start_at < :end_at AND sh.end_at > :start_at
         ORDER BY sh.start_at, e.full_name
    """
    return (
        db.session.execute(text(sql), {"start_at": start_at, "end_at": end_at})
        .mappings()
        .all()
    )


def overlapping_shifts():
    sql = """
        SELECT e.id AS employee_id, e.full_name,
               s1.id AS first_shift_id, s1.name AS first_shift, s1.start_at AS first_start, s1.end_at AS first_end,
               s2.id AS second_shift_id, s2.name AS second_shift, s2.start_at AS second_start, s2.end_at AS second_end
          FROM shift_assignments a
          JOIN shift_assignments b
            ON a.employee_id = b.employee_id AND a.id < b.id
          JOIN shifts s1 ON s1.id = a.shift_id
          JOIN shifts s2 ON s2.id = b.shift_id
          JOIN employees e ON e.id = a.employee_id
         WHERE s1.start_at < s2.end_at AND s1.end_at > s2.start_at
         ORDER BY e.full_name, s1.start_at
    """
    return db.session.execute(text(sql)).mappings().all()


def equipment_due(days_ahead: int = 30):
    sql = """
        SELECT e.id AS equipment_id, e.asset_code, e.equipment_type, e.status,
               e.next_maintenance_date, a.name AS auditorium_name,
               DATEDIFF(e.next_maintenance_date, CURDATE()) AS days_until_due
          FROM equipment e
          LEFT JOIN auditoriums a ON a.id = e.auditorium_id
         WHERE e.status <> 'RETIRED'
           AND e.next_maintenance_date IS NOT NULL
           AND e.next_maintenance_date <= DATE_ADD(CURDATE(), INTERVAL :days_ahead DAY)
         ORDER BY e.next_maintenance_date, e.asset_code
    """
    return db.session.execute(text(sql), {"days_ahead": days_ahead}).mappings().all()


def auditorium_utilization(start_at: datetime, end_at: datetime, operating_minutes: int):
    sql = """
        SELECT a.id AS auditorium_id, a.name, a.auditorium_type,
               COUNT(DISTINCT s.id) AS screenings,
               COALESCE(SUM(TIMESTAMPDIFF(MINUTE, s.start_at, s.end_at)), 0) AS scheduled_minutes,
               ROUND(100 * COALESCE(SUM(TIMESTAMPDIFF(MINUTE, s.start_at, s.end_at)), 0)
                     / NULLIF(:operating_minutes, 0), 1) AS utilization_pct
          FROM auditoriums a
          LEFT JOIN screenings s
            ON s.auditorium_id = a.id
           AND s.status <> 'CANCELLED'
           AND s.start_at >= :start_at
           AND s.start_at < :end_at
         WHERE a.active = 1
         GROUP BY a.id, a.name, a.auditorium_type
         ORDER BY utilization_pct DESC, a.name
    """
    return (
        db.session.execute(
            text(sql),
            {
                "start_at": start_at,
                "end_at": end_at,
                "operating_minutes": operating_minutes,
            },
        )
        .mappings()
        .all()
    )


def peak_hours(start_at: datetime, end_at: datetime, offset_minutes: int = 0):
    sql = """
        SELECT HOUR(DATE_ADD(s.start_at, INTERVAL :offset_minutes MINUTE)) AS start_hour,
               COUNT(DISTINCT s.id) AS screenings,
               COALESCE(SUM(ss.status = 'SOLD'), 0) AS tickets_sold
          FROM screenings s
          LEFT JOIN screening_seats ss ON ss.screening_id = s.id
         WHERE s.status <> 'CANCELLED'
           AND s.start_at >= :start_at
           AND s.start_at < :end_at
         GROUP BY start_hour
         ORDER BY start_hour
    """
    return (
        db.session.execute(
            text(sql),
            {
                "start_at": start_at,
                "end_at": end_at,
                "offset_minutes": offset_minutes,
            },
        )
        .mappings()
        .all()
    )


def booking_summary(start_at: datetime, end_at: datetime):
    sql = """
        SELECT COUNT(*) AS booking_count,
               COALESCE(SUM(b.total_amount), 0) AS revenue,
               COALESCE(SUM(items.ticket_count), 0) AS tickets
          FROM bookings b
          LEFT JOIN (
              SELECT booking_id, COUNT(*) AS ticket_count
                FROM booking_items
               GROUP BY booking_id
          ) items ON items.booking_id = b.id
         WHERE b.status = 'CONFIRMED'
           AND b.created_at >= :start_at
           AND b.created_at < :end_at
    """
    return (
        db.session.execute(text(sql), {"start_at": start_at, "end_at": end_at})
        .mappings()
        .one()
    )


def occupancy_summary(start_at: datetime, end_at: datetime):
    sql = """
        SELECT COUNT(DISTINCT s.id) AS screenings,
               COUNT(ss.id) AS total_seats,
               COALESCE(SUM(ss.status = 'SOLD'), 0) AS sold_seats
          FROM screenings s
          LEFT JOIN screening_seats ss ON ss.screening_id = s.id
         WHERE s.status <> 'CANCELLED'
           AND s.start_at >= :start_at
           AND s.start_at < :end_at
    """
    return (
        db.session.execute(text(sql), {"start_at": start_at, "end_at": end_at})
        .mappings()
        .one()
    )
