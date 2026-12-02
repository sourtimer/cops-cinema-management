"""Add MySQL 5.7 triggers for scheduling and seat invariants.

MySQL 5.7 does not enforce CHECK constraints, so the four critical invariants
are guarded here as well as in the service layer:

1. ``screenings`` cannot overlap in the same auditorium (except cancellations).
2. ``shift_assignments`` cannot give one employee overlapping shifts.
3. ``screening_seats`` cannot be SOLD without a booking, and an AVAILABLE seat
   cannot retain a booking pointer.
4. A screening seat's booking must belong to the same screening.

Revision ID: 8f2c1d4a7b90
Revises: b40596cf078d
"""
from alembic import op

revision = "8f2c1d4a7b90"
down_revision = "b40596cf078d"
branch_labels = None
depends_on = None


SCREENING_INSERT = """
CREATE TRIGGER trg_screenings_no_overlap_ins
BEFORE INSERT ON screenings
FOR EACH ROW
BEGIN
    IF NEW.end_at <= NEW.start_at THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'screening end_at must be after start_at';
    END IF;
    IF NEW.status <> 'CANCELLED' AND EXISTS (
        SELECT 1 FROM screenings s
         WHERE s.auditorium_id = NEW.auditorium_id
           AND s.status <> 'CANCELLED'
           AND s.start_at < NEW.end_at
           AND s.end_at > NEW.start_at
    ) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'auditorium already has an overlapping screening';
    END IF;
END
"""

SCREENING_UPDATE = """
CREATE TRIGGER trg_screenings_no_overlap_upd
BEFORE UPDATE ON screenings
FOR EACH ROW
BEGIN
    IF NEW.end_at <= NEW.start_at THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'screening end_at must be after start_at';
    END IF;
    IF NEW.status <> 'CANCELLED' AND EXISTS (
        SELECT 1 FROM screenings s
         WHERE s.auditorium_id = NEW.auditorium_id
           AND s.id <> NEW.id
           AND s.status <> 'CANCELLED'
           AND s.start_at < NEW.end_at
           AND s.end_at > NEW.start_at
    ) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'auditorium already has an overlapping screening';
    END IF;
END
"""

SHIFT_INSERT = """
CREATE TRIGGER trg_shift_assignments_no_overlap_ins
BEFORE INSERT ON shift_assignments
FOR EACH ROW
BEGIN
    IF EXISTS (
        SELECT 1
          FROM shift_assignments sa
          JOIN shifts existing ON existing.id = sa.shift_id
          JOIN shifts incoming ON incoming.id = NEW.shift_id
         WHERE sa.employee_id = NEW.employee_id
           AND sa.shift_id <> NEW.shift_id
           AND existing.start_at < incoming.end_at
           AND existing.end_at > incoming.start_at
    ) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'employee already has an overlapping shift';
    END IF;
END
"""

SHIFT_UPDATE = """
CREATE TRIGGER trg_shift_assignments_no_overlap_upd
BEFORE UPDATE ON shift_assignments
FOR EACH ROW
BEGIN
    IF EXISTS (
        SELECT 1
          FROM shift_assignments sa
          JOIN shifts existing ON existing.id = sa.shift_id
          JOIN shifts incoming ON incoming.id = NEW.shift_id
         WHERE sa.employee_id = NEW.employee_id
           AND sa.id <> NEW.id
           AND existing.start_at < incoming.end_at
           AND existing.end_at > incoming.start_at
    ) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'employee already has an overlapping shift';
    END IF;
END
"""

SEAT_INSERT = """
CREATE TRIGGER trg_screening_seats_booking_ins
BEFORE INSERT ON screening_seats
FOR EACH ROW
BEGIN
    IF NEW.status = 'SOLD' AND NEW.current_booking_id IS NULL THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'SOLD seat requires a booking';
    END IF;
    IF NEW.status = 'AVAILABLE' AND NEW.current_booking_id IS NOT NULL THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'AVAILABLE seat cannot reference a booking';
    END IF;
    IF NEW.current_booking_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM bookings b
         WHERE b.id = NEW.current_booking_id
           AND b.screening_id = NEW.screening_id
           AND b.status = 'CONFIRMED'
    ) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'seat booking must be confirmed and belong to this screening';
    END IF;
END
"""

SEAT_UPDATE = """
CREATE TRIGGER trg_screening_seats_booking_upd
BEFORE UPDATE ON screening_seats
FOR EACH ROW
BEGIN
    IF NEW.status = 'SOLD' AND NEW.current_booking_id IS NULL THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'SOLD seat requires a booking';
    END IF;
    IF NEW.status = 'AVAILABLE' AND NEW.current_booking_id IS NOT NULL THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'AVAILABLE seat cannot reference a booking';
    END IF;
    IF NEW.current_booking_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM bookings b
         WHERE b.id = NEW.current_booking_id
           AND b.screening_id = NEW.screening_id
           AND b.status = 'CONFIRMED'
    ) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'seat booking must be confirmed and belong to this screening';
    END IF;
END
"""


def upgrade():
    op.execute(SCREENING_INSERT)
    op.execute(SCREENING_UPDATE)
    op.execute(SHIFT_INSERT)
    op.execute(SHIFT_UPDATE)
    op.execute(SEAT_INSERT)
    op.execute(SEAT_UPDATE)


def downgrade():
    for name in (
        "trg_screenings_no_overlap_ins",
        "trg_screenings_no_overlap_upd",
        "trg_shift_assignments_no_overlap_ins",
        "trg_shift_assignments_no_overlap_upd",
        "trg_screening_seats_booking_ins",
        "trg_screening_seats_booking_upd",
    ):
        op.execute(f"DROP TRIGGER IF EXISTS {name}")
