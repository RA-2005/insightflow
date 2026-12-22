"""Integration tests: the whole pipeline on the sample, against a real PostgreSQL.

They use their own database, insightflow_test, so they never touch the data you loaded.
Without a running database they are skipped, not failed.
"""

import pandas as pd
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError, OperationalError

from insightflow import load as load_module
from insightflow import pipeline
from insightflow.clean import clean_employees, clean_holidays
from insightflow.config import HOLIDAY_YEAR, SAMPLE_CSV, database_url
from insightflow.ingest import load_hr_csv
from insightflow.validate import ValidationError

TEST_DB = "insightflow_test"
DATA_TABLES = ["stg_employee", "stg_holiday", "dim_department", "dim_job_role", "dim_education",
               "dim_tenure_band", "dim_income_band", "dim_date", "fact_employee"]


@pytest.fixture(scope="module")
def test_db():
    """Create an empty insightflow_test database, and remove it when these tests finish."""
    # AUTOCOMMIT because PostgreSQL can't create a database inside a transaction
    admin = create_engine(database_url(), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB}"))
            conn.execute(text(f"CREATE DATABASE {TEST_DB}"))
    except OperationalError as error:
        pytest.skip(f"no database: {error.orig}")
    engine = create_engine(database_url(TEST_DB))
    yield engine
    engine.dispose()  # close our connections, or the database can't be dropped
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE {TEST_DB}"))


@pytest.fixture
def engine(test_db, monkeypatch):
    """The test database, with three fixed holidays in place of the web API."""
    raw = pd.DataFrame([
        {"date": f"{HOLIDAY_YEAR}-01-01", "name": "New Year", "global": True, "types": ["Public"]},
        {"date": f"{HOLIDAY_YEAR}-12-25", "name": "Christmas", "global": True, "types": ["Public"]},
        {"date": f"{HOLIDAY_YEAR}-05-01", "name": "Local", "global": False, "types": ["Public"]},
    ])
    monkeypatch.setattr(pipeline, "fetch_holidays", lambda year, country: raw)
    return test_db


def query(engine, sql: str) -> list[tuple]:
    with engine.connect() as conn:
        return [tuple(row) for row in conn.execute(text(sql))]


def snapshot(engine) -> dict[str, list[tuple]]:
    """Every row of every data table, keys included."""
    return {table: query(engine, f"SELECT * FROM {table} ORDER BY 1, 2") for table in DATA_TABLES}


def test_pipeline_loads_the_sample(engine):
    run_id = pipeline.run(engine, "sample")

    raw = load_hr_csv(SAMPLE_CSV)
    leavers = int((raw["Attrition"] == "Yes").sum())
    assert query(engine, "SELECT COUNT(*), SUM(attrition_flag) FROM fact_employee") == [
        (len(raw), leavers)]
    assert query(engine, "SELECT tenure_band FROM dim_tenure_band ORDER BY tenure_band_key") == [
        ("0-2 years",), ("3-5 years",), ("6-10 years",), ("11+ years",)]
    assert query(engine, "SELECT holiday_name FROM dim_date WHERE holiday_name IS NOT NULL "
                         "ORDER BY date") == [("New Year",), ("Christmas",)]
    assert query(engine, "SELECT COUNT(*) FROM dim_date WHERE is_working_day "
                         "AND (is_weekend OR holiday_name IS NOT NULL)") == [(0,)]

    [(status, rows_in, rows_out, dropped, checks, error)] = query(
        engine, "SELECT status, rows_in, rows_out, rows_dropped, checks_passed, error "
                f"FROM pipeline_runs WHERE run_id = {run_id}")
    assert (status, rows_in, rows_out, checks, error) == ("success", len(raw), len(raw), 9, None)
    assert dropped["holidays"]["drop_non_public_holidays"] == 1


