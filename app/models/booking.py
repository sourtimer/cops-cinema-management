"""Booking, ticket-item and demo-payment models."""
from __future__ import annotations

from decimal import Decimal

from app.extensions import db
from app.utils.time import utc_now


class Booking(db.Model):
    __tablename__ = "bookings"

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    screening_id = db.Column(
        db.Integer, db.ForeignKey("screenings.id", ondelete="RESTRICT"), nullable=False
    )
    status = db.Column(
        db.Enum("CONFIRMED", "CANCELLED", name="booking_status"),
        nullable=False,
        default="CONFIRMED",
        server_default="CONFIRMED",
    )
    total_amount = db.Column(db.Numeric(10, 2), nullable=False, default=Decimal("0.00"))
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    cancelled_at = db.Column(db.DateTime, nullable=True)

    customer = db.relationship("User", back_populates="bookings")
    screening = db.relationship("Screening", back_populates="bookings")
    items = db.relationship(
        "BookingItem", back_populates="booking", cascade="all, delete-orphan", order_by="BookingItem.id"
    )
    payment = db.relationship(
        "Payment", back_populates="booking", uselist=False, cascade="all, delete-orphan"
    )

    @property
    def seat_labels(self) -> list[str]:
        return [item.screening_seat.seat.label for item in self.items]

    @property
    def ticket_count(self) -> int:
        return len(self.items)

    def __repr__(self) -> str:
        return f"<Booking {self.id} {self.status} {self.total_amount}>"


class BookingItem(db.Model):
    __tablename__ = "booking_items"

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(
        db.Integer, db.ForeignKey("bookings.id", ondelete="RESTRICT"), nullable=False
    )
    screening_seat_id = db.Column(
        db.Integer, db.ForeignKey("screening_seats.id", ondelete="RESTRICT"), nullable=False
    )
    ticket_price = db.Column(db.Numeric(10, 2), nullable=False)

    booking = db.relationship("Booking", back_populates="items")
    screening_seat = db.relationship("ScreeningSeat")

    __table_args__ = (
        db.UniqueConstraint("booking_id", "screening_seat_id", name="uq_booking_item_seat"),
    )

    def __repr__(self) -> str:
        return f"<BookingItem booking={self.booking_id} seat={self.screening_seat_id}>"


class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(
        db.Integer, db.ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    method = db.Column(
        db.Enum("DEMO", name="payment_method"), nullable=False, default="DEMO", server_default="DEMO"
    )
    status = db.Column(
        db.Enum("SUCCESS", "REFUNDED", name="payment_status"),
        nullable=False,
        default="SUCCESS",
        server_default="SUCCESS",
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    booking = db.relationship("Booking", back_populates="payment")

    def __repr__(self) -> str:
        return f"<Payment booking={self.booking_id} {self.status}>"
