"""Cleaning: one small pure function per rule in docs/data_problems.md.

"Pure" means each function takes a DataFrame and returns a new one. It never changes its
input and never touches files, which makes it easy to test. Only main() reads and writes.

Run:  python -m insightflow.clean            (full Kaggle file)
      python -m insightflow.clean --sample   (300-row sample)
"""

import argparse
import logging
import re

import pandas as pd

from insightflow.config import (
    EMPLOYEES_CLEAN_CSV,
    HOLIDAY_COUNTRY,
    HOLIDAY_YEAR,
    HOLIDAYS_CLEAN_CSV,
    RAW_CSV,
    SAMPLE_CSV,
)
from insightflow.ingest import fetch_holidays, load_hr_csv

log = logging.getLogger(__name__)

CONSTANT_COLUMNS = ["employee_count", "over18", "standard_hours"]

NUMERIC_COLUMNS = [
    "age", "daily_rate", "distance_from_home", "education", "employee_number",
    "environment_satisfaction", "hourly_rate", "job_involvement", "job_level",
    "job_satisfaction", "monthly_income", "monthly_rate", "num_companies_worked",
    "percent_salary_hike", "performance_rating", "relationship_satisfaction",
    "stock_option_level", "total_working_years", "training_times_last_year",
    "work_life_balance", "years_at_company", "years_in_current_role",
    "years_since_last_promotion", "years_with_curr_manager",
]

# The one correct spelling of every category.
CATEGORIES = {
    "business_travel": ["Non-Travel", "Travel Rarely", "Travel Frequently"],
    "department": ["Human Resources", "Research & Development", "Sales"],
    "education_field": ["Human Resources", "Life Sciences", "Marketing", "Medical",
                        "Other", "Technical Degree"],
    "gender": ["Female", "Male"],
    "job_role": ["Healthcare Representative", "Human Resources", "Laboratory Technician",
                 "Manager", "Manufacturing Director", "Research Director",
                 "Research Scientist", "Sales Executive", "Sales Representative"],
    "marital_status": ["Divorced", "Married", "Single"],
}

# Meaning of the coded columns, from the dataset's data dictionary on Kaggle.
LEVELS = {1: "Low", 2: "Medium", 3: "High", 4: "Very High"}
LABELS = {
    "education": {1: "Below College", 2: "College", 3: "Bachelor", 4: "Master", 5: "Doctor"},
    "environment_satisfaction": LEVELS,
    "job_involvement": LEVELS,
    "job_satisfaction": LEVELS,
    "relationship_satisfaction": LEVELS,
    "performance_rating": {1: "Low", 2: "Good", 3: "Excellent", 4: "Outstanding"},
    "work_life_balance": {1: "Bad", 2: "Good", 3: "Better", 4: "Best"},
}


# --- Fix names, text and types ---------------------------------------------------------

def rename_to_snake_case(df: pd.DataFrame) -> pd.DataFrame:
    """MonthlyIncome -> monthly_income. Puts "_" before each capital except the first."""
    return df.rename(columns=lambda name: re.sub(r"(?<!^)(?=[A-Z])", "_", name.strip()).lower())


def trim_text(df: pd.DataFrame) -> pd.DataFrame:
    """Remove spaces around text values and turn empty text into a real missing value."""
    out = df.copy()
    for col in out.select_dtypes(include=["object", "string"]):
        out[col] = out[col].str.strip().replace("", pd.NA)
    return out


def drop_constant_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Drop the three columns that hold the same value in every row."""
    return df.drop(columns=CONSTANT_COLUMNS)


def convert_numbers(df: pd.DataFrame) -> pd.DataFrame:
    """Convert text such as "5,993" to whole numbers; text that isn't a number becomes missing.

    Int64 (capital I) is the pandas integer type that allows missing values.
    """
    out = df.copy()
    for col in NUMERIC_COLUMNS:
        text = out[col].astype("string").str.replace(",", "")
        numbers = pd.to_numeric(text, errors="coerce")  # "coerce": unreadable -> missing
        unreadable = int((numbers.isna() & text.notna()).sum())
        if unreadable:
            log.warning("%s: %d unreadable value(s) set to missing", col, unreadable)
        out[col] = numbers.astype("Int64")
    return out


def standardize_categories(df: pd.DataFrame) -> pd.DataFrame:
    """Map spelling variants ("SALES", "Travel_Rarely") to one spelling; missing -> "Unknown".

    A value we don't recognise is left as it is, so Phase 2 validation can stop on it.
    """
    out = df.copy()
    for col, allowed in CATEGORIES.items():
        correct = {name.lower(): name for name in allowed}
        key = out[col].str.replace("_", " ").str.lower()
        out[col] = key.map(correct).fillna(out[col]).fillna("Unknown")
    return out


def convert_flags(df: pd.DataFrame) -> pd.DataFrame:
    """Replace the Yes/No columns with 1/0 flags, so the average of a flag is a rate."""
    out = df.copy()
    for old, new in {"attrition": "attrition_flag", "over_time": "overtime_flag"}.items():
        out[new] = out[old].str.lower().map({"yes": 1, "no": 0}).astype("Int64")
        out = out.drop(columns=old)
    return out


# --- Drop rows we cannot use -----------------------------------------------------------

def drop_missing_employee_number(df: pd.DataFrame) -> pd.DataFrame:
    """Without its key, an employee can't be identified or loaded."""
    return df[df["employee_number"].notna()]


