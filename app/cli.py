"""Flask CLI commands for setup, demo data and operational checks."""
from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import click
from flask import current_app
from flask.cli import with_appcontext
from sqlalchemy import func, select, text

from app.extensions import db
from app.models import (
    Auditorium,
    Booking,
    BookingItem,
    Employee,
    Equipment,
    Genre,
    MaintenanceRecord,
    Movie,
    MovieGenre,
    Payment,
    Screening,
    ScreeningSeat,
    Seat,
    Shift,
    ShiftAssignment,
    User,
)
from app.services.scheduling import create_screening
from app.utils.time import local_to_utc, utc_now


def register_cli(app):
    app.cli.add_command(create_admin)
    app.cli.add_command(seed_demo)
    app.cli.add_command(seed_benchmark)
    app.cli.add_command(check_db)
    app.cli.add_command(expire_screenings)


@click.command("create-admin")
@click.option("--username", prompt=True)
@click.option("--email", prompt=True)
@click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
@with_appcontext
def create_admin(username: str, email: str, password: str):
    """Create or update an administrator account."""
    username, email = username.strip(), email.strip().lower()
    if len(password) < 8:
        raise click.ClickException("Password must be at least 8 characters.")
    user = db.session.execute(
        select(User).where((User.username == username) | (User.email == email))
    ).scalar_one_or_none()
    if user is None:
        user = User(username=username, email=email, role="ADMIN", active=True)
        db.session.add(user)
        action = "created"
    else:
        user.username, user.email, user.role, user.active = username, email, "ADMIN", True
        action = "updated"
    user.set_password(password)
    db.session.commit()
    click.echo(f"Administrator '{username}' {action}.")


@click.command("expire-screenings")
@with_appcontext
def expire_screenings():
    """Mark finished screenings COMPLETED (never deletes financial history)."""
    now = utc_now()
    rows = db.session.execute(
        select(Screening).where(Screening.status == "SCHEDULED", Screening.end_at < now)
    ).scalars().all()
    for screening in rows:
        screening.status = "COMPLETED"
    db.session.commit()
    click.echo(f"{len(rows)} screening(s) marked COMPLETED.")


