"""Employee directory for web sign-in, kept in SQLite (``data/runtime/users.db``).

Only employees whose role is in :data:`ALLOWED_LOGIN_ROLES` may sign in to TalentLens. Other
employees (role ``employee``) exist in the directory so the sign-in page can say clearly that
their designation is not authorised. There is no self sign-up: HR admins add people.

Auth codes are stored as salted PBKDF2 hashes. The demo code is ``123456`` (``HR_DEMO_AUTH_CODE``
changes it); in production the second factor comes from Entra ID, not from this table.
"""

from __future__ import annotations

import functools
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ALLOWED_LOGIN_ROLES = frozenset({"hr_admin", "recruiter", "hiring_manager"})
DIRECTORY_ROLES = ALLOWED_LOGIN_ROLES | {"employee"}
ROLE_TITLES = {"hr_admin": "HR Admin", "recruiter": "Recruiter", "hiring_manager": "Hiring Manager", "employee": "Employee"}
EMPLOYEE_ID_RE = re.compile(r"^[A-Za-z0-9]{3,20}$")
AUTH_CODE_RE = re.compile(r"^\d{6}$")
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")
CODE_ROUNDS = 120_000

SEED_EMPLOYEES: list[dict[str, str]] = [
    {"employee_id": "2001001", "name": "Priya Nair", "email": "priya.nair@talentlens.local", "designation": "HR Admin", "role": "hr_admin"},
    {"employee_id": "2001002", "name": "Arjun Menon", "email": "arjun.menon@talentlens.local", "designation": "Talent Acquisition Recruiter", "role": "recruiter"},
    {"employee_id": "2001003", "name": "Karthik Rao", "email": "karthik.rao@talentlens.local", "designation": "Hiring Manager", "role": "hiring_manager"},
    {"employee_id": "2001004", "name": "Rahul Verma", "email": "rahul.verma@talentlens.local", "designation": "Systems Engineer", "role": "employee"},
]
# One-click demo logins (the three authorised seeded employees; never the blocked one).
DEMO_LOGIN_IDS = ("2001001", "2001002", "2001003")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    employee_id    TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    email          TEXT NOT NULL UNIQUE,
    designation    TEXT NOT NULL,
    role           TEXT NOT NULL CHECK (role IN ('hr_admin', 'recruiter', 'hiring_manager', 'employee')),
    demo_auth_code TEXT NOT NULL,
    is_active      INTEGER NOT NULL DEFAULT 1,
    created_at     TEXT NOT NULL
)
"""


def hash_code(code: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", code.encode(), salt, CODE_ROUNDS)
    return f"pbkdf2_sha256${CODE_ROUNDS}${salt.hex()}${digest.hex()}"


def verify_code(code: str, stored: str) -> bool:
    try:
        algo, rounds, salt_hex, digest_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", code.encode(), bytes.fromhex(salt_hex), int(rounds))
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


@functools.lru_cache(maxsize=4)
def _default_code_hash(code: str) -> str:
    """Hash of the demo code, computed once per process so seeding stays fast."""
    return hash_code(code)


def default_auth_code() -> str:
    code = os.getenv("HR_DEMO_AUTH_CODE", "123456").strip()
    return code if AUTH_CODE_RE.fullmatch(code) else "123456"


@dataclass(frozen=True)
class Employee:
    employee_id: str
    name: str
    email: str
    designation: str
    role: str
    is_active: bool
    created_at: str

    @property
    def can_sign_in(self) -> bool:
        return self.is_active and self.role in ALLOWED_LOGIN_ROLES

    def public(self) -> dict[str, Any]:
        """Safe view for the API: never includes the auth code hash."""
        return asdict(self)


class DirectoryError(ValueError):
    """Bad input for the employee directory (shown to the HR admin)."""


class UserDirectory:
    def __init__(self, path: Path, seed: bool = True):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute(_SCHEMA)
        if seed:
            self.seed()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def _row(r: sqlite3.Row) -> Employee:
        return Employee(r["employee_id"], r["name"], r["email"], r["designation"], r["role"], bool(r["is_active"]), r["created_at"])

    def seed(self) -> int:
        """Insert the sample employees that are missing. Existing rows are never changed."""
        added = 0
        with self._lock, closing(self._connect()) as db:
            for e in SEED_EMPLOYEES:
                cur = db.execute(
                    "INSERT OR IGNORE INTO users (employee_id, name, email, designation, role, demo_auth_code, is_active, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, 1, ?)",
                    (e["employee_id"], e["name"], e["email"], e["designation"], e["role"], _default_code_hash(default_auth_code()), _now()))
                added += cur.rowcount
        return added

    # -- reads ------------------------------------------------------------------------------
    def get(self, employee_id: str) -> Employee | None:
        if not EMPLOYEE_ID_RE.fullmatch(employee_id or ""):
            return None
        with closing(self._connect()) as db:
            r = db.execute("SELECT * FROM users WHERE employee_id = ?", (employee_id,)).fetchone()
        return self._row(r) if r else None

    def list(self) -> list[Employee]:
        with closing(self._connect()) as db:
            return [self._row(r) for r in db.execute("SELECT * FROM users ORDER BY employee_id")]

    def check_code(self, employee_id: str, code: str) -> bool:
        with closing(self._connect()) as db:
            r = db.execute("SELECT demo_auth_code FROM users WHERE employee_id = ?", (employee_id,)).fetchone()
        # Always hash, so an unknown ID takes as long as a wrong code.
        return verify_code(code or "", r["demo_auth_code"] if r else _default_code_hash("000000")) and r is not None

    # -- writes -----------------------------------------------------------------------------
    def add(self, employee_id: str, name: str, email: str, designation: str, role: str, auth_code: str | None = None) -> Employee:
        employee_id = (employee_id or "").strip()
        name, designation, email = (name or "").strip(), (designation or "").strip(), (email or "").strip().lower()
        if not EMPLOYEE_ID_RE.fullmatch(employee_id):
            raise DirectoryError("Employee ID must be 3 to 20 letters or digits.")
        if not 2 <= len(name) <= 100:
            raise DirectoryError("Name must be 2 to 100 characters.")
        if not EMAIL_RE.fullmatch(email):
            raise DirectoryError("Enter a valid work email.")
        if not 2 <= len(designation) <= 100:
            raise DirectoryError("Designation must be 2 to 100 characters.")
        if role not in ALLOWED_LOGIN_ROLES:
            raise DirectoryError("Role must be HR Admin, Recruiter or Hiring Manager.")
        code = auth_code or default_auth_code()
        if not AUTH_CODE_RE.fullmatch(code):
            raise DirectoryError("Auth code must be exactly 6 digits.")
        with self._lock, closing(self._connect()) as db:
            try:
                db.execute("INSERT INTO users (employee_id, name, email, designation, role, demo_auth_code, is_active, created_at) "
                           "VALUES (?, ?, ?, ?, ?, ?, 1, ?)", (employee_id, name, email, designation, role, hash_code(code), _now()))
            except sqlite3.IntegrityError as exc:
                taken = "email" if "email" in str(exc) else "Employee ID"
                raise DirectoryError(f"That {taken} is already in the directory.") from exc
        return self.get(employee_id)  # type: ignore[return-value]

    def update(self, employee_id: str, role: str | None = None, is_active: bool | None = None) -> tuple[Employee, dict[str, Any]]:
        current = self.get(employee_id)
        if not current:
            raise LookupError(employee_id)
        changes: dict[str, Any] = {}
        if role is not None and role != current.role:
            if role not in DIRECTORY_ROLES:
                raise DirectoryError("Role must be HR Admin, Recruiter, Hiring Manager or Employee (no access).")
            changes["role"] = role
        if is_active is not None and bool(is_active) != current.is_active:
            changes["is_active"] = 1 if is_active else 0
        if changes:
            sets = ", ".join(f"{k} = ?" for k in changes)
            with self._lock, closing(self._connect()) as db:
                db.execute(f"UPDATE users SET {sets} WHERE employee_id = ?", (*changes.values(), employee_id))  # noqa: S608 - fixed column names
        return self.get(employee_id), changes  # type: ignore[return-value]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
