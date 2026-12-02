"""Staff back-office: movies, rooms, seats, screenings and bookings."""
from __future__ import annotations

from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user
from PIL import Image, UnidentifiedImageError
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.analytics.queries import booking_summary, equipment_due, occupancy_summary
from app.auth import staff_required
from app.extensions import db
from app.forms import (
    AuditoriumForm,
    MovieForm,
    ScreeningForm,
    SeatLayoutForm,
)
from app.models import (
    Auditorium,
    Booking,
    Employee,
    Genre,
    Movie,
    Screening,
    Seat,
    User,
)
from app.services.booking import cancel_booking
from app.services.errors import DomainError
from app.services.scheduling import (
    bulk_create_seats,
    create_screening,
    deactivate_auditorium,
    deactivate_seat,
    update_auditorium,
    update_screening,
)
from app.utils.misc import parse_int
from app.utils.time import (
    local_date_range_utc,
    local_day_bounds_utc,
    local_to_utc,
    parse_local_date,
    utc_now,
    utc_to_local,
)

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.get("/")
@staff_required
def dashboard():
    today = utc_to_local(utc_now()).date()
    start, end = local_day_bounds_utc(today)
    sales = booking_summary(start, end)
    occupancy = occupancy_summary(start, end)
    next_week = utc_now() + timedelta(days=7)
    upcoming = db.session.execute(
        select(func.count(Screening.id)).where(
            Screening.status == "SCHEDULED", Screening.start_at >= utc_now(), Screening.start_at < next_week
        )
    ).scalar_one()
    active_movies = db.session.execute(
        select(func.count(Movie.id)).where(Movie.status == "ACTIVE")
    ).scalar_one()
    employees = db.session.execute(
        select(func.count(Employee.id)).where(Employee.active.is_(True))
    ).scalar_one()
    due = equipment_due(30)
    recent = (
        db.session.execute(
            select(Booking)
            .options(joinedload(Booking.customer), joinedload(Booking.screening).joinedload(Screening.movie))
            .order_by(Booking.created_at.desc())
            .limit(8)
        )
        .scalars()
        .all()
    )
    upcoming_screenings = (
        db.session.execute(
            select(Screening)
            .options(joinedload(Screening.movie), joinedload(Screening.auditorium))
            .where(Screening.status == "SCHEDULED", Screening.start_at >= utc_now())
            .order_by(Screening.start_at)
            .limit(8)
        )
        .scalars()
        .all()
    )
    return render_template(
        "admin/dashboard.html",
        sales=sales,
        occupancy=occupancy,
        upcoming=upcoming,
        active_movies=active_movies,
        employees=employees,
        due=due,
        recent=recent,
        upcoming_screenings=upcoming_screenings,
    )


# Movies
@bp.get("/movies")
@staff_required
def movies():
    q = (request.args.get("q") or "").strip()
    page = parse_int(request.args.get("page"), 1, 1, 100000)
    stmt = select(Movie).order_by(Movie.title)
    if q:
        stmt = stmt.where(or_(Movie.title.like(f"%{q}%"), Movie.description.like(f"%{q}%")))
    pagination = db.paginate(stmt, page=page, per_page=20, error_out=False)
    return render_template("admin/movies.html", pagination=pagination, q=q)


POSTER_FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
POSTER_MIN_SIZE = (200, 300)
POSTER_MAX_SIZE = (4000, 6000)


def _poster_folder() -> Path:
    folder = Path(current_app.static_folder) / "uploads" / "posters"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _save_poster(upload) -> str | None:
    """Validate and store an uploaded poster, returning its relative path.

    Extension checks alone are not enough: a renamed text/HTML file must never
    land under ``static/``.  Pillow confirms the real format and dimensions
    before the stream is saved with an unguessable filename.
    """
    if upload is None or not upload.filename:
        return None
    suffix = Path(upload.filename).suffix.lower()
    expected_format = POSTER_FORMATS.get(suffix)
    if expected_format is None:
        raise ValueError("Poster must be a JPG, PNG or WebP image.")

    stream = upload.stream
    stream.seek(0)
    try:
        with Image.open(stream) as image:
            actual_format = (image.format or "").upper()
            width, height = image.size
            image.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError("The poster file is not a valid image.") from exc
    finally:
        stream.seek(0)

    if actual_format != expected_format:
        raise ValueError(
            f"Poster content is {actual_format or 'unknown'}, not {expected_format}."
        )
    if width < POSTER_MIN_SIZE[0] or height < POSTER_MIN_SIZE[1]:
        raise ValueError(
            f"Poster must be at least {POSTER_MIN_SIZE[0]}×{POSTER_MIN_SIZE[1]} pixels."
        )
    if width > POSTER_MAX_SIZE[0] or height > POSTER_MAX_SIZE[1]:
        raise ValueError(
            f"Poster must be at most {POSTER_MAX_SIZE[0]}×{POSTER_MAX_SIZE[1]} pixels."
        )

    name = f"{uuid4().hex}{'.jpg' if suffix == '.jpeg' else suffix}"
    upload.save(_poster_folder() / name)
    return f"uploads/posters/{name}"


