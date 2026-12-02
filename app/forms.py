"""WTForms used by authentication and staff-facing screens."""
from __future__ import annotations

from datetime import date

from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import (
    BooleanField,
    DateField,
    DateTimeLocalField,
    DecimalField,
    HiddenField,
    IntegerField,
    PasswordField,
    SelectField,
    SelectMultipleField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import (
    DataRequired,
    EqualTo,
    Length,
    NumberRange,
    Optional,
    Regexp,
    ValidationError,
)

from app.models import User


class LoginForm(FlaskForm):
    identifier = StringField("Username or email", validators=[DataRequired(), Length(max=120)])
    password = PasswordField("Password", validators=[DataRequired()])
    remember = BooleanField("Remember me")
    submit = SubmitField("Sign in")


class RegistrationForm(FlaskForm):
    username = StringField("Username", validators=[DataRequired(), Length(min=3, max=80)])
    email = StringField(
        "Email",
        validators=[
            DataRequired(),
            Length(max=120),
            Regexp(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", message="Enter a valid email address."),
        ],
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(),
            Length(min=8, max=128, message="Password must be at least 8 characters long."),
        ],
    )
    confirm_password = PasswordField(
        "Confirm password", validators=[DataRequired(), EqualTo("password")]
    )
    submit = SubmitField("Create account")

    def validate_username(self, field):
        if User.query.filter_by(username=field.data.strip()).first():
            raise ValidationError("That username is already registered.")

    def validate_email(self, field):
        if User.query.filter_by(email=field.data.strip().lower()).first():
            raise ValidationError("That email is already registered.")


class MovieForm(FlaskForm):
    title = StringField("Title", validators=[DataRequired(), Length(max=200)])
    duration_minutes = IntegerField(
        "Duration (minutes)", validators=[DataRequired(), NumberRange(min=1, max=600)]
    )
    description = TextAreaField("Description", validators=[Optional(), Length(max=5000)])
    tagline = StringField("Tagline", validators=[Optional(), Length(max=200)])
    release_date = DateField("Release date", validators=[Optional()])
    rating = DecimalField(
        "Rating (0–10)", places=1, validators=[Optional(), NumberRange(min=0, max=10)]
    )
    certificate = StringField("Certificate", validators=[Optional(), Length(max=12)])
    poster_file = FileField(
        "Poster image",
        validators=[
            Optional(),
            FileAllowed(["jpg", "jpeg", "png", "webp"], "Poster must be a JPG, PNG or WebP image."),
        ],
    )
    remove_poster = BooleanField("Remove the current poster")
    status = SelectField(
        "Status", choices=[("ACTIVE", "Active"), ("INACTIVE", "Inactive")], validators=[DataRequired()]
    )
    genre_ids = SelectMultipleField("Genres", coerce=int, validators=[Optional()])
    new_genres = StringField(
        "Add genres (comma separated)", validators=[Optional(), Length(max=200)]
    )
    submit = SubmitField("Save movie")


class AuditoriumForm(FlaskForm):
    name = StringField("Name", validators=[DataRequired(), Length(max=80)])
    auditorium_type = StringField("Type", validators=[DataRequired(), Length(max=40)])
    active = BooleanField("Active", default=True)
    submit = SubmitField("Save auditorium")


class SeatLayoutForm(FlaskForm):
    row_count = IntegerField("Rows", validators=[DataRequired(), NumberRange(min=1, max=26)], default=8)
    seats_per_row = IntegerField(
        "Seats per row", validators=[DataRequired(), NumberRange(min=1, max=30)], default=10
    )
    seat_type = SelectField(
        "Seat type",
        choices=[
            ("STANDARD", "Standard"),
            ("PREMIUM", "Premium"),
            ("ACCESSIBLE", "Accessible"),
        ],
        default="STANDARD",
    )
    replace_existing = BooleanField("Replace existing layout (only if unused)")
    submit = SubmitField("Generate seats")


class ScreeningForm(FlaskForm):
    movie_id = SelectField("Movie", coerce=int, validators=[DataRequired()])
    auditorium_id = SelectField("Auditorium", coerce=int, validators=[DataRequired()])
    start_at = DateTimeLocalField(
        "Start time (local)", format="%Y-%m-%dT%H:%M", validators=[DataRequired()]
    )
    base_price = DecimalField("Base price", places=2, validators=[DataRequired(), NumberRange(min=0.01)])
    status = SelectField(
        "Status",
        choices=[("SCHEDULED", "Scheduled"), ("CANCELLED", "Cancelled"), ("COMPLETED", "Completed")],
        default="SCHEDULED",
    )
    submit = SubmitField("Save screening")


class EmployeeForm(FlaskForm):
    user_id = SelectField("Linked user account", coerce=int, validators=[Optional()])
    full_name = StringField("Full name", validators=[DataRequired(), Length(max=120)])
    job_role = StringField("Job role", validators=[DataRequired(), Length(max=60)])
    contact = StringField("Contact", validators=[Optional(), Length(max=120)])
    active = BooleanField("Active", default=True)
    submit = SubmitField("Save employee")


class ShiftForm(FlaskForm):
    name = StringField("Shift name", validators=[DataRequired(), Length(max=80)])
    start_at = DateTimeLocalField(
        "Start (local)", format="%Y-%m-%dT%H:%M", validators=[DataRequired()]
    )
    end_at = DateTimeLocalField("End (local)", format="%Y-%m-%dT%H:%M", validators=[DataRequired()])
    role_required = StringField("Role note (advisory)", validators=[Optional(), Length(max=60)])
    submit = SubmitField("Save shift")


class AssignmentForm(FlaskForm):
    employee_id = SelectField("Employee", coerce=int, validators=[DataRequired()])
    shift_id = SelectField("Shift", coerce=int, validators=[DataRequired()])
    submit = SubmitField("Assign")


class EquipmentForm(FlaskForm):
    auditorium_id = SelectField("Auditorium", coerce=int, validators=[Optional()])
    asset_code = StringField("Asset code", validators=[DataRequired(), Length(max=60)])
    equipment_type = StringField("Equipment type", validators=[DataRequired(), Length(max=80)])
    status = SelectField(
        "Status",
        choices=[
            ("OPERATIONAL", "Operational"),
            ("MAINTENANCE", "In maintenance"),
            ("RETIRED", "Retired"),
        ],
        default="OPERATIONAL",
    )
    next_maintenance_date = DateField("Next maintenance", validators=[Optional()])
    submit = SubmitField("Save equipment")


class MaintenanceForm(FlaskForm):
    maintenance_date = DateField("Maintenance date", default=date.today, validators=[DataRequired()])
    description = TextAreaField("Work performed", validators=[DataRequired(), Length(max=5000)])
    performed_by = SelectField("Performed by", coerce=int, validators=[Optional()])
    result = SelectField(
        "Result",
        choices=[
            ("OK", "OK"),
            ("NEEDS_FOLLOW_UP", "Needs follow-up"),
            ("FAILED", "Failed"),
        ],
        default="OK",
    )
    next_maintenance_date = DateField("Next maintenance", validators=[Optional()])
    submit = SubmitField("Record maintenance")


class FilterForm(FlaskForm):
    """CSRF-only helper for GET filter forms is not needed; kept for POST actions."""

    submit = SubmitField("Filter")


class ConfirmForm(FlaskForm):
    submit = SubmitField("Confirm")