@click.command("check-db")
@with_appcontext
def check_db():
    """Print server version, table counts and invariant violations."""
    version = db.session.execute(text("SELECT VERSION()")).scalar_one()
    click.echo(f"MySQL version: {version}")
    tables = [
        User, Movie, Genre, Auditorium, Seat, Screening, ScreeningSeat,
        Booking, BookingItem, Payment, Employee, Shift, ShiftAssignment,
        Equipment, MaintenanceRecord,
    ]
    for model in tables:
        count = db.session.execute(select(func.count()).select_from(model)).scalar_one()
        click.echo(f"{model.__tablename__:<20} {count:>8}")
    overlap_screenings = db.session.execute(
        text(
            """
            SELECT COUNT(*) FROM screenings a
              JOIN screenings b ON a.auditorium_id = b.auditorium_id AND a.id < b.id
             WHERE a.status <> 'CANCELLED' AND b.status <> 'CANCELLED'
               AND a.start_at < b.end_at AND a.end_at > b.start_at
            """
        )
    ).scalar_one()
    double_sold = db.session.execute(
        text(
            """
            SELECT COUNT(*) FROM (
              SELECT screening_id, seat_id, COUNT(*) c
                FROM screening_seats GROUP BY screening_id, seat_id HAVING c > 1
            ) x
            """
        )
    ).scalar_one()
    shift_overlaps = db.session.execute(
        text(
            """
            SELECT COUNT(*) FROM shift_assignments a
              JOIN shift_assignments b ON a.employee_id = b.employee_id AND a.id < b.id
              JOIN shifts s1 ON s1.id = a.shift_id
              JOIN shifts s2 ON s2.id = b.shift_id
             WHERE s1.start_at < s2.end_at AND s1.end_at > s2.start_at
            """
        )
    ).scalar_one()
    sold_pointer_errors = db.session.execute(
        text(
            """
            SELECT COUNT(*)
              FROM screening_seats ss
              LEFT JOIN bookings b ON b.id = ss.current_booking_id
             WHERE ss.status = 'SOLD'
               AND (ss.current_booking_id IS NULL
                    OR b.id IS NULL
                    OR b.status <> 'CONFIRMED'
                    OR b.screening_id <> ss.screening_id)
            """
        )
    ).scalar_one()
    sold_item_errors = db.session.execute(
        text(
            """
            SELECT COUNT(*)
              FROM screening_seats ss
              LEFT JOIN booking_items bi
                ON bi.screening_seat_id = ss.id
               AND bi.booking_id = ss.current_booking_id
             WHERE ss.status = 'SOLD' AND bi.id IS NULL
            """
        )
    ).scalar_one()
    available_pointer_errors = db.session.execute(
        text(
            """
            SELECT COUNT(*) FROM screening_seats
             WHERE status = 'AVAILABLE' AND current_booking_id IS NOT NULL
            """
        )
    ).scalar_one()
    payment_errors = db.session.execute(
        text(
            """
            SELECT COUNT(*)
              FROM bookings b
              LEFT JOIN payments p ON p.booking_id = b.id
             WHERE (b.status = 'CONFIRMED'
                    AND (p.id IS NULL OR p.status <> 'SUCCESS' OR p.amount <> b.total_amount))
                OR (b.status = 'CANCELLED'
                    AND (p.id IS NULL OR p.status <> 'REFUNDED'))
            """
        )
    ).scalar_one()
    click.echo(f"screenings overlapping : {overlap_screenings}")
    click.echo(f"duplicate seat snapshots: {double_sold}")
    click.echo(f"employee shift overlaps: {shift_overlaps}")
    click.echo(f"SOLD seat pointer errors: {sold_pointer_errors}")
    click.echo(f"SOLD seat item errors  : {sold_item_errors}")
    click.echo(f"AVAILABLE pointer errors: {available_pointer_errors}")
    click.echo(f"payment consistency errors: {payment_errors}")
    if any(
        (
            overlap_screenings,
            double_sold,
            shift_overlaps,
            sold_pointer_errors,
            sold_item_errors,
            available_pointer_errors,
            payment_errors,
        )
    ):
        raise click.ClickException("Invariant violations found.")


# Demo data
GENRES = [
    "Action",
    "Adventure",
    "Animation",
    "Biography",
    "Comedy",
    "Crime",
    "Drama",
    "Family",
    "Fantasy",
    "History",
    "Horror",
    "Music",
    "Mystery",
    "Romance",
    "Sci-Fi",
    "Thriller",
]

