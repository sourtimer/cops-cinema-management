"""Public catalogue, movie details and seat-map pages."""
from __future__ import annotations

from collections import OrderedDict
from datetime import timedelta

from flask import Blueprint, abort, current_app, render_template, request
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.analytics.queries import screenings_browse
from app.extensions import db
from app.models import Genre, Movie, Screening, ScreeningSeat, Seat
from app.utils.time import utc_now, utc_to_local

bp = Blueprint("main", __name__)


@bp.get("/")
def index():
    now = utc_now()
    search = (request.args.get("q") or "").strip() or None
    genre_id = request.args.get("genre", type=int)
    screenings = screenings_browse(
        start_at=now,
        end_at=now + timedelta(days=7),
        search=search,
        genre_id=genre_id,
        limit=60,
    )
    genres = db.session.execute(select(Genre).order_by(Genre.name)).scalars().all()
    movies = (
        db.session.execute(
            select(Movie)
            .where(Movie.status == "ACTIVE")
            .order_by(
                Movie.release_date.desc(),
                func.coalesce(Movie.rating, 0).desc(),
                Movie.title,
            )
            .limit(12)
        )
        .scalars()
        .all()
    )
    grouped: OrderedDict = OrderedDict()
    for row in screenings:
        local_start = utc_to_local(row["start_at"])
        grouped.setdefault(local_start.date(), []).append(row)
    days = [
        {"date": day, "screenings": rows}
        for day, rows in grouped.items()
    ]
    return render_template(
        "main/index.html",
        screenings=screenings,
        days=days,
        genres=genres,
        movies=movies,
        search=search or "",
        selected_genre=genre_id,
    )


@bp.get("/movies/<int:movie_id>")
def movie_detail(movie_id: int):
    movie = db.session.get(Movie, movie_id)
    if movie is None:
        abort(404)
    screenings = screenings_browse(
        start_at=utc_now(),
        end_at=utc_now() + timedelta(days=30),
        movie_id=movie.id,
        limit=100,
    )
    return render_template("main/movie_detail.html", movie=movie, screenings=screenings)


@bp.get("/screenings/<int:screening_id>/seats")
def seat_map(screening_id: int):
    screening = db.session.execute(
        select(Screening)
        .options(joinedload(Screening.movie), joinedload(Screening.auditorium))
        .where(Screening.id == screening_id)
    ).scalar_one_or_none()
    if screening is None:
        abort(404)
    rows = (
        db.session.execute(
            select(ScreeningSeat, Seat)
            .join(Seat, ScreeningSeat.seat_id == Seat.id)
            .where(ScreeningSeat.screening_id == screening.id)
            .order_by(Seat.row_label, Seat.seat_number)
        )
        .all()
    )
    by_row: OrderedDict[str, list] = OrderedDict()
    for screening_seat, seat in rows:
        by_row.setdefault(seat.row_label, []).append((screening_seat, seat))
    available = sum(1 for ss, _ in rows if ss.status == "AVAILABLE")
    return render_template(
        "main/seat_map.html",
        screening=screening,
        rows=by_row,
        available_count=available,
        total_count=len(rows),
        max_seats=current_app.config.get("MAX_SEATS_PER_BOOKING", 8),
    )
