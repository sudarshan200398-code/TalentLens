"""Validate and apply a recruiter's corrections to an extracted candidate profile."""

from __future__ import annotations

import re
from typing import Any

from ..domain.models import CandidateProfile, Education
from ..extraction.taxonomy import canonical_location, canonical_skill, degree_level
from ..security.guardrails import detect_prompt_injection

# API field name -> profile attribute. Anything else is refused.
EDITABLE_FIELDS = {
    "name": "full_name", "full_name": "full_name", "email": "email", "phone": "phone", "location": "location",
    "current_title": "current_title", "experience_years": "total_experience_years",
    "total_experience_years": "total_experience_years", "skills": "skills", "education": "education",
    "certifications": "certifications",
}
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")
_MAX_LIST = 60
_MAX_ITEM = 80


class ProfileEditError(ValueError):
    pass


def _clean_text(value: Any, field: str, max_len: int = 120, allow_empty: bool = True) -> str | None:
    if value is None:
        if allow_empty:
            return None
        raise ProfileEditError(f"{field} is required")
    if not isinstance(value, (str, int, float)):
        raise ProfileEditError(f"{field} must be text")
    text = " ".join(str(value).split())
    if not text:
        if allow_empty:
            return None
        raise ProfileEditError(f"{field} is required")
    if len(text) > max_len:
        raise ProfileEditError(f"{field} is too long (max {max_len} characters)")
    if detect_prompt_injection(text).is_injection:
        raise ProfileEditError(f"{field} contains text that looks like instructions to the assistant")
    return text


def _as_list(value: Any, field: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [v for v in re.split(r"[;,\n]", value)]
    if not isinstance(value, list):
        raise ProfileEditError(f"{field} must be a list")
    items = [t for t in (_clean_text(v, field, _MAX_ITEM) for v in value) if t]
    if len(items) > _MAX_LIST:
        raise ProfileEditError(f"{field}: at most {_MAX_LIST} entries")
    return items


def _education(value: Any) -> list[Education]:
    if value is None:
        return []
    if not isinstance(value, list):
        value = _as_list(value, "education")
    out: list[Education] = []
    for item in value[:20]:
        if isinstance(item, str):
            degree = _clean_text(item, "education", 160)
            if degree:
                out.append(Education(degree=degree, level=degree_level(degree)))
            continue
        if not isinstance(item, dict):
            raise ProfileEditError("education entries must be text or objects with a degree")
        degree = _clean_text(item.get("degree"), "education.degree", 160, allow_empty=False)
        year = item.get("year")
        if year not in (None, ""):
            try:
                year = int(year)
            except (TypeError, ValueError) as exc:
                raise ProfileEditError("education.year must be a year") from exc
            if not 1950 <= year <= 2100:
                raise ProfileEditError("education.year out of range")
        else:
            year = None
        out.append(Education(degree=degree or "", field=_clean_text(item.get("field"), "education.field"),
                             institution=_clean_text(item.get("institution"), "education.institution", 160),
                             year=year, level=degree_level(f"{degree} {item.get('field') or ''}")))
    return out


def apply_profile_changes(profile: CandidateProfile, changes: dict[str, Any],
                          others: list[CandidateProfile]) -> tuple[CandidateProfile, list[str]]:
    """Return an updated copy and the list of attributes that actually changed."""
    if not isinstance(changes, dict) or not changes:
        raise ProfileEditError("No changes supplied")
    unknown = sorted(set(changes) - set(EDITABLE_FIELDS))
    if unknown:
        raise ProfileEditError(f"These fields cannot be edited: {', '.join(unknown)}")
    new: dict[str, Any] = {}
    for key, raw in changes.items():
        attr = EDITABLE_FIELDS[key]
        if attr == "full_name":
            new[attr] = _clean_text(raw, "name", 120, allow_empty=False)
        elif attr == "email":
            email = _clean_text(raw, "email", 254)
            if email:
                email = email.lower()
                if not _EMAIL_RE.match(email):
                    raise ProfileEditError("email is not a valid address")
                clash = next((o for o in others if o.candidate_id != profile.candidate_id and (o.email or "").lower() == email), None)
                if clash:
                    raise ProfileEditError(f"{email} already belongs to candidate {clash.candidate_id}")
            new[attr] = email
        elif attr == "phone":
            phone = _clean_text(raw, "phone", 30)
            if phone:
                digits = re.sub(r"\D", "", phone)
                if not 7 <= len(digits) <= 15 or not re.fullmatch(r"[+\d\s().-]+", phone):
                    raise ProfileEditError("phone must have 7 to 15 digits")
            new[attr] = phone
        elif attr == "location":
            loc = _clean_text(raw, "location", 80)
            new[attr] = canonical_location(loc) if loc else None
        elif attr == "current_title":
            new[attr] = _clean_text(raw, "current_title", 120)
        elif attr == "total_experience_years":
            try:
                years = float(raw)
            except (TypeError, ValueError) as exc:
                raise ProfileEditError("experience_years must be a number") from exc
            if not 0 <= years <= 60:
                raise ProfileEditError("experience_years must be between 0 and 60")
            new[attr] = round(years, 1)
        elif attr == "skills":
            new[attr] = list(dict.fromkeys(canonical_skill(s) for s in _as_list(raw, "skills")))
        elif attr == "certifications":
            new[attr] = list(dict.fromkeys(_as_list(raw, "certifications")))
        elif attr == "education":
            new[attr] = _education(raw)
    current = profile.model_dump()
    changed = []
    for attr, value in new.items():
        before = current.get(attr)
        after = [e.model_dump() for e in value] if attr == "education" else value
        if before != after:
            changed.append(attr)
    if not changed:
        return profile, []
    updated = profile.model_copy(update={a: new[a] for a in changed})
    updated = CandidateProfile.model_validate(updated.model_dump())  # re-run field validators
    if "manually_edited" not in updated.extraction_method:
        updated.extraction_method = f"{updated.extraction_method}+manually_edited"
    return updated, changed


def build_manual_profile(data: dict[str, Any], others: list[CandidateProfile], source_file: str | None = None) -> CandidateProfile:
    """A profile typed in by a recruiter, e.g. for a scanned resume the reader could not parse."""
    if not isinstance(data, dict) or not data.get("name"):
        raise ProfileEditError("name is required")
    if not (data.get("email") or data.get("phone")):
        raise ProfileEditError("Add an email or phone number so duplicates can be detected")
    stub = CandidateProfile(full_name="New candidate")
    profile, _ = apply_profile_changes(stub, data, [])  # duplicates are handled by the caller, with a clearer answer
    src = _clean_text(source_file, "source_file", 160) if source_file else None
    profile.source_files = [f"manual entry ({src})" if src else "manual entry"]
    profile.extraction_method = "manual"
    profile.extraction_confidence = 1.0
    profile.candidate_id = ""
    profile.ensure_id()
    return profile
