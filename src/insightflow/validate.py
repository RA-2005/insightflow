"""Validation: stop bad data before it reaches the database.

clean.py repairs what it can. validate.py repairs nothing: it only says yes or no.
Each check returns a list of problems, and an empty list means it passed. validate() runs
every check, then raises one error listing everything that is wrong, so you can fix it all
in one go instead of one problem per run.
"""

import logging

import pandas as pd

from insightflow.clean import CATEGORIES, LABELS, NUMERIC_COLUMNS

log = logging.getLogger(__name__)

# (lowest, highest) number of employees we accept from each file.
EXPECTED_ROWS = {"full": (1400, 1550), "sample": (270, 330)}

# A few gaps are normal. More than 5% missing means something is wrong with the file.
MAX_MISSING_SHARE = 0.05

# Text columns and every value they may hold. "Unknown" is what clean.py writes for a gap.
ALLOWED_VALUES = {
    **CATEGORIES,
    **{f"{col}_label": list(labels.values()) for col, labels in LABELS.items()},
    "income_band": ["Q1 (lowest)", "Q2", "Q3", "Q4 (highest)"],
    "tenure_band": ["0-2 years", "3-5 years", "6-10 years", "11+ years"],
}

# (lowest, highest) sensible value. These are wider than today's data on purpose: a new
# employee with an income of 25,000 is fine, one with an income of -5 is not.
VALUE_RANGES = {
    "age": (18, 70),
    "monthly_income": (1, 100_000),
    "distance_from_home": (0, 200),
    "percent_salary_hike": (0, 100),
    "num_companies_worked": (0, 50),
    "training_times_last_year": (0, 50),
    "job_level": (1, 5),
    "stock_option_level": (0, 3),
    "total_working_years": (0, 55),
    "years_at_company": (0, 55),
    "years_in_current_role": (0, 55),
    "years_since_last_promotion": (0, 55),
    "years_with_curr_manager": (0, 55),
    "attrition_flag": (0, 1),
    "overtime_flag": (0, 1),
    **{col: (min(labels), max(labels)) for col, labels in LABELS.items()},
}

# The first column can never be larger than the second.
NOT_MORE_THAN = [
    ("years_in_current_role", "years_at_company"),
    ("years_with_curr_manager", "years_at_company"),
    ("years_since_last_promotion", "years_at_company"),
    ("years_at_company", "total_working_years"),
]

KEY_COLUMNS = ["employee_number", "attrition_flag", *ALLOWED_VALUES]
EMPLOYEE_COLUMNS = sorted({*NUMERIC_COLUMNS, "overtime_flag", *KEY_COLUMNS})


class ValidationError(Exception):
    """The data failed at least one check, so nothing may be loaded."""


# --- Employee checks -------------------------------------------------------------------

def check_columns(df: pd.DataFrame) -> list[str]:
    """Every expected column is present and there are no extra ones."""
    missing = sorted(set(EMPLOYEE_COLUMNS) - set(df.columns))
    extra = sorted(set(df.columns) - set(EMPLOYEE_COLUMNS))
    return [f"missing column: {col}" for col in missing] + [
        f"unexpected column: {col}" for col in extra]


def check_row_count(df: pd.DataFrame, expected: tuple[int, int]) -> list[str]:
    """Catches a half-downloaded file, or cleaning that dropped far too many rows."""
    low, high = expected
    return [] if low <= len(df) <= high else [f"{len(df)} rows, expected {low} to {high}"]


def check_no_nulls_in_keys(df: pd.DataFrame) -> list[str]:
    """The primary key, the target and every column that becomes a label must be filled."""
    nulls = df[KEY_COLUMNS].isna().sum()
    return [f"{col}: {count} empty value(s)" for col, count in nulls[nulls > 0].items()]


def check_unique_key(df: pd.DataFrame) -> list[str]:
    """One row per employee."""
    repeated = df.loc[df["employee_number"].duplicated(), "employee_number"].unique()
    return [f"employee_number repeated: {_examples(repeated)}"] if len(repeated) else []


def check_value_ranges(df: pd.DataFrame) -> list[str]:
    """Numbers are sensible. Gaps are skipped here; check_missing_share counts them."""
    problems = []
    for col, (low, high) in VALUE_RANGES.items():
        values = df[col].dropna()
        bad = values[~values.between(low, high)]
        if len(bad):
            problems.append(f"{col}: {len(bad)} value(s) outside {low} to {high}, "
                            f"such as {_examples(bad.unique())}")
    return problems


def check_allowed_values(df: pd.DataFrame) -> list[str]:
    """Categories hold only values we know, for example no department called "Catering"."""
    problems = []
    for col, allowed in ALLOWED_VALUES.items():
        unknown = set(df[col].dropna()) - {*allowed, "Unknown"}
        if unknown:
            problems.append(f"{col}: unrecognised value(s) {_examples(sorted(unknown))}")
    return problems


def check_missing_share(df: pd.DataFrame) -> list[str]:
    """No column is mostly gaps. "Unknown" counts as a gap."""
    share = (df.isna() | (df == "Unknown").fillna(False)).mean()
    return [f"{col}: {part:.0%} missing, limit is {MAX_MISSING_SHARE:.0%}"
            for col, part in share[share > MAX_MISSING_SHARE].items()]


def check_tenure_logic(df: pd.DataFrame) -> list[str]:
    """Nobody has spent longer in their role than at the company, and so on."""
    problems = []
    for smaller, larger in NOT_MORE_THAN:
        broken = int((df[smaller] > df[larger]).sum())
        if broken:
            problems.append(f"{broken} row(s) where {smaller} is more than {larger}")
    return problems


# --- Holiday check ---------------------------------------------------------------------

def check_holidays(df: pd.DataFrame, year: int) -> list[str]:
    """The calendar needs named holidays, one per date, all in the year we asked for."""
    if df.empty:
        return ["no holidays"]
    problems = []
    if df.isna().any(axis=None):
        problems.append("empty date or name")
    if df["date"].duplicated().any():
        problems.append("two holidays on the same date")
    if (df["date"].dropna().dt.year != year).any():
        problems.append(f"a date outside {year}")
    return problems


# --- Run them all ----------------------------------------------------------------------

def validate(employees: pd.DataFrame, holidays: pd.DataFrame,
             expected_rows: tuple[int, int], holiday_year: int) -> int:
    """Run every check. Return how many passed, or raise ValidationError listing all problems."""
    problems = check_columns(employees)
    if problems:  # the other checks would crash on a missing column, so stop here
        raise ValidationError(_message({"columns": problems}))

    results = {
        "columns": problems,
        "row count": check_row_count(employees, expected_rows),
        "no nulls in keys": check_no_nulls_in_keys(employees),
        "unique key": check_unique_key(employees),
        "value ranges": check_value_ranges(employees),
        "allowed values": check_allowed_values(employees),
        "missing share": check_missing_share(employees),
        "tenure logic": check_tenure_logic(employees),
        "holidays": check_holidays(holidays, holiday_year),
    }
    failed = {name: found for name, found in results.items() if found}
    if failed:
        raise ValidationError(_message(failed))
    log.info("All %d checks passed", len(results))
    return len(results)


def _message(failed: dict[str, list[str]]) -> str:
    lines = [f"{len(failed)} check(s) failed, so nothing was loaded:"]
    lines += [f"  [{name}] {problem}" for name, found in failed.items() for problem in found]
    return "\n".join(lines)


def _examples(values) -> str:
    """The first three values, so an error about 1,000 rows stays readable."""
    return ", ".join(str(value) for value in list(values)[:3])
