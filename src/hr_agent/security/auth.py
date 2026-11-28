"""Web sign-in with an Employee ID: a 6-digit Auth Code, or Easy Auth number matching.

Production should sign people in with Entra ID and map app roles with
:func:`hr_agent.security.rbac.principal_from_claims`. This module models that enterprise flow for
demos and small deployments:

* the SQLite employee directory (:mod:`hr_agent.security.users_db`) is the source of truth;
* only HR Admin, Recruiter and Hiring Manager may sign in; other employees get 403;
* Easy Auth issues a 2-digit number-matching challenge that expires after 2 minutes;
* HS256 JWTs are signed with ``HR_JWT_SECRET`` (or a random secret kept in the runtime folder);
* logout revokes the token id, repeated failures lock an Employee ID for a few minutes, and the
  role is re-read from the directory on every request, so revoking access applies at once.
"""

from __future__ import annotations

import os
import random
import secrets
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import jwt

from .rbac import Principal, Role
from .users_db import ALLOWED_LOGIN_ROLES, AUTH_CODE_RE, DEMO_LOGIN_IDS, ROLE_TITLES, Employee, UserDirectory

ALGORITHM = "HS256"
ISSUER = "talentlens"
COOKIE_NAME = "tl_session"
MAX_FAILED_LOGINS = 5
LOCKOUT_SECONDS = 300
CHALLENGE_TTL_SECONDS = 120

INVALID_ID = "Invalid Employee ID or inactive account"
ACCESS_DENIED = ("Access Denied: Your designation is not authorized to access TalentLens. "
                 "Only HR Admin, Recruiter, and Hiring Manager roles are permitted.")


class AuthError(Exception):
    """Login or token problem. ``status`` is the HTTP status to return."""

    def __init__(self, message: str, status: int = 401, employee: Employee | None = None):
        super().__init__(message)
        self.status = status
        self.employee = employee


