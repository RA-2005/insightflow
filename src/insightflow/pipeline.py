"""The whole pipeline: ingest -> clean -> validate -> load, with a log row for every run.

Run:  python -m insightflow.pipeline            (full Kaggle file)
      python -m insightflow.pipeline --sample   (300-row sample)

Both load the same database, so the last one you run is what the tables hold.
"""

import argparse
import json
import logging
import sys

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError

from insightflow.clean import clean_employees, clean_holidays, format_report
from insightflow.config import HOLIDAY_COUNTRY, HOLIDAY_YEAR, RAW_CSV, SAMPLE_CSV, database_url
from insightflow.ingest import fetch_holidays, load_hr_csv
from insightflow.load import LoadError, create_tables, load
from insightflow.validate import EXPECTED_ROWS, ValidationError, validate

SOURCES = {"full": RAW_CSV, "sample": SAMPLE_CSV}

# Bad data, a missing CSV, or the holiday API giving up (RuntimeError, see ingest.py)
EXPECTED_FAILURES = (ValidationError, LoadError, FileNotFoundError, RuntimeError)


def start_run(engine: Engine, source_file: str) -> int:
    """Add a "running" row to pipeline_runs and return its run_id."""
    with engine.begin() as conn:
        return conn.execute(
            text("INSERT INTO pipeline_runs (source_file) VALUES (:file) RETURNING run_id"),
            {"file": source_file},
        ).scalar_one()


def finish_run(engine: Engine, run_id: int, status: str, report: dict) -> None:
    """Fill in how the run ended.

    This is a separate transaction from the load. Inside the load's transaction, a failure
    would roll back the log row too, and we would lose the record of what went wrong.
    """
    with engine.begin() as conn:
        conn.execute(
            text("""
                UPDATE pipeline_runs
                SET finished_at = now(), status = :status, rows_in = :rows_in,
                    rows_out = :rows_out, rows_dropped = CAST(:rows_dropped AS JSONB),
                    checks_passed = :checks_passed, error = :error
                WHERE run_id = :run_id
            """),
            {**report, "rows_dropped": json.dumps(report["rows_dropped"]),
             "status": status, "run_id": run_id},
        )


def run(engine: Engine, source: str = "full") -> int:
    """Run every step for "full" or "sample" data and return the run_id."""
    path = SOURCES[source]
    create_tables(engine)
    run_id = start_run(engine, path.name)
    # Filled in as we go, so a failed run still shows how far it got.
    report = {"rows_in": None, "rows_out": None, "rows_dropped": {}, "checks_passed": None,
              "error": None}
    try:
        raw_employees = load_hr_csv(path)
        report["rows_in"] = len(raw_employees)
        raw_holidays = fetch_holidays(HOLIDAY_YEAR, HOLIDAY_COUNTRY)

        employees, employees_dropped = clean_employees(raw_employees)
        holidays, holidays_dropped = clean_holidays(raw_holidays)
        report["rows_dropped"] = {"employees": employees_dropped, "holidays": holidays_dropped}
        print(format_report("Employees", len(raw_employees), len(employees), employees_dropped))
        print(format_report("Holidays", len(raw_holidays), len(holidays), holidays_dropped))

        report["checks_passed"] = validate(
            employees, holidays, EXPECTED_ROWS[source], HOLIDAY_YEAR)
        report["rows_out"] = load(engine, employees, holidays)
    except Exception as error:
        report["error"] = f"{type(error).__name__}: {error}"
        finish_run(engine, run_id, "failed", report)
        raise
    finish_run(engine, run_id, "success", report)
    return run_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ingest, clean, validate and load.")
    parser.add_argument("--sample", action="store_true", help="use the 300-row sample")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    engine = create_engine(database_url())
    try:
        with engine.connect():  # find out now, not halfway through
            pass
    except OperationalError as error:
        sys.exit(f"Can't connect to the database: {error.orig}\n"
                 "Check that Docker Desktop is open and that `docker compose ps` shows "
                 "insightflow-db as healthy.\nIf it says the password is wrong, .env was "
                 "changed after the database was first created.")

    try:
        run_id = run(engine, "sample" if args.sample else "full")
    except EXPECTED_FAILURES as error:  # a short message; a bug still shows its full traceback
        sys.exit(f"\nPipeline FAILED. {type(error).__name__}: {error}")
    print(f"\nPipeline finished. This is run {run_id} in the pipeline_runs table.")


if __name__ == "__main__":
    main()
