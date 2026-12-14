"""Create a small, reproducible sample of the raw CSV for tests and CI.

Run:  python -m insightflow.make_sample
"""

import pandas as pd

from insightflow.config import RAW_CSV, SAMPLE_CSV

SAMPLE_SIZE = 300
SEED = 42  # fixed seed -> the same rows every time (reproducible)


def stratified_sample(df: pd.DataFrame, n: int, target: str, seed: int = SEED) -> pd.DataFrame:
    """Take n rows while keeping the same Yes/No mix of `target` as the full data.

    groupby(target) splits the rows into "Yes" and "No" groups; each group is sampled
    with the same fraction, so a 16% attrition rate stays about 16% in the sample.
    """
    frac = n / len(df)
    return (
        df.groupby(target, group_keys=False)
        .sample(frac=frac, random_state=seed)
        .sort_index()
    )


def main() -> None:
    # The Kaggle file starts with an invisible BOM. utf-8-sig removes it, so the first
    # column is always "Age" (pandas often does this anyway; we make it explicit).
    df = pd.read_csv(RAW_CSV, encoding="utf-8-sig")
    sample = stratified_sample(df, SAMPLE_SIZE, target="Attrition")
    SAMPLE_CSV.parent.mkdir(parents=True, exist_ok=True)
    sample.to_csv(SAMPLE_CSV, index=False)
    print(f"Read {len(df)} rows from {RAW_CSV.name}")
    print(f"Wrote {len(sample)} rows to {SAMPLE_CSV}")
    print("Attrition share, full vs sample:")
    print(pd.DataFrame({
        "full": df["Attrition"].value_counts(normalize=True).round(3),
        "sample": sample["Attrition"].value_counts(normalize=True).round(3),
    }))


if __name__ == "__main__":
    main()
