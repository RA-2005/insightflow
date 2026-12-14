import pandas as pd

from insightflow.make_sample import stratified_sample


def make_df() -> pd.DataFrame:
    # 100 rows: 20 "Yes" and 80 "No" -> 20% attrition
    return pd.DataFrame({"id": range(100), "Attrition": ["Yes"] * 20 + ["No"] * 80})


def test_sample_size_and_class_mix():
    sample = stratified_sample(make_df(), n=50, target="Attrition")
    assert len(sample) == 50
    assert (sample["Attrition"] == "Yes").sum() == 10  # still 20%


def test_sample_is_reproducible():
    a = stratified_sample(make_df(), n=50, target="Attrition", seed=1)
    b = stratified_sample(make_df(), n=50, target="Attrition", seed=1)
    assert a["id"].tolist() == b["id"].tolist()
