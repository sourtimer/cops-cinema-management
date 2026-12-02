"""User accounts and authentication model."""
from __future__ import annotations

from datetime import datetime

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.utils.time import utc_now


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), nullable=False, unique=True)
    email = db.Column(db.String(120), nullable=False, unique=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(
        db.Enum("CUSTOMER", "STAFF", "ADMIN", name="user_role"),
        nullable=False,
        default="CUSTOMER",
        server_default="CUSTOMER",
    )
    active = db.Column(db.Boolean, nullable=False, default=True, server_default=db.text("1"))
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    bookings = db.relationship("Booking", back_populates="customer", lazy="dynamic")
    employee = db.relationship("Employee", back_populates="user", uselist=False)

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def is_active(self) -> bool:  # Flask-Login consults this
        return bool(self.active)

    @property
    def is_admin(self) -> bool:
        return self.role == "ADMIN"

    @property
    def is_staff(self) -> bool:
        return self.role in {"STAFF", "ADMIN"}

    @property
    def display_name(self) -> str:
        return self.username

    def __repr__(self) -> str:
        return f"<User {self.username} ({self.role})>"