def test_labels_match_the_source_file(engine):
    """Undo the star: join the labels back and compare with the CSV, employee by employee."""
    pipeline.run(engine, "sample")
    rows = query(engine, """
        SELECT f.employee_number, d.department, r.job_role, e.education_level, e.education_field
        FROM fact_employee f
        JOIN dim_department d USING (department_key)
        JOIN dim_job_role   r USING (job_role_key)
        JOIN dim_education  e USING (education_key)
    """)
    raw = load_hr_csv(SAMPLE_CSV)
    expected = zip(raw["EmployeeNumber"].astype(int), raw["Department"], raw["JobRole"],
                   raw["Education"].astype(int), raw["EducationField"], strict=True)
    assert sorted(rows) == sorted(expected)


def test_running_twice_gives_identical_tables(engine):
    pipeline.run(engine, "sample")
    first = snapshot(engine)
    pipeline.run(engine, "sample")
    assert snapshot(engine) == first


def test_bad_data_is_logged_and_never_loaded(engine, monkeypatch):
    pipeline.run(engine, "sample")
    before = snapshot(engine)

    bad = load_hr_csv(SAMPLE_CSV)
    bad.loc[0, "Department"] = "Catering"
    monkeypatch.setattr(pipeline, "load_hr_csv", lambda path: bad)
    with pytest.raises(ValidationError):
        pipeline.run(engine, "sample")

    assert snapshot(engine) == before
    [(status, rows_out, error)] = query(
        engine, "SELECT status, rows_out, error FROM pipeline_runs ORDER BY run_id DESC LIMIT 1")
    assert (status, rows_out) == ("failed", None)
    assert "Catering" in error


def test_a_failed_load_rolls_back(engine, monkeypatch):
    """Fail after the tables were emptied and refilled: the old rows must come back."""
    pipeline.run(engine, "sample")
    before = snapshot(engine)

    def fail(conn, employees):
        raise load_module.LoadError("totals differ")

    monkeypatch.setattr(load_module, "check_totals", fail)
    smaller = load_hr_csv(SAMPLE_CSV).head(280)
    monkeypatch.setattr(pipeline, "load_hr_csv", lambda path: smaller)
    with pytest.raises(load_module.LoadError):
        pipeline.run(engine, "sample")
    assert snapshot(engine) == before


def test_check_totals_notices_a_lost_employee(engine):
    pipeline.run(engine, "sample")
    employees, _ = clean_employees(load_hr_csv(SAMPLE_CSV))
    with engine.connect() as conn:
        assert load_module.check_totals(conn, employees) == len(employees)
        conn.execute(text("DELETE FROM fact_employee WHERE employee_number = "
                          "(SELECT MIN(employee_number) FROM fact_employee)"))
        with pytest.raises(load_module.LoadError):
            load_module.check_totals(conn, employees)
    # leaving the block without a commit undoes the DELETE


def test_gaps_load_as_unknown(engine):
    """A missing education or income keeps the employee, under the label Unknown."""
    raw = load_hr_csv(SAMPLE_CSV)
    raw.loc[0, ["Education", "MonthlyIncome", "Department"]] = None
    employees, _ = clean_employees(raw)
    holidays, _ = clean_holidays(pipeline.fetch_holidays(HOLIDAY_YEAR, "US"))
    load_module.create_tables(engine)
    assert load_module.load(engine, employees, holidays) == len(raw)
    assert query(engine, """
        SELECT department, education_level, education_label, income_band
        FROM fact_employee
        JOIN dim_department USING (department_key)
        JOIN dim_education USING (education_key)
        JOIN dim_income_band USING (income_band_key)
        WHERE monthly_income IS NULL
    """) == [("Unknown", None, "Unknown", "Unknown")]


def test_database_rejects_an_unknown_key(engine):
    """Referential integrity: no employee may point at a department that doesn't exist."""
    pipeline.run(engine, "sample")
    with pytest.raises(IntegrityError, match="foreign key"), engine.begin() as conn:
        conn.execute(text("UPDATE fact_employee SET department_key = 999"))