def _env_true(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


def principal_for(e: Employee) -> Principal:
    return Principal(user_id=e.employee_id, role=Role(e.role), display_name=e.name)


class AuthService:
    def __init__(self, runtime_dir: Path, directory: UserDirectory | None = None, secret: str | None = None,
                 token_ttl_minutes: int = 480, demo_logins: bool = True):
        self.runtime_dir = Path(runtime_dir)
        self.directory = directory or UserDirectory(self.runtime_dir / "users.db")
        self.ttl = max(5, token_ttl_minutes) * 60
        self.demo_logins = demo_logins
        self._secret = secret or self._load_or_create_secret()
        self._revoked: dict[str, float] = {}
        self._failed: dict[str, list[float]] = {}
        self._challenges: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._rng = random.SystemRandom()

    @classmethod
    def from_env(cls, runtime_dir: Path, directory: UserDirectory | None = None) -> "AuthService":
        return cls(runtime_dir, directory=directory, secret=os.getenv("HR_JWT_SECRET") or None,
                   token_ttl_minutes=int(os.getenv("HR_JWT_TTL_MINUTES", "480")),
                   demo_logins=_env_true("HR_DEMO_ACCOUNTS", "true"))

    # -- secret ----------------------------------------------------------------------------
    def _load_or_create_secret(self) -> str:
        """No HR_JWT_SECRET: keep a random secret in the runtime folder so restarts keep sessions."""
        path = self.runtime_dir / "jwt_secret"
        try:
            if path.exists():
                value = path.read_text(encoding="utf-8").strip()
                if len(value) >= 32:
                    return value
            self.runtime_dir.mkdir(parents=True, exist_ok=True)
            value = secrets.token_urlsafe(48)
            path.write_text(value, encoding="utf-8")
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
            return value
        except OSError:
            return secrets.token_urlsafe(48)

    # -- lockout -------------------------------------------------------------------------------
    def _check_lockout(self, key: str) -> None:
        now = time.time()
        with self._lock:
            recent = [t for t in self._failed.get(key, []) if now - t < LOCKOUT_SECONDS]
            self._failed[key] = recent
            if len(recent) >= MAX_FAILED_LOGINS:
                raise AuthError("Too many failed sign-in attempts. Try again in a few minutes.", 429)

    def _fail(self, key: str) -> None:
        with self._lock:
            self._failed.setdefault(key, []).append(time.time())

    # -- access check (shared by every sign-in method) -----------------------------------------
    def check_access(self, employee_id: str) -> Employee:
        """401 for an unknown or inactive ID, 403 for an employee whose role may not sign in."""
        e = self.directory.get((employee_id or "").strip())
        if not e or not e.is_active:
            raise AuthError(INVALID_ID, 401)
        if e.role not in ALLOWED_LOGIN_ROLES:
            raise AuthError(ACCESS_DENIED, 403, employee=e)
        return e

    # -- auth code -------------------------------------------------------------------------------
    def login_with_code(self, employee_id: str, auth_code: str) -> Employee:
        key = (employee_id or "").strip()
        self._check_lockout(key)
        if not AUTH_CODE_RE.fullmatch(auth_code or ""):
            raise AuthError("The auth code must be exactly 6 digits.", 422)
        try:
            e = self.check_access(key)
        except AuthError as exc:
            if exc.status == 401:
                self.directory.check_code(key, auth_code)  # same work as a real check: no timing hint
                self._fail(key)
            raise
        if not self.directory.check_code(e.employee_id, auth_code):
            self._fail(key)
            raise AuthError("Incorrect auth code.", 401)
        with self._lock:
            self._failed.pop(key, None)
        return e

    # -- easy auth (number matching) -----------------------------------------------------------
    def easy_auth_initiate(self, employee_id: str) -> dict[str, Any]:
        key = (employee_id or "").strip()
        self._check_lockout(key)
        e = self.check_access(key)
        number = self._rng.randint(10, 99)
        options = {number}
        while len(options) < 3:
            options.add(self._rng.randint(10, 99))
        shuffled = list(options)
        self._rng.shuffle(shuffled)
        challenge_id = secrets.token_urlsafe(18)
        now = time.time()
        with self._lock:
            self._challenges = {k: v for k, v in self._challenges.items() if v["expires"] > now and not v["used"]}
            self._challenges[challenge_id] = {"employee_id": e.employee_id, "number": number, "expires": now + CHALLENGE_TTL_SECONDS, "used": False}
        return {"challenge_id": challenge_id, "display_number": number, "options": shuffled,
                "expires_in": CHALLENGE_TTL_SECONDS, "name": e.name}

    def easy_auth_verify(self, challenge_id: str, selected_number: int) -> Employee:
        now = time.time()
        with self._lock:
            ch = self._challenges.get(challenge_id or "")
            if not ch or ch["used"]:
                raise AuthError("This sign-in request is no longer valid. Send a new Easy Auth request.", 401)
            ch["used"] = True  # one answer per challenge, right or wrong
            if ch["expires"] < now:
                raise AuthError("The Easy Auth request expired. Send a new one.", 401)
        key = ch["employee_id"]
        if int(selected_number) != ch["number"]:
            self._fail(key)
            raise AuthError("The number didn't match. Send a new Easy Auth request.", 401)
        # Re-check: access may have been revoked while the challenge was pending.
        return self.check_access(key)

    # -- demo ------------------------------------------------------------------------------------
    def demo_accounts(self) -> list[dict[str, str]]:
        """The one-click buttons on the sign-in page (authorised seeded employees only)."""
        if not self.demo_logins:
            return []
        out = []
        for eid in DEMO_LOGIN_IDS:
            e = self.directory.get(eid)
            if e and e.can_sign_in:
                out.append({"employee_id": e.employee_id, "name": e.name, "role": e.role, "label": ROLE_TITLES[e.role], "designation": e.designation})
        return out

    def demo_login(self, employee_id: str) -> Employee:
        if not self.demo_logins:
            raise AuthError("Demo sign-in is turned off.", 403)
        e = self.check_access(employee_id)  # unknown -> 401, blocked designation -> 403
        if e.employee_id not in DEMO_LOGIN_IDS:
            raise AuthError("Demo sign-in is only available for the demo Employee IDs 2001001, 2001002 and 2001003.", 403)
        return e

    # -- tokens ------------------------------------------------------------------------------
    def issue_token(self, e: Employee) -> tuple[str, int]:
        now = int(time.time())
        claims = {"sub": e.employee_id, "name": e.name, "email": e.email, "designation": e.designation, "role": e.role,
                  "iss": ISSUER, "iat": now, "nbf": now, "exp": now + self.ttl, "jti": uuid.uuid4().hex}
        return jwt.encode(claims, self._secret, algorithm=ALGORITHM), self.ttl

    def decode(self, token: str) -> dict[str, Any]:
        try:
            claims = jwt.decode(token, self._secret, algorithms=[ALGORITHM], issuer=ISSUER,
                                options={"require": ["exp", "iat", "sub", "role", "jti"]})
        except jwt.ExpiredSignatureError as exc:
            raise AuthError("Session expired. Please sign in again.") from exc
        except jwt.PyJWTError as exc:
            raise AuthError("Invalid session token.") from exc
        with self._lock:
            if claims["jti"] in self._revoked:
                raise AuthError("Session has been signed out.")
        return claims

    def employee_from_token(self, token: str) -> Employee:
        claims = self.decode(token)
        e = self.directory.get(str(claims["sub"]))
        # Role and status come from the directory, not only the token, so a change applies at once.
        if not e or not e.is_active:
            raise AuthError("Your account is no longer active.")
        if e.role not in ALLOWED_LOGIN_ROLES:
            raise AuthError(ACCESS_DENIED, 403)
        return e

    def principal_from_token(self, token: str) -> Principal:
        return principal_for(self.employee_from_token(token))

    def revoke(self, token: str) -> None:
        try:
            claims = jwt.decode(token, self._secret, algorithms=[ALGORITHM], issuer=ISSUER)
        except jwt.PyJWTError:
            return
        now = time.time()
        with self._lock:
            self._revoked = {j: exp for j, exp in self._revoked.items() if exp > now}
            self._revoked[claims["jti"]] = float(claims.get("exp", now + self.ttl))
