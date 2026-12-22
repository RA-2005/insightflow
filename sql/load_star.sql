-- Rebuild the star schema from staging. load.py runs this inside one transaction.

-- 1. Empty the star. RESTART IDENTITY starts the keys at 1 again, so loading the same
--    data twice gives the same keys as well as the same rows.
TRUNCATE fact_employee, dim_department, dim_job_role, dim_education,
         dim_tenure_band, dim_income_band, dim_date
RESTART IDENTITY;

-- 2. Fill the dimensions first, because the fact table points at them.
--    ORDER BY decides which label gets key 1, 2, 3 and so on.
INSERT INTO dim_department (department)
SELECT DISTINCT department
FROM stg_employee
ORDER BY department;

INSERT INTO dim_job_role (job_role)
SELECT DISTINCT job_role
FROM stg_employee
ORDER BY job_role;

INSERT INTO dim_education (education_level, education_label, education_field)
SELECT DISTINCT education, education_label, education_field
FROM stg_employee
ORDER BY education, education_field;

-- Sorted as text, '11+ years' would come before '3-5 years'. Sorting each band by its
-- smallest value puts the bands in their real order.
INSERT INTO dim_tenure_band (tenure_band)
SELECT tenure_band
FROM stg_employee
GROUP BY tenure_band
ORDER BY MIN(years_at_company) NULLS LAST;

INSERT INTO dim_income_band (income_band)
SELECT income_band
FROM stg_employee
GROUP BY income_band
ORDER BY MIN(monthly_income) NULLS LAST;

-- 3. Build the calendar: every day of the holiday year, marked with its holiday if any.
INSERT INTO dim_date (date_key, date, year, quarter, month, month_name, day_name,
                      is_weekend, holiday_name, is_working_day)
WITH bounds AS (
    SELECT date_trunc('year', MIN(date)::timestamp)                       AS first_day,
           date_trunc('year', MAX(date)::timestamp) + INTERVAL '1 year'
                                                    - INTERVAL '1 day'    AS last_day
    FROM stg_holiday
),
days AS (
    SELECT generate_series(first_day, last_day, INTERVAL '1 day')::date AS date
    FROM bounds
)
SELECT to_char(d.date, 'YYYYMMDD')::integer,
       d.date,
       EXTRACT(YEAR FROM d.date),
       EXTRACT(QUARTER FROM d.date),
       EXTRACT(MONTH FROM d.date),
       to_char(d.date, 'FMMonth'),
       to_char(d.date, 'FMDay'),
       EXTRACT(ISODOW FROM d.date) >= 6,                         -- 6 Saturday, 7 Sunday
       h.holiday_name,
       EXTRACT(ISODOW FROM d.date) < 6 AND h.holiday_name IS NULL
FROM days d
LEFT JOIN stg_holiday h ON h.date = d.date                       -- LEFT keeps ordinary days
ORDER BY d.date;

-- 4. Fill the fact table, swapping each label for its key.
--    LEFT JOIN, not JOIN: if a label had no match, JOIN would silently lose the employee.
--    LEFT JOIN gives an empty key instead, which NOT NULL rejects, so the load stops.
INSERT INTO fact_employee (
    employee_number, department_key, job_role_key, education_key, tenure_band_key,
    income_band_key, gender, marital_status, business_travel, age, distance_from_home,
    job_level, monthly_income, percent_salary_hike, stock_option_level,
    num_companies_worked, total_working_years, training_times_last_year,
    years_at_company, years_in_current_role, years_since_last_promotion,
    years_with_curr_manager, environment_satisfaction, job_involvement,
    job_satisfaction, relationship_satisfaction, performance_rating, work_life_balance,
    overtime_flag, attrition_flag
)
SELECT
    s.employee_number, d.department_key, r.job_role_key, e.education_key, t.tenure_band_key,
    i.income_band_key, s.gender, s.marital_status, s.business_travel, s.age, s.distance_from_home,
    s.job_level, s.monthly_income, s.percent_salary_hike, s.stock_option_level,
    s.num_companies_worked, s.total_working_years, s.training_times_last_year,
    s.years_at_company, s.years_in_current_role, s.years_since_last_promotion,
    s.years_with_curr_manager, s.environment_satisfaction, s.job_involvement,
    s.job_satisfaction, s.relationship_satisfaction, s.performance_rating, s.work_life_balance,
    s.overtime_flag, s.attrition_flag
FROM stg_employee s
LEFT JOIN dim_department  d ON d.department  = s.department
LEFT JOIN dim_job_role    r ON r.job_role    = s.job_role
LEFT JOIN dim_education   e ON e.education_label = s.education_label
                           AND e.education_field = s.education_field
LEFT JOIN dim_tenure_band t ON t.tenure_band = s.tenure_band
LEFT JOIN dim_income_band i ON i.income_band = s.income_band
ORDER BY s.employee_number;