# Ten-film demo catalogue, newest first. Posters live in app/static/images/posters.
MOVIES = [
    (
        "The Odyssey", 172,
        "A king far from home must survive gods, monsters and the long shadow of war before he can reclaim the life he left behind.",
        ["Adventure", "Drama", "Fantasy"], date(2026, 7, 17), "8.6", "PG-13",
        "The journey home is only the beginning.", "images/posters/the-odyssey.jpg",
    ),
    (
        "Alien: Romulus", 119,
        "A salvage crew boards a derelict station and finds that something has already made a home there.",
        ["Horror", "Sci-Fi", "Thriller"], date(2024, 8, 16), "7.2", "R",
        "The darkest place is beyond the stars.", "images/posters/alien-romulus.jpg",
    ),
    (
        "Oppenheimer", 180,
        "A brilliant physicist leads a secret wartime project, then spends years reckoning with what it unleashed.",
        ["Biography", "Drama", "History"], date(2023, 7, 21), "8.3", "R",
        "The world changes when the light arrives.", "images/posters/oppenheimer.jpg",
    ),
    (
        "Barbie", 114,
        "A doll leaves the pastel perfection of Barbie Land and discovers the messy rules of the real world.",
        ["Adventure", "Comedy", "Fantasy"], date(2023, 7, 21), "7.0", "PG-13",
        "A perfect world has a very imperfect edge.", "images/posters/barbie.jpg",
    ),
    (
        "Tenet", 150,
        "An operative learns to move through time in reverse to stop an attack that has already happened.",
        ["Action", "Sci-Fi", "Thriller"], date(2020, 8, 26), "7.3", "PG-13",
        "Time runs backward. Trust nothing.", "images/posters/tenet.jpg",
    ),
    (
        "Knives Out", 130,
        "A detective arrives at a country estate to untangle a wealthy family's stories, alibis and loose ends.",
        ["Crime", "Comedy", "Mystery"], date(2019, 11, 27), "7.9", "PG-13",
        "Everyone is a suspect.", "images/posters/knives-out.jpg",
    ),
    (
        "Coco", 105,
        "A boy who dreams of music crosses into the Land of the Dead to uncover the truth about his family.",
        ["Animation", "Family", "Music"], date(2017, 11, 22), "8.4", "PG",
        "Some songs never leave the family.", "images/posters/coco.jpg",
    ),
    (
        "Man of Steel", 143,
        "A child sent from a dying world grows into a man who must decide what his powers are for.",
        ["Action", "Adventure", "Sci-Fi"], date(2013, 6, 14), "7.1", "PG-13",
        "A world made of steel still needs hope.", "images/posters/man-of-steel.jpg",
    ),
    (
        "Spider-Man", 121,
        "A student bitten by a strange spider learns that power without responsibility has a price.",
        ["Action", "Adventure", "Sci-Fi"], date(2002, 5, 3), "7.4", "PG-13",
        "A hero is born between the webs.", "images/posters/spider-man-2002.jpg",
    ),
    (
        "Titanic", 194,
        "Two passengers from opposite ends of society fall in love aboard the most famous liner in the world.",
        ["Drama", "History", "Romance"], date(1997, 12, 19), "7.9", "PG-13",
        "A love story against the edge of the Atlantic.", "images/posters/titanic.jpg",
    ),
]

ROOMS = [
    ("Hall A", "STANDARD", 10, 12),
    ("Hall B", "STANDARD", 8, 10),
    ("Hall C", "INTIMATE", 6, 8),
    ("IMAX One", "IMAX", 12, 14),
]

SLOTS = [time(10, 0), time(13, 45), time(17, 30), time(21, 15)]


def _wipe_database():
    click.echo("Clearing existing rows ...")
    for model in (
        MaintenanceRecord, ShiftAssignment, Shift, Equipment,
        BookingItem, Payment, ScreeningSeat, Booking, Screening,
        Seat, Auditorium, MovieGenre, Movie, Genre, Employee, User,
    ):
        db.session.query(model).delete()
    db.session.commit()


def _seed_users(rng: random.Random):
    admin = User(username="admin", email="admin@example.com", role="ADMIN", active=True)
    admin.set_password(current_app.config["DEMO_ADMIN_PASSWORD"])
    staff = User(username="staff", email="staff@example.com", role="STAFF", active=True)
    staff.set_password(current_app.config["DEMO_STAFF_PASSWORD"])
    db.session.add_all([admin, staff])
    customers = []
    names = ["alice", "bob", "maya.chen", "daniel.liu", "sophie.wang", "noah.kim",
             "emily.zhao", "liam.wu", "grace.zhou", "ethan.li", "chloe.sun",
             "marcus.tan", "nina.ho", "owen.ma", "ruby.lin", "sam.zhou"]
    for name in names:
        user = User(username=name, email=f"{name}@example.com", role="CUSTOMER", active=True)
        user.set_password(current_app.config["DEMO_CUSTOMER_PASSWORD"])
        db.session.add(user)
        customers.append(user)
    db.session.flush()
    return admin, staff, customers


def _seed_employees(admin: User):
    people = [
        ("Mei Chen", "Duty Manager", "mei.chen@example.com"),
        ("Ravi Patel", "Projectionist", None),
        ("Sofia Alvarez", "Box Office", None),
        ("Daniel Wu", "Usher", None),
        ("Aisha Khan", "Projectionist", None),
        ("Tom Becker", "Usher", None),
        ("Yuki Tanaka", "Box Office", None),
        ("Grace Liu", "Cleaner", None),
    ]
    employees = []
    for i, (name, role, email) in enumerate(people):
        emp = Employee(full_name=name, job_role=role, contact=f"555-01{i:02d}", active=True)
        if i == 0:
            emp.user_id = admin.id
        employees.append(emp)
        db.session.add(emp)
    db.session.flush()
    return employees