def _delete_uploaded_poster(poster: str | None) -> None:
    if not poster or not poster.startswith("uploads/posters/"):
        return
    try:
        (_poster_folder() / Path(poster).name).unlink(missing_ok=True)
    except OSError:
        # Do not let a missing old file block the form.
        pass


def _movie_form(form: MovieForm, movie: Movie | None = None):
    genres = db.session.execute(select(Genre).order_by(Genre.name)).scalars().all()
    form.genre_ids.choices = [(g.id, g.name) for g in genres]
    if request.method == "GET" and movie is not None:
        form.title.data = movie.title
        form.duration_minutes.data = movie.duration_minutes
        form.description.data = movie.description
        form.tagline.data = movie.tagline
        form.release_date.data = movie.release_date
        form.rating.data = movie.rating
        form.certificate.data = movie.certificate
        form.status.data = movie.status
        form.genre_ids.data = [g.id for g in movie.genres]
    if form.validate_on_submit():
        target = movie or Movie()
        if (
            movie is not None
            and form.duration_minutes.data != movie.duration_minutes
            and db.session.execute(
                select(func.count(Screening.id)).where(
                    Screening.movie_id == movie.id,
                    Screening.status != "CANCELLED",
                    Screening.start_at > utc_now(),
                )
            ).scalar_one()
        ):
            form.duration_minutes.errors.append(
                "Duration cannot be changed while future screenings are scheduled; "
                "cancel or reschedule them first."
            )
            return render_template("admin/movie_form.html", form=form, movie=movie)
        try:
            uploaded_poster = _save_poster(form.poster_file.data)
        except (OSError, ValueError) as exc:
            form.poster_file.errors.append(str(exc))
            return render_template("admin/movie_form.html", form=form, movie=movie)
        if uploaded_poster:
            _delete_uploaded_poster(target.poster)
            target.poster = uploaded_poster
        elif form.remove_poster.data:
            _delete_uploaded_poster(target.poster)
            target.poster = ""
        elif not target.poster:
            target.poster = ""
        target.title = form.title.data.strip()
        target.duration_minutes = form.duration_minutes.data
        target.description = (form.description.data or "").strip()
        target.tagline = (form.tagline.data or "").strip()
        target.release_date = form.release_date.data
        target.rating = form.rating.data
        target.certificate = (form.certificate.data or "PG").strip().upper()
        target.status = form.status.data
        selected = [g for g in genres if g.id in set(form.genre_ids.data or [])]
        for name in (form.new_genres.data or "").split(","):
            clean = name.strip()
            if not clean:
                continue
            genre = db.session.execute(select(Genre).where(Genre.name == clean)).scalar_one_or_none()
            if genre is None:
                genre = Genre(name=clean)
                db.session.add(genre)
                genres.append(genre)
            if genre not in selected:
                selected.append(genre)
        target.genres = selected
        if movie is None:
            db.session.add(target)
        db.session.commit()
        flash("Movie saved.", "success")
        return redirect(url_for("admin.movies"))
    return render_template("admin/movie_form.html", form=form, movie=movie)


@bp.route("/movies/new", methods=["GET", "POST"])
@staff_required
def movie_new():
    return _movie_form(MovieForm())


@bp.route("/movies/<int:movie_id>/edit", methods=["GET", "POST"])
@staff_required
def movie_edit(movie_id: int):
    movie = db.session.get(Movie, movie_id)
    if movie is None:
        abort(404)
    return _movie_form(MovieForm(), movie)


