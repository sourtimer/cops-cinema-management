"""Cinema catalogue, auditorium, screening and seat-inventory models."""
from __future__ import annotations

from decimal import Decimal

from app.extensions import db
from app.utils.time import utc_now


class Movie(db.Model):
    __tablename__ = "movies"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False, index=True)
    duration_minutes = db.Column(db.SmallInteger, nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    tagline = db.Column(db.String(200), nullable=False, default="", server_default="")
    release_date = db.Column(db.Date, nullable=True)
    rating = db.Column(db.Numeric(3, 1), nullable=True)
    certificate = db.Column(
        db.String(12), nullable=False, default="PG", server_default="PG"
    )
    poster = db.Column(db.String(255), nullable=False, default="", server_default="")
    status = db.Column(
        db.Enum("ACTIVE", "INACTIVE", name="movie_status"),
        nullable=False,
        default="ACTIVE",
        server_default="ACTIVE",
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    genres = db.relationship(
        "Genre",
        secondary="movie_genres",
        back_populates="movies",
        order_by="Genre.name",
    )
    screenings = db.relationship("Screening", back_populates="movie", lazy="dynamic")

    @property
    def genre_names(self) -> str:
        return ", ".join(g.name for g in self.genres) or "—"

    def __repr__(self) -> str:
        return f"<Movie {self.title}>"


class Genre(db.Model):
    __tablename__ = "genres"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(60), nullable=False, unique=True)

    movies = db.relationship("Movie", secondary="movie_genres", back_populates="genres")

    def __repr__(self) -> str:
        return f"<Genre {self.name}>"


class MovieGenre(db.Model):
    __tablename__ = "movie_genres"

    movie_id = db.Column(db.Integer, db.ForeignKey("movies.id", ondelete="CASCADE"), primary_key=True)
    genre_id = db.Column(db.Integer, db.ForeignKey("genres.id", ondelete="CASCADE"), primary_key=True)

    __table_args__ = (db.UniqueConstraint("movie_id", "genre_id", name="uq_movie_genre"),)


class Auditorium(db.Model):
    __tablename__ = "auditoriums"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False, unique=True)
    auditorium_type = db.Column(db.String(40), nullable=False, default="STANDARD")
    active = db.Column(db.Boolean, nullable=False, default=True, server_default=db.text("1"))

    seats = db.relationship(
        "Seat",
        back_populates="auditorium",
        order_by=lambda: (Seat.row_label, Seat.seat_number),
    )
    screenings = db.relationship("Screening", back_populates="auditorium", lazy="dynamic")
    equipment = db.relationship("Equipment", back_populates="auditorium", lazy="dynamic")

    @property
    def active_seats(self) -> list["Seat"]:
        return [seat for seat in self.seats if seat.active]

    def __repr__(self) -> str:
        return f"<Auditorium {self.name}>"


class Seat(db.Model):
    __tablename__ = "seats"

    id = db.Column(db.Integer, primary_key=True)
    auditorium_id = db.Column(
        db.Integer, db.ForeignKey("auditoriums.id", ondelete="RESTRICT"), nullable=False
    )
    row_label = db.Column(db.String(8), nullable=False)
    seat_number = db.Column(db.SmallInteger, nullable=False)
    seat_type = db.Column(
        db.Enum("STANDARD", "PREMIUM", "ACCESSIBLE", name="seat_type"),
        nullable=False,
        default="STANDARD",
        server_default="STANDARD",
    )
    active = db.Column(db.Boolean, nullable=False, default=True, server_default=db.text("1"))

    auditorium = db.relationship("Auditorium", back_populates="seats")
    screening_seats = db.relationship("ScreeningSeat", back_populates="seat", lazy="dynamic")

    __table_args__ = (
        db.UniqueConstraint("auditorium_id", "row_label", "seat_number", name="uq_auditorium_seat_position"),
    )

    @property
    def label(self) -> str:
        return f"{self.row_label}{self.seat_number}"

    def __repr__(self) -> str:
        return f"<Seat {self.auditorium_id}:{self.label}>"


class Screening(db.Model):
    __tablename__ = "screenings"

    id = db.Column(db.Integer, primary_key=True)
    movie_id = db.Column(db.Integer, db.ForeignKey("movies.id", ondelete="RESTRICT"), nullable=False)
    auditorium_id = db.Column(
        db.Integer, db.ForeignKey("auditoriums.id", ondelete="RESTRICT"), nullable=False
    )
    start_at = db.Column(db.DateTime, nullable=False)
    end_at = db.Column(db.DateTime, nullable=False)
    base_price = db.Column(db.Numeric(10, 2), nullable=False, default=Decimal("0.00"))
    status = db.Column(
        db.Enum("SCHEDULED", "CANCELLED", "COMPLETED", name="screening_status"),
        nullable=False,
        default="SCHEDULED",
        server_default="SCHEDULED",
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    movie = db.relationship("Movie", back_populates="screenings")
    auditorium = db.relationship("Auditorium", back_populates="screenings")
    screening_seats = db.relationship(
        "ScreeningSeat", back_populates="screening", cascade="all, delete-orphan"
    )
    bookings = db.relationship("Booking", back_populates="screening", lazy="dynamic")

    @property
    def seats_total(self) -> int:
        return len(self.screening_seats)

    @property
    def seats_sold(self) -> int:
        return sum(1 for seat in self.screening_seats if seat.status == "SOLD")

    @property
    def occupancy_rate(self) -> float:
        total = self.seats_total
        return round((self.seats_sold / total) * 100, 1) if total else 0.0

    def __repr__(self) -> str:
        return f"<Screening {self.id} movie={self.movie_id} room={self.auditorium_id}>"


class ScreeningSeat(db.Model):
    __tablename__ = "screening_seats"

    id = db.Column(db.Integer, primary_key=True)
    screening_id = db.Column(
        db.Integer, db.ForeignKey("screenings.id", ondelete="CASCADE"), nullable=False
    )
    seat_id = db.Column(db.Integer, db.ForeignKey("seats.id", ondelete="RESTRICT"), nullable=False)
    status = db.Column(
        db.Enum("AVAILABLE", "SOLD", name="screening_seat_status"),
        nullable=False,
        default="AVAILABLE",
        server_default="AVAILABLE",
    )
    current_booking_id = db.Column(
        db.Integer, db.ForeignKey("bookings.id", ondelete="SET NULL"), nullable=True
    )

    screening = db.relationship("Screening", back_populates="screening_seats")
    seat = db.relationship("Seat", back_populates="screening_seats")
    current_booking = db.relationship("Booking", foreign_keys=[current_booking_id])

    __table_args__ = (
        db.UniqueConstraint("screening_id", "seat_id", name="uq_screening_seat"),
    )

    def __repr__(self) -> str:
        return f"<ScreeningSeat s={self.screening_id} seat={self.seat_id} {self.status}>"