def _seed_catalogue():
    genres = {}
    for name in GENRES:
        genre = Genre(name=name)
        db.session.add(genre)
        genres[name] = genre
    db.session.flush()
    movies = []
    for (title, duration, description, genre_names, released, rating,
         certificate, tagline, poster) in MOVIES:
        movie = Movie(
            title=title,
            duration_minutes=duration,
            description=description,
            tagline=tagline,
            release_date=released,
            rating=Decimal(rating),
            certificate=certificate,
            poster=poster,
            status="ACTIVE",
        )
        movie.genres = [genres[g] for g in genre_names]
        db.session.add(movie)
        movies.append(movie)
    rooms = []
    for name, room_type, rows, per_row in ROOMS:
        room = Auditorium(name=name, auditorium_type=room_type, active=True)
        db.session.add(room)
        db.session.flush()
        for r in range(rows):
            label = chr(ord("A") + r)
            for number in range(1, per_row + 1):
                seat_type = "PREMIUM" if r == 0 else "STANDARD"
                db.session.add(
                    Seat(
                        auditorium_id=room.id,
                        row_label=label,
                        seat_number=number,
                        seat_type=seat_type,
                        active=True,
                    )
                )
        rooms.append(room)
    db.session.flush()
    return movies, rooms


def _seed_screenings(movies, rooms, *, days_back=21, days_forward=14, slots=None):
    today = datetime.now().date()
    demo_times = slots is None
    slots = slots or SLOTS
    screenings = []
    status_counts = {"SCHEDULED": 0, "COMPLETED": 0}
    for day_offset in range(-days_back, days_forward + 1):
        day = today + timedelta(days=day_offset)
        for room_index, room in enumerate(rooms):
            seats = db.session.execute(
                select(Seat).where(Seat.auditorium_id == room.id, Seat.active.is_(True))
            ).scalars().all()
            for slot_index, slot in enumerate(slots):
                movie = movies[(day_offset + room_index * 2 + slot_index) % len(movies)]
                jitter = (room_index * 10 + (day_offset % 3) * 5) if demo_times else 0
                start_local = datetime.combine(day, slot) + timedelta(minutes=jitter)
                start_at = local_to_utc(start_local)
                end_at = start_at + timedelta(minutes=movie.duration_minutes + 15)
                status = "SCHEDULED" if start_at >= utc_now() else "COMPLETED"
                if room.auditorium_type == "IMAX":
                    price = Decimal("75.00") if start_local.hour < 16 else Decimal("105.00")
                else:
                    price = Decimal("45.00") if start_local.hour < 16 else Decimal("65.00")
                screening = Screening(
                    movie_id=movie.id,
                    auditorium_id=room.id,
                    start_at=start_at,
                    end_at=end_at,
                    base_price=price,
                    status=status,
                )
                db.session.add(screening)
                db.session.flush()
                db.session.execute(
                    ScreeningSeat.__table__.insert(),
                    [
                        {"screening_id": screening.id, "seat_id": seat.id, "status": "AVAILABLE"}
                        for seat in seats
                    ],
                )
                screenings.append(screening)
                status_counts[status] += 1
            db.session.flush()
    click.echo(
        f"Created {len(screenings)} screenings "
        f"({status_counts['SCHEDULED']} scheduled, {status_counts['COMPLETED']} completed)."
    )
    return screenings


