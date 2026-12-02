"""Employee scheduling, equipment and maintenance models."""
from __future__ import annotations

from app.extensions import db
from app.utils.time import utc_now


class Employee(db.Model):
    __tablename__ = "employees"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    full_name = db.Column(db.String(120), nullable=False)
    job_role = db.Column(db.String(60), nullable=False)
    contact = db.Column(db.String(120), nullable=False, default="")
    active = db.Column(db.Boolean, nullable=False, default=True, server_default=db.text("1"))
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    user = db.relationship("User", back_populates="employee")
    assignments = db.relationship(
        "ShiftAssignment", back_populates="employee", cascade="all, delete-orphan", lazy="dynamic"
    )
    maintenance_records = db.relationship(
        "MaintenanceRecord", back_populates="performed_by_employee"
    )

    def __repr__(self) -> str:
        return f"<Employee {self.full_name} ({self.job_role})>"


class Shift(db.Model):
    __tablename__ = "shifts"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    start_at = db.Column(db.DateTime, nullable=False)
    end_at = db.Column(db.DateTime, nullable=False)
    role_required = db.Column(db.String(60), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    assignments = db.relationship(
        "ShiftAssignment", back_populates="shift", cascade="all, delete-orphan", lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"<Shift {self.name} {self.start_at}>"


class ShiftAssignment(db.Model):
    __tablename__ = "shift_assignments"

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer, db.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    shift_id = db.Column(db.Integer, db.ForeignKey("shifts.id", ondelete="CASCADE"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    employee = db.relationship("Employee", back_populates="assignments")
    shift = db.relationship("Shift", back_populates="assignments")

    __table_args__ = (
        db.UniqueConstraint("employee_id", "shift_id", name="uq_employee_shift"),
    )

    def __repr__(self) -> str:
        return f"<ShiftAssignment employee={self.employee_id} shift={self.shift_id}>"


class Equipment(db.Model):
    __tablename__ = "equipment"

    id = db.Column(db.Integer, primary_key=True)
    auditorium_id = db.Column(
        db.Integer, db.ForeignKey("auditoriums.id", ondelete="SET NULL"), nullable=True
    )
    asset_code = db.Column(db.String(60), nullable=False, unique=True)
    equipment_type = db.Column(db.String(80), nullable=False)
    status = db.Column(
        db.Enum("OPERATIONAL", "MAINTENANCE", "RETIRED", name="equipment_status"),
        nullable=False,
        default="OPERATIONAL",
        server_default="OPERATIONAL",
    )
    next_maintenance_date = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    auditorium = db.relationship("Auditorium", back_populates="equipment")
    maintenance_records = db.relationship(
        "MaintenanceRecord", back_populates="equipment", cascade="all, delete-orphan", lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"<Equipment {self.asset_code}>"


class MaintenanceRecord(db.Model):
    __tablename__ = "maintenance_records"

    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(
        db.Integer, db.ForeignKey("equipment.id", ondelete="CASCADE"), nullable=False
    )
    maintenance_date = db.Column(db.Date, nullable=False)
    description = db.Column(db.Text, nullable=False)
    performed_by = db.Column(
        db.Integer, db.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    result = db.Column(db.String(200), nullable=False, default="OK")
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    equipment = db.relationship("Equipment", back_populates="maintenance_records")
    performed_by_employee = db.relationship("Employee", back_populates="maintenance_records")

    def __repr__(self) -> str:
        return f"<MaintenanceRecord equipment={self.equipment_id} {self.maintenance_date}>"
