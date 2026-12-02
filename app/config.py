"""Application configuration loaded from environment variables.

All timestamps are stored in MySQL as naive UTC DATETIME values.  Conversion
to/from the configured display timezone happens at the application boundary.
"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def database_uri(db_name: str | None = None) -> str:
    user = quote_plus(os.getenv("DB_USER", "root"))
    password = quote_plus(os.getenv("DB_PASSWORD", ""))
    host = os.getenv("DB_HOST", "127.0.0.1")
    port = os.getenv("DB_PORT", "3306")
    name = db_name or os.getenv("DB_NAME", "cinema_ops")
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{name}?charset=utf8mb4"


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-secret-change-me")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL") or database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
        "connect_args": {"charset": "utf8mb4"},
    }
    SQLALCHEMY_ECHO = _as_bool(os.getenv("SQLALCHEMY_ECHO"), False)

    APP_TIMEZONE = os.getenv("APP_TIMEZONE", "Asia/Shanghai")
    SCREENING_CLEANUP_MINUTES = int(os.getenv("SCREENING_CLEANUP_MINUTES", "15"))
    MAX_SEATS_PER_BOOKING = int(os.getenv("MAX_SEATS_PER_BOOKING", "8"))
    BOOKING_CUTOFF_MINUTES = int(os.getenv("BOOKING_CUTOFF_MINUTES", "0"))

    WTF_CSRF_TIME_LIMIT = None
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    # Posters are the only upload path; Flask rejects larger request bodies
    # before WTForms/Pillow see them.
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_UPLOAD_MB", "5")) * 1024 * 1024

    TEST_DB_NAME = os.getenv("TEST_DB_NAME", "cinema_ops_test")
    BENCHMARK_DB_NAME = os.getenv("BENCHMARK_DB_NAME", "cinema_ops_benchmark")

    DEMO_ADMIN_PASSWORD = os.getenv("DEMO_ADMIN_PASSWORD", "Admin123!")
    DEMO_STAFF_PASSWORD = os.getenv("DEMO_STAFF_PASSWORD", "Staff123!")
    DEMO_CUSTOMER_PASSWORD = os.getenv("DEMO_CUSTOMER_PASSWORD", "Customer123!")


class TestConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = os.getenv("TEST_DATABASE_URL") or database_uri(
        os.getenv("TEST_DB_NAME", "cinema_ops_test")
    )
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
        "connect_args": {"charset": "utf8mb4"},
    }
