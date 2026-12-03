
# COps — Cinema Operation Management and Scheduling System

COps is a web-based cinema management system developed for the DSC5003
Storing and Retrieving Data group project (Track 1 — Database Application
Development) at City University of Hong Kong.

The system integrates customer ticket booking with daily cinema operations,
including screening scheduling, staff assignments, equipment maintenance
and operational reporting.

## Group Members

| Name |
|---|
| Yibin GAO |
| Yihan LIU |
| Jingqi SUN |
| Ningze XIA |
| Yuxuan ZHANG |

## Main Features

- **Movie and auditorium management:** Film catalogue, genres, auditoriums
  and physical seat layouts.
- **Screening scheduling:** Screening creation, time conflict detection
  and cleaning buffers.
- **Ticket booking:** Interactive seat selection, multi-seat booking,
  simulated payment and cancellation.
- **Staff scheduling:** Employee records, shift assignments and
  overlapping shift detection.
- **Equipment maintenance:** Equipment status, maintenance history and
  upcoming maintenance records.
- **Operational reporting:** Ticket revenue, film box office, seat occupancy,
  auditorium utilisation and booking statistics.

## Technology Stack

Target environment: **Python 3.12.6 and MySQL 5.7 on Windows**.

| Component | Technology |
|---|---|
| Back end | Python, Flask 3.1 |
| Front end | Jinja2, HTML, CSS, JavaScript |
| Database | MySQL 5.7, InnoDB |
| ORM | Flask-SQLAlchemy 3.1, SQLAlchemy 2.0 |
| Database driver | PyMySQL |
| Database migration | Flask-Migrate, Alembic |
| Authentication and forms | Flask-Login, Flask-WTF, WTForms |
| Testing | pytest |

## Database Design

The relational database contains 16 business tables covering users,
movies, genres, auditoriums, seats, screenings, bookings, payments,
employees, shifts and equipment maintenance.

The main database mechanisms include:

- Primary keys, foreign keys and composite unique constraints.
- Relational schema design based on normalisation principles.
- Transactions and row-level locking to prevent duplicate seat bookings.
- Database triggers for screening conflicts, seat consistency and
  overlapping employee assignments.
- Parameterised SQL queries for operational reporting.
- Eleven supplementary composite indexes for query optimisation.

Physical seats and screening-specific seat inventory are stored separately,
allowing the same physical seat to be booked for different screenings
while preserving historical booking records.

## Project Structure

```text
cinema-management/
|-- app/
|   |-- auth/          Accounts and role guards
|   |-- cinema/        Catalogue, seat map and staff back office
|   |-- booking/       Booking, payment and cancellation
|   |-- operations/    Employees, shifts and equipment maintenance
|   |-- analytics/     Operational reports and SQL queries
|   |-- models/        SQLAlchemy database models
|   |-- services/      Business logic and transaction management
|   |-- templates/     Jinja templates
|   `-- static/        CSS, JavaScript and poster images
|-- migrations/        Database schema, triggers and indexes
|-- tests/             MySQL integration tests
|-- scripts/           Benchmark and demonstration utilities
|-- requirements.txt
|-- .env.example
`-- README.md
```

## Installation and Setup

### 1. Python environment

Open PowerShell in the project directory:

```powershell
Set-Location path\to\cinema-management
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### 2. MySQL configuration

Ensure that MySQL Server 5.7 is installed and running.

Execute the following SQL statements using Navicat or another MySQL client
with an administrator account:

```sql
CREATE DATABASE cinema_ops
CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE DATABASE cinema_ops_test
CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE DATABASE cinema_ops_benchmark
CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE USER 'cinema'@'127.0.0.1'
IDENTIFIED BY 'change-me';

GRANT ALL PRIVILEGES ON cinema_ops.*
TO 'cinema'@'127.0.0.1';

GRANT ALL PRIVILEGES ON cinema_ops_test.*
TO 'cinema'@'127.0.0.1';

GRANT ALL PRIVILEGES ON cinema_ops_benchmark.*
TO 'cinema'@'127.0.0.1';

FLUSH PRIVILEGES;
```

Replace `change-me` with a local database password.

The application, testing and benchmark databases are separated to avoid
interference between normal operations and experiments.

### 3. Environment configuration

Create a local configuration file from the provided template:

```powershell
Copy-Item .env.example .env
notepad .env
```

Update the database connection settings and other required configuration
values in `.env`.

The `.env` file contains local configuration and should not be committed
to Git. If it already exists, edit it directly instead of overwriting it.

### 4. Database initialisation

Apply the database migrations and initialise the demonstration data:

```powershell
python -m flask --app app db upgrade
python -m flask --app app create-admin
python -m flask --app app seed-demo --reset
```

The `--reset` option resets demonstration data. Use it only on a local
database intended for demonstration.

### 5. Run the application

```powershell
python -m flask --app app run --debug
```

Open the following address in a browser:

http://127.0.0.1:5000

Debug mode is intended for local development and demonstration only.

## Demo Accounts

The following accounts are provided by the demonstration data generator.

| Role | Username | Password |
|---|---|---|
| Administrator | `admin` | `Admin123!` |
| Staff | `staff` | `Staff123!` |
| Customer | `alice` | `Customer123!` |

These accounts are intended for local demonstration only and should not
be used in a production environment.

## Testing

Integration tests are performed against a dedicated MySQL database with
the same schema and triggers as the application database.

The test database name must end in `_test`.

```powershell
$env:TEST_DATABASE_URL = "mysql+pymysql://cinema:change-me@127.0.0.1:3306/cinema_ops_test?charset=utf8mb4"

python -m pytest -q
```

Replace `change-me` with the configured database password.

The tests cover authentication, booking and cancellation, concurrent
seat booking, screening conflicts, shift conflicts, database constraints
and other application functions.

To check the consistency of the application database:

```powershell
python -m flask --app app check-db
```

## Query Performance Evaluation

The benchmark compares representative SQL queries before and after
adding supplementary composite indexes. Query execution times and
EXPLAIN plans are used to evaluate index effectiveness.

Run the benchmark in a separate PowerShell session using only the
dedicated benchmark database:

```powershell
.\.venv\Scripts\Activate.ps1

$env:DATABASE_URL = "mysql+pymysql://cinema:change-me@127.0.0.1:3306/cinema_ops_benchmark?charset=utf8mb4"

python -m flask --app app db upgrade
python -m flask --app app seed-benchmark --reset
python scripts/benchmark_queries.py --runs 7
```

The benchmark database name must end in `_benchmark`. The benchmark
data should be kept separate from the demonstration database.

Raw measurements are saved to `instance/benchmark.json`.

Close the benchmark PowerShell session before returning to normal
application operations.

## Project Notes

- The application is designed for a single cinema.
- Payments and refunds are simulated. No actual financial transactions
  are performed.
- MySQL 5.7 is the target database version. The implementation avoids
  unsupported features such as enforced CHECK constraints, CTEs,
  window functions and EXPLAIN ANALYZE.
- Film titles are real titles used for demonstration purposes.
  Poster images are locally generated abstract artwork rather than
  official studio posters.
- Bookings, payments, employee records and maintenance records are
  synthetic demonstration data.

## References

- DSC5003 — Storing and Retrieving Data, course lecture materials.
- [MySQL 5.7 Reference Manual](https://dev.mysql.com/doc/refman/5.7/en/)
- [Flask Documentation](https://flask.palletsprojects.com/)
- [SQLAlchemy 2.0 Documentation](https://docs.sqlalchemy.org/en/20/)
