"""Load: cleaned data -> staging tables -> star schema, all in one transaction."""

import logging
from pathlib import Path

import pandas as pd
from sqlalchemy import Connection, Engine, text

from insightflow.config import SQL_DIR

log = logging.getLogger(__name__)


class LoadError(Exception):
    """The star schema doesn't match what we put in, so the load is undone."""


def run_sql_file(conn: Connection, path: Path) -> None:
    """Run a .sql file exactly as written."""
    conn.exec_driver_sql(path.read_text(encoding="utf-8"))


def create_tables(engine: Engine) -> None:
    """Create any table that doesn't exist yet."""
    with engine.begin() as conn:
        run_sql_file(conn, SQL_DIR / "schema.sql")


def load(engine: Engine, employees: pd.DataFrame, holidays: pd.DataFrame) -> int:
    """Replace the database contents with this data. Return the number of employees loaded.

    engine.begin() opens a transaction. If the block finishes, everything is saved
    (COMMIT). If anything inside raises, everything is undone (ROLLBACK), so the
    database keeps the previous good load and never holds half of a new one.
    """
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE stg_employee, stg_holiday"))
        # "append" adds rows to our table; "replace" would drop it and lose our column types
        employees.to_sql("stg_employee", conn, if_exists="append", index=False)
        holidays.to_sql("stg_holiday", conn, if_exists="append", index=False)
        run_sql_file(conn, SQL_DIR / "load_star.sql")
        rows = check_totals(conn, employees)
    log.info("Loaded %d employees into the star schema", rows)
    return rows


def check_totals(conn: Connection, employees: pd.DataFrame) -> int:
    """Compare the finished star with the DataFrame: same employees, leavers and income.

    The query joins every dimension, so it also proves that each key finds its label.
    """
    found = conn.execute(text("""
        SELECT COUNT(*), COALESCE(SUM(f.attrition_flag), 0), COALESCE(SUM(f.monthly_income), 0)
        FROM fact_employee f
        JOIN dim_department  USING (department_key)
        JOIN dim_job_role    USING (job_role_key)
        JOIN dim_education   USING (education_key)
        JOIN dim_tenure_band USING (tenure_band_key)
        JOIN dim_income_band USING (income_band_key)
    """)).one()
    expected = (len(employees), int(employees["attrition_flag"].sum()),
                int(employees["monthly_income"].sum()))
    if tuple(found) != expected:
        raise LoadError(f"(employees, leavers, total income) is {tuple(found)} in the star "
                        f"schema, expected {expected}")
    return found[0]
