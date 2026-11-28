"""Web sign-in: user accounts, password hashing and signed JWT session tokens.

Production should sign people in with Entra ID and map app roles with
:func:`hr_agent.security.rbac.principal_from_claims`. This module gives the web app a real
login for demos and small deployments:

* four seeded demo accounts, one per role (switch off with ``HR_DEMO_ACCOUNTS=false``);
* extra accounts from a JSON file (``HR_USERS_FILE``) with PBKDF2 password hashes;
* HS256 JWTs signed with ``HR_JWT_SECRET`` (or a random secret kept in the runtime folder);
* logout revokes the token id, and repeated failed logins lock an e-mail for a few minutes.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jwt

from .rbac import Principal, Role

ALGORITHM = "HS256"
ISSUER = "talentlens"
COOKIE_NAME = "tl_session"
PBKDF2_ROUNDS = 200_000
MAX_FAILED_LOGINS = 5
LOCKOUT_SECONDS = 300


class AuthError(Exception):
    """Login or token problem. ``status`` is the HTTP status to return."""

    def __init__(self, message: str, status: int = 401):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class UserAccount:
    email: str
    name: str
    role: Role
    password_hash: str
    demo: bool = False

    def principal(self) -> Principal:
        return Principal(user_id=self.email, role=self.role, display_name=self.name)


# Demo accounts are for local demos and testing only. The passwords are public on purpose.
DEMO_ACCOUNTS: list[dict[str, str]] = [
    {"email": "admin@talentlens.local", "name": "Asha Admin", "role": "hr_admin", "password": "Admin@123", "label": "HR Admin"},
    {"email": "recruiter@talentlens.local", "name": "Rahul Recruiter", "role": "recruiter", "password": "Recruiter@123", "label": "Recruiter"},
    {"email": "manager@talentlens.local", "name": "Meera Manager", "role": "hiring_manager", "password": "Manager@123", "label": "Hiring Manager"},
    {"email": "viewer@talentlens.local", "name": "Vik Viewer", "role": "viewer", "password": "Viewer@123", "label": "Viewer"},
]


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, rounds, salt_hex, digest_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds))
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def _env_true(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


class AuthService:
    def __init__(self, runtime_dir: Path, secret: str | None = None, token_ttl_minutes: int = 480,
                 demo_accounts: bool = True, users_file: Path | None = None):
        self.runtime_dir = Path(runtime_dir)
        self.ttl = max(5, token_ttl_minutes) * 60
        self._secret = secret or self._load_or_create_secret()
        self._users: dict[str, UserAccount] = {}
        self._revoked: dict[str, float] = {}
        self._failed: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        if demo_accounts:
            # Hashed once at start-up with a fixed salt per account, so start-up stays fast and repeatable.
            for a in DEMO_ACCOUNTS:
                salt = hashlib.sha256(a["email"].encode()).digest()[:16]
                self._users[a["email"]] = UserAccount(a["email"], a["name"], Role(a["role"]), hash_password(a["password"], salt), demo=True)
        if users_file and Path(users_file).exists():
            for u in json.loads(Path(users_file).read_text(encoding="utf-8")):
                self._users[u["email"].lower()] = UserAccount(u["email"].lower(), u.get("name", u["email"]), Role(u["role"]), u["password_hash"])

    @classmethod
    def from_env(cls, runtime_dir: Path) -> "AuthService":
        users_file = os.getenv("HR_USERS_FILE")
        return cls(runtime_dir, secret=os.getenv("HR_JWT_SECRET") or None,
                   token_ttl_minutes=int(os.getenv("HR_JWT_TTL_MINUTES", "480")),
                   demo_accounts=_env_true("HR_DEMO_ACCOUNTS", "true"),
                   users_file=Path(users_file) if users_file else None)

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

    # -- accounts ----------------------------------------------------------------------------
    def demo_accounts(self) -> list[dict[str, str]]:
        """What the login page shows on its quick-login buttons."""
        return [{k: a[k] for k in ("email", "password", "role", "label", "name")} for a in DEMO_ACCOUNTS if a["email"] in self._users]

    def authenticate(self, email: str, password: str) -> UserAccount:
        key = (email or "").strip().lower()
        now = time.time()
        with self._lock:
            recent = [t for t in self._failed.get(key, []) if now - t < LOCKOUT_SECONDS]
            self._failed[key] = recent
            if len(recent) >= MAX_FAILED_LOGINS:
                raise AuthError("Too many failed sign-in attempts. Try again in a few minutes.", 429)
        user = self._users.get(key)
        # Always run a hash check so unknown e-mails take as long as wrong passwords.
        ok = verify_password(password or "", user.password_hash if user else hash_password("x", b"0" * 16))
        if not user or not ok:
            with self._lock:
                self._failed.setdefault(key, []).append(now)
            raise AuthError("Incorrect e-mail or password.")
        with self._lock:
            self._failed.pop(key, None)
        return user

    # -- tokens ------------------------------------------------------------------------------
    def issue_token(self, user: UserAccount) -> tuple[str, int]:
        now = int(time.time())
        claims = {"sub": user.email, "name": user.name, "role": user.role.value, "iss": ISSUER,
                  "iat": now, "nbf": now, "exp": now + self.ttl, "jti": uuid.uuid4().hex}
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
        if claims["sub"] not in self._users:
            raise AuthError("Account no longer exists.")
        return claims

    def principal_from_token(self, token: str) -> Principal:
        claims = self.decode(token)
        user = self._users[claims["sub"]]
        # Role comes from the account store, not only the token, so a role change applies at once.
        return user.principal()

    def revoke(self, token: str) -> None:
        try:
            claims = jwt.decode(token, self._secret, algorithms=[ALGORITHM], issuer=ISSUER)
        except jwt.PyJWTError:
            return
        now = time.time()
        with self._lock:
            self._revoked = {j: exp for j, exp in self._revoked.items() if exp > now}
            self._revoked[claims["jti"]] = float(claims.get("exp", now + self.ttl))
