"""Each check passes on good data and fails on data broken in one specific way."""

import pandas as pd
import pytest

from insightflow import validate as v
from insightflow.clean import clean_employees
from insightflow.config import SAMPLE_CSV
from insightflow.ingest import load_hr_csv

SAMPLE_ROWS = v.EXPECTED_ROWS["sample"]


@pytest.fixture
def good() -> pd.DataFrame:
    """A fresh copy of the clean sample for each test to break."""
    employees, _ = clean_employees(load_hr_csv(SAMPLE_CSV))
    return employees


@pytest.fixture
def holidays() -> pd.DataFrame:
    return pd.DataFrame({"date": pd.to_datetime(["2026-01-01", "2026-12-25"]),
                         "holiday_name": ["New Year's Day", "Christmas Day"]})


def test_good_data_passes_every_check(good, holidays):
    assert v.validate(good, holidays, SAMPLE_ROWS, 2026) == 9


def test_check_columns(good):
    assert v.check_columns(good) == []
    broken = good.drop(columns="age").assign(shoe_size=42)
    assert v.check_columns(broken) == ["missing column: age", "unexpected column: shoe_size"]


def test_check_row_count(good):
    assert v.check_row_count(good, SAMPLE_ROWS) == []
    assert v.check_row_count(good.head(10), SAMPLE_ROWS) == ["10 rows, expected 270 to 330"]


@pytest.mark.parametrize("col", ["employee_number", "attrition_flag", "department"])
def test_check_no_nulls_in_keys(good, col):
    assert v.check_no_nulls_in_keys(good) == []
    good.loc[0, col] = pd.NA
    assert v.check_no_nulls_in_keys(good) == [f"{col}: 1 empty value(s)"]


def test_check_unique_key(good):
    assert v.check_unique_key(good) == []
    good.loc[1, "employee_number"] = good.loc[0, "employee_number"]
    assert v.check_unique_key(good) == [
        f"employee_number repeated: {good.loc[0, 'employee_number']}"]


@pytest.mark.parametrize("col, value", [
    ("age", 17), ("age", 71), ("monthly_income", 0), ("job_satisfaction", 5),
    ("attrition_flag", 2),
])
def test_check_value_ranges(good, col, value):
    assert v.check_value_ranges(good) == []
    good.loc[0, col] = value
    problems = v.check_value_ranges(good)
    assert len(problems) == 1
    assert problems[0].startswith(f"{col}: 1 value(s) outside")


def test_check_value_ranges_accepts_the_edges_and_gaps(good):
    good.loc[0, "age"], good.loc[1, "age"], good.loc[2, "age"] = 18, 70, pd.NA
    assert v.check_value_ranges(good) == []


def test_check_allowed_values(good):
    good.loc[0, "department"] = "Unknown"  # what clean.py writes for a gap: allowed
    assert v.check_allowed_values(good) == []
    good.loc[1, "department"] = "Catering"
    assert v.check_allowed_values(good) == ["department: unrecognised value(s) Catering"]


@pytest.mark.parametrize("col, gap", [("monthly_income", pd.NA), ("department", "Unknown")])
def test_check_missing_share(good, col, gap):
    good.loc[:14, col] = gap  # 15 of 300 rows is exactly 5%: still allowed
    assert v.check_missing_share(good) == []
    good.loc[:29, col] = gap  # 30 of 300 rows
    assert v.check_missing_share(good) == [f"{col}: 10% missing, limit is 5%"]


@pytest.mark.parametrize("smaller, larger", v.NOT_MORE_THAN)
def test_check_tenure_logic(good, smaller, larger):
    assert v.check_tenure_logic(good) == []
    good.loc[0, smaller] = good.loc[0, larger] + 1
    assert f"1 row(s) where {smaller} is more than {larger}" in v.check_tenure_logic(good)


def test_check_holidays(holidays):
    assert v.check_holidays(holidays, 2026) == []
    assert v.check_holidays(holidays.head(0), 2026) == ["no holidays"]
    assert v.check_holidays(holidays, 2025) == ["a date outside 2025"]
    twice = pd.concat([holidays, holidays.head(1)])
    assert v.check_holidays(twice, 2026) == ["two holidays on the same date"]
    holidays.loc[0, "holiday_name"] = None
    assert v.check_holidays(holidays, 2026) == ["empty date or name"]


def test_validate_reports_every_problem_at_once(good, holidays):
    good.loc[0, "age"] = 5
    good.loc[1, "department"] = "Catering"
    with pytest.raises(v.ValidationError) as error:
        v.validate(good, holidays, SAMPLE_ROWS, 2026)
    assert "2 check(s) failed" in str(error.value)
    assert "[value ranges] age" in str(error.value)
    assert "[allowed values] department" in str(error.value)


def test_validate_stops_early_when_a_column_is_missing(good, holidays):
    with pytest.raises(v.ValidationError, match="missing column: age"):
        v.validate(good.drop(columns="age"), holidays, SAMPLE_ROWS, 2026)
