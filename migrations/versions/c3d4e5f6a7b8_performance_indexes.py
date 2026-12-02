"""Composite indexes for scheduling, booking and analytics queries.

MySQL 5.7 creates a single-column index for each foreign key, but the hot
queries filter on several columns at once.  These indexes are introduced in a
separate revision so that ``scripts/benchmark_queries.py`` can drop and recreate
exactly this set for an honest before/after measurement.

Revision ID: c3d4e5f6a7b8
Revises: 8f2c1d4a7b90
"""
from alembic import op

revision = "c3d4e5f6a7b8"
down_revision = "8f2c1d4a7b90"
branch_labels = None
depends_on = None


INDEXES = [
    ("ix_screenings_room_status_start", "screenings", ["auditorium_id", "status", "start_at", "end_at"]),
    ("ix_screenings_status_start", "screenings", ["status", "start_at"]),
    ("ix_screening_seats_screening_status", "screening_seats", ["screening_id", "status"]),
    ("ix_bookings_status_created", "bookings", ["status", "created_at"]),
    ("ix_bookings_customer_status_created", "bookings", ["customer_id", "status", "created_at"]),
    ("ix_bookings_screening_status", "bookings", ["screening_id", "status"]),
    ("ix_shifts_start_end", "shifts", ["start_at", "end_at"]),
    ("ix_equipment_status_due", "equipment", ["status", "next_maintenance_date"]),
    ("ix_maintenance_equipment_date", "maintenance_records", ["equipment_id", "maintenance_date"]),
    ("ix_seats_room_active_position", "seats", ["auditorium_id", "active", "row_label", "seat_number"]),
    ("ix_movie_genres_genre_movie", "movie_genres", ["genre_id", "movie_id"]),
]


def upgrade():
    for name, table, columns in INDEXES:
        op.create_index(name, table, columns, unique=False)


def downgrade():
    for name, _table, _columns in reversed(INDEXES):
        op.drop_index(name, table_name=_table)
