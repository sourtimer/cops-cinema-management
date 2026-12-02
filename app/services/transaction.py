"""Transaction boundary and retry helpers.

Business services own their transaction: they lock rows, validate, mutate and
commit exactly once.  This module centralises rollback and retry handling for
MySQL deadlocks / lock-wait timeouts.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

from sqlalchemy.exc import OperationalError

from app.extensions import db
from app.services.errors import ConflictError

T = TypeVar("T")

RETRYABLE_MYSQL_ERRORS = {1205, 1213}  # lock wait timeout, deadlock


def mysql_error_code(exc: OperationalError) -> int | None:
    orig = getattr(exc, "orig", None)
    args = getattr(orig, "args", None)
    if args and isinstance(args[0], int):
        return args[0]
    return None


def run_in_transaction(operation: Callable[[], T], *, retries: int = 3) -> T:
    """Execute ``operation`` in one transaction; commit once on success.

    The operation must not commit or roll back itself.  Any exception rolls the
    whole unit of work back, preventing partial bookings or assignments.
    """
    for attempt in range(1, retries + 1):
        try:
            result = operation()
            db.session.commit()
            return result
        except OperationalError as exc:
            db.session.rollback()
            code = mysql_error_code(exc)
            if code in RETRYABLE_MYSQL_ERRORS and attempt < retries:
                time.sleep(0.05 * attempt)
                continue
            if code in RETRYABLE_MYSQL_ERRORS:
                raise ConflictError(
                    "The database was busy and the operation was rolled back. Please try again."
                ) from exc
            raise
        except Exception:
            db.session.rollback()
            raise
    raise AssertionError("unreachable")
