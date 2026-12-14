"""Project settings, read from the .env file (never hard-code passwords)."""

import os
from pathlib import Path

from dotenv import load_dotenv

# Repo root = three levels up from this file: src/insightflow/config.py
ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATA_RAW = ROOT / "data" / "raw"
DATA_SAMPLE = ROOT / "data" / "sample"
DATA_PROCESSED = ROOT / "data" / "processed"

RAW_CSV = DATA_RAW / os.getenv("RAW_CSV", "WA_Fn-UseC_-HR-Employee-Attrition.csv")
SAMPLE_CSV = DATA_SAMPLE / "hr_attrition_sample.csv"


def database_url() -> str:
    """Build the SQLAlchemy connection string from the .env values."""
    user = os.getenv("POSTGRES_USER", "insightflow")
    password = os.getenv("POSTGRES_PASSWORD", "")
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "insightflow")
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{db}"
