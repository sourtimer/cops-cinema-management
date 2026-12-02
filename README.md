# COps — Cinema Operation Management and Scheduling System

A Flask + SQLAlchemy cinema management application for the DSC5003 database course
project. It covers the public booking flow and the staff back office: film catalogue,
screens and seats, screening scheduling, multi-seat booking, cancellation and refund,
shifts, equipment maintenance and SQL-based reporting.

Target environment: **Python 3.12.6 + MySQL 5.7 on Windows**.

## Stack

- Flask 3.1, Flask-SQLAlchemy 3.1, SQLAlchemy 2.0, Flask-Migrate/Alembic
- PyMySQL, Flask-Login, Flask-WTF/WTForms
- MySQL 5.7, InnoDB, `utf8mb4_unicode_ci`
- pytest against a real MySQL test database
- Jinja templates, plain CSS and JavaScript

## Project layout

```text
cinema-management/
|-- app/
|   |-- auth/          accounts and role guards
|   |-- cinema/        catalogue, seat map and staff back office
|   |-- booking/       checkout, ticket list and cancellation
|   |-- operations/    employees, shifts, equipment and maintenance
|   |-- analytics/     reports and native SQL
|   |-- models/        16 SQLAlchemy models
|   |-- services/      scheduling, booking, operations and transaction helper
|   |-- templates/     Jinja templates
|   `-- static/        CSS, JavaScript and poster images
|-- migrations/        schema, triggers and performance indexes
|-- tests/             integration tests
|-- scripts/           benchmark, template check and demo query helpers
|-- requirements.txt
|-- .env.example
`-- README.md
```

## Quick start

```powershell
Set-Location path\to\cinema-management
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Create the databases and a local MySQL account:

```sql
CREATE DATABASE cinema_ops CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE cinema_ops_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE cinema_ops_benchmark CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE USER 'cinema'@'127.0.0.1' IDENTIFIED BY 'change-me';
GRANT ALL PRIVILEGES ON cinema_ops.* TO 'cinema'@'127.0.0.1';
GRANT ALL PRIVILEGES ON cinema_ops_test.* TO 'cinema'@'127.0.0.1';
GRANT ALL PRIVILEGES ON cinema_ops_benchmark.* TO 'cinema'@'127.0.0.1';
FLUSH PRIVILEGES;
```

Configure and run:

```powershell
Copy-Item .env.example .env
notepad .env

python -m flask --app app db upgrade
python -m flask --app app create-admin
python -m flask --app app seed-demo --reset
python -m flask --app app run --debug
```

Open <http://127.0.0.1:5000>.

Demo accounts created by `seed-demo`:

| Role | Username | Password |
|---|---|---|
| Administrator | `admin` | `Admin123!` |
| Staff | `staff` | `Staff123!` |
| Customer | `alice` | `Customer123!` |

## Tests

The suite uses a dedicated MySQL database and the real triggers. A database name must
end in `_test`; the fixture will not touch the demo database.

```powershell
$env:TEST_DATABASE_URL = "mysql+pymysql://cinema:change-me@127.0.0.1:3306/cinema_ops_test?charset=utf8mb4"
python -m pytest -q
```

Database consistency report:

```powershell
python -m flask --app app check-db
```

## Benchmark

Use only the separate benchmark database. The script refuses names that do not end in
`_benchmark`.

```powershell
$env:DATABASE_URL = "mysql+pymysql://cinema:change-me@127.0.0.1:3306/cinema_ops_benchmark?charset=utf8mb4"
python -m flask --app app db upgrade
python -m flask --app app seed-benchmark --reset
python scripts/benchmark_queries.py --runs 7
```

Raw measurements are written to `instance/benchmark.json` (ignored by Git).

## Notes

MySQL 5.7 is a hard requirement. The schema avoids `CHECK` constraints, CTEs, window
functions and `EXPLAIN ANALYZE`; critical rules are enforced by services and by
`BEFORE INSERT/UPDATE` triggers using `SIGNAL SQLSTATE '45000'`.

The ten films are real titles used as demo content. Poster art is original abstract
artwork generated locally, not studio artwork. Bookings, payments, staff and
maintenance records are synthetic demo data.
