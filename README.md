# InsightFlow

End-to-end HR attrition analytics pipeline: CSV + REST API ingestion → cleaning →
validation → PostgreSQL star schema → hand-written SQL analysis → Power BI dashboard.

**Status:** In progress (Phase 2 done: validation and the PostgreSQL star schema).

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

Fetch the holidays and clean the data (add `--sample` to use the 300-row sample):

```powershell
python -m insightflow.ingest         # reads the CSV, fetches and caches the holidays
python -m insightflow.clean          # writes data/processed/*.csv and prints a drop report
```

Run everything and load PostgreSQL (`docker compose ps` must show `insightflow-db` as healthy):

```powershell
python -m insightflow.pipeline       # ingest, clean, validate, load; safe to run again
```

With `--sample` it loads the 300-row sample into the same tables, replacing the full data.

How the code works: `docs/phase1_walkthrough.md` and `docs/phase2_walkthrough.md`.

Open `notebooks/01_eda.ipynb` and run all cells. Data problems: `docs/data_problems.md`.
