"""Candidate repository abstraction (Interface Segregation / Dependency Inversion).

Services depend on :class:`CandidateRepository`; concrete stores are the local Excel
workbook (:mod:`.excel_repository`) and the Microsoft Graph Excel workbook on
SharePoint / OneDrive (:mod:`.graph_excel_repository`).
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator, Protocol

from ..domain.models import CandidateProfile

COLUMNS = [
    "candidate_id", "full_name", "email", "phone", "location", "current_title", "total_experience_years",
    "skills", "certifications", "highest_education", "education_json", "experience_json", "linkedin",
    "status", "source_files", "extraction_confidence", "extraction_method", "risk_flags", "summary",
    "created_at", "updated_at", "version",
]
LIST_SEP = "; "


CHANGELOG_COLUMNS = ["ts", "candidate_id", "action", "version", "source", "operation", "actor", "role", "details"]

# Who is changing the tracker and why. Set by the tool layer so every ChangeLog row can say
# which operation, user and role made the change (the repository itself has no request context).
_change_context: ContextVar[dict[str, Any] | None] = ContextVar("change_context", default=None)


@contextmanager
def change_context(operation: str, actor: str, role: str) -> Iterator[dict[str, Any]]:
    ctx = {"operation": operation, "actor": actor, "role": role, "details": {}}
    token = _change_context.set(ctx)
    try:
        yield ctx
    finally:
        _change_context.reset(token)


def note_change(**details: Any) -> None:
    """Add details (changed fields, old/new stage, merge source...) to the next ChangeLog rows."""
    ctx = _change_context.get()
    if ctx is not None:
        ctx["details"].update(details)


def changelog_extra() -> list[Any]:
    ctx = _change_context.get() or {}
    details = ctx.get("details") or {}
    return [ctx.get("operation", ""), ctx.get("actor", ""), ctx.get("role", ""),
            json.dumps(details, default=str)[:1000] if details else ""]


class CandidateRepository(Protocol):
    def get(self, candidate_id: str) -> CandidateProfile | None: ...
    def list_all(self) -> list[CandidateProfile]: ...
    def upsert(self, profile: CandidateProfile) -> CandidateProfile: ...
    def delete(self, candidate_id: str) -> bool: ...


def profile_to_row(p: CandidateProfile) -> list[Any]:
    from ..security.guardrails import sanitize_for_storage

    edu_names = {0: "", 1: "Diploma", 2: "Bachelor", 3: "Master", 4: "Doctorate"}
    values = {
        **p.model_dump(mode="json"),
        "skills": LIST_SEP.join(p.skills),
        "certifications": LIST_SEP.join(p.certifications),
        "highest_education": edu_names.get(p.highest_education_level, ""),
        "education_json": json.dumps([e.model_dump() for e in p.education]),
        "experience_json": json.dumps([e.model_dump() for e in p.experience]),
        "source_files": LIST_SEP.join(p.source_files),
        "risk_flags": LIST_SEP.join(p.risk_flags),
        "status": p.status.value,
    }
    return [sanitize_for_storage(values.get(c)) for c in COLUMNS]


def row_to_profile(row: dict[str, Any]) -> CandidateProfile:
    def split(v: Any) -> list[str]:
        return [s for s in str(v).split(LIST_SEP.strip()) if s.strip()] if v not in (None, "") else []

    def unq(v: Any) -> Any:
        return v[1:] if isinstance(v, str) and v.startswith("'") else v

    row = {k: unq(v) for k, v in row.items()}
    return CandidateProfile(
        candidate_id=str(row["candidate_id"]),
        full_name=str(row["full_name"]),
        email=row.get("email") or None,
        phone=str(row["phone"]) if row.get("phone") not in (None, "") else None,
        location=row.get("location") or None,
        current_title=row.get("current_title") or None,
        total_experience_years=float(row.get("total_experience_years") or 0),
        skills=[s.strip() for s in split(row.get("skills"))],
        certifications=[s.strip() for s in split(row.get("certifications"))],
        education=json.loads(row.get("education_json") or "[]"),
        experience=json.loads(row.get("experience_json") or "[]"),
        linkedin=row.get("linkedin") or None,
        status=row.get("status") or "New",
        source_files=[s.strip() for s in split(row.get("source_files"))],
        extraction_confidence=float(row.get("extraction_confidence") or 0),
        extraction_method=row.get("extraction_method") or "rules",
        risk_flags=[s.strip() for s in split(row.get("risk_flags"))],
        summary=row.get("summary") or None,
        created_at=str(row.get("created_at") or ""),
        updated_at=str(row.get("updated_at") or ""),
        version=int(row.get("version") or 1),
    )
