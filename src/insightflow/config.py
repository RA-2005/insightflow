"""Project settings, read from the .env file (never hard-code passwords)."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import URL

# Repo root = three levels up from this file: src/insightflow/config.py
ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATA_RAW = ROOT / "data" / "raw"
DATA_SAMPLE = ROOT / "data" / "sample"
DATA_PROCESSED = ROOT / "data" / "processed"
SQL_DIR = ROOT / "sql"

RAW_CSV = DATA_RAW / os.getenv("RAW_CSV", "WA_Fn-UseC_-HR-Employee-Attrition.csv")
SAMPLE_CSV = DATA_SAMPLE / "hr_attrition_sample.csv"
EMPLOYEES_CLEAN_CSV = DATA_PROCESSED / "employees_clean.csv"
HOLIDAYS_CLEAN_CSV = DATA_PROCESSED / "holidays_clean.csv"

# Which public holidays to fetch from the Nager.Date API.
# The HR file has no dates or country, so these are our assumption, not a fact in the data.
HOLIDAY_COUNTRY = os.getenv("HOLIDAY_COUNTRY", "US")
HOLIDAY_YEAR = int(os.getenv("HOLIDAY_YEAR", "2026"))


def database_url(database: str | None = None) -> URL:
    """Build the connection details from .env. The tests pass their own database name.

    URL.create also handles passwords containing symbols such as @, and hides the password
    if the URL is ever printed.
    """
    return URL.create(
        "postgresql+psycopg",
        username=os.getenv("POSTGRES_USER", "insightflow"),
        password=os.getenv("POSTGRES_PASSWORD", ""),
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        database=database or os.getenv("POSTGRES_DB", "insightflow"),
    )
