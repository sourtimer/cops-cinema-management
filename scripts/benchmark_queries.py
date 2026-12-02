"""Measure the composite-index benchmark on a seeded benchmark database."""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import text  # noqa: E402

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.utils.time import local_utc_offset_minutes, utc_now  # noqa: E402

# Keep in sync with migrations/versions/c3d4e5f6a7b8_performance_indexes.py.
INDEXES = [
    ("ix_screenings_room_status_start", "screenings", ["auditorium_id", "status", "start_at", "end_at"]),
    ("ix_screenings_status_start", "screenings", ["status", "start_at"]),
    ("ix_screening_seats_screening_status", "screening_seats", ["screening_id", "status"]),
    ("ix_bookings_status_created", "bookings", ["status", "created_at"]),
    ("ix_bookings_customer_status_created", "bookings", ["customer_id", "status", "created_at"]),
    ("ix_bookings_screening_status", "bookings", ["screening_id", "status"]),
    ("ix_shifts_start_end", "shifts", ["start_at", "end_at"]),
    ("ix_equipment_status_due", "equipment", ["status", "next_maintenance_date"]),
    ("ix_maintenance_equipment_date", "maintenance_records", ["equipment_id", "maintenance_date"]),
    ("ix_seats_room_active_position", "seats", ["auditorium_id", "active", "row_label", "seat_number"]),
    ("ix_movie_genres_genre_movie", "movie_genres", ["genre_id", "movie_id"]),
]

QUERIES = {
    "overlap_check": {
        "sql": """
            SELECT COUNT(*)
              FROM screenings
             WHERE auditorium_id = :auditorium_id
               AND status <> 'CANCELLED'
               AND start_at < :end_at
               AND end_at > :start_at
        """,
        "params": ("auditorium_id", "start_at", "end_at"),
    },
    "seat_availability": {
        "sql": """
            SELECT st.id, st.row_label, st.seat_number
              FROM screening_seats ss
              JOIN seats st ON st.id = ss.seat_id
             WHERE ss.screening_id = :screening_id
               AND ss.status = 'AVAILABLE'
               AND st.active = 1
             ORDER BY st.row_label, st.seat_number
        """,
        "params": ("screening_id",),
    },
    "box_office": {
        "sql": """
            SELECT m.id, m.title, COUNT(DISTINCT b.id) AS bookings,
                   COUNT(bi.id) AS tickets, COALESCE(SUM(bi.ticket_price), 0) AS revenue
              FROM booking_items bi
              JOIN bookings b ON b.id = bi.booking_id AND b.status = 'CONFIRMED'
              JOIN screenings s ON s.id = b.screening_id
              JOIN movies m ON m.id = s.movie_id
             WHERE s.start_at >= :start_at AND s.start_at < :end_at
             GROUP BY m.id, m.title
             ORDER BY revenue DESC, tickets DESC
             LIMIT 20
        """,
        "params": ("start_at", "end_at"),
    },
    "daily_sales": {
        "sql": """
            SELECT DATE(DATE_ADD(b.created_at, INTERVAL :offset_minutes MINUTE)) AS sales_date,
                   COUNT(*) AS booking_count,
                   COALESCE(SUM(b.total_amount), 0) AS revenue,
                   COALESCE(SUM(items.ticket_count), 0) AS tickets
              FROM bookings b
              LEFT JOIN (
                  SELECT booking_id, COUNT(*) AS ticket_count
                    FROM booking_items GROUP BY booking_id
              ) items ON items.booking_id = b.id
             WHERE b.status = 'CONFIRMED'
               AND b.created_at >= :start_at
               AND b.created_at < :end_at
             GROUP BY sales_date
             ORDER BY sales_date
        """,
        "params": ("start_at", "end_at", "offset_minutes"),
    },
    "occupancy_by_screening": {
        "sql": """
            SELECT s.id, m.title, a.name, s.start_at,
                   COUNT(ss.id) AS total_seats,
                   COALESCE(SUM(ss.status = 'SOLD'), 0) AS sold_seats,
                   ROUND(100 * COALESCE(SUM(ss.status = 'SOLD'), 0) / NULLIF(COUNT(ss.id), 0), 1)
                       AS occupancy_pct
              FROM screenings s
              JOIN movies m ON m.id = s.movie_id
              JOIN auditoriums a ON a.id = s.auditorium_id
              LEFT JOIN screening_seats ss ON ss.screening_id = s.id
             WHERE s.start_at >= :start_at AND s.start_at < :end_at
               AND s.status <> 'CANCELLED'
             GROUP BY s.id, m.title, a.name, s.start_at
             ORDER BY s.start_at DESC
             LIMIT 50
        """,
        "params": ("start_at", "end_at"),
    },
    "shift_roster": {
        "sql": """
            SELECT sh.id, sh.name, sh.start_at, sh.end_at, e.full_name
              FROM shifts sh
              JOIN shift_assignments sa ON sa.shift_id = sh.id
              JOIN employees e ON e.id = sa.employee_id
             WHERE sh.start_at < :end_at AND sh.end_at > :start_at
             ORDER BY sh.start_at, e.full_name
        """,
        "params": ("start_at", "end_at"),
    },
}