# Auditoriums and seats
@bp.get("/auditoriums")
@staff_required
def auditoriums():
    seat_counts = dict(
        db.session.execute(
            select(Seat.auditorium_id, func.count(Seat.id))
            .where(Seat.active.is_(True))
            .group_by(Seat.auditorium_id)
        ).all()
    )
    rooms = db.session.execute(select(Auditorium).order_by(Auditorium.name)).scalars().all()
    return render_template("admin/auditoriums.html", auditoriums=rooms, seat_counts=seat_counts)


def _auditorium_form(form: AuditoriumForm, auditorium: Auditorium | None = None):
    if request.method == "GET" and auditorium is not None:
        form.name.data = auditorium.name
        form.auditorium_type.data = auditorium.auditorium_type
        form.active.data = auditorium.active
    if form.validate_on_submit():
        if auditorium is None:
            target = Auditorium(
                name=form.name.data.strip(),
                auditorium_type=form.auditorium_type.data.strip(),
                active=form.active.data,
            )
            db.session.add(target)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                form.name.errors.append("That auditorium name already exists.")
            else:
                flash("Auditorium saved.", "success")
                return redirect(url_for("admin.auditoriums"))
        else:
            try:
                update_auditorium(
                    auditorium.id,
                    name=form.name.data,
                    auditorium_type=form.auditorium_type.data,
                    active=form.active.data,
                )
            except DomainError as exc:
                db.session.rollback()
                flash(exc.message, "danger")
            except IntegrityError:
                db.session.rollback()
                form.name.errors.append("That auditorium name already exists.")
            else:
                flash("Auditorium saved.", "success")
                return redirect(url_for("admin.auditoriums"))
    return render_template("admin/auditorium_form.html", form=form, auditorium=auditorium)


@bp.route("/auditoriums/new", methods=["GET", "POST"])
@staff_required
def auditorium_new():
    return _auditorium_form(AuditoriumForm())


@bp.route("/auditoriums/<int:auditorium_id>/edit", methods=["GET", "POST"])
@staff_required
def auditorium_edit(auditorium_id: int):
    auditorium = db.session.get(Auditorium, auditorium_id)
    if auditorium is None:
        abort(404)
    return _auditorium_form(AuditoriumForm(), auditorium)


@bp.post("/auditoriums/<int:auditorium_id>/deactivate")
@staff_required
def auditorium_deactivate(auditorium_id: int):
    try:
        deactivate_auditorium(auditorium_id)
    except DomainError as exc:
        flash(exc.message, "danger")
    else:
        flash("Auditorium deactivated.", "success")
    return redirect(url_for("admin.auditoriums"))


@bp.route("/auditoriums/<int:auditorium_id>/seats", methods=["GET", "POST"])
@staff_required
def seats(auditorium_id: int):
    auditorium = db.session.get(Auditorium, auditorium_id)
    if auditorium is None:
        abort(404)
    form = SeatLayoutForm()
    if form.validate_on_submit():
        try:
            count = bulk_create_seats(
                auditorium.id,
                row_count=form.row_count.data,
                seats_per_row=form.seats_per_row.data,
                seat_type=form.seat_type.data,
                replace_existing=form.replace_existing.data,
            )
        except DomainError as exc:
            flash(exc.message, "danger")
        else:
            flash(f"{count} seats generated.", "success")
            return redirect(url_for("admin.seats", auditorium_id=auditorium.id))
    seat_rows = (
        db.session.execute(
            select(Seat).where(Seat.auditorium_id == auditorium.id).order_by(Seat.row_label, Seat.seat_number)
        )
        .scalars()
        .all()
    )
    return render_template(
        "admin/seats.html", auditorium=auditorium, seats=seat_rows, form=form
    )


@bp.post("/seats/<int:seat_id>/deactivate")
@staff_required
def seat_deactivate(seat_id: int):
    seat = db.session.get(Seat, seat_id)
    if seat is None:
        abort(404)
    try:
        deactivate_seat(seat.id)
    except DomainError as exc:
        flash(exc.message, "danger")
    else:
        flash("Seat deactivated.", "success")
    return redirect(url_for("admin.seats", auditorium_id=seat.auditorium_id))


