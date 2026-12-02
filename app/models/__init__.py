"""Import all models so Alembic and create_all see the full metadata."""
from app.models.booking import Booking, BookingItem, Payment
from app.models.cinema import Auditorium, Genre, Movie, MovieGenre, Screening, ScreeningSeat, Seat
from app.models.operations import Employee, Equipment, MaintenanceRecord, Shift, ShiftAssignment
from app.models.user import User

__all__ = [
    "Auditorium",
    "Booking",
    "BookingItem",
    "Employee",
    "Equipment",
    "Genre",
    "MaintenanceRecord",
    "Movie",
    "MovieGenre",
    "Payment",
    "Screening",
    "ScreeningSeat",
    "Seat",
    "Shift",
    "ShiftAssignment",
    "User",
]
