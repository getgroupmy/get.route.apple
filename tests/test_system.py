"""Update from the console and the changelog, against a throwaway git remote.

    python -m pytest -q tests/test_system.py
"""
import subprocess

import pytest

from app import system
from tests.conftest import ADMIN


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    remote, work, dev = tmp_path / "remote.git", tmp_path / "work", tmp_path / "dev"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    subprocess.run(["git", "clone", "-q", str(remote), str(dev)], check=True)
    git(dev, "config", "user.email", "t@example.com")
    git(dev, "config", "user.name", "t")
    (dev / "app").mkdir()
    (dev / "app" / "__init__.py").write_text("")
    (dev / "app" / "main.py").write_text("OK = 1\n")
    (dev / "requirements.txt").write_text("")
    git(dev, "add", ".")
    git(dev, "commit", "-qm", "first")
    git(dev, "push", "-q", "-u", "origin", "main")
    subprocess.run(["git", "clone", "-q", str(remote), str(work)], check=True)
    monkeypatch.setattr(system, "ROOT", work)
    monkeypatch.setattr(system, "_log_path", lambda: tmp_path / "changelog.jsonl")
    restarts = []
    monkeypatch.setattr(system, "restart_soon", lambda *a: restarts.append(1))

    def push(subject, main="OK = 2\n", body=""):
        (dev / "app" / "main.py").write_text(main)
        git(dev, "commit", "-qam", subject + ("\n\n" + body if body else ""))
        git(dev, "push", "-q")
    return work, push, restarts


def test_check_lists_waiting_changes(repo, env):
    work, push, _ = repo
    assert system.check()["updatable"] is False
    push("Stress test on Try it", body="Many lookups at once.\n\nCo-Authored-By: x")
    s = system.check()
    assert s["updatable"] and [c["subject"] for c in s["waiting"]] == ["Stress test on Try it"]
    assert s["waiting"][0]["details"] == "Many lookups at once."


def test_update_fast_forwards_logs_and_restarts(repo, env):
    c, _ = env
    work, push, restarts = repo
    system.note_startup()
    push("New feature")
    r = c.post("/admin/api/system/update", headers=ADMIN)
    assert r.status_code == 200, r.text
    assert (work / "app" / "main.py").read_text() == "OK = 2\n" and restarts == [1]
    log = c.get("/admin/api/changelog", headers=ADMIN).json()["entries"]
    assert log[0]["status"] == "updated" and log[0]["how"] == "console"
    assert log[0]["changes"][0]["subject"] == "New feature"
    assert system.note_startup() is None, "the restart does not log it twice"
    assert c.get("/admin/api/audit", headers=ADMIN).json()[0]["action"] == "system.updated"


def test_a_broken_version_rolls_back(repo, env):
    c, _ = env
    work, push, restarts = repo
    before = git(work, "rev-parse", "HEAD")
    push("Broken", main="raise SystemExit(1)\n")
    r = c.post("/admin/api/system/update", headers=ADMIN)
    assert r.status_code == 409 and "rolled back" in r.json()["detail"]
    assert git(work, "rev-parse", "HEAD") == before and not restarts
    assert system.changelog()[0]["status"] == "failed"


def test_local_changes_block_an_update(repo, env):
    work, push, _ = repo
    (work / "app" / "main.py").write_text("OK = 99\n")
    push("Upstream change")
    s = system.check()
    assert not s["updatable"] and "local changes" in s["reason"]


def test_a_terminal_update_is_recorded(repo, env):
    work, push, _ = repo
    system.note_startup()
    push("Pulled by hand")
    git(work, "pull", "-q")
    e = system.note_startup()
    assert e["how"] == "updated outside the console" and e["changes"][0]["subject"] == "Pulled by hand"


def test_only_owners_and_admins_update(repo, env):
    c, _ = env
    c.post("/admin/api/admins", json={"username": "dev", "password": "a-long-password", "role": "developer"},
           headers=ADMIN)
    c.post("/admin/session/login", json={"username": "dev", "password": "a-long-password"})
    assert c.get("/admin/api/changelog").status_code == 200, "everyone signed in sees the changelog"
    assert c.get("/admin/api/system").status_code == 403
    assert c.post("/admin/api/system/update").status_code == 403
