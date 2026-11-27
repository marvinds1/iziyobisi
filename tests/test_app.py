import threading
import time
from contextlib import contextmanager
from datetime import date

import pytest

from app import create_app
from iziyobisi.rating import fuzzy_rating
from iziyobisi.recommendations import Ranker, read_rows

TOKEN = "test-admin-token"


class FakeRepo:
    def __init__(self):
        self._lock = threading.Lock()

    def drugs(self, disease):
        return [("Panadol Extra", "Rp 10.000"), ("Panadol Cold", "Rp 12.000"), ("Bodrex", "Rp 5.000")]

    @contextmanager
    def refresh_lock(self):
        acquired = self._lock.acquire(blocking=False)
        try:
            yield acquired
        finally:
            if acquired:
                self._lock.release()


class FakeTwitter:
    def __init__(self, delay=0.0):
        self.delay = delay

    def count(self, term, day):
        time.sleep(self.delay)
        return {"panadol": 80, "bodrex": 10}.get(term.lower(), 0)


class FakeTrends:
    def interest(self, term, today):
        return 50.0


@pytest.fixture
def make_client(tmp_path):
    def _make(delay=0.0):
        (tmp_path / "asma.csv").write_text("0,Neo Napacin,Rp 2.300,86.2\n1,Asthma Soho,Rp 1.700,33.2\n")
        (tmp_path / "rekomendasiawal.csv").write_text("0,Neo Napacin,Rp 2.300,86.2\n")
        ranker = Ranker(FakeTwitter(delay), FakeTrends())
        app = create_app(
            {"DATA_DIR": str(tmp_path), "ADMIN_TOKEN": TOKEN, "TESTING": True},
            repo=FakeRepo(),
            ranker=ranker,
            today=lambda: date(2026, 11, 27),
        )
        return app.test_client()

    return _make


def test_recommendation_reads_every_row_including_the_first(make_client):
    resp = make_client().post("/recommendation", data={"penyakit": "Asma"})
    body = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "Neo Napacin" in body and "Asthma Soho" in body


@pytest.mark.parametrize("value", ["../app", "token", "asma; DROP TABLE asma", ""])
def test_recommendation_rejects_unknown_disease(make_client, value):
    resp = make_client().post("/recommendation", data={"penyakit": value})
    assert resp.status_code == 400


def test_security_headers(make_client):
    resp = make_client().get("/")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'self'" in resp.headers["Content-Security-Policy"]


@pytest.mark.parametrize("header", [None, "Bearer wrong"])
def test_refresh_requires_admin_token(make_client, header):
    headers = {"Authorization": header} if header else {}
    assert make_client().post("/admin/refresh", headers=headers).status_code == 401


def test_refresh_is_not_a_get_endpoint(make_client):
    assert make_client().get("/admin/refresh").status_code == 405


def test_refresh_ranks_and_dedupes(make_client, tmp_path):
    resp = make_client().post("/admin/refresh", headers={"Authorization": f"Bearer {TOKEN}"})
    assert resp.status_code == 200
    rows = read_rows(tmp_path / "flu.csv")
    names = [r[1] for r in rows]
    assert names[0] == "Panadol Extra"
    assert "Panadol Cold" not in names
    assert [r[0] for r in rows] == [str(i) for i in range(len(rows))]


def test_concurrent_refresh_only_one_wins(make_client):
    client = make_client(delay=0.01)
    results = []

    def call():
        results.append(
            client.post("/admin/refresh", headers={"Authorization": f"Bearer {TOKEN}"}).status_code
        )

    threads = [threading.Thread(target=call) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results).count(200) == 1
    assert results.count(409) == 4


def test_fuzzy_rating_ranges():
    assert fuzzy_rating(90, 90, 90) > fuzzy_rating(10, 10, 10)
    assert 0 <= fuzzy_rating(-50, 500, 50) <= 100


def test_fuzzy_rating_gap_returns_zero_instead_of_crashing():
    assert fuzzy_rating(55, 10, 10) == 0.0
