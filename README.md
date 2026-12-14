# InsightFlow

End-to-end HR attrition analytics pipeline: CSV + REST API ingestion → cleaning →
validation → PostgreSQL star schema → hand-written SQL analysis → Power BI dashboard.

**Status:** In progress (Phase 0: setup and EDA).

**Dataset:** [IBM HR Analytics Employee Attrition & Performance](https://www.kaggle.com/datasets/pavansubhasht/ibm-hr-analytics-attrition-dataset) (Kaggle).
The full file is not committed; `data/sample/` holds a 300-row stratified sample.

## Setup (Windows, PowerShell)

```powershell
python -m venv .venv                 # create a virtual environment
.\.venv\Scripts\Activate.ps1         # activate it
pip install -r requirements.txt      # install libraries
pip install -e .                     # make "import insightflow" work
Copy-Item .env.example .env          # then edit the password in .env
docker compose up -d                 # start PostgreSQL 16
```

Download the CSV from Kaggle into `data/raw/`, then:

```powershell
python -m insightflow.make_sample    # writes data/sample/hr_attrition_sample.csv
pytest                               # run tests
```

Open `notebooks/01_eda.ipynb` and run all cells. Data problems: `docs/data_problems.md`.