def _seed_bookings(screenings, customers, rng: random.Random):
    total_items = 0
    total_bookings = 0
    for screening in screenings:
        seat_rows = db.session.execute(
            select(ScreeningSeat)
            .where(ScreeningSeat.screening_id == screening.id)
            .order_by(ScreeningSeat.id)
        ).scalars().all()
        past = screening.start_at < utc_now()
        booking_count = rng.randint(3, 10) if past else rng.randint(0, 5)
        available = list(seat_rows)
        for _ in range(booking_count):
            if len(available) < 1:
                break
            count = min(len(available), rng.choices([1, 2, 3, 4], weights=[25, 40, 25, 10])[0])
            chosen = rng.sample(available, count)
            for seat_row in chosen:
                available.remove(seat_row)
            customer = rng.choice(customers)
            if screening.start_at < utc_now():
                created_at = screening.start_at - timedelta(
                    days=rng.randint(0, 8), minutes=rng.randint(0, 600)
                )
            else:
                created_at = utc_now() - timedelta(days=rng.randint(0, 3), minutes=rng.randint(0, 600))
            cancelled = rng.random() < 0.12
            total = sum(screening.base_price for _ in chosen)
            booking = Booking(
                customer_id=customer.id,
                screening_id=screening.id,
                status="CANCELLED" if cancelled else "CONFIRMED",
                total_amount=total,
                created_at=created_at,
                cancelled_at=created_at + timedelta(hours=2) if cancelled else None,
            )
            db.session.add(booking)
            db.session.flush()
            for seat_row in chosen:
                db.session.add(
                    BookingItem(
                        booking_id=booking.id,
                        screening_seat_id=seat_row.id,
                        ticket_price=screening.base_price,
                    )
                )
                if not cancelled:
                    seat_row.status = "SOLD"
                    seat_row.current_booking_id = booking.id
                total_items += 1
            db.session.add(
                Payment(
                    booking_id=booking.id,
                    amount=total,
                    method="DEMO",
                    status="REFUNDED" if cancelled else "SUCCESS",
                    created_at=created_at,
                )
            )
            total_bookings += 1
        if total_bookings % 200 < booking_count:
            db.session.flush()
    db.session.flush()
    click.echo(f"Created {total_bookings} bookings with {total_items} tickets.")


def _seed_shifts(employees):
    today = datetime.now().date()
    shift_templates = [
        ("Morning", time(8, 0), time(14, 0)),
        ("Afternoon", time(14, 0), time(20, 0)),
        ("Evening", time(20, 0), time(23, 30)),
    ]
    total = 0
    for day_offset in range(-14, 15):
        day = today + timedelta(days=day_offset)
        for i, (name, start, end) in enumerate(shift_templates):
            shift = Shift(
                name=name,
                start_at=local_to_utc(datetime.combine(day, start)),
                end_at=local_to_utc(datetime.combine(day, end)),
            )
            db.session.add(shift)
            db.session.flush()
            for employee in (employees[(i * 2) % len(employees)], employees[(i * 2 + 1) % len(employees)]):
                db.session.add(ShiftAssignment(employee_id=employee.id, shift_id=shift.id))
                total += 1
    click.echo(f"Created {total} shift assignments.")


def _seed_equipment(rooms):
    equipment = [
        ("PRJ-A01", "Projector", rooms[0], "OPERATIONAL", 12),
        ("PRJ-B01", "Projector", rooms[1], "OPERATIONAL", 30),
        ("PRJ-C01", "Projector", rooms[2], "MAINTENANCE", -2),
        ("PRJ-I01", "Laser projector", rooms[3], "OPERATIONAL", 5),
        ("SND-A01", "Sound processor", rooms[0], "OPERATIONAL", 48),
        ("SND-B01", "Sound processor", rooms[1], "OPERATIONAL", 90),
        ("SND-I01", "Dolby processor", rooms[3], "OPERATIONAL", 20),
        ("HVAC-A01", "Air handling unit", rooms[0], "OPERATIONAL", 70),
        ("HVAC-I01", "Air handling unit", rooms[3], "MAINTENANCE", 3),
        ("SCR-A01", "Screen", rooms[0], "OPERATIONAL", 365),
        ("SCR-C01", "Screen", rooms[2], "RETIRED", None),
        ("EMG-001", "Emergency lighting", None, "OPERATIONAL", 15),
    ]
    rows = []
    for code, kind, room, status, due_days in equipment:
        item = Equipment(
            asset_code=code,
            equipment_type=kind,
            auditorium_id=room.id if room else None,
            status=status,
            next_maintenance_date=(date.today() + timedelta(days=due_days)) if due_days is not None else None,
        )
        db.session.add(item)
        rows.append(item)
    db.session.flush()
    db.session.add(
        MaintenanceRecord(
            equipment_id=rows[2].id,
            maintenance_date=date.today() - timedelta(days=3),
            description="Replaced air filter; lamp hours within tolerance.",
            performed_by=None,
            result="NEEDS_FOLLOW_UP",
        )
    )
    db.session.add(
        MaintenanceRecord(
            equipment_id=rows[8].id,
            maintenance_date=date.today() - timedelta(days=1),
            description="Compressor inspection; awaiting replacement part.",
            performed_by=None,
            result="NEEDS_FOLLOW_UP",
        )
    )
    click.echo(f"Created {len(rows)} equipment items.")


