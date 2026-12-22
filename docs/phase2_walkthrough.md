# Phase 2 walkthrough: validate and load

```
ingest.py -> clean.py -> validate.py -> load.py --> stg_* tables --> star schema
                             |                                        (one transaction)
                             +-- a check fails: stop, load nothing

pipeline.py runs these in order and writes one row to pipeline_runs, even when a run fails
```

| File | Job |
|---|---|
| `src/insightflow/validate.py` | 9 checks. It says yes or no and repairs nothing |
| `sql/schema.sql` | Creates every table |
| `sql/load_star.sql` | Moves rows from staging into the star schema |
| `src/insightflow/load.py` | Runs the load as one transaction |
| `src/insightflow/pipeline.py` | Runs the steps in order and keeps the run log |

## What a star schema is

```
          dim_department   dim_job_role   dim_education
                       \        |        /
                         fact_employee
                       /                 \
          dim_tenure_band           dim_income_band          dim_date (stands alone)
```

- The **fact table** has one row per employee. It holds the numbers we count and average.
- A **dimension table** has one row per label, such as `Sales`. It holds what we group by.
- The fact stores `department_key = 3` instead of the text `Sales`.

Why not one big table?
- Each label is stored once, so correcting a spelling means changing one row.
- A foreign key stops an employee from having a department that doesn't exist.
- Power BI is designed for this shape: a slicer on a dimension filters the fact.

For 1,470 rows, one big table would also be fast enough. We use a star for the clear structure and
because it is how larger warehouses are built.

**Why `dim_date` stands alone:** the HR file has no dates, such as when somebody joined or left.
There is nothing to link, so `dim_date` is only a working-days calendar. Say this openly if asked.

**Why gender, marital status and travel stay in the fact table:** they have 2 to 4 values and no
extra details, so a dimension for each would add joins and no information.

## Why validate before loading

If bad data is loaded first, people may read wrong numbers before anyone notices, and you have to
work out which rows to undo. Checking first means the database keeps the last good load.

| Check | Example of what it catches |
|---|---|
| Columns | A renamed or missing column |
| Row count | A half-downloaded file |
| No nulls in keys | An employee without a number |
| Unique key | The same employee twice |
| Value ranges | Age 5, satisfaction 7 |
| Allowed values | A department called "Catering" |
| Missing share | More than 5% of a column is empty or "Unknown" |
| Tenure logic | More years in the role than at the company |
| Holidays | Two holidays on one date, or the wrong year |

A tenth safeguard is in the database. Foreign keys and `NOT NULL` check that the fact and the
dimensions match (*referential integrity*), because the keys only exist once the data is there.

## The load, step by step

1. `TRUNCATE` empties the staging tables, and pandas `to_sql` fills them with the cleaned rows.
2. `load_star.sql` empties the star and restarts the keys at 1.
3. It fills the dimensions with `SELECT DISTINCT`, before the fact that points at them.
4. It fills the fact by joining each label to its dimension to find the key.
5. `check_totals` compares employees, leavers and total income with what we put in.

**One transaction:** `with engine.begin()` saves everything if all five steps work. If any step
fails, it undoes all of them, including the `TRUNCATE`.

**Idempotent** means running it again gives the same result. We get that from emptying the tables
first (no duplicates), `RESTART IDENTITY` (keys start at 1 again) and `ORDER BY` (each label gets
the same key every time).

**`LEFT JOIN` in step 4:** a plain `JOIN` silently drops an employee whose label has no match. A
`LEFT JOIN` keeps the row with an empty key, which `NOT NULL` rejects. We want the loud failure.

**The run log is saved in its own transaction.** Otherwise a failed load would undo its own log row.

## Try it

```powershell
python -m insightflow.pipeline
docker compose exec db psql -U insightflow -d insightflow -c "SELECT department, COUNT(*) AS employees, ROUND(AVG(attrition_flag) * 100, 1) AS attrition_pct FROM fact_employee JOIN dim_department USING (department_key) GROUP BY department ORDER BY attrition_pct DESC;"
docker compose exec db psql -U insightflow -d insightflow -c "SELECT run_id, status, rows_in, rows_out, checks_passed FROM pipeline_runs ORDER BY run_id;"
```

The first query should show Sales 20.6%, Human Resources 19.0% and Research & Development 13.8%.
Because the flag is 1 or 0, its average is the attrition rate.

The integration tests use a separate database, `insightflow_test`, which they create and delete.
Your loaded data is not touched.

## Interview questions

1. Why validate before loading, and what does the database still check afterwards?
2. What is the difference between a fact table and a dimension table? Why not one big table?
3. What makes your load idempotent, and what happens if it fails halfway through?
