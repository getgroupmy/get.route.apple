"""The console's stress test, against the fake Apple.   python -m pytest -q tests/test_stress.py"""
import time

from tests.conftest import ADMIN

BASE = {"from": "3.158,101.712", "to": "3.134,101.686"}


def run(c, **kw):
    r = c.post("/admin/api/stress", json={**BASE, **kw}, headers=ADMIN)
    assert r.status_code == 200, r.text
    for _ in range(200):
        s = c.get("/admin/api/stress", headers=ADMIN).json()
        if s["state"] not in ("running", "stopping"):
            return s
        time.sleep(0.05)
    raise AssertionError("the stress test did not finish")


def apple_calls(apple):
    return [r for r in apple.requests if r.url.path == "/v1/directions"]


def test_the_same_trip_asks_apple_once(env):
    c, apple = env
    s = run(c, calls=30, at_once=10, kind="same")
    assert s["state"] == "done" and s["done"] == 30 and s["ok"] == 30
    assert s["apple_calls"] == 1 and len(apple_calls(apple)) == 1
    assert s["by_source"] == {"apple": 1, "cache": 29}
    assert s["ms"]["p50"] is not None and s["per_second"] > 0


def test_a_different_trip_each_call_asks_apple_each_time(env):
    c, apple = env
    s = run(c, calls=12, at_once=4, kind="vary")
    assert s["ok"] == 12 and s["apple_calls"] == 12 and len(apple_calls(apple)) == 12
    destinations = {r.url.params["destination"] for r in apple_calls(apple)}
    assert len(destinations) == 12


def test_the_minute_limit_applies_unless_set_aside(env):
    c, _ = env
    c.put("/admin/api/settings", json={"max_per_minute": 5}, headers=ADMIN)
    s = run(c, calls=8, at_once=8, kind="vary")
    assert s["ok"] == 5 and s["by_status"]["503"] == 3
    from app.guard import guard
    guard._recent.clear()
    s = run(c, calls=8, at_once=8, kind="vary", skip_minute_limit=True)
    assert s["ok"] == 8


def test_the_daily_limit_always_applies(env):
    c, _ = env
    c.put("/admin/api/settings", json={"daily_limit": 3}, headers=ADMIN)
    s = run(c, calls=6, at_once=2, kind="vary", skip_minute_limit=True)
    assert s["ok"] == 3 and s["apple_calls"] == 3


def test_every_call_is_logged_and_counted(env):
    c, _ = env
    run(c, calls=5, at_once=5, kind="vary")
    logs = [x for x in c.get("/admin/api/logs", headers=ADMIN).json() if x["endpoint"] == "stress-test"]
    assert len(logs) == 5 and sum(x["apple_calls"] for x in logs) == 5
    assert c.get("/admin/api/apple", headers=ADMIN).json()["quota"]["calls_today"] == 5
    assert c.get("/admin/api/audit", headers=ADMIN).json()[0]["action"] == "stress.start"


def test_a_place_name_cant_vary(env):
    c, _ = env
    r = c.post("/admin/api/stress", json={"from": "KLCC", "to": "Beranang", "calls": 3, "kind": "vary"}, headers=ADMIN)
    assert r.status_code == 422 and "lat,lng" in r.json()["detail"]


def test_limits_and_roles(env):
    c, _ = env
    assert c.post("/admin/api/stress", json={**BASE, "calls": 501}, headers=ADMIN).status_code == 422
    c.post("/admin/api/admins", json={"username": "dev", "password": "a-long-password", "role": "developer"},
           headers=ADMIN)
    c.post("/admin/session/login", json={"username": "dev", "password": "a-long-password"})
    assert c.post("/admin/api/stress", json={**BASE, "calls": 2}).status_code == 403, "developers can't stress"
    assert c.post("/admin/api/try", json=BASE).status_code == 200, "but can still Try it"
