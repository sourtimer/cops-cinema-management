"""Employee shift assignment and maintenance services."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Employee, Equipment, MaintenanceRecord, Shift, ShiftAssignment
from app.services.errors import ConflictError, NotFoundError, ValidationError
from app.services.transaction import run_in_transaction
from app.utils.time import fmt_local, utc_now


def _utc_naive(value: datetime) -> datetime:
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _validate_shift_times(start_at: datetime, end_at: datetime) -> tuple[datetime, datetime]:
    start_utc = _utc_naive(start_at)
    end_utc = _utc_naive(end_at)
    if end_utc <= start_utc:
        raise ValidationError("Shift end must be after its start.")
    if end_utc - start_utc > timedelta(hours=24):
        raise ValidationError("A shift cannot be longer than 24 hours.")
    return start_utc, end_utc


def _assert_employee_free(
    employee_id: int, start_at: datetime, end_at: datetime, exclude_shift_id: int | None = None
) -> None:
    stmt = (
        select(Shift)
        .join(ShiftAssignment, ShiftAssignment.shift_id == Shift.id)
        .where(
            ShiftAssignment.employee_id == employee_id,
            Shift.start_at < end_at,
            Shift.end_at > start_at,
        )
    )
    if exclude_shift_id is not None:
        stmt = stmt.where(Shift.id != exclude_shift_id)
    clash = db.session.execute(stmt.order_by(Shift.start_at).limit(1)).scalar_one_or_none()
    if clash:
        raise ConflictError(
            "Shift conflict: this employee is already assigned to "
            f"'{clash.name}' from {fmt_local(clash.start_at)} to {fmt_local(clash.end_at)}."
        )


def create_shift(*, name: str, start_at: datetime, end_at: datetime, role_required: str | None) -> Shift:
    start_utc, end_utc = _validate_shift_times(start_at, end_at)
    if not name or not name.strip():
        raise ValidationError("Shift name is required.")

    def operation() -> Shift:
        shift = Shift(
            name=name.strip(),
            start_at=start_utc,
            end_at=end_utc,
            role_required=(role_required or "").strip() or None,
        )
        db.session.add(shift)
        return shift

    return run_in_transaction(operation)


def update_shift(
    shift_id: int, *, name: str, start_at: datetime, end_at: datetime, role_required: str | None
) -> Shift:
    start_utc, end_utc = _validate_shift_times(start_at, end_at)
    if not name or not name.strip():
        raise ValidationError("Shift name is required.")

    def operation() -> Shift:
        shift = db.session.execute(
            select(Shift).where(Shift.id == shift_id).with_for_update()
        ).scalar_one_or_none()
        if shift is None:
            raise NotFoundError("Shift not found.")

        employee_ids = [
            row[0]
            for row in db.session.execute(
                select(ShiftAssignment.employee_id)
                .where(ShiftAssignment.shift_id == shift.id)
                .order_by(ShiftAssignment.employee_id)
            ).all()
        ]
        if employee_ids:
            locked = (
                db.session.execute(
                    select(Employee)
                    .where(Employee.id.in_(employee_ids))
                    .order_by(Employee.id)
                    .with_for_update()
                )
                .scalars()
                .all()
            )
            if len(locked) != len(employee_ids):
                raise ConflictError("A shift assignment references a missing employee.")
            for employee_id in employee_ids:
                _assert_employee_free(employee_id, start_utc, end_utc, exclude_shift_id=shift.id)

        shift.name = name.strip()
        shift.start_at = start_utc
        shift.end_at = end_utc
        shift.role_required = (role_required or "").strip() or None
        return shift

    return run_in_transaction(operation)


def assign_employee(employee_id: int, shift_id: int) -> ShiftAssignment:
    def operation() -> ShiftAssignment:
        # Serialize assignments per employee before checking overlap.
        employee = db.session.execute(
            select(Employee).where(Employee.id == employee_id).with_for_update()
        ).scalar_one_or_none()
        if employee is None:
            raise NotFoundError("Employee not found.")
        if not employee.active:
            raise ValidationError("Inactive employees cannot be assigned to shifts.")
        shift = db.session.get(Shift, shift_id)
        if shift is None:
            raise NotFoundError("Shift not found.")
        _assert_employee_free(employee.id, shift.start_at, shift.end_at)
        assignment = ShiftAssignment(employee_id=employee.id, shift_id=shift.id)
        db.session.add(assignment)
        return assignment

    try:
        return run_in_transaction(operation)
    except IntegrityError as exc:
        db.session.rollback()
        raise ConflictError("This employee is already assigned to that shift.") from exc


def remove_assignment(assignment_id: int) -> None:
    def operation() -> None:
        assignment = db.session.execute(
            select(ShiftAssignment).where(ShiftAssignment.id == assignment_id).with_for_update()
        ).scalar_one_or_none()
        if assignment is None:
            raise NotFoundError("Shift assignment not found.")
        db.session.delete(assignment)

    run_in_transaction(operation)


def record_maintenance(
    equipment_id: int,
    *,
    maintenance_date: date,
    description: str,
    performed_by: int | None,
    result: str,
    next_maintenance_date: date | None,
) -> MaintenanceRecord:
    if not description or not description.strip():
        raise ValidationError("Maintenance description is required.")
    if result not in {"OK", "NEEDS_FOLLOW_UP", "FAILED"}:
        raise ValidationError("Invalid maintenance result.")
    if next_maintenance_date and next_maintenance_date < maintenance_date:
        raise ValidationError("Next maintenance date cannot be before this maintenance date.")
    if maintenance_date > utc_now().date() + timedelta(days=1):
        raise ValidationError("Maintenance date cannot be in the future.")

    def operation() -> MaintenanceRecord:
        equipment = db.session.execute(
            select(Equipment).where(Equipment.id == equipment_id).with_for_update()
        ).scalar_one_or_none()
        if equipment is None:
            raise NotFoundError("Equipment not found.")
        if equipment.status == "RETIRED":
            raise ValidationError("Retired equipment cannot receive maintenance records.")
        if performed_by is not None and db.session.get(Employee, performed_by) is None:
            raise ValidationError("Selected employee does not exist.")

        record = MaintenanceRecord(
            equipment_id=equipment.id,
            maintenance_date=maintenance_date,
            description=description.strip(),
            performed_by=performed_by,
            result=result,
        )
        db.session.add(record)
        if next_maintenance_date:
            equipment.next_maintenance_date = next_maintenance_date
        if result == "OK" and equipment.status == "MAINTENANCE":
            equipment.status = "OPERATIONAL"
        return record

    return run_in_transaction(operation)