# Screenings
def _screening_choices(form: ScreeningForm, screening: Screening | None = None):
    movies = (
        db.session.execute(select(Movie).where(Movie.status == "ACTIVE").order_by(Movie.title))
        .scalars()
        .all()
    )
    rooms = (
        db.session.execute(select(Auditorium).where(Auditorium.active.is_(True)).order_by(Auditorium.name))
        .scalars()
        .all()
    )
    # Keep a deactivated current movie/room selectable while editing.
    if screening is not None:
        if all(m.id != screening.movie_id for m in movies):
            movies.insert(0, screening.movie)
        if all(a.id != screening.auditorium_id for a in rooms):
            rooms.insert(0, screening.auditorium)
    form.movie_id.choices = [(m.id, f"{m.title} ({m.duration_minutes} min)") for m in movies]
    form.auditorium_id.choices = [(a.id, a.name) for a in rooms]
    return movies, rooms


@bp.get("/screenings")
@staff_required
def screenings():
    status = request.args.get("status") or ""
    q = (request.args.get("q") or "").strip()
    page = parse_int(request.args.get("page"), 1, 1, 100000)
    stmt = (
        select(Screening)
        .options(joinedload(Screening.movie), joinedload(Screening.auditorium))
        .order_by(Screening.start_at.desc())
    )
    if status in {"SCHEDULED", "CANCELLED", "COMPLETED"}:
        stmt = stmt.where(Screening.status == status)
    if q:
        stmt = stmt.join(Screening.movie).where(Movie.title.like(f"%{q}%"))
    pagination = db.paginate(stmt, page=page, per_page=25, error_out=False)
    return render_template("admin/screenings.html", pagination=pagination, status=status, q=q)


def _screening_form(form: ScreeningForm, screening: Screening | None = None):
    _screening_choices(form, screening)
    if request.method == "GET":
        if screening is not None:
            form.movie_id.data = screening.movie_id
            form.auditorium_id.data = screening.auditorium_id
            form.start_at.data = utc_to_local(screening.start_at).replace(tzinfo=None)
            form.base_price.data = screening.base_price
            form.status.data = screening.status
        else:
            tomorrow = (utc_to_local(utc_now()) + timedelta(days=1)).date()
            form.start_at.data = datetime.combine(tomorrow, time(19, 0))
    if form.validate_on_submit():
        payload = dict(
            movie_id=form.movie_id.data,
            auditorium_id=form.auditorium_id.data,
            start_at=local_to_utc(form.start_at.data),
            base_price=Decimal(form.base_price.data),
        )
        try:
            if screening is None:
                create_screening(**payload)
                flash("Screening created with its seat map.", "success")
            else:
                update_screening(screening.id, status=form.status.data, **payload)
                flash("Screening updated.", "success")
        except DomainError as exc:
            flash(exc.message, "danger")
        else:
            return redirect(url_for("admin.screenings"))
    return render_template("admin/screening_form.html", form=form, screening=screening)


@bp.route("/screenings/new", methods=["GET", "POST"])
@staff_required
def screening_new():
    return _screening_form(ScreeningForm())


@bp.route("/screenings/<int:screening_id>/edit", methods=["GET", "POST"])
@staff_required
def screening_edit(screening_id: int):
    screening = db.session.get(Screening, screening_id)
    if screening is None:
        abort(404)
    return _screening_form(ScreeningForm(), screening)


# Booking overview
@bp.get("/bookings")
@staff_required
def bookings():
    status = request.args.get("status") or ""
    q = (request.args.get("q") or "").strip()
    page = parse_int(request.args.get("page"), 1, 1, 100000)
    stmt = (
        select(Booking)
        .options(
            joinedload(Booking.customer),
            joinedload(Booking.screening).joinedload(Screening.movie),
            joinedload(Booking.screening).joinedload(Screening.auditorium),
        )
        .order_by(Booking.created_at.desc())
    )
    if status in {"CONFIRMED", "CANCELLED"}:
        stmt = stmt.where(Booking.status == status)
    if q:
        booking_id = parse_int(q, -1, -1, 10**9)
        stmt = stmt.join(Booking.customer).where(
            or_(
                User.username.like(f"%{q}%"),
                User.email.like(f"%{q}%"),
                Booking.id == booking_id,
            )
        )
    pagination = db.paginate(stmt, page=page, per_page=25, error_out=False)
    return render_template("admin/bookings.html", pagination=pagination, status=status, q=q)


@bp.post("/bookings/<int:booking_id>/cancel")
@staff_required
def booking_cancel(booking_id: int):
    try:
        cancel_booking(booking_id, actor_id=current_user.id, staff_override=True)
    except DomainError as exc:
        flash(exc.message, "danger")
    else:
        flash("Booking cancelled and seats released.", "success")
    return redirect(url_for("admin.bookings"))
