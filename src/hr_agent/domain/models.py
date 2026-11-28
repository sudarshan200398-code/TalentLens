"""Domain models (pydantic) shared by every layer.

These are the contracts between the parser, extractor, repository, matcher, MCP tools and
agent. Validation lives here so that bad data (from a resume, a user or an LLM) is
rejected at the boundary before it reaches Excel or Teams.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class CandidateStatus(str, Enum):
    NEW = "New"
    SCREENING = "Screening"
    SHORTLISTED = "Shortlisted"
    INTERVIEW = "Interview"
    OFFER = "Offer"
    HIRED = "Hired"
    REJECTED = "Rejected"
    ON_HOLD = "On Hold"


class Education(BaseModel):
    degree: str
    field: str | None = None
    institution: str | None = None
    year: int | None = None
    level: int = Field(0, description="0 unknown, 1 diploma, 2 bachelor, 3 master, 4 doctorate")


class Experience(BaseModel):
    title: str
    company: str | None = None
    start_year: int | None = None
    end_year: int | None = None  # None = present
    description: str | None = None


class CandidateProfile(BaseModel):
    candidate_id: str = ""
    full_name: str
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    current_title: str | None = None
    summary: str | None = None
    total_experience_years: float = 0.0
    skills: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    experience: list[Experience] = Field(default_factory=list)
    linkedin: str | None = None
    status: CandidateStatus = CandidateStatus.NEW
    source_files: list[str] = Field(default_factory=list)
    extraction_confidence: float = 0.0
    extraction_method: str = "rules"
    risk_flags: list[str] = Field(default_factory=list, description="e.g. prompt_injection, hidden_text")
    created_at: str = Field(default_factory=utcnow)
    updated_at: str = Field(default_factory=utcnow)
    version: int = 1

    @field_validator("full_name")
    @classmethod
    def _name_not_blank(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v or len(v) > 120:
            raise ValueError("full_name must be 1..120 characters")
        return v

    @field_validator("total_experience_years")
    @classmethod
    def _exp_range(cls, v: float) -> float:
        if v < 0 or v > 60:
            raise ValueError("total_experience_years out of range 0..60")
        return round(v, 1)

    @field_validator("skills", "certifications")
    @classmethod
    def _dedupe(cls, v: list[str]) -> list[str]:
        seen: dict[str, str] = {}
        for item in v:
            item = item.strip()
            if item and item.lower() not in seen:
                seen[item.lower()] = item
        return list(seen.values())

    @property
    def highest_education_level(self) -> int:
        return max((e.level for e in self.education), default=0)

    def ensure_id(self) -> str:
        if not self.candidate_id:
            basis = (self.email or self.phone or self.full_name).lower()
            self.candidate_id = "CAND-" + hashlib.sha256(basis.encode()).hexdigest()[:10].upper()
        return self.candidate_id


class JobDescription(BaseModel):
    jd_id: str
    title: str
    location: str | None = None
    remote_ok: bool = False
    min_experience_years: float = 0
    max_experience_years: float | None = None
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    min_education_level: int = 0
    description: str = ""
    department: str | None = None
    status: str = "open"  # open | archived
    created_by: str | None = None
    updated_at: str | None = None


class ScoreBreakdown(BaseModel):
    skills: float
    experience: float
    education: float
    location: float
    certifications: float
    semantic: float


class MatchResult(BaseModel):
    candidate_id: str
    full_name: str
    jd_id: str
    score: float = Field(ge=0, le=100)
    breakdown: ScoreBreakdown
    matched_skills: list[str]
    missing_skills: list[str]
    explanation: str
    risk_flags: list[str] = Field(default_factory=list)


class SearchQuery(BaseModel):
    text: str = ""
    skills: list[str] = Field(default_factory=list)
    min_experience_years: float | None = None
    max_experience_years: float | None = None
    location: str | None = None
    min_education_level: int | None = None
    certifications: list[str] = Field(default_factory=list)
    status: CandidateStatus | None = None
    limit: int = Field(10, ge=1, le=50)


class SearchHit(BaseModel):
    candidate_id: str
    full_name: str
    score: float
    current_title: str | None
    location: str | None
    total_experience_years: float
    matched_skills: list[str]
    reason: str


class IngestionOutcome(str, Enum):
    CREATED = "created"
    UPDATED = "updated"
    DUPLICATE_MERGED = "duplicate_merged"
    POSSIBLE_DUPLICATE = "possible_duplicate"
    REJECTED = "rejected"


class IngestionResult(BaseModel):
    file_name: str
    outcome: IngestionOutcome
    candidate_id: str | None = None
    full_name: str | None = None
    duplicate_of: str | None = None
    match_reason: str | None = None
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None
    profile: dict[str, Any] | None = None
