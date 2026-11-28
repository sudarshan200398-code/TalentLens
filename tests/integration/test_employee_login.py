"""Employee ID sign-in: SQLite directory, Auth Code, Easy Auth number matching, 3-role access, Users API."""

from __future__ import annotations

import importlib
import json
import sqlite3

import pytest

from hr_agent.security import auth as auth_mod
from hr_agent.security.auth import ACCESS_DENIED, AuthService
from hr_agent.security.users_db import ALLOWED_LOGIN_ROLES, UserDirectory

pytestmark = pytest.mark.integration
ADMIN, RECRUITER, MANAGER, EMPLOYEE = "2001001", "2001002", "2001003", "2001004"
ALLOWED = [(ADMIN, "hr_admin"), (RECRUITER, "recruiter"), (MANAGER, "hiring_manager")]


@pytest.fixture
def app_module(settings, monkeypatch):
    monkeypatch.setenv("HR_DEV_AUTH", "false")
    from hr_agent.api import app as module

    return importlib.reload(module)


@pytest.fixture
def c(app_module):
    from fastapi.testclient import TestClient

    return TestClient(app_module.app)


def code_login(c, eid, code="123456"):
    return c.post("/api/auth/login/auth-code", json={"employee_id": eid, "auth_code": code})


def easy(c, eid, pick=None):
    ch = c.post("/api/auth/easy-auth/initiate", json={"employee_id": eid})
    if ch.status_code != 200:
        return ch, None
    body = ch.json()
    number = body["display_number"] if pick is None else pick(body)
    return c.post("/api/auth/easy-auth/verify", json={"challenge_id": body["challenge_id"], "selected_number": number}), body


def bearer(c, eid):
    tok = code_login(c, eid).json()["token"]
    c.cookies.clear()
    return {"Authorization": f"Bearer {tok}"}


def audit(settings):
    path = settings.runtime_dir / "audit.jsonl"
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


# ---------------- directory ----------------
def test_directory_schema_seed_and_hashing(settings, app_module):
    db = sqlite3.connect(settings.users_db_path)
    cols = [r[1] for r in db.execute("PRAGMA table_info(users)")]
    assert cols == ["employee_id", "name", "email", "designation", "role", "demo_auth_code", "is_active", "created_at"]
    rows = {r[0]: r for r in db.execute("SELECT employee_id, name, designation, role, demo_auth_code, is_active FROM users")}
    assert rows[ADMIN][1:4] == ("Priya Nair", "HR Admin", "hr_admin")
    assert rows[RECRUITER][1:4] == ("Arjun Menon", "Talent Acquisition Recruiter", "recruiter")
    assert rows[MANAGER][1:4] == ("Karthik Rao", "Hiring Manager", "hiring_manager")
    assert rows[EMPLOYEE][1:4] == ("Rahul Verma", "Systems Engineer", "employee")
    assert all(r[4].startswith("pbkdf2_sha256$") and "123456" not in r[4] and r[5] == 1 for r in rows.values())
    # seeding again changes nothing (no duplicates, existing edits kept)
    d = UserDirectory(settings.users_db_path)
    d.update(RECRUITER, is_active=False)
    assert d.seed() == 0 and len(d.list()) == 4 and not d.get(RECRUITER).is_active
    assert ALLOWED_LOGIN_ROLES == {"hr_admin", "recruiter", "hiring_manager"}


# ---------------- allowed roles: both methods ----------------
@pytest.mark.parametrize("eid,role", ALLOWED)
def test_allowed_roles_sign_in_with_auth_code(c, eid, role):
    r = code_login(c, eid)
    assert r.status_code == 200 and r.json()["user"]["role"] == role and r.json()["user"]["employee_id"] == eid
    assert c.get("/api/auth/me").json()["role"] == role