def _index_exists(connection, table: str, name: str) -> bool:
    return bool(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.statistics "
                "WHERE table_schema = DATABASE() AND table_name = :table AND index_name = :name"
            ),
            {"table": table, "name": name},
        ).scalar_one()
    )


def _fk_leading_columns(connection, table: str) -> set[str]:
    rows = connection.execute(
        text(
            "SELECT COLUMN_NAME FROM information_schema.KEY_COLUMN_USAGE "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :table "
            "AND REFERENCED_TABLE_NAME IS NOT NULL AND ORDINAL_POSITION = 1"
        ),
        {"table": table},
    )
    return {row[0] for row in rows}


def _temp_index_name(table: str, column: str) -> str:
    return f"__bench_fk_{table}_{column}"[:64]


def _drop_indexes() -> None:
    """Drop the composite indexes, keeping a temporary FK-usable index.

    MySQL refuses to drop an index that is the only index serving a foreign
    key (for example ``screenings.auditorium_id``).  The temporary
    single-column index is removed again once the composite indexes are
    restored, so the final schema is unchanged.
    """
    with db.engine.begin() as connection:
        for name, table, columns in INDEXES:
            if not _index_exists(connection, table, name):
                continue
            leading = columns[0]
            if leading in _fk_leading_columns(connection, table):
                other = connection.execute(
                    text(
                        "SELECT COUNT(*) FROM information_schema.statistics "
                        "WHERE table_schema = DATABASE() AND table_name = :table "
                        "AND column_name = :column AND seq_in_index = 1 "
                        "AND index_name <> :name"
                    ),
                    {"table": table, "column": leading, "name": name},
                ).scalar_one()
                if not other:
                    temporary = _temp_index_name(table, leading)
                    if not _index_exists(connection, table, temporary):
                        connection.execute(
                            text(
                                f"CREATE INDEX `{temporary}` ON `{table}` (`{leading}`)"
                            )
                        )
            connection.execute(text(f"DROP INDEX `{name}` ON `{table}`"))


def _create_indexes() -> None:
    with db.engine.begin() as connection:
        for name, table, columns in INDEXES:
            if _index_exists(connection, table, name):
                continue
            column_sql = ", ".join(f"`{column}`" for column in columns)
            connection.execute(
                text(f"CREATE INDEX `{name}` ON `{table}` ({column_sql})")
            )
        # The composite indexes now serve the FKs again; remove the guards.
        for _name, table, columns in INDEXES:
            temporary = _temp_index_name(table, columns[0])
            if _index_exists(connection, table, temporary):
                connection.execute(text(f"DROP INDEX `{temporary}` ON `{table}`"))


def _params() -> dict:
    with db.engine.connect() as connection:
        room_id = connection.execute(
            text(
                "SELECT auditorium_id FROM screenings "
                "GROUP BY auditorium_id ORDER BY COUNT(*) DESC LIMIT 1"
            )
        ).scalar_one()
        screening_id = connection.execute(
            text(
                "SELECT screening_id FROM screening_seats "
                "GROUP BY screening_id ORDER BY COUNT(*) DESC LIMIT 1"
            )
        ).scalar_one()
    now = utc_now()
    return {
        "auditorium_id": room_id,
        "screening_id": screening_id,
        "start_at": now - timedelta(days=30),
        "end_at": now + timedelta(days=1),
        "offset_minutes": local_utc_offset_minutes(),
    }


def _run_query(sql: str, params: dict, runs: int) -> dict:
    statement = text(sql)
    db.session.execute(statement, params).all()
    db.session.rollback()
    samples = []
    for _ in range(runs):
        started = time.perf_counter()
        db.session.execute(statement, params).all()
        samples.append((time.perf_counter() - started) * 1000)
        db.session.rollback()
    ordered = sorted(samples)
    return {
        "runs": runs,
        "median_ms": round(statistics.median(samples), 3),
        "min_ms": round(ordered[0], 3),
        "p95_ms": round(ordered[max(0, int(len(ordered) * 0.95) - 1)], 3),
        "samples_ms": [round(value, 3) for value in samples],
    }