def drop_missing_attrition(df: pd.DataFrame) -> pd.DataFrame:
    """Attrition is what we measure. Guessing it would invent the answer."""
    return df[df["attrition_flag"].notna()]


def drop_duplicate_employees(df: pd.DataFrame) -> pd.DataFrame:
    """Keep the first row for each employee_number (the natural key)."""
    return df.drop_duplicates(subset="employee_number", keep="first")


# --- Add columns for analysis ----------------------------------------------------------

def add_labels(df: pd.DataFrame) -> pd.DataFrame:
    """Add a readable column next to each code, e.g. education 3 -> education_label Bachelor."""
    out = df.copy()
    for col, labels in LABELS.items():
        out[f"{col}_label"] = out[col].map(labels).fillna("Unknown")
    return out


def add_income_band(df: pd.DataFrame) -> pd.DataFrame:
    """Split employees into four equal-sized groups (quartiles) by monthly income."""
    out = df.copy()
    bands = pd.qcut(out["monthly_income"].astype("Float64"), q=4,
                    labels=["Q1 (lowest)", "Q2", "Q3", "Q4 (highest)"])
    out["income_band"] = bands.astype("object").fillna("Unknown")
    return out


def add_tenure_band(df: pd.DataFrame) -> pd.DataFrame:
    """Group years at the company into 0-2, 3-5, 6-10 and 11+ years.

    pd.cut includes the right edge: (-1, 2] is 0-2, (2, 5] is 3-5, and so on.
    """
    out = df.copy()
    bands = pd.cut(out["years_at_company"].astype("Float64"),
                   bins=[-1, 2, 5, 10, float("inf")],
                   labels=["0-2 years", "3-5 years", "6-10 years", "11+ years"])
    out["tenure_band"] = bands.astype("object").fillna("Unknown")
    return out


# --- Holidays --------------------------------------------------------------------------

def tidy_holidays(df: pd.DataFrame) -> pd.DataFrame:
    """Keep the columns we need, with a real date type."""
    out = df[["date", "name", "global", "types"]].rename(columns={"name": "holiday_name"})
    out["date"] = pd.to_datetime(out["date"], format="%Y-%m-%d")
    return out


def drop_non_public_holidays(df: pd.DataFrame) -> pd.DataFrame:
    """Keep nationwide public holidays. global=False means only some states observe it."""
    is_public = df["types"].apply(lambda types: "Public" in types)
    return df[df["global"] & is_public].drop(columns=["global", "types"])


def drop_duplicate_dates(df: pd.DataFrame) -> pd.DataFrame:
    """Two holidays can share a date; a calendar needs one row per date."""
    return df.drop_duplicates(subset="date", keep="first")


# --- Run the steps in order ------------------------------------------------------------

# Order matters: text must be trimmed before it is converted, numbers must be converted
# before we look for duplicates (" 7" and "7" are the same employee), and bands are
# worked out last, on the rows we keep.
EMPLOYEE_STEPS = [
    rename_to_snake_case,
    trim_text,
    drop_constant_columns,
    convert_numbers,
    standardize_categories,
    convert_flags,
    drop_missing_employee_number,
    drop_missing_attrition,
    drop_duplicate_employees,
    add_labels,
    add_income_band,
    add_tenure_band,
]
HOLIDAY_STEPS = [tidy_holidays, drop_non_public_holidays, drop_duplicate_dates]


def run_steps(df: pd.DataFrame, steps: list) -> tuple[pd.DataFrame, dict[str, int]]:
    """Run each step in turn and count the rows it removed.

    Returns the clean data and a report such as {"drop_duplicate_employees": 2}. Every
    "drop" step that works on rows is listed even when it removed 0, so you can see it ran.
    """
    dropped = {}
    for step in steps:
        rows_before = len(df)
        df = step(df)
        removed = rows_before - len(df)
        if removed or (step.__name__.startswith("drop_") and step is not drop_constant_columns):
            dropped[step.__name__] = removed
    return df.reset_index(drop=True), dropped


def clean_employees(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    return run_steps(raw, EMPLOYEE_STEPS)


def clean_holidays(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    return run_steps(raw, HOLIDAY_STEPS)


def format_report(name: str, rows_in: int, rows_out: int, dropped: dict[str, int]) -> str:
    lines = [f"{name}: {rows_in} rows in, {rows_out} rows out"]
    lines += [f"  {step:<32}{count:>5} dropped" for step, count in dropped.items()]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean the HR data and the holidays.")
    parser.add_argument("--sample", action="store_true", help="use the 300-row sample")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    raw = load_hr_csv(SAMPLE_CSV if args.sample else RAW_CSV)
    employees, dropped = clean_employees(raw)
    EMPLOYEES_CLEAN_CSV.parent.mkdir(parents=True, exist_ok=True)
    employees.to_csv(EMPLOYEES_CLEAN_CSV, index=False)
    print(format_report("Employees", len(raw), len(employees), dropped))
    print(f"  columns dropped: {', '.join(CONSTANT_COLUMNS)}")
    print(f"  saved to {EMPLOYEES_CLEAN_CSV}")

    raw = fetch_holidays(HOLIDAY_YEAR, HOLIDAY_COUNTRY)
    holidays, dropped = clean_holidays(raw)
    holidays.to_csv(HOLIDAYS_CLEAN_CSV, index=False)
    print(format_report("Holidays", len(raw), len(holidays), dropped))
    print(f"  saved to {HOLIDAYS_CLEAN_CSV}")


if __name__ == "__main__":
    main()
