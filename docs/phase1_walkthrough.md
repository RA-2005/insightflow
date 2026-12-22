# Phase 1 walkthrough: ingest and clean

```
Kaggle CSV -----> load_hr_csv ----> clean_employees --> data/processed/employees_clean.csv
Nager.Date API -> fetch_holidays -> clean_holidays ---> data/processed/holidays_clean.csv
```

`ingest.py` collects data and changes nothing. `clean.py` changes data and collects nothing.
When something looks wrong, that split tells you which file to open.

## ingest.py

**`load_hr_csv`** reads every column as text (`dtype=str`). If pandas guessed types, one bad
value such as `"5,993"` would silently turn a whole number column into text. We convert types
ourselves in `clean.py`, where the rule is visible and tested.

**`get_json_with_retry`** asks the API for data and expects it to fail sometimes.
- Temporary problems (no connection, timeout, 429, 5xx) are tried up to 4 times.
- The waits double: 1, 2, then 4 seconds. This is *exponential backoff*, and it gives a
  struggling server time to recover.
- A 404 is not retried, because the same wrong request would fail again.

**`fetch_holidays`** saves the API's answer unchanged in `data/raw/holidays_US_2026.json`. The next
run reads that file, so it is fast, works offline and gives the same data. Delete the file to
download again.

The HR data has no dates or country. **US and 2026 are our assumption**, set in `config.py`, and
you can change them in `.env`.

## clean.py

Every rule is a **pure function**: a DataFrame goes in, a new one comes out, and the input isn't
changed. So a test needs only a four-row table, with no files or database.

| Function | pandas idea to know |
|---|---|
| `rename_to_snake_case` | The regex `(?<!^)(?=[A-Z])` means "the spot before a capital, but not at the start" |
| `trim_text` | `.str.strip()` works on a whole column at once |
| `drop_constant_columns` | Removes columns, not rows |
| `convert_numbers` | `errors="coerce"` turns unreadable text into missing; `Int64` allows missing values |
| `standardize_categories` | `.map(dict)` looks up each value; `.fillna(...)` handles the ones not found |
| `convert_flags` | With 1/0, `mean()` of the column is the attrition rate |
| `drop_missing_*` | `df[condition]` keeps only the rows where the condition is true |
| `drop_duplicate_employees` | `subset=` says which column identifies a row |
| `add_labels` | The code stays (for sorting) and the label is added (for reading) |
| `add_income_band` | `qcut` makes groups with equal **numbers of people** |
| `add_tenure_band` | `cut` makes groups at **edges we choose** |

**`run_steps`** runs the functions in list order. It compares the row count before and after each
one, and that is the whole drop report.

**Order matters.** For example, `" 7"` and `"7"` are only recognised as the same employee after
the numbers are converted, so duplicates are checked after that.

## What to expect

The Kaggle file gives **1470 rows in, 1470 rows out, 0 dropped**. That is correct: the dataset is
synthetic and has no missing or repeated rows. The tests prove the rules work by feeding them
broken rows.

The holiday API gives **17 rows in, 10 rows out, 7 dropped** for US 2026. The dropped rows are
days that only some states observe, plus Columbus Day, which the API marks nationwide only as a
bank holiday.

The income bands are quartiles of whichever file you clean, so the sample and the full file have
slightly different cut-off points.

## Interview questions

1. Why should cleaning functions be pure, and how did that help you test them?
2. Which API errors do you retry, which do you not, and why does the wait double each time?
3. Why drop a row with missing `attrition`, but only mark a missing `department` as "Unknown"?
