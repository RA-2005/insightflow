"""Ingestion: read the HR CSV and fetch public holidays from the Nager.Date REST API.

This step only collects data. It does not fix anything; that is clean.py's job.

Run:  python -m insightflow.ingest            (full Kaggle file)
      python -m insightflow.ingest --sample   (300-row sample)
"""

import argparse
import json
import logging
import time
from pathlib import Path

import pandas as pd
import requests

from insightflow.config import DATA_RAW, HOLIDAY_COUNTRY, HOLIDAY_YEAR, RAW_CSV, SAMPLE_CSV

log = logging.getLogger(__name__)

API_URL = "https://date.nager.at/api/v3/PublicHolidays/{year}/{country}"
MAX_ATTEMPTS = 4
TIMEOUT_SECONDS = 10


def load_hr_csv(path: Path) -> pd.DataFrame:
    """Read the HR file with every column as text.

    dtype=str stops pandas from guessing types. One bad value such as "5,993" would
    otherwise change how a whole column is read. clean.py converts the types on purpose.
    """
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Download the Kaggle CSV into data/raw/ (see README), "
            "or add --sample to use the small committed sample."
        )
    df = pd.read_csv(path, encoding="utf-8-sig", dtype=str)
    log.info("Read %d rows and %d columns from %s", len(df), df.shape[1], path.name)
    return df


def get_json_with_retry(url: str, attempts: int = MAX_ATTEMPTS) -> list[dict]:
    """GET a URL and return its JSON, retrying problems that may fix themselves.

    Retried: no connection, timeouts, 429 (too many requests) and 5xx (server errors).
    Not retried: other 4xx errors such as 404, because the same request would fail again.
    Waits 1, 2, then 4 seconds between tries (exponential backoff).
    """
    for attempt in range(1, attempts + 1):
        try:
            response = requests.get(url, timeout=TIMEOUT_SECONDS)
            if response.status_code != 429 and response.status_code < 500:
                response.raise_for_status()  # raises HTTPError for the other 4xx codes
                return response.json()
            problem = f"HTTP {response.status_code}"
        except (requests.ConnectionError, requests.Timeout) as error:
            problem = type(error).__name__

        if attempt < attempts:
            wait = 2 ** (attempt - 1)
            log.warning("Attempt %d/%d failed (%s), retrying in %ds",
                        attempt, attempts, problem, wait)
            time.sleep(wait)

    raise RuntimeError(f"Gave up on {url} after {attempts} attempts. Last problem: {problem}")


def fetch_holidays(year: int, country: str, cache_dir: Path = DATA_RAW) -> pd.DataFrame:
    """Return one year of public holidays, from the local cache if we already have them.

    The first call saves the API's answer unchanged as JSON. Later calls read that file,
    so re-runs are fast, work offline and always see the same data.
    To force a fresh download, delete the JSON file.
    """
    cache_file = cache_dir / f"holidays_{country}_{year}.json"
    if cache_file.exists():
        log.info("Using cached holidays from %s", cache_file.name)
        records = json.loads(cache_file.read_text(encoding="utf-8"))
    else:
        records = get_json_with_retry(API_URL.format(year=year, country=country))
        if not records:  # do not cache an empty answer, or we would reuse it forever
            raise RuntimeError(f"The holiday API returned nothing for {country} {year}")
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
        log.info("Fetched %d holidays and cached them in %s", len(records), cache_file.name)
    return pd.DataFrame(records)


def main() -> None:
    parser = argparse.ArgumentParser(description="Read the HR CSV and fetch public holidays.")
    parser.add_argument("--sample", action="store_true", help="use the 300-row sample")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    employees = load_hr_csv(SAMPLE_CSV if args.sample else RAW_CSV)
    holidays = fetch_holidays(HOLIDAY_YEAR, HOLIDAY_COUNTRY)
    print(f"Employees: {len(employees)} rows")
    print(f"Holidays:  {len(holidays)} rows ({HOLIDAY_COUNTRY} {HOLIDAY_YEAR})")


if __name__ == "__main__":
    main()