@pytest.mark.parametrize("eid,role", ALLOWED)
def test_allowed_roles_sign_in_with_easy_auth(c, eid, role):
    r, ch = easy(c, eid)
    assert 10 <= ch["display_number"] <= 99 and len(set(ch["options"])) == 3 and ch["display_number"] in ch["options"]
    assert all(10 <= n <= 99 for n in ch["options"]) and ch["expires_in"] == 120
    assert r.status_code == 200 and r.json()["user"]["role"] == role
    assert c.get("/api/auth/me").json()["employee_id"] == eid


@pytest.mark.parametrize("eid,role", ALLOWED)
def test_demo_login_for_the_three_demo_ids(c, eid, role):
    r = c.post("/api/auth/demo-login", json={"employee_id": eid})
    assert r.status_code == 200 and r.json()["user"]["role"] == role


# ---------------- blocked employee ----------------
def test_systems_engineer_blocked_everywhere(c, settings):
    r = code_login(c, EMPLOYEE)
    assert r.status_code == 403 and r.json()["detail"] == ACCESS_DENIED
    r, _ = easy(c, EMPLOYEE)
    assert r.status_code == 403 and r.json()["detail"] == ACCESS_DENIED  # no challenge is issued
    assert c.post("/api/auth/demo-login", json={"employee_id": EMPLOYEE}).status_code == 403
    assert "tl_session" not in c.cookies
    denied = [e for e in audit(settings) if e["action"] == "auth.login" and e["outcome"] == "denied" and e["actor"] == EMPLOYEE]
    assert len(denied) == 3 and all(e["details"]["reason"] == "designation_not_authorized" for e in denied)
    assert denied[0]["details"]["designation"] == "Systems Engineer"
    assert not [d for d in c.get("/api/auth/demo-accounts").json()["accounts"] if d["employee_id"] == EMPLOYEE]


# ---------------- unknown ID / wrong code ----------------
def test_unknown_id_inactive_and_wrong_code(c, app_module):
    r = code_login(c, "7777777")
    assert r.status_code == 401 and r.json()["detail"] == "Invalid Employee ID or inactive account"
    assert c.post("/api/auth/easy-auth/initiate", json={"employee_id": "7777777"}).status_code == 401
    assert code_login(c, RECRUITER, "654321").status_code == 401
    assert code_login(c, RECRUITER, "12345").status_code == 422  # must be exactly 6 digits
    assert code_login(c, RECRUITER, "12345a").status_code == 422
    assert c.post("/api/auth/login/auth-code", json={"employee_id": "../x", "auth_code": "123456"}).status_code == 422
    app_module.container.users.update(MANAGER, is_active=False)
    assert code_login(c, MANAGER).status_code == 401
    assert c.post("/api/auth/demo-login", json={"employee_id": "2001009"}).status_code == 401
    c.cookies.clear()
    assert c.post("/api/auth/demo-login", json={"employee_id": "2001003"}).status_code == 401  # inactive


def test_easy_auth_wrong_number_reuse_and_expiry(c, app_module, monkeypatch):
    r, ch = easy(c, RECRUITER, pick=lambda b: next(n for n in b["options"] if n != b["display_number"]))
    assert r.status_code == 401
    # one answer per challenge: the right number no longer works on the same challenge
    again = c.post("/api/auth/easy-auth/verify", json={"challenge_id": ch["challenge_id"], "selected_number": ch["display_number"]})
    assert again.status_code == 401
    ok, ch2 = easy(c, RECRUITER)
    assert ok.status_code == 200
    assert c.post("/api/auth/easy-auth/verify", json={"challenge_id": ch2["challenge_id"], "selected_number": ch2["display_number"]}).status_code == 401
    # expired after 2 minutes
    c.cookies.clear()
    body = c.post("/api/auth/easy-auth/initiate", json={"employee_id": RECRUITER}).json()
    real = auth_mod.time.time
    monkeypatch.setattr(auth_mod.time, "time", lambda: real() + 121)
    r = c.post("/api/auth/easy-auth/verify", json={"challenge_id": body["challenge_id"], "selected_number": body["display_number"]})
    assert r.status_code == 401 and "expired" in r.json()["detail"]