def _explain(sql: str, params: dict, fmt: str | None = None) -> object:
    prefix = "EXPLAIN" + (f" FORMAT={fmt}" if fmt else "") + " "
    rows = db.session.execute(text(prefix + sql), params)
    result = [dict(row._mapping) for row in rows]
    db.session.rollback()
    if fmt == "JSON":
        # MySQL returns one JSON document in a single column/row.
        return json.loads(result[0]["EXPLAIN"]) if result else None
    return result


def _apply_params(query: dict, values: dict) -> dict:
    return {key: values[key] for key in query["params"]}


def _capture(values: dict, runs: int, include_explain: bool) -> dict:
    captured = {}
    for name, query in QUERIES.items():
        params = _apply_params(query, values)
        entry = {"sql": " ".join(query["sql"].split()), "params": params}
        entry.update(_run_query(query["sql"], params, runs))
        if include_explain:
            entry["explain"] = _explain(query["sql"], params)
            entry["explain_json"] = _explain(query["sql"], params, "JSON")
        captured[name] = entry
    return captured


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=7, help="Timed executions per query (default 7).")
    parser.add_argument(
        "--output", default=str(PROJECT_ROOT / "instance" / "benchmark.json"), help="JSON report path."
    )
    parser.add_argument("--skip-json-explain", action="store_true", help="Omit EXPLAIN FORMAT=JSON.")
    parser.add_argument(
        "--allow-any-db", action="store_true", help="Allow a database name that does not end in _benchmark."
    )
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        database = db.engine.url.database or ""
        if db.engine.dialect.name != "mysql":
            raise SystemExit("This benchmark requires the real MySQL server, not SQLite.")
        if not args.allow_any_db and not database.endswith("_benchmark"):
            raise SystemExit(
                f"Refusing to benchmark '{database}'. Use the *_benchmark database or pass --allow-any-db."
            )
        version = db.session.execute(text("SELECT VERSION()")).scalar_one()
        counts = {}
        for table in ("screenings", "screening_seats", "bookings", "booking_items", "shifts"):
            counts[table] = db.session.execute(
                text(f"SELECT COUNT(*) FROM `{table}`")
            ).scalar_one()
        db.session.rollback()
        if counts["screenings"] < 100:
            raise SystemExit("Not enough benchmark data. Run: python -m flask seed-benchmark --reset")

        params = _params()
        print(f"MySQL {version} · database {database} · runs {args.runs}")
        print("rows:", ", ".join(f"{k}={v:,}" for k, v in counts.items()))

        _drop_indexes()
        try:
            print("Measuring WITHOUT composite indexes ...")
            before = _capture(params, args.runs, include_explain=not args.skip_json_explain)
        finally:
            # Never leave the benchmark database without its production indexes,
            # even if a measurement or EXPLAIN fails.
            _create_indexes()
        print("Measuring WITH composite indexes ...")
        after = _capture(params, args.runs, include_explain=not args.skip_json_explain)

        report = {
            "generated_at": utc_now().isoformat() + "Z",
            "mysql_version": version,
            "database": database,
            "runs_per_query": args.runs,
            "row_counts": counts,
            "parameters": {key: str(value) for key, value in params.items()},
            "indexes": [
                {"name": name, "table": table, "columns": columns}
                for name, table, columns in INDEXES
            ],
            "queries": {},
        }
        for name in QUERIES:
            report["queries"][name] = {
                "sql": before[name]["sql"],
                "params": before[name]["params"],
                "before": {k: before[name][k] for k in ("median_ms", "min_ms", "p95_ms", "samples_ms")},
                "after": {k: after[name][k] for k in ("median_ms", "min_ms", "p95_ms", "samples_ms")},
                "speedup": round(
                    before[name]["median_ms"] / after[name]["median_ms"], 2
                ) if after[name]["median_ms"] else None,
                "explain_before": before[name].get("explain"),
                "explain_after": after[name].get("explain"),
                "explain_json_before": before[name].get("explain_json"),
                "explain_json_after": after[name].get("explain_json"),
            }

        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
        print(f"\nWrote {output}\n")
        print(f"{'query':<28}{'before ms':>12}{'after ms':>12}{'speedup':>10}")
        for name, row in report["queries"].items():
            print(
                f"{name:<28}{row['before']['median_ms']:>12.3f}"
                f"{row['after']['median_ms']:>12.3f}{row['speedup']:>9.2f}x"
            )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