@click.command("seed-demo")
@click.option("--reset", is_flag=True, help="Delete existing rows before seeding.")
@click.option("--seed", default=20240501, show_default=True, help="Random seed for reproducible data.")
@with_appcontext
def seed_demo(reset: bool, seed: int):
    """Seed a realistic, repeatable demo dataset (past and future)."""
    rng = random.Random(seed)
    existing = db.session.execute(select(func.count(Movie.id))).scalar_one()
    if existing and not reset:
        raise click.ClickException(
            "Database already contains movies. Re-run with --reset to replace demo data."
        )
    if reset:
        _wipe_database()
    admin, staff, customers = _seed_users(rng)
    employees = _seed_employees(admin)
    movies, rooms = _seed_catalogue()
    db.session.flush()
    screenings = _seed_screenings(movies, rooms)
    _seed_bookings(screenings, customers, rng)
    _seed_shifts(employees)
    _seed_equipment(rooms)
    db.session.commit()
    click.echo("Demo data committed.")
    click.echo("Accounts: admin/Admin123!  staff/Staff123!  alice/Customer123!")


@click.command("seed-benchmark")
@click.option("--reset", is_flag=True, help="Delete existing rows before seeding.")
@click.option("--days", default=75, show_default=True, type=click.IntRange(14, 365),
              help="Days of history to generate.")
@click.option("--seed", default=20240601, show_default=True, help="Random seed for reproducible data.")
@click.option("--allow-any-db", is_flag=True,
              help="Allow seeding a database whose name does not end in _benchmark.")
@with_appcontext
def seed_benchmark(reset: bool, days: int, seed: int, allow_any_db: bool):
    """Seed a large, repeatable dataset for EXPLAIN and index benchmarks."""
    database = db.engine.url.database or ""
    if not allow_any_db and not database.endswith("_benchmark"):
        raise click.ClickException(
            f"Refusing to seed '{database}': expected a database name ending in _benchmark. "
            "Set DATABASE_URL or pass --allow-any-db."
        )
    rng = random.Random(seed)
    existing = db.session.execute(select(func.count(Movie.id))).scalar_one()
    if existing and not reset:
        raise click.ClickException(
            "Benchmark database already contains movies. Re-run with --reset."
        )
    if existing:
        _wipe_database()

    admin, _staff, customers = _seed_users(rng)
    employees = _seed_employees(admin)
    movies, rooms = _seed_catalogue()
    db.session.flush()
    # 210-minute spacing fits the longest film plus cleaning.
    slots = [time(8, 0), time(11, 30), time(15, 0), time(18, 30), time(22, 0)]
    screenings = _seed_screenings(
        movies, rooms, days_back=days, days_forward=14, slots=slots
    )
    _seed_bookings(screenings, customers, rng)
    _seed_shifts(employees)
    _seed_equipment(rooms)
    db.session.commit()
    click.echo(f"Benchmark data committed to '{database}'.")
    click.echo(f"Screenings: {len(screenings)} · customers: {len(customers)} · seed: {seed}")