def test_access_revoked_while_challenge_pending(c, app_module):
    body = c.post("/api/auth/easy-auth/initiate", json={"employee_id": MANAGER}).json()
    app_module.container.users.update(MANAGER, role="employee")
    r = c.post("/api/auth/easy-auth/verify", json={"challenge_id": body["challenge_id"], "selected_number": body["display_number"]})
    assert r.status_code == 403


def test_demo_login_can_be_turned_off(tmp_path):
    svc = AuthService(tmp_path, demo_logins=False)
    assert svc.demo_accounts() == []


# ---------------- Users API ----------------
def test_users_api_is_hr_admin_only(c):
    for eid in (RECRUITER, MANAGER):
        h = bearer(c, eid)
        assert c.get("/api/users", headers=h).status_code == 403
        assert c.post("/api/users", headers=h, json={"employee_id": "3000001", "name": "Neha Shah", "email": "neha@x.com", "designation": "Recruiter", "role": "recruiter"}).status_code == 403
        assert c.patch(f"/api/users/{EMPLOYEE}/role", headers=h, json={"role": "hr_admin"}).status_code == 403
    assert c.get("/api/users").status_code == 401


def test_admin_lists_adds_and_revokes(c, settings):
    h = bearer(c, ADMIN)
    users = c.get("/api/users", headers=h).json()["users"]
    assert len(users) == 4 and all("demo_auth_code" not in u for u in users)
    new = {"employee_id": "3000001", "name": "Neha Shah", "email": "Neha.Shah@talentlens.local", "designation": "Senior Recruiter", "role": "recruiter"}
    r = c.post("/api/users", headers=h, json=new).json()
    assert r["status"] == "ok" and r["user"]["email"] == "neha.shah@talentlens.local" and "demo_auth_code" not in r["user"]
    assert code_login(c, "3000001").status_code == 200
    c.cookies.clear()
    # duplicate id / email, and roles outside the three are refused
    assert c.post("/api/users", headers=h, json=new).json()["status"] == "error"
    assert c.post("/api/users", headers=h, json={**new, "employee_id": "3000002", "role": "employee"}).status_code == 422
    assert c.post("/api/users", headers=h, json={**new, "employee_id": "3000003", "role": "viewer"}).status_code == 422
    # promote the systems engineer, then revoke
    assert c.patch(f"/api/users/{EMPLOYEE}/role", headers=h, json={"role": "hiring_manager"}).json()["changed"] == {"role": "hiring_manager"}
    tok = bearer(c, EMPLOYEE)
    assert c.get("/api/auth/me", headers=tok).json()["role"] == "hiring_manager"
    r = c.patch(f"/api/users/{EMPLOYEE}/role", headers=h, json={"is_active": False}).json()
    assert r["status"] == "ok" and r["user"]["is_active"] is False
    assert c.get("/api/auth/me", headers=tok).status_code == 401  # existing session stops at once
    assert c.patch("/api/users/9999999/role", headers=h, json={"is_active": True}).json()["status"] == "not_found"
    logged = [e["action"] for e in audit(settings) if e["actor"] == ADMIN]
    assert {"add_user", "update_user", "list_users"} <= set(logged)


def test_admin_cannot_lock_themselves_out(c):
    h = bearer(c, ADMIN)
    assert c.patch(f"/api/users/{ADMIN}/role", headers=h, json={"role": "recruiter"}).json()["status"] == "error"
    assert c.patch(f"/api/users/{ADMIN}/role", headers=h, json={"is_active": False}).json()["status"] == "error"
    assert c.get("/api/auth/me", headers=h).json()["role"] == "hr_admin"


def test_dev_header_auth_still_works_for_tests_and_cli(settings, monkeypatch):
    from fastapi.testclient import TestClient

    from hr_agent.api import app as module

    monkeypatch.setenv("HR_DEV_AUTH", "true")
    client = TestClient(importlib.reload(module).app)
    assert client.get("/api/me", headers={"X-User-Role": "viewer", "X-User-Id": "cli"}).json()["role"] == "viewer"
