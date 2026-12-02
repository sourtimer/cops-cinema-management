r"""Read-only queries for the COps screen recording.

Run from the project root, for example:

    .\.venv\Scripts\python.exe scripts\demo_query.py booking
    .\.venv\Scripts\python.exe scripts\demo_query.py daily 2026-11-19 2026-11-25
    .\.venv\Scripts\python.exe scripts\demo_query.py plan
    .\.venv\Scripts\python.exe scripts\demo_query.py triggers

The script reads the normal application configuration, so no password is
printed or typed on camera. It only issues SELECT / EXPLAIN statements.
"""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app
from app.extensions import db
from app.utils.time import local_day_bounds_utc, local_utc_offset_minutes, utc_now, utc_to_local


def rule(title: str) -> None:
    print()
    print(title)
    print("-" * len(title))


def booking() -> None:
    row = db.session.execute(
        text(
            """
            SELECT b.id, u.username, m.title, s.start_at, a.name AS room_name,
                   b.status, b.total_amount, b.created_at,
                   p.status AS payment_status, p.method,
                   COUNT(bi.id) AS tickets,
                   GROUP_CONCAT(CONCAT(se.row_label, se.seat_number)
                                ORDER BY se.row_label, se.seat_number SEPARATOR ', ') AS seats
              FROM bookings b
              JOIN users u ON u.id = b.customer_id
              JOIN screenings s ON s.id = b.screening_id
              JOIN movies m ON m.id = s.movie_id
              JOIN auditoriums a ON a.id = s.auditorium_id
              JOIN booking_items bi ON bi.booking_id = b.id
              JOIN screening_seats ss ON ss.id = bi.screening_seat_id
              JOIN seats se ON se.id = ss.seat_id
              LEFT JOIN payments p ON p.booking_id = b.id
             WHERE u.username = 'alice' AND b.status = 'CONFIRMED'
             GROUP BY b.id, u.username, m.title, s.start_at, a.name,
                      b.status, b.total_amount, b.created_at,
                      p.status, p.method
             ORDER BY b.created_at DESC, b.id DESC
             LIMIT 1
            """
        )
    ).mappings().first()

    if row is None:
        print("No confirmed alice booking was found. Book seats first, then rerun.")
        return

    rule("BOOKING / ITEMS / PAYMENT / SEAT SNAPSHOTS")
    print(f"booking        #{row['id']}  {row['status']}")
    print(f"customer       {row['username']}")
    print(f"film / room    {row['title']} / {row['room_name']}")
    print(f"screening      {utc_to_local(row['start_at']):%Y-%m-%d %H:%M} (Asia/Shanghai)")
    print(f"tickets        {row['tickets']}  seats: {row['seats']}")
    print(f"total          CNY {row['total_amount']:.2f}")
    print(f"payment        {row['payment_status']} via {row['method']}")
    print(f"booked at      {utc_to_local(row['created_at']):%Y-%m-%d %H:%M}")

    items = db.session.execute(
        text(
            """
            SELECT se.row_label, se.seat_number, bi.ticket_price, ss.status
              FROM booking_items bi
              JOIN screening_seats ss ON ss.id = bi.screening_seat_id
              JOIN seats se ON se.id = ss.seat_id
             WHERE bi.booking_id = :booking_id
             ORDER BY se.row_label, se.seat_number
            """
        ),
        {"booking_id": row["id"]},
    ).mappings().all()
    print()
    print("booking_items + screening_seats")
    for item in items:
        print(
            f"  {item['row_label']}{item['seat_number']:<3} "
            f"CNY {item['ticket_price']:.2f}  snapshot={item['status']}"
        )


