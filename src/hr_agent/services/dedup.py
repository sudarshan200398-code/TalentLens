"""Duplicate candidate detection.

Strong identifiers (definite duplicate -> merge):
  * normalised e-mail (case-insensitive, whitespace stripped; ``+tag`` removed),
  * normalised phone (digits only, last 10 digits compared so "+91 98765 43210" == "098765-43210").

Weak identifiers (possible duplicate -> flag for human review, never auto-merge):
  * same normalised full name **and** same location, or name similarity >= 0.9 with
    overlapping skills.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

from ..domain.models import CandidateProfile


def normalise_email(email: str | None) -> str | None:
    if not email:
        return None
    email = email.strip().lower()
    if "@" not in email:
        return None
    local, domain = email.split("@", 1)
    local = local.split("+", 1)[0]
    return f"{local}@{domain}"


def normalise_phone_key(phone: str | None) -> str | None:
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    return digits[-10:] if len(digits) >= 10 else None


def normalise_name(name: str | None) -> str:
    if not name:
        return ""
    name = unicodedata.normalize("NFKD", name)
    name = "".join(c for c in name if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z\s]", "", name.lower()).split())


@dataclass
class DuplicateMatch:
    candidate: CandidateProfile
    strength: str  # "definite" | "possible"
    reason: str


class DuplicateDetector:
    def __init__(self, name_threshold: float = 0.9):
        self.name_threshold = name_threshold

    def find(self, new: CandidateProfile, existing: list[CandidateProfile]) -> DuplicateMatch | None:
        email, phone = normalise_email(new.email), normalise_phone_key(new.phone)
        possible: DuplicateMatch | None = None
        for cand in existing:
            if email and email == normalise_email(cand.email):
                return DuplicateMatch(cand, "definite", "email")
            if phone and phone == normalise_phone_key(cand.phone):
                return DuplicateMatch(cand, "definite", "phone")
            if possible is None:
                n1, n2 = normalise_name(new.full_name), normalise_name(cand.full_name)
                if n1 and n1 == n2 and (new.location or "").lower() == (cand.location or "").lower():
                    possible = DuplicateMatch(cand, "possible", "name+location")
                elif n1 and n2 and SequenceMatcher(None, n1, n2).ratio() >= self.name_threshold and set(new.skills) & set(cand.skills):
                    possible = DuplicateMatch(cand, "possible", "similar_name+skills")
        return possible


def merge_profiles(existing: CandidateProfile, incoming: CandidateProfile) -> CandidateProfile:
    """Merge a re-submitted resume into the existing record (newest non-empty value wins)."""
    merged = existing.model_copy(deep=True)
    for field_name in ("full_name", "email", "phone", "location", "current_title", "summary", "linkedin"):
        value = getattr(incoming, field_name)
        if value:
            setattr(merged, field_name, value)
    if incoming.total_experience_years:
        merged.total_experience_years = max(existing.total_experience_years, incoming.total_experience_years)
    merged.skills = list(dict.fromkeys(existing.skills + incoming.skills))
    merged.certifications = list(dict.fromkeys(existing.certifications + incoming.certifications))
    if incoming.education:
        merged.education = incoming.education
    if incoming.experience:
        merged.experience = incoming.experience
    merged.source_files = list(dict.fromkeys(existing.source_files + incoming.source_files))
    merged.risk_flags = list(dict.fromkeys(existing.risk_flags + incoming.risk_flags))
    merged.extraction_confidence = max(existing.extraction_confidence, incoming.extraction_confidence)
    return CandidateProfile.model_validate(merged.model_dump())
