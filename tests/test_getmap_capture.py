"""Every answer is also sent to get.map (app/getmap_capture.py), unchanged.   python -m pytest -q"""
from app import getmap_capture
from tests.conftest import add_app

Q = "/routes/search?from=3.158,101.712&to=3.134,101.686"


def test_answers_are_captured_unchanged(env, monkeypatch):
    c, _ = env
    sent = []
    monkeypatch.setattr(getmap_capture, "submit", sent.append)
    key = add_app(c)["api_key"]

    r = c.get(Q, headers={"X-Route-Key": key, "X-Client-Ref": "rider-hash"})
    assert r.status_code == 200
    d = c.get("/directions?origin=3.158,101.712&destination=3.134,101.686", headers={"X-Route-Key": key})
    c.get("/health")

    assert [e["endpoint"] for e in sent] == ["routes_search", "routes_search"]
    ev = sent[0]
    assert ev["source"] == "get_route_apple" and ev["client_ref"] == "rider-hash"
    assert ev["request"] == {"from": "3.158,101.712", "to": "3.134,101.686"}
    assert ev["response"] == r.json()
    assert sent[1]["request"]["from"] == "3.158,101.712" and sent[1]["status_code"] == d.status_code


def test_refused_calls_are_not_captured(env, monkeypatch):
    c, _ = env
    sent = []
    monkeypatch.setattr(getmap_capture, "submit", sent.append)
    assert c.get(Q).status_code == 401
    assert sent == []


def test_health_reports_capture_with_a_key(env):
    c, _ = env
    key = add_app(c)["api_key"]
    g = c.get("/health", headers={"X-Route-Key": key}).json()["getmap"]
    assert g["enabled"] is False and "spooled" in g          # GETMAP_URL isn't set in the tests
    assert "getmap" not in c.get("/health").json()
