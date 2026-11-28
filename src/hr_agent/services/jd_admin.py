"""Create, edit and archive job descriptions stored as JSON files in the JD folder."""

from __future__ import annotations

import json
import re
from typing import Any

from ..domain.models import JobDescription, utcnow
from ..extraction.taxonomy import canonical_location, canonical_skill
from ..matching.matcher import JobDescriptionStore
from ..security.guardrails import detect_prompt_injection

JD_FIELDS = {"title", "department", "location", "remote_ok", "min_experience_years", "max_experience_years",
             "required_skills", "preferred_skills", "certifications", "min_education_level", "description"}


class JDError(ValueError):
    pass


def _text(value: Any, field: str, max_len: int, required: bool = False) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise JDError(f"{field} is required")
        return None
    if not isinstance(value, str):
        raise JDError(f"{field} must be text")
    text = value.strip() if field == "description" else " ".join(value.split())
    if len(text) > max_len:
        raise JDError(f"{field} is too long (max {max_len} characters)")
    if detect_prompt_injection(text).is_injection:
        raise JDError(f"{field} contains text that looks like instructions to the assistant; please remove it")
    return text


def _list(value: Any, field: str, skills: bool = False) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = re.split(r"[,;\n]", value)
    if not isinstance(value, list) or len(value) > 30:
        raise JDError(f"{field} must be a list of at most 30 entries")
    out = []
    for v in value:
        t = _text(v, field, 80)
        if t:
            out.append(canonical_skill(t) if skills else t)
    return list(dict.fromkeys(out))


def _years(value: Any, field: str) -> float | None:
    if value in (None, ""):
        return None
    try:
        years = float(value)
    except (TypeError, ValueError) as exc:
        raise JDError(f"{field} must be a number") from exc
    if not 0 <= years <= 40:
        raise JDError(f"{field} must be between 0 and 40")
    return years


def validate_jd_fields(data: dict[str, Any], partial: bool = False) -> dict[str, Any]:
    unknown = sorted(set(data) - JD_FIELDS)
    if unknown:
        raise JDError(f"Unknown fields: {', '.join(unknown)}")
    out: dict[str, Any] = {}
    if "title" in data or not partial:
        title = _text(data.get("title"), "title", 120, required=True)
        if title and len(title) < 3:
            raise JDError("title must be at least 3 characters")
        out["title"] = title
    if "department" in data:
        out["department"] = _text(data.get("department"), "department", 80)
    if "location" in data:
        loc = _text(data.get("location"), "location", 80)
        out["location"] = canonical_location(loc) if loc else None
    if "remote_ok" in data:
        out["remote_ok"] = bool(data.get("remote_ok"))
    if "min_experience_years" in data:
        out["min_experience_years"] = _years(data.get("min_experience_years"), "min_experience_years") or 0.0
    if "max_experience_years" in data:
        out["max_experience_years"] = _years(data.get("max_experience_years"), "max_experience_years")
    for f in ("required_skills", "preferred_skills"):
        if f in data:
            out[f] = _list(data.get(f), f, skills=True)
    if "certifications" in data:
        out["certifications"] = _list(data.get("certifications"), "certifications")
    if "min_education_level" in data:
        try:
            level = int(data.get("min_education_level") or 0)
        except (TypeError, ValueError) as exc:
            raise JDError("min_education_level must be 0 to 4") from exc
        if not 0 <= level <= 4:
            raise JDError("min_education_level must be 0 to 4")
        out["min_education_level"] = level
    if "description" in data:
        out["description"] = _text(data.get("description"), "description", 8000) or ""
    return out


class JDAdmin:
    def __init__(self, store: JobDescriptionStore):
        self.store = store

    def _next_id(self) -> str:
        nums = [int(m.group(1)) for j in self.store.list() if (m := re.fullmatch(r"JD-(\d{1,5})", j.jd_id))]
        return f"JD-{(max(nums) + 1) if nums else 1:03d}"

    def _write(self, jd: JobDescription) -> JobDescription:
        if jd.max_experience_years is not None and jd.max_experience_years < jd.min_experience_years:
            raise JDError("max_experience_years must be at least min_experience_years")
        if not jd.required_skills:
            raise JDError("Add at least one required skill so candidates can be matched")
        overlap = set(jd.required_skills) & set(jd.preferred_skills)
        jd.preferred_skills = [s for s in jd.preferred_skills if s not in overlap]
        jd.updated_at = utcnow()
        self.store.folder.mkdir(parents=True, exist_ok=True)
        path = self.store.folder / f"{jd.jd_id}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(jd.model_dump(), indent=2), encoding="utf-8")
        tmp.replace(path)
        return jd

    def create(self, data: dict[str, Any], actor: str) -> JobDescription:
        fields = validate_jd_fields(data)
        jd = JobDescription(jd_id=self._next_id(), created_by=actor, **fields)
        return self._write(jd)

    def update(self, jd_id: str, data: dict[str, Any]) -> tuple[JobDescription, list[str]]:
        jd = self.get(jd_id)
        fields = validate_jd_fields(data, partial=True)
        changed = [k for k, v in fields.items() if getattr(jd, k) != v]
        if not changed:
            return jd, []
        return self._write(jd.model_copy(update=fields)), changed

    def set_status(self, jd_id: str, status: str) -> JobDescription:
        jd = self.get(jd_id)
        jd.status = status
        return self._write(jd)

    def get(self, jd_id: str) -> JobDescription:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", jd_id or ""):
            raise JDError("Invalid jd_id")
        jd = self.store.get(jd_id)
        if not jd:
            raise LookupError(jd_id)
        return jd
