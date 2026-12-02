"""Regression tests for the destructive-test-database safety gate."""
from __future__ import annotations

import pytest

from tests import conftest
from tests.db_safety import assert_safe_test_database


@pytest.mark.parametrize(
    "name",
    [
        "cinema_ops",          # production application database
        "cinema_ops_benchmark",
        "mysql",
        "information_schema",
        "",
        "cinema_ops_test;DROP",
    ],
)
def test_unsafe_database_names_are_rejected(name: str):
    uri = f"mysql+pymysql://tester:secret@127.0.0.1:3306/{name}?charset=utf8mb4"
    with pytest.raises(RuntimeError):
        assert_safe_test_database(uri)


def test_safe_test_database_is_accepted():
    uri = "mysql+pymysql://tester:secret@127.0.0.1:3306/cinema_ops_test?charset=utf8mb4"
    assert assert_safe_test_database(uri) == "cinema_ops_test"


def test_bad_url_is_rejected_before_any_connection_or_drop(monkeypatch):
    called = {"engine": False}

    def exploding_engine(*args, **kwargs):
        called["engine"] = True
        raise AssertionError("create_engine must not be reached for an unsafe database")

    monkeypatch.setattr(conftest, "create_engine", exploding_engine)

    with pytest.raises(RuntimeError):
        conftest._ensure_database(
            "mysql+pymysql://tester:secret@127.0.0.1:3306/cinema_ops?charset=utf8mb4"
        )

    assert called["engine"] is False
