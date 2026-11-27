"""Candidate repository abstraction (Interface Segregation / Dependency Inversion).

Services depend on :class:`CandidateRepository`; concrete stores are the local Excel
workbook (:mod:`.excel_repository`) and the Microsoft Graph Excel workbook on
SharePoint / OneDrive (:mod:`.graph_excel_repository`).
"""

from __future__ import annotations

import json
from typing import Any, Protocol

from ..domain.models import CandidateProfile

COLUMNS = [
    "candidate_id", "full_name", "email", "phone", "location", "current_title", "total_experience_years",
    "skills", "certifications", "highest_education", "education_json", "experience_json", "linkedin",
    "status", "source_files", "extraction_confidence", "extraction_method", "risk_flags", "summary",
    "created_at", "updated_at", "version",
]
LIST_SEP = "; "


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
