"""Shared pytest fixtures.

The suite runs against a real MySQL 5.7 schema created by the Alembic
migrations (including the triggers), never against SQLite.  The test database
is recreated at session start and truncated between tests so trigger behaviour
and transaction semantics are exercised exactly as in production.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from flask_migrate import upgrade as migrate_upgrade
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.models import Auditorium, Movie, User  # noqa: F401 - re-exported for tests
from app.services.scheduling import bulk_create_seats  # noqa: F401
from tests.db_safety import assert_safe_test_database
from tests.support import make_movie, make_room, make_screening, make_user

BASE_DIR = Path(__file__).resolve().parent.parent


def _ensure_database(uri: str) -> None:
    # This check must happen before create_engine/connect: the fixture below
    # drops and truncates every table in the database it is pointed at.
    assert_safe_test_database(uri)
    url = make_url(uri)
    # ``URL.set(database=None)`` is ignored by SQLAlchemy 2.x (None means
    # "keep the current value"), so use an empty database to connect to the
    # server before the test schema exists.
    server_engine = create_engine(
        url.set(database=""),
        isolation_level="AUTOCOMMIT",
        connect_args={"charset": "utf8mb4"},
    )
    with server_engine.connect() as connection:
        connection.execute(
            text(
                f"CREATE DATABASE IF NOT EXISTS `{url.database}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        )
    server_engine.dispose()


def _assert_connected_test_database() -> None:
    """Second line of defence before any destructive statement."""
    assert_safe_test_database(str(db.engine.url))


def _wipe_schema() -> None:
    _assert_connected_test_database()
    with db.engine.begin() as connection:
        connection.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        for table in reversed(db.metadata.sorted_tables):
            connection.execute(text(f"DROP TABLE IF EXISTS `{table.name}`"))
        connection.execute(text("DROP TABLE IF EXISTS `alembic_version`"))
        connection.execute(text("SET FOREIGN_KEY_CHECKS = 1"))


def _truncate_all() -> None:
    _assert_connected_test_database()
    with db.engine.begin() as connection:
        connection.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        for table in reversed(db.metadata.sorted_tables):
            connection.execute(text(f"TRUNCATE TABLE `{table.name}`"))
        connection.execute(text("SET FOREIGN_KEY_CHECKS = 1"))


@pytest.fixture(scope="session")
def app():
    uri = os.getenv("TEST_DATABASE_URL") or TestConfig.SQLALCHEMY_DATABASE_URI
    _ensure_database(uri)
    application = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SECRET_KEY": "pytest-secret",
            "SQLALCHEMY_DATABASE_URI": uri,
            "SQLALCHEMY_ENGINE_OPTIONS": {
                "pool_pre_ping": True,
                "connect_args": {"charset": "utf8mb4"},
            },
        }
    )
    with application.app_context():
        _wipe_schema()
        migrate_upgrade(directory=str(BASE_DIR / "migrations"))
        yield application
        db.session.remove()
        db.engine.dispose()


@pytest.fixture(autouse=True)
def clean_database(app):
    with app.app_context():
        db.session.remove()
        _truncate_all()
        yield
        db.session.remove()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def seeded(app):
    """Create one customer, one staff user and a future screening with seats."""
    customer = make_user("customer")
    staff = make_user("staff", role="STAFF")
    admin = make_user("admin", role="ADMIN")
    movie = make_movie()
    room = make_room()
    screening = make_screening(movie=movie, room=room)
    db.session.commit()
    return {
        "customer": customer,
        "staff": staff,
        "admin": admin,
        "movie": movie,
        "room": room,
        "screening": screening,
    }
