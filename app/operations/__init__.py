"""Staff operations: employees, shifts, equipment and maintenance."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.auth import staff_required
from app.extensions import db
from app.forms import (
    AssignmentForm,
    EmployeeForm,
    EquipmentForm,
    MaintenanceForm,
    ShiftForm,
)
from app.models import (
    Auditorium,
    Employee,
    Equipment,
    MaintenanceRecord,
    Shift,
    ShiftAssignment,
    User,
)
from app.services.errors import DomainError, ValidationError
from app.services.operations import (
    assign_employee,
    create_shift,
    record_maintenance,
    remove_assignment,
    update_shift,
)
from app.utils.misc import parse_int
from app.utils.time import local_day_bounds_utc, local_to_utc, parse_local_date, utc_now, utc_to_local

bp = Blueprint("operations", __name__, url_prefix="/operations")


@bp.get("/")
@staff_required
def dashboard():
    day = parse_local_date(request.args.get("date")) or utc_to_local(utc_now()).date()
    start, end = local_day_bounds_utc(day)
    shifts = (
        db.session.execute(
            select(Shift)
            .options(
                joinedload(Shift.assignments).joinedload(ShiftAssignment.employee)
            )
            .where(Shift.start_at < end, Shift.end_at > start)
            .order_by(Shift.start_at)
        )
        .unique()
        .scalars()
        .all()
    )
    due = (
        db.session.execute(
            select(Equipment)
            .options(joinedload(Equipment.auditorium))
            .where(
                Equipment.status != "RETIRED",
                Equipment.next_maintenance_date.is_not(None),
                Equipment.next_maintenance_date <= day + timedelta(days=30),
            )
            .order_by(Equipment.next_maintenance_date)
        )
        .scalars()
        .all()
    )
    team = (
        db.session.execute(
            select(Employee).where(Employee.active.is_(True)).order_by(Employee.full_name)
        )
        .scalars()
        .all()
    )
    active_employees = len(team)
    equipment_total = db.session.execute(select(func.count(Equipment.id))).scalar_one()
    return render_template(
        "operations/dashboard.html",
        day=day,
        prev_day=day - timedelta(days=1),
        next_day=day + timedelta(days=1),
        shifts=shifts,
        due=due,
        active_employees=active_employees,
        team=team,
        equipment_total=equipment_total,
        today=utc_to_local(utc_now()).date(),
    )


# Employees
def _user_choices():
    users = db.session.execute(select(User).order_by(User.username)).scalars().all()
    return [(0, "— no linked login —")] + [
        (u.id, f"{u.username} ({u.role})") for u in users
    ]


def _employee_form(form: EmployeeForm, employee: Employee | None = None):
    form.user_id.choices = _user_choices()
    if request.method == "GET" and employee is not None:
        form.user_id.data = employee.user_id or 0
        form.full_name.data = employee.full_name
        form.job_role.data = employee.job_role
        form.contact.data = employee.contact
        form.active.data = employee.active
    if form.validate_on_submit():
        target = employee or Employee()
        target.user_id = form.user_id.data or None
        target.full_name = form.full_name.data.strip()
        target.job_role = form.job_role.data.strip()
        target.contact = (form.contact.data or "").strip()
        target.active = form.active.data
        if employee is None:
            db.session.add(target)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            form.user_id.errors.append("That user account is already linked to another employee.")
        else:
            flash("Employee saved.", "success")
            return redirect(url_for("operations.employees"))
    return render_template("operations/employee_form.html", form=form, employee=employee)


@bp.get("/employees")
@staff_required
def employees():
    q = (request.args.get("q") or "").strip()
    active = request.args.get("active")
    stmt = select(Employee).order_by(Employee.active.desc(), Employee.full_name)
    if q:
        stmt = stmt.where(or_(Employee.full_name.like(f"%{q}%"), Employee.job_role.like(f"%{q}%")))
    if active in {"0", "1"}:
        stmt = stmt.where(Employee.active.is_(active == "1"))
    people = db.session.execute(stmt).scalars().all()
    return render_template("operations/employees.html", employees=people, q=q, active=active or "")


@bp.route("/employees/new", methods=["GET", "POST"])
@staff_required
def employee_new():
    return _employee_form(EmployeeForm())


@bp.route("/employees/<int:employee_id>/edit", methods=["GET", "POST"])
@staff_required
def employee_edit(employee_id: int):
    employee = db.session.get(Employee, employee_id)
    if employee is None:
        abort(404)
    return _employee_form(EmployeeForm(), employee)


# Shifts
@bp.get("/shifts")
@staff_required
def shifts():
    day = parse_local_date(request.args.get("date")) or utc_to_local(utc_now()).date()
    start, end = local_day_bounds_utc(day)
    rows = (
        db.session.execute(
            select(Shift)
            .options(joinedload(Shift.assignments).joinedload(ShiftAssignment.employee))
            .where(Shift.start_at < end, Shift.end_at > start)
            .order_by(Shift.start_at)
        )
        .unique()
        .scalars()
        .all()
    )
    return render_template("operations/shifts.html", shifts=rows, day=day)


def _shift_form(form: ShiftForm, shift: Shift | None = None):
    if request.method == "GET" and shift is not None:
        form.name.data = shift.name
        form.start_at.data = utc_to_local(shift.start_at).replace(tzinfo=None)
        form.end_at.data = utc_to_local(shift.end_at).replace(tzinfo=None)
        form.role_required.data = shift.role_required
    if form.validate_on_submit():
        payload = dict(
            name=form.name.data,
            start_at=local_to_utc(form.start_at.data),
            end_at=local_to_utc(form.end_at.data),
            role_required=form.role_required.data,
        )
        try:
            if shift is None:
                create_shift(**payload)
                flash("Shift created.", "success")
            else:
                update_shift(shift.id, **payload)
                flash("Shift updated.", "success")
        except DomainError as exc:
            flash(exc.message, "danger")
        else:
            return redirect(
                url_for(
                    "operations.shifts",
                    date=utc_to_local(payload["start_at"]).date().isoformat(),
                )
            )
    return render_template("operations/shift_form.html", form=form, shift=shift)


@bp.route("/shifts/new", methods=["GET", "POST"])
@staff_required
def shift_new():
    return _shift_form(ShiftForm())


@bp.route("/shifts/<int:shift_id>/edit", methods=["GET", "POST"])
@staff_required
def shift_edit(shift_id: int):
    shift = db.session.get(Shift, shift_id)
    if shift is None:
        abort(404)
    return _shift_form(ShiftForm(), shift)


@bp.route("/shifts/<int:shift_id>", methods=["GET", "POST"])
@staff_required
def shift_detail(shift_id: int):
    shift = db.session.execute(
        select(Shift)
        .options(joinedload(Shift.assignments).joinedload(ShiftAssignment.employee))
        .where(Shift.id == shift_id)
    ).unique().scalar_one_or_none()
    if shift is None:
        abort(404)
    form = AssignmentForm()
    form.shift_id.choices = [(shift.id, shift.name)]
    form.shift_id.data = shift.id
    people = (
        db.session.execute(select(Employee).where(Employee.active.is_(True)).order_by(Employee.full_name))
        .scalars()
        .all()
    )
    form.employee_id.choices = [(p.id, f"{p.full_name} — {p.job_role}") for p in people]
    if form.validate_on_submit():
        try:
            assign_employee(form.employee_id.data, shift.id)
        except DomainError as exc:
            flash(exc.message, "danger")
        else:
            flash("Employee assigned.", "success")
            return redirect(url_for("operations.shift_detail", shift_id=shift.id))
    return render_template(
        "operations/shift_detail.html", shift=shift, form=form, employees=people
    )


@bp.post("/assignments/<int:assignment_id>/remove")
@staff_required
def assignment_remove(assignment_id: int):
    assignment = db.session.get(ShiftAssignment, assignment_id)
    if assignment is None:
        abort(404)
    shift_id = assignment.shift_id
    try:
        remove_assignment(assignment_id)
    except DomainError as exc:
        flash(exc.message, "danger")
    else:
        flash("Assignment removed.", "success")
    return redirect(url_for("operations.shift_detail", shift_id=shift_id))


# Equipment and maintenance
def _room_choices():
    rooms = db.session.execute(select(Auditorium).order_by(Auditorium.name)).scalars().all()
    return [(0, "— unassigned —")] + [(a.id, a.name) for a in rooms]


def _equipment_form(form: EquipmentForm, equipment: Equipment | None = None):
    form.auditorium_id.choices = _room_choices()
    if request.method == "GET" and equipment is not None:
        form.auditorium_id.data = equipment.auditorium_id or 0
        form.asset_code.data = equipment.asset_code
        form.equipment_type.data = equipment.equipment_type
        form.status.data = equipment.status
        form.next_maintenance_date.data = equipment.next_maintenance_date
    if form.validate_on_submit():
        target = equipment or Equipment()
        target.auditorium_id = form.auditorium_id.data or None
        target.asset_code = form.asset_code.data.strip().upper()
        target.equipment_type = form.equipment_type.data.strip()
        target.status = form.status.data
        target.next_maintenance_date = form.next_maintenance_date.data
        if equipment is None:
            db.session.add(target)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            form.asset_code.errors.append("That asset code is already registered.")
        else:
            flash("Equipment saved.", "success")
            return redirect(url_for("operations.equipment_list"))
    return render_template("operations/equipment_form.html", form=form, equipment=equipment)


@bp.get("/equipment")
@staff_required
def equipment_list():
    status = request.args.get("status") or ""
    q = (request.args.get("q") or "").strip()
    stmt = (
        select(Equipment)
        .options(joinedload(Equipment.auditorium))
        .order_by(Equipment.next_maintenance_date.is_(None), Equipment.next_maintenance_date, Equipment.asset_code)
    )
    if status in {"OPERATIONAL", "MAINTENANCE", "RETIRED"}:
        stmt = stmt.where(Equipment.status == status)
    if q:
        stmt = stmt.where(
            or_(Equipment.asset_code.like(f"%{q}%"), Equipment.equipment_type.like(f"%{q}%"))
        )
    rows = db.session.execute(stmt).scalars().all()
    return render_template("operations/equipment.html", equipment=rows, status=status, q=q)


@bp.route("/equipment/new", methods=["GET", "POST"])
@staff_required
def equipment_new():
    return _equipment_form(EquipmentForm())


@bp.route("/equipment/<int:equipment_id>/edit", methods=["GET", "POST"])
@staff_required
def equipment_edit(equipment_id: int):
    equipment = db.session.get(Equipment, equipment_id)
    if equipment is None:
        abort(404)
    return _equipment_form(EquipmentForm(), equipment)


@bp.route("/equipment/<int:equipment_id>", methods=["GET", "POST"])
@staff_required
def equipment_detail(equipment_id: int):
    equipment = db.session.execute(
        select(Equipment)
        .options(joinedload(Equipment.auditorium), joinedload(Equipment.maintenance_records))
        .where(Equipment.id == equipment_id)
    ).unique().scalar_one_or_none()
    if equipment is None:
        abort(404)
    form = MaintenanceForm()
    people = (
        db.session.execute(select(Employee).where(Employee.active.is_(True)).order_by(Employee.full_name))
        .scalars()
        .all()
    )
    form.performed_by.choices = [(0, "— external / unknown —")] + [
        (p.id, p.full_name) for p in people
    ]
    if form.validate_on_submit():
        try:
            record_maintenance(
                equipment.id,
                maintenance_date=form.maintenance_date.data,
                description=form.description.data,
                performed_by=form.performed_by.data or None,
                result=form.result.data,
                next_maintenance_date=form.next_maintenance_date.data,
            )
        except DomainError as exc:
            flash(exc.message, "danger")
        else:
            flash("Maintenance recorded.", "success")
            return redirect(url_for("operations.equipment_detail", equipment_id=equipment.id))
    return render_template(
        "operations/equipment_detail.html", equipment=equipment, form=form, employees=people
    )
