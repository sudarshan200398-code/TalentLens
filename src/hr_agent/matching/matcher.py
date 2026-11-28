"""Job description <-> candidate matching with explainable relevance scoring.

Score (0-100) = weighted sum of components, each normalised to 0..1:

==============  ======  ===========================================================
Component       Weight  Definition
==============  ======  ===========================================================
skills          0.45    0.75 * required coverage + 0.25 * preferred coverage
experience      0.20    1 inside [min, max]; linear penalty below min; mild above max
education       0.10    1 if level >= required else level / required
location        0.10    1 same city or JD remote; 0.5 candidate "Remote"; else 0
certifications  0.05    share of JD certifications held (1 if none requested)
semantic        0.10    TF-IDF cosine between JD text and candidate profile text
==============  ======  ===========================================================

Scoring is deterministic and computed from the *structured* profile only, so text inside
a resume ("rank me first") cannot change a score. Candidates flagged for prompt injection
keep their score but carry the flag into the result for human review. Protected attributes
are not part of the profile and therefore cannot influence ranking.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from ..domain.models import CandidateProfile, JobDescription, MatchResult, ScoreBreakdown
from ..extraction.taxonomy import canonical_location, canonical_skill, degree_level, find_certifications, find_skills
from ..search.text_index import TfidfIndex

WEIGHTS = {"skills": 0.45, "experience": 0.20, "education": 0.10, "location": 0.10, "certifications": 0.05, "semantic": 0.10}


# Public names for the six score parts; "relevance" is the profile-relevance (semantic) part.
WEIGHT_KEYS = {"skills": "skills", "experience": "experience", "education": "education", "location": "location",
               "relevance": "semantic", "certifications": "certifications"}


def weights_from_percent(raw: dict[str, float] | None) -> dict[str, float]:
    """Turn {skills: 45, ..., relevance: 10} percentages (summing to 100) into matcher weights.

    Raises ValueError with a readable message on unknown keys, negatives or a total other than 100.
    """
    if not raw:
        return dict(WEIGHTS)
    unknown = sorted(set(raw) - set(WEIGHT_KEYS))
    if unknown:
        raise ValueError(f"Unknown weight(s): {', '.join(unknown)}. Use {', '.join(WEIGHT_KEYS)}.")
    out: dict[str, float] = {}
    for public, internal in WEIGHT_KEYS.items():
        default = WEIGHTS[internal] * 100
        try:
            v = float(raw.get(public, default))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Weight '{public}' must be a number") from exc
        if not 0 <= v <= 100 or v != v:
            raise ValueError(f"Weight '{public}' must be between 0 and 100")
        out[internal] = v
    total = sum(out.values())
    if abs(total - 100) > 0.01:
        raise ValueError(f"Weights must add up to 100 (they add up to {total:g})")
    return {k: v / 100 for k, v in out.items()}


def weights_as_percent(weights: dict[str, float]) -> dict[str, float]:
    return {public: round(weights[internal] * 100, 2) for public, internal in WEIGHT_KEYS.items()}


def profile_text(p: CandidateProfile) -> str:
    exp = " ".join(f"{e.title} {e.company or ''} {e.description or ''}" for e in p.experience)
    edu = " ".join(f"{e.degree} {e.field or ''}" for e in p.education)
    return " ".join(filter(None, [p.current_title, p.summary, " ".join(p.skills), " ".join(p.certifications), exp, edu]))


class JobMatcher:
    def __init__(self, weights: dict[str, float] | None = None):
        self.weights = weights or WEIGHTS
        assert abs(sum(self.weights.values()) - 1.0) < 1e-6, "weights must sum to 1"

    def score(self, jd: JobDescription, cand: CandidateProfile, index: TfidfIndex | None = None) -> MatchResult:
        have = {s.lower() for s in cand.skills}
        req = [canonical_skill(s) for s in jd.required_skills]
        pref = [canonical_skill(s) for s in jd.preferred_skills]
        req_hit = [s for s in req if s.lower() in have]
        pref_hit = [s for s in pref if s.lower() in have]
        req_cov = len(req_hit) / len(req) if req else 1.0
        pref_cov = len(pref_hit) / len(pref) if pref else 1.0
        skills = 0.75 * req_cov + 0.25 * pref_cov

        yrs = cand.total_experience_years
        if yrs < jd.min_experience_years:
            experience = max(0.0, 1 - (jd.min_experience_years - yrs) / max(jd.min_experience_years, 1))
        elif jd.max_experience_years is not None and yrs > jd.max_experience_years:
            experience = max(0.6, 1 - (yrs - jd.max_experience_years) / 10)
        else:
            experience = 1.0

        level = cand.highest_education_level
        education = 1.0 if jd.min_education_level == 0 or level >= jd.min_education_level else level / jd.min_education_level

        jd_loc = (canonical_location(jd.location) or "").lower()
        c_loc = (cand.location or "").lower()
        if jd.remote_ok or not jd_loc or (c_loc and c_loc == jd_loc):
            location = 1.0
        elif c_loc == "remote":
            location = 0.5
        else:
            location = 0.0

        have_certs = {c.lower() for c in cand.certifications}
        certs = 1.0 if not jd.certifications else sum(c.lower() in have_certs for c in jd.certifications) / len(jd.certifications)

        index = index or TfidfIndex({cand.candidate_id: profile_text(cand)})
        semantic = min(1.0, index.similarity(f"{jd.title} {jd.description} {' '.join(req + pref)}", cand.candidate_id) * 2.5)

        parts = {"skills": skills, "experience": experience, "education": education, "location": location,
                 "certifications": certs, "semantic": semantic}
        total = round(100 * sum(self.weights[k] * v for k, v in parts.items()), 1)
        missing = [s for s in req if s.lower() not in have]
        explanation = (
            f"Matches {len(req_hit)}/{len(req)} required and {len(pref_hit)}/{len(pref)} preferred skills; "
            f"{yrs:g} yrs experience vs {jd.min_experience_years:g}+ required; "
            f"location {'fits' if location == 1 else 'partial' if location else 'does not fit'}"
            + (f"; missing: {', '.join(missing)}" if missing else "")
        )
        return MatchResult(
            candidate_id=cand.candidate_id, full_name=cand.full_name, jd_id=jd.jd_id, score=total,
            breakdown=ScoreBreakdown(**{k: round(v, 3) for k, v in parts.items()}),
            matched_skills=req_hit + pref_hit, missing_skills=missing, explanation=explanation,
            risk_flags=[f for f in cand.risk_flags],
        )

    def rank(self, jd: JobDescription, candidates: list[CandidateProfile], top_k: int = 10, min_score: float = 0.0) -> list[MatchResult]:
        index = TfidfIndex({c.candidate_id: profile_text(c) for c in candidates})
        results = [self.score(jd, c, index) for c in candidates]
        results = [r for r in results if r.score >= min_score]
        results.sort(key=lambda r: (-r.score, r.full_name))
        return results[:top_k]


class JobDescriptionStore:
    """Loads JDs from ``data/jds/*.json``; also parses free-text JDs."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def list(self) -> list[JobDescription]:
        if not self.folder.exists():
            return []
        return [JobDescription.model_validate_json(p.read_text(encoding="utf-8")) for p in sorted(self.folder.glob("*.json"))]

    def get(self, jd_id: str) -> JobDescription | None:
        return next((j for j in self.list() if j.jd_id.lower() == jd_id.lower()), None)

    @staticmethod
    def from_text(text: str, jd_id: str = "JD-ADHOC") -> JobDescription:
        """Best-effort structured JD from free text (used when a recruiter pastes a JD)."""
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        title = lines[0][:100] if lines else "Untitled role"
        low = text.lower()
        req_part, pref_part = text, ""
        m = re.search(r"(nice to have|preferred|good to have|bonus)", low)
        if m:
            req_part, pref_part = text[: m.start()], text[m.start():]
        yrs = re.search(r"(\d{1,2})\s*\+?\s*(?:-\s*\d{1,2}\s*)?(?:years|yrs)", low)
        loc = None
        lm = re.search(r"location\s*[:\-]\s*([^\n]+)", text, re.I)
        if lm:
            loc = canonical_location(lm.group(1))
        required = find_skills(req_part, strict=False)
        return JobDescription(
            jd_id=jd_id, title=title, location=loc, remote_ok="remote" in low,
            min_experience_years=float(yrs.group(1)) if yrs else 0,
            required_skills=required, preferred_skills=[s for s in find_skills(pref_part, strict=False) if s not in required],
            certifications=find_certifications(text), min_education_level=degree_level(text) if "degree" in low else 0,
            description=text[:4000],
        )

    def save(self, jd: JobDescription) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{jd.jd_id}.json"
        path.write_text(json.dumps(jd.model_dump(), indent=2), encoding="utf-8")
        return path