def daily(start_arg: str | None = None, end_arg: str | None = None) -> None:
    offset = local_utc_offset_minutes()
    if start_arg and end_arg:
        start_local = date.fromisoformat(start_arg)
        end_local = date.fromisoformat(end_arg)
    else:
        latest = db.session.execute(
            text(
                """
                SELECT MAX(DATE(DATE_ADD(created_at, INTERVAL :offset MINUTE)))
                  FROM bookings
                 WHERE status = 'CONFIRMED'
                """
            ),
            {"offset": offset},
        ).scalar()
        end_local = date.fromisoformat(str(latest)) if latest else date.today()
        start_local = end_local - timedelta(days=6)
    start_utc, _ = local_day_bounds_utc(start_local)
    _, end_utc = local_day_bounds_utc(end_local)

    sql = """
        SELECT DATE(DATE_ADD(b.created_at, INTERVAL :offset MINUTE)) AS sales_date,
               COUNT(*) AS bookings,
               COALESCE(SUM(items.ticket_count), 0) AS tickets,
               COALESCE(SUM(b.total_amount), 0) AS revenue
          FROM bookings b
          LEFT JOIN (
              SELECT booking_id, COUNT(*) AS ticket_count
                FROM booking_items
               GROUP BY booking_id
          ) items ON items.booking_id = b.id
         WHERE b.status = 'CONFIRMED'
           AND b.created_at >= :start_utc
           AND b.created_at < :end_utc
         GROUP BY sales_date
         ORDER BY sales_date
    """
    rows = db.session.execute(
        text(sql),
        {"offset": offset, "start_utc": start_utc, "end_utc": end_utc},
    ).mappings().all()

    rule("DAILY SALES — confirmed bookings, Asia/Shanghai calendar day")
    print(f"window: {start_local} .. {end_local} (7 days); created_at is stored as UTC")
    print()
    print(f"{'date':<12}{'bookings':>10}{'tickets':>10}{'revenue CNY':>15}")
    total_bookings = total_tickets = 0
    total_revenue = 0
    for row in rows:
        total_bookings += int(row["bookings"])
        total_tickets += int(row["tickets"])
        total_revenue += float(row["revenue"])
        print(
            f"{str(row['sales_date']):<12}{int(row['bookings']):>10}"
            f"{int(row['tickets']):>10}{float(row['revenue']):>15,.2f}"
        )
    print("-" * 47)
    print(f"{'total':<12}{total_bookings:>10}{total_tickets:>10}{total_revenue:>15,.2f}")


def plan() -> None:
    screening = db.session.execute(
        text(
            """
            SELECT s.id, s.auditorium_id, s.start_at, s.end_at, m.title, a.name AS room_name
              FROM screenings s
              JOIN movies m ON m.id = s.movie_id
              JOIN auditoriums a ON a.id = s.auditorium_id
             WHERE s.status = 'SCHEDULED' AND s.start_at > :now
             ORDER BY s.start_at
             LIMIT 1
            """
        ),
        {"now": utc_now()},
    ).mappings().first()
    if screening is None:
        print("No future screening found.")
        return

    start = screening["start_at"] - timedelta(minutes=30)
    finish = screening["start_at"] + timedelta(minutes=90)
    sql = f"""
EXPLAIN SELECT COUNT(*)
  FROM screenings
 WHERE auditorium_id = {int(screening['auditorium_id'])}
   AND status <> 'CANCELLED'
   AND start_at < '{finish:%Y-%m-%d %H:%M:%S}'
   AND end_at   > '{start:%Y-%m-%d %H:%M:%S}'
"""
    rows = db.session.execute(text(sql)).mappings().all()

    rule("OVERLAP QUERY — real EXPLAIN on MySQL 5.7")
    print(
        f"probe: {screening['room_name']} around "
        f"{utc_to_local(screening['start_at']):%Y-%m-%d %H:%M} "
        f"({screening['title']})"
    )
    print(sql.strip())
    print()
    print(f"{'table':<15}{'type':<10}{'key':<38}{'rows':>7}  Extra")
    for row in rows:
        print(
            f"{str(row['table']):<15}{str(row['type']):<10}"
            f"{str(row['key']):<38}{str(row['rows']):>7}  {row['Extra']}"
        )


def triggers() -> None:
    rows = db.session.execute(
        text(
            """
            SELECT trigger_name, event_manipulation, event_object_table
              FROM information_schema.triggers
             WHERE trigger_schema = DATABASE()
             ORDER BY trigger_name
            """
        )
    ).mappings().all()
    rule("TRIGGERS ENFORCING THE DATABASE-SIDE INVARIANTS")
    for row in rows:
        print(
            f"{row['trigger_name']:<45} {row['event_manipulation']:<7} "
            f"{row['event_object_table']}"
        )
    print(f"\n{len(rows)} triggers in the current schema.")


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else "booking"
    actions = {"booking": booking, "daily": daily, "plan": plan, "triggers": triggers}
    if command not in actions:
        print(
            "usage: python scripts/demo_query.py "
            "[booking|daily [YYYY-MM-DD YYYY-MM-DD]|plan|triggers]"
        )
        return 2

    app = create_app()
    with app.app_context():
        print(f"database: {app.config['SQLALCHEMY_DATABASE_URI'].split('@')[-1].split('?')[0]}")
        if command == "daily":
            daily(*sys.argv[2:4])
        else:
            actions[command]()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
