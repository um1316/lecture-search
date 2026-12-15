from types import SimpleNamespace

import pytest

from lecture_search import create_app

LECTURES = [
    {"key": "a", "course": "C", "title": "Lecture 3 - Monday group", "cues": [(0, 5, "x"), (5, 3600.5, "y")],
     "chapters": [{"start": 0, "end": 600, "title": "Introduction", "summary": "s"},
                  {"start": 600, "end": 3600.5, "title": "", "summary": ""}]},
    {"key": "b", "course": "C", "title": "Tutorial Week 3 - Thursday group", "cues": [(0, 1, "z"), (1, 1800, "w")],
     "chapters": []},
    {"key": "c", "course": "C", "title": "Office hours - 6.12", "cues": [(0, 900, "q")], "chapters": [],
     "skipped": ["noisy"]},
]
LOCAL = "http://127.0.0.1:8765"


@pytest.fixture
def client():
    return create_app(SimpleNamespace(lectures=LECTURES), 8765).test_client()


def listed(client):
    response = client.get("/api/lectures", base_url=LOCAL)
    assert response.status_code == 200
    return response.get_json()


def lectures(client):
    return {item["key"]: item for item in listed(client)}


def test_lists_every_lecture_with_kind_week_and_length(client):
    items = listed(client)
    assert [item["key"] for item in items] == ["a", "b", "c"]
    a, b, c = items
    assert (a["kind"], a["week"], a["length"]) == ("lecture", 3, 3600.5)
    assert (b["kind"], b["week"], b["length"]) == ("practice", 3, 1800)
    assert c["week"] is None
    assert (a["course"], a["title"]) == ("C", "Lecture 3 - Monday group")


def test_only_titled_chapters_are_sent(client):
    items = lectures(client)
    assert items["a"]["chapters"] == [{"start": 0, "end": 600, "title": "Introduction", "summary": "s"}]
    assert items["b"]["chapters"] == []


def test_bad_recordings_are_listed_and_flagged(client):
    items = lectures(client)
    assert items["c"]["skipped"] is True
    assert items["a"]["skipped"] is False


def test_other_hosts_are_refused(client):
    assert client.get("/api/lectures", base_url="http://evil.example:8765").status_code == 403
