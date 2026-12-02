"""Customer booking flow."""
from __future__ import annotations

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import Booking, BookingItem, Screening, ScreeningSeat, Seat
from app.services.booking import cancel_booking, confirm_booking
from app.services.errors import DomainError
from app.utils.misc import parse_int

bp = Blueprint("booking", __name__, url_prefix="/booking")


@bp.post("/checkout")
@login_required
def checkout():
    screening_id = request.form.get("screening_id", type=int)
    seat_ids = [int(v) for v in request.form.getlist("seat_ids") if v.isdigit()]
    if not screening_id:
        abort(400)
    try:
        booking = confirm_booking(current_user.id, screening_id, seat_ids)
    except DomainError as exc:
        flash(exc.message, "danger")
        return redirect(url_for("main.seat_map", screening_id=screening_id))
    flash(f"Booking #{booking.id} confirmed. Enjoy the show!", "success")
    return redirect(url_for("booking.detail", booking_id=booking.id))


@bp.get("/mine")
@login_required
def mine():
    page = parse_int(request.args.get("page"), 1, 1, 100000)
    stmt = (
        select(Booking)
        .options(
            joinedload(Booking.screening).joinedload(Screening.movie),
            joinedload(Booking.screening).joinedload(Screening.auditorium),
        )
        .where(Booking.customer_id == current_user.id)
        .order_by(Booking.created_at.desc())
    )
    pagination = db.paginate(stmt, page=page, per_page=15, error_out=False)
    return render_template("booking/mine.html", pagination=pagination)


def _load_booking(booking_id: int) -> Booking:
    booking = db.session.execute(
        select(Booking)
        .options(
            joinedload(Booking.customer),
            joinedload(Booking.screening).joinedload(Screening.movie),
            joinedload(Booking.screening).joinedload(Screening.auditorium),
            joinedload(Booking.items)
            .joinedload(BookingItem.screening_seat)
            .joinedload(ScreeningSeat.seat),
            joinedload(Booking.payment),
        )
        .where(Booking.id == booking_id)
    ).unique().scalar_one_or_none()
    if booking is None:
        abort(404)
    if booking.customer_id != current_user.id and not current_user.is_staff:
        abort(403)
    return booking


@bp.get("/<int:booking_id>")
@login_required
def detail(booking_id: int):
    return render_template("booking/detail.html", booking=_load_booking(booking_id))


@bp.post("/<int:booking_id>/cancel")
@login_required
def cancel(booking_id: int):
    booking = _load_booking(booking_id)
    try:
        cancel_booking(
            booking.id,
            actor_id=current_user.id,
            staff_override=current_user.is_staff and booking.customer_id != current_user.id,
        )
    except DomainError as exc:
        flash(exc.message, "danger")
    else:
        flash("Booking cancelled. The seats are available again.", "success")
    return redirect(url_for("booking.detail", booking_id=booking.id))
