from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError, IntegrityError

from app.extensions import db
from app.models import Employee, Equipment, MaintenanceRecord, Shift, ShiftAssignment
from app.services.errors import ConflictError, ValidationError
from app.services.operations import (
    assign_employee,
    create_shift,
    record_maintenance,
    remove_assignment,
    update_shift,
)
from app.utils.time import utc_now


def _employee(name="Usher One", active=True):
    employee = Employee(full_name=name, job_role="Usher", contact="555-0100", active=active)
    db.session.add(employee)
    db.session.flush()
    return employee


def _shift(name, start, hours=8):
    return create_shift(name=name, start_at=start, end_at=start + timedelta(hours=hours), role_required="Usher")


def test_employee_cannot_be_assigned_to_overlapping_shifts(app):
    employee = _employee()
    start = (utc_now() + timedelta(days=2)).replace(microsecond=0)
    morning = _shift("Morning", start)
    afternoon = _shift("Afternoon", start + timedelta(hours=6))
    db.session.commit()

    assignment = assign_employee(employee.id, morning.id)
    db.session.commit()
    assert assignment.id

    with pytest.raises(ConflictError):
        assign_employee(employee.id, afternoon.id)

    adjacent = _shift("Adjacent", start + timedelta(hours=8))
    db.session.commit()
    second = assign_employee(employee.id, adjacent.id)
    db.session.commit()
    assert second.id


def test_shift_update_rechecks_assigned_employees(app):
    employee = _employee()
    start = (utc_now() + timedelta(days=3)).replace(microsecond=0)
    first = _shift("First", start)
    second = _shift("Second", start + timedelta(hours=10))
    db.session.commit()
    assign_employee(employee.id, first.id)
    assign_employee(employee.id, second.id)
    db.session.commit()

    with pytest.raises(ConflictError):
        update_shift(
            second.id,
            name="Second moved",
            start_at=start + timedelta(hours=4),
            end_at=start + timedelta(hours=9),
            role_required="Usher",
        )


def test_duplicate_assignment_is_rejected_and_removal_frees_it(app):
    employee = _employee()
    start = (utc_now() + timedelta(days=2)).replace(microsecond=0)
    shift = _shift("Morning", start)
    db.session.commit()
    first = assign_employee(employee.id, shift.id)
    db.session.commit()

    with pytest.raises(ConflictError):
        assign_employee(employee.id, shift.id)
    with pytest.raises(IntegrityError):
        db.session.execute(
            text(
                "INSERT INTO shift_assignments (employee_id, shift_id, created_at) "
                "VALUES (:e, :s, UTC_TIMESTAMP())"
            ),
            {"e": employee.id, "s": shift.id},
        )
        db.session.flush()
    db.session.rollback()

    remove_assignment(first.id)
    db.session.commit()
    again = assign_employee(employee.id, shift.id)
    db.session.commit()
    assert again.id


def test_inactive_employee_cannot_be_assigned(app):
    employee = _employee(active=False)
    start = (utc_now() + timedelta(days=2)).replace(microsecond=0)
    shift = _shift("Morning", start)
    db.session.commit()
    with pytest.raises(ValidationError):
        assign_employee(employee.id, shift.id)


def test_database_trigger_rejects_direct_overlapping_assignment(app):
    employee = _employee()
    start = (utc_now() + timedelta(days=2)).replace(microsecond=0)
    first = _shift("Morning", start)
    second = _shift("Afternoon", start + timedelta(hours=6))
    db.session.commit()
    assign_employee(employee.id, first.id)
    db.session.commit()

    with pytest.raises(OperationalError) as caught:
        db.session.execute(
            text(
                "INSERT INTO shift_assignments (employee_id, shift_id, created_at) "
                "VALUES (:e, :s, UTC_TIMESTAMP())"
            ),
            {"e": employee.id, "s": second.id},
        )
        db.session.flush()
    assert "overlapping shift" in str(caught.value)
    db.session.rollback()


def test_maintenance_updates_due_date_and_returns_operational_equipment(app):
    equipment = Equipment(
        asset_code="PROJ-001",
        equipment_type="PROJECTOR",
        status="MAINTENANCE",
        next_maintenance_date=date.today() + timedelta(days=30),
    )
    employee = _employee()
    db.session.add(equipment)
    db.session.commit()
    next_date = date.today() + timedelta(days=90)

    record = record_maintenance(
        equipment.id,
        maintenance_date=date.today(),
        description="Replaced lamp",
        performed_by=employee.id,
        result="OK",
        next_maintenance_date=next_date,
    )
    db.session.commit()

    db.session.refresh(equipment)
    assert isinstance(record, MaintenanceRecord)
    assert equipment.next_maintenance_date == next_date
    assert equipment.status == "OPERATIONAL"


def test_maintenance_validation_and_retired_equipment(app):
    equipment = Equipment(asset_code="AMP-001", equipment_type="AMPLIFIER", status="OPERATIONAL")
    db.session.add(equipment)
    db.session.commit()

    with pytest.raises(ValidationError):
        record_maintenance(
            equipment.id,
            maintenance_date=date.today(),
            description="",
            performed_by=None,
            result="OK",
            next_maintenance_date=None,
        )
    with pytest.raises(ValidationError):
        record_maintenance(
            equipment.id,
            maintenance_date=date.today() + timedelta(days=3),
            description="Future work",
            performed_by=None,
            result="OK",
            next_maintenance_date=None,
        )
    with pytest.raises(ValidationError):
        record_maintenance(
            equipment.id,
            maintenance_date=date.today(),
            description="Bad result",
            performed_by=None,
            result="BROKEN",
            next_maintenance_date=None,
        )

    equipment.status = "RETIRED"
    db.session.commit()
    with pytest.raises(ValidationError):
        record_maintenance(
            equipment.id,
            maintenance_date=date.today(),
            description="Should fail",
            performed_by=None,
            result="OK",
            next_maintenance_date=None,
        )
