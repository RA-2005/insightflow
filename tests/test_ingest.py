"""Ingestion tests. The API is faked, so they need no internet and never wait."""

import pytest
import requests

from insightflow import ingest

HOLIDAYS = [{"date": "2026-01-01", "name": "New Year's Day", "global": True, "types": ["Public"]}]


class FakeResponse:
    def __init__(self, status_code, data=None):
        self.status_code = status_code
        self.data = data

    def json(self):
        return self.data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


@pytest.fixture
def fake_api(monkeypatch):
    """Replace requests.get with a queue of prepared answers, and record calls and waits."""
    class Api:
        calls = 0

    api = Api()
    api.answers, api.waits = [], []

    def fake_get(url, timeout):
        api.calls += 1
        answer = api.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(ingest.requests, "get", fake_get)
    monkeypatch.setattr(ingest.time, "sleep", api.waits.append)
    return api


def test_csv_is_read_as_text_without_bom(tmp_path):
    path = tmp_path / "hr.csv"
    path.write_text("Age,MonthlyIncome\n41,\"5,993\"\n", encoding="utf-8-sig")
    df = ingest.load_hr_csv(path)
    assert df.columns.tolist() == ["Age", "MonthlyIncome"]
    assert df.loc[0].tolist() == ["41", "5,993"]


def test_missing_csv_explains_what_to_do(tmp_path):
    with pytest.raises(FileNotFoundError, match="--sample"):
        ingest.load_hr_csv(tmp_path / "nope.csv")


def test_retries_temporary_problems_then_succeeds(fake_api):
    fake_api.answers = [requests.ConnectionError(), FakeResponse(503), FakeResponse(200, HOLIDAYS)]
    assert ingest.get_json_with_retry("http://test") == HOLIDAYS
    assert fake_api.waits == [1, 2]


def test_gives_up_after_the_last_attempt(fake_api):
    fake_api.answers = [requests.Timeout()] * 4
    with pytest.raises(RuntimeError, match="after 4 attempts"):
        ingest.get_json_with_retry("http://test")
    assert fake_api.waits == [1, 2, 4]


def test_does_not_retry_a_404(fake_api):
    fake_api.answers = [FakeResponse(404)]
    with pytest.raises(requests.HTTPError):
        ingest.get_json_with_retry("http://test")
    assert fake_api.calls == 1


def test_second_fetch_uses_the_cache(fake_api, tmp_path):
    fake_api.answers = [FakeResponse(200, HOLIDAYS)]
    first = ingest.fetch_holidays(2026, "US", cache_dir=tmp_path)
    second = ingest.fetch_holidays(2026, "US", cache_dir=tmp_path)
    assert fake_api.calls == 1
    assert first.equals(second)


def test_empty_answer_is_not_cached(fake_api, tmp_path):
    fake_api.answers = [FakeResponse(200, [])]
    with pytest.raises(RuntimeError, match="returned nothing"):
        ingest.fetch_holidays(2026, "US", cache_dir=tmp_path)
    assert list(tmp_path.iterdir()) == []
