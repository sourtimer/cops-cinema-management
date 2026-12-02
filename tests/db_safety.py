"""Hard safety gate for the destructive pytest database fixture.

The test suite drops and truncates every mapped table at session/test startup.
That is intentional for ``cinema_ops_test`` but catastrophic if someone points
``TEST_DATABASE_URL`` at the demo, benchmark or a real database.  All test
database work must pass through :func:`assert_safe_test_database` first.
"""
from __future__ import annotations

import os
import re

from sqlalchemy.engine import make_url

_SAFE_NAME = re.compile(r"^[A-Za-z0-9_]+$")
_SYSTEM_SCHEMAS = {"information_schema", "mysql", "performance_schema", "sys"}


def assert_safe_test_database(uri: str) -> str:
    """Return the database name only when it is safe to drop/truncate.

    The rules are deliberately strict and checked before opening any database
    connection, let alone executing ``CREATE``/``DROP``/``TRUNCATE``.
    """
    if not uri or not str(uri).strip():
        raise RuntimeError("TEST_DATABASE_URL / test database URI is empty.")

    url = make_url(str(uri))
    name = (url.database or "").strip()
    if not name:
        raise RuntimeError("The test database URL must include a database name.")
    if not _SAFE_NAME.match(name):
        raise RuntimeError(
            "Refusing an unsafe test database name. Use letters, digits and underscores only."
        )

    lowered = name.lower()
    if not lowered.endswith("_test"):
        raise RuntimeError(
            f"Refusing to run destructive tests against '{name}': "
            "the database name must end with '_test'."
        )
    if lowered in _SYSTEM_SCHEMAS:
        raise RuntimeError(f"Refusing to run tests against system schema '{name}'.")
    if "benchmark" in lowered:
        raise RuntimeError("Refusing to run the integration suite against a benchmark database.")

    production_name = (os.getenv("DB_NAME") or "cinema_ops").strip().lower()
    if lowered == production_name:
        raise RuntimeError(
            f"Refusing to use the configured application database '{name}' for tests. "
            "Create a dedicated database ending in '_test'."
        )
    return name
