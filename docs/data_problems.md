# Data problems found in EDA (Phase 0)

Source: IBM HR Analytics Employee Attrition (Kaggle), 1,470 rows × 35 columns.
Evidence for each row is in `notebooks/01_eda.ipynb` (section number in brackets).

| # | Problem | Rule (implemented in Phase 1 / 2) |
|---|---|---|
| 1 | File starts with a UTF-8 BOM (§1) | Always read with `encoding="utf-8-sig"` |
| 2 | CamelCase column names (§1) | Rename to snake_case |
| 3 | `EmployeeCount`, `Over18`, `StandardHours` are constant (§4) | Drop and log |
| 4 | `Attrition`, `OverTime` are "Yes"/"No" text (§5) | Convert to 1/0 flags |
| 5 | Ordinal columns are numeric codes (§6) | Add label columns from the data dictionary |
| 6 | "Human Resources" appears in Department, JobRole and EducationField (§5) | Separate dimensions |
| 7 | `DailyRate`, `HourlyRate`, `MonthlyRate` don't correlate with income (§10) | Staging only; not analysed |
| 8 | `MonthlyIncome` right-skewed, 114 IQR outliers (§8–9) | Keep; add `income_band` |
| 9 | Tenure columns have long tails (§8–9) | Keep; add `tenure_band` |
| 10 | Target imbalanced, 16.1% Yes (§7) | Use rates; stratify samples and splits |
| 11 | No nulls or duplicates in this file (§3) | Still validate: unique `employee_number`, no null keys |
| 12 | Cross-column tenure rules all hold (§11) | Encode as validation checks |

**Honest note for the README and interviews:** this dataset is synthetic (created by IBM data
scientists) and already fairly clean. The real cleaning work is structural (types, codes,
labels, bands) plus validation that would catch bad data in future loads.
