"""Account creation validation and safe post-login redirects."""
from __future__ import annotations

from sqlalchemy import func, select

from app.extensions import db
from app.models import User
from tests.support import make_user


def test_duplicate_username_is_rejected(app, client):
    make_user("taken-name")
    db.session.commit()

    response = client.post(
        "/auth/register",
        data={
            "username": "taken-name",
            "email": "different@example.com",
            "password": "StrongPass1!",
            "confirm_password": "StrongPass1!",
        },
    )
    assert response.status_code == 200
    assert "username is already registered" in response.get_data(as_text=True)
    assert db.session.execute(select(func.count(User.id))).scalar_one() == 1


def test_duplicate_email_is_rejected(app, client):
    make_user("first-user")
    db.session.commit()

    response = client.post(
        "/auth/register",
        data={
            "username": "second-user",
            "email": "first-user@example.com",
            "password": "StrongPass1!",
            "confirm_password": "StrongPass1!",
        },
    )
    assert response.status_code == 200
    assert "email is already registered" in response.get_data(as_text=True)
    assert db.session.execute(select(func.count(User.id))).scalar_one() == 1


def test_short_password_is_rejected(app, client):
    response = client.post(
        "/auth/register",
        data={
            "username": "short-password",
            "email": "short@example.com",
            "password": "Short1!",
            "confirm_password": "Short1!",
        },
    )
    assert response.status_code == 200
    assert "at least 8 characters" in response.get_data(as_text=True)
    assert db.session.execute(select(func.count(User.id))).scalar_one() == 0
