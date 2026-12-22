"""One test (or more) per cleaning function, each on a tiny messy table."""

import pandas as pd

from insightflow import clean
from insightflow.config import SAMPLE_CSV
from insightflow.ingest import load_hr_csv


def test_rename_to_snake_case():
    df = pd.DataFrame(columns=["Age", " MonthlyIncome ", "YearsWithCurrManager", "Over18"])
    assert clean.rename_to_snake_case(df).columns.tolist() == [
        "age", "monthly_income", "years_with_curr_manager", "over18"]


def test_trim_text():
    df = pd.DataFrame({"department": [" Sales ", "   ", None]})
    out = clean.trim_text(df)["department"]
    assert out[0] == "Sales"
    assert out.isna().tolist() == [False, True, True]


def test_drop_constant_columns():
    df = pd.DataFrame({"age": [30], "employee_count": [1], "over18": ["Y"], "standard_hours": [80]})
    assert clean.drop_constant_columns(df).columns.tolist() == ["age"]


def test_convert_numbers(caplog):
    df = pd.DataFrame({col: ["1", "2", "3", None] for col in clean.NUMERIC_COLUMNS})
    df["monthly_income"] = ["5993", "5,993", "abc", None]
    out = clean.convert_numbers(df)["monthly_income"]
    assert out.dtype == "Int64"
    assert out[0] == out[1] == 5993
    assert out[2:].isna().all()
    assert "monthly_income: 1 unreadable" in caplog.text  # "abc" is logged, None is not


def test_standardize_categories():
    df = pd.DataFrame({col: ["Other"] * 4 for col in clean.CATEGORIES})
    df["business_travel"] = ["Travel_Rarely", "TRAVEL RARELY", "non-travel", None]
    df["department"] = ["sales", "Research & Development", "Catering", None]
    out = clean.standardize_categories(df)
    assert out["business_travel"].tolist() == [
        "Travel Rarely", "Travel Rarely", "Non-Travel", "Unknown"]
    # "Catering" isn't a known department: it stays visible for Phase 2 validation
    assert out["department"].tolist() == ["Sales", "Research & Development", "Catering", "Unknown"]


def test_convert_flags():
    df = pd.DataFrame({"attrition": ["Yes", "no", "maybe"], "over_time": ["NO", "yes", None]})
    out = clean.convert_flags(df)
    assert out.columns.tolist() == ["attrition_flag", "overtime_flag"]
    assert out["attrition_flag"].tolist() == [1, 0, pd.NA]
    assert out["overtime_flag"].tolist() == [0, 1, pd.NA]


def test_drop_missing_employee_number():
    df = pd.DataFrame({"employee_number": pd.array([1, None, 3], dtype="Int64")})
    assert clean.drop_missing_employee_number(df)["employee_number"].tolist() == [1, 3]


def test_drop_missing_attrition():
    df = pd.DataFrame({"attrition_flag": pd.array([1, None, 0], dtype="Int64")})
    assert clean.drop_missing_attrition(df)["attrition_flag"].tolist() == [1, 0]


def test_drop_duplicate_employees_keeps_the_first():
    df = pd.DataFrame({"employee_number": [1, 2, 1], "age": [30, 40, 99]})
    assert clean.drop_duplicate_employees(df)["age"].tolist() == [30, 40]


def test_add_labels():
    df = pd.DataFrame({col: pd.array([1, 4, None], dtype="Int64") for col in clean.LABELS})
    out = clean.add_labels(df)
    assert out["education_label"].tolist() == ["Below College", "Master", "Unknown"]
    assert out["work_life_balance_label"].tolist() == ["Bad", "Best", "Unknown"]
    assert out["education"].tolist() == [1, 4, pd.NA]  # the code is kept


def test_add_income_band():
    df = pd.DataFrame({"monthly_income": pd.array([100, 200, 300, 400, None], dtype="Int64")})
    assert clean.add_income_band(df)["income_band"].tolist() == [
        "Q1 (lowest)", "Q2", "Q3", "Q4 (highest)", "Unknown"]


def test_add_tenure_band_edges():
    years = pd.array([0, 2, 3, 5, 6, 10, 11, 40, None], dtype="Int64")
    out = clean.add_tenure_band(pd.DataFrame({"years_at_company": years}))
    assert out["tenure_band"].tolist() == [
        "0-2 years", "0-2 years", "3-5 years", "3-5 years", "6-10 years", "6-10 years",
        "11+ years", "11+ years", "Unknown"]


def raw_holidays() -> pd.DataFrame:
    return pd.DataFrame([
        {"date": "2026-01-01", "name": "New Year's Day", "global": True, "types": ["Public"]},
        {"date": "2026-01-01", "name": "Second name", "global": True, "types": ["Public"]},
        {"date": "2026-04-03", "name": "Good Friday", "global": False, "types": ["Public"]},
        {"date": "2026-05-01", "name": "Bank only", "global": True, "types": ["Bank"]},
    ])


def test_tidy_holidays():
    out = clean.tidy_holidays(raw_holidays())
    assert out["date"][0] == pd.Timestamp("2026-01-01")
    assert "holiday_name" in out.columns


def test_drop_non_public_holidays():
    out = clean.drop_non_public_holidays(clean.tidy_holidays(raw_holidays()))
    assert out["holiday_name"].tolist() == ["New Year's Day", "Second name"]


def test_drop_duplicate_dates():
    out = clean.drop_duplicate_dates(clean.tidy_holidays(raw_holidays()))
    assert out["date"].is_unique


def test_clean_holidays_report():
    out, dropped = clean.clean_holidays(raw_holidays())
    assert out["holiday_name"].tolist() == ["New Year's Day"]
    assert dropped == {"drop_non_public_holidays": 2, "drop_duplicate_dates": 1}


def test_clean_employees_counts_every_dropped_row():
    """Break a few rows of the real sample and check that each one is reported."""
    raw = load_hr_csv(SAMPLE_CSV).head(20)
    before = raw.copy()
    raw.loc[0, "EmployeeNumber"] = None
    raw.loc[1, "Attrition"] = "?"
    raw = pd.concat([raw, raw.loc[[5]].assign(EmployeeNumber=" " + raw.loc[5, "EmployeeNumber"])])
    broken = raw.copy()

    out, dropped = clean.clean_employees(raw)

    assert dropped == {"drop_missing_employee_number": 1, "drop_missing_attrition": 1,
                       "drop_duplicate_employees": 1}
    assert len(out) == len(before) - 2
    assert out["employee_number"].is_unique
    pd.testing.assert_frame_equal(raw, broken)  # the input was not changed


def test_clean_employees_on_the_untouched_sample():
    raw = load_hr_csv(SAMPLE_CSV)
    out, dropped = clean.clean_employees(raw)
    assert len(out) == len(raw)
    assert sum(dropped.values()) == 0
    assert out.isna().sum().sum() == 0
    for col, allowed in clean.CATEGORIES.items():
        assert set(out[col]) <= set(allowed)
