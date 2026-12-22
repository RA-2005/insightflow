-- Every table InsightFlow uses. Safe to run again: existing tables are left alone.
--
--   stg_*          staging: the cleaned rows, exactly as Python produced them
--   dim_*, fact_*  the star schema that the analysis and Power BI read
--   pipeline_runs  one row per pipeline run, kept forever
--
-- IF NOT EXISTS also means that editing a table here won't change one that already
-- exists. While developing, reset with:  docker compose down -v ; docker compose up -d


-- ---------- Staging ---------------------------------------------------------------------
-- No keys or rules here on purpose: staging is only a landing area.

CREATE TABLE IF NOT EXISTS stg_employee (
    employee_number                 INTEGER,
    age                             INTEGER,
    gender                          TEXT,
    marital_status                  TEXT,
    business_travel                 TEXT,
    department                      TEXT,
    job_role                        TEXT,
    job_level                       INTEGER,
    education                       INTEGER,
    education_label                 TEXT,
    education_field                 TEXT,
    distance_from_home              INTEGER,
    daily_rate                      INTEGER,   -- the three *_rate columns stop here:
    hourly_rate                     INTEGER,   -- they don't relate to income (see
    monthly_rate                    INTEGER,   -- docs/data_problems.md, problem 7)
    monthly_income                  INTEGER,
    income_band                     TEXT,
    percent_salary_hike             INTEGER,
    stock_option_level              INTEGER,
    num_companies_worked            INTEGER,
    total_working_years             INTEGER,
    training_times_last_year        INTEGER,
    years_at_company                INTEGER,
    tenure_band                     TEXT,
    years_in_current_role           INTEGER,
    years_since_last_promotion      INTEGER,
    years_with_curr_manager         INTEGER,
    environment_satisfaction        INTEGER,
    environment_satisfaction_label  TEXT,
    job_involvement                 INTEGER,
    job_involvement_label           TEXT,
    job_satisfaction                INTEGER,
    job_satisfaction_label          TEXT,
    relationship_satisfaction       INTEGER,
    relationship_satisfaction_label TEXT,
    performance_rating              INTEGER,
    performance_rating_label        TEXT,
    work_life_balance               INTEGER,
    work_life_balance_label         TEXT,
    overtime_flag                   INTEGER,
    attrition_flag                  INTEGER
);

CREATE TABLE IF NOT EXISTS stg_holiday (
    date         DATE,
    holiday_name TEXT
);


-- ---------- Dimensions: the labels we group and filter by -------------------------------
-- Each *_key is a small number the database makes up (a "surrogate key").
-- UNIQUE stops a label from appearing twice, which would double-count employees in joins.

CREATE TABLE IF NOT EXISTS dim_department (
    department_key INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    department     TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS dim_job_role (
    job_role_key INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_role     TEXT NOT NULL UNIQUE
);

-- One row per combination that occurs, such as (Bachelor, Medical).
CREATE TABLE IF NOT EXISTS dim_education (
    education_key   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    education_level INTEGER,                   -- 1 to 5; empty when the label is Unknown
    education_label TEXT NOT NULL,
    education_field TEXT NOT NULL,
    UNIQUE (education_label, education_field)
);

-- Band keys are numbered from the lowest band up, so sorting by key gives the right order.
CREATE TABLE IF NOT EXISTS dim_tenure_band (
    tenure_band_key INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenure_band     TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS dim_income_band (
    income_band_key INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    income_band     TEXT NOT NULL UNIQUE
);

-- The working-days calendar. It is NOT linked to fact_employee, because the HR file has
-- no dates to link on.
CREATE TABLE IF NOT EXISTS dim_date (
    date_key       INTEGER PRIMARY KEY,        -- 2026-01-31 becomes 20260131
    date           DATE NOT NULL UNIQUE,
    year           INTEGER NOT NULL,
    quarter        INTEGER NOT NULL,
    month          INTEGER NOT NULL,
    month_name     TEXT NOT NULL,
    day_name       TEXT NOT NULL,
    is_weekend     BOOLEAN NOT NULL,
    holiday_name   TEXT,                       -- empty on days that aren't holidays
    is_working_day BOOLEAN NOT NULL            -- not a weekend and not a holiday
);


-- ---------- Fact: one row per employee --------------------------------------------------
-- REFERENCES is a foreign key: the database refuses an employee whose department_key
-- doesn't exist in dim_department.

CREATE TABLE IF NOT EXISTS fact_employee (
    employee_number            INTEGER PRIMARY KEY,
    department_key             INTEGER NOT NULL REFERENCES dim_department,
    job_role_key               INTEGER NOT NULL REFERENCES dim_job_role,
    education_key              INTEGER NOT NULL REFERENCES dim_education,
    tenure_band_key            INTEGER NOT NULL REFERENCES dim_tenure_band,
    income_band_key            INTEGER NOT NULL REFERENCES dim_income_band,

    -- Short descriptions with 2 to 4 values each; a dimension per column would only add joins
    gender                     TEXT NOT NULL,
    marital_status             TEXT NOT NULL,
    business_travel            TEXT NOT NULL,

    -- Numbers to sum and average
    age                        INTEGER,
    distance_from_home         INTEGER,
    job_level                  INTEGER,
    monthly_income             INTEGER,
    percent_salary_hike        INTEGER,
    stock_option_level         INTEGER,
    num_companies_worked       INTEGER,
    total_working_years        INTEGER,
    training_times_last_year   INTEGER,
    years_at_company           INTEGER,
    years_in_current_role      INTEGER,
    years_since_last_promotion INTEGER,
    years_with_curr_manager    INTEGER,
    environment_satisfaction   INTEGER,        -- scores: 1 is lowest, 4 is highest
    job_involvement            INTEGER,
    job_satisfaction           INTEGER,
    relationship_satisfaction  INTEGER,
    performance_rating         INTEGER,
    work_life_balance          INTEGER,
    overtime_flag              INTEGER CHECK (overtime_flag IN (0, 1)),
    attrition_flag             INTEGER NOT NULL CHECK (attrition_flag IN (0, 1))
);

-- PostgreSQL indexes primary keys by itself, but not foreign keys.
CREATE INDEX IF NOT EXISTS ix_fact_department  ON fact_employee (department_key);
CREATE INDEX IF NOT EXISTS ix_fact_job_role    ON fact_employee (job_role_key);
CREATE INDEX IF NOT EXISTS ix_fact_education   ON fact_employee (education_key);
CREATE INDEX IF NOT EXISTS ix_fact_tenure_band ON fact_employee (tenure_band_key);
CREATE INDEX IF NOT EXISTS ix_fact_income_band ON fact_employee (income_band_key);


-- ---------- Run log ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id        INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_file   TEXT NOT NULL,               -- shows whether it was the sample or full file
    started_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at   TIMESTAMPTZ,
    status        TEXT NOT NULL DEFAULT 'running'
                  CHECK (status IN ('running', 'success', 'failed')),
    rows_in       INTEGER,                     -- employees read from the CSV
    rows_out      INTEGER,                     -- employees loaded into fact_employee
    rows_dropped  JSONB,                       -- rows removed by each cleaning rule
    checks_passed INTEGER,
    error         TEXT
);
