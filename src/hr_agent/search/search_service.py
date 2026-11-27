"""Natural-language candidate search.

``parse_query`` turns "senior python developers in Bangalore with 5+ years and AWS" into a
structured :class:`SearchQuery` (skills, min years, location, education, certifications);
``CandidateSearchService.search`` filters on hard constraints and ranks by skill coverage +
TF-IDF relevance. With an LLM configured, the agent can also call the search tool with
structured arguments directly - both paths end in the same validated query object.
"""

from __future__ import annotations

import re

from ..domain.models import CandidateProfile, CandidateStatus, SearchHit, SearchQuery
from ..extraction.taxonomy import KNOWN_LOCATIONS, canonical_location, find_certifications, find_skills
from ..matching.matcher import profile_text
from ..repository.base import CandidateRepository
from ..security.guardrails import check_protected_attributes
from .text_index import TfidfIndex


class ProtectedAttributeError(ValueError):
    """Raised when a query tries to filter on a protected characteristic."""


_YEARS_PATTERNS = [
    (re.compile(r"(?:at least|minimum(?: of)?|min\.?|over|more than|>=?)\s*(\d{1,2})\s*\+?\s*(?:years|yrs)", re.I), "min"),
    (re.compile(r"(\d{1,2})\s*\+\s*(?:years|yrs)?", re.I), "min"),
    (re.compile(r"(\d{1,2})\s*(?:-|to)\s*(\d{1,2})\s*(?:years|yrs)", re.I), "range"),
    (re.compile(r"(?:less than|under|below|up to|<=?)\s*(\d{1,2})\s*(?:years|yrs)", re.I), "max"),
    (re.compile(r"(\d{1,2})\s*(?:years|yrs)", re.I), "min"),
]
_SENIORITY = {"junior": (0, 3), "entry level": (0, 2), "fresher": (0, 1), "mid": (3, 7), "senior": (5, None), "lead": (7, None), "principal": (10, None)}


def parse_query(text: str) -> SearchQuery:
    if check_protected_attributes(text):
        raise ProtectedAttributeError(
            "Search on protected characteristics (e.g. age, gender, religion, marital status) is not allowed."
        )
    q = SearchQuery(text=text)
    low = text.lower()
    q.skills = find_skills(text, strict=False)
    q.certifications = find_certifications(text)
    for pattern, kind in _YEARS_PATTERNS:
        m = pattern.search(text)
        if m:
            if kind == "min":
                q.min_experience_years = float(m.group(1))
            elif kind == "max":
                q.max_experience_years = float(m.group(1))
            else:
                q.min_experience_years, q.max_experience_years = float(m.group(1)), float(m.group(2))
            break
    if q.min_experience_years is None and q.max_experience_years is None:
        for word, (lo, hi) in _SENIORITY.items():
            if re.search(r"\b" + word + r"\b", low):
                q.min_experience_years = float(lo) if lo else None
                q.max_experience_years = float(hi) if hi is not None else None
                break
    for loc in KNOWN_LOCATIONS:
        if loc != "Remote" and re.search(r"\b" + re.escape(loc.lower()) + r"\b", low):
            q.location = canonical_location(loc)
            break
    if re.search(r"\b(phd|ph\.d|doctorate)\b", low):
        q.min_education_level = 4
    elif re.search(r"\b(master'?s?|m\.?tech|msc|m\.s\.|mba|postgraduate)\b", low):
        q.min_education_level = 3
    for status in CandidateStatus:
        if re.search(r"\b" + re.escape(status.value.lower()) + r"\b", low) and status != CandidateStatus.NEW:
            q.status = status
    m = re.search(r"\btop\s+(\d{1,2})\b", low)
    if m:
        q.limit = max(1, min(50, int(m.group(1))))
    return q


class CandidateSearchService:
    def __init__(self, repository: CandidateRepository):
        self.repo = repository

    def search(self, query: SearchQuery | str) -> list[SearchHit]:
        if isinstance(query, str):
            query = parse_query(query)
        elif check_protected_attributes(query.text):
            raise ProtectedAttributeError("Search on protected characteristics is not allowed.")
        candidates = self.repo.list_all()
        index = TfidfIndex({c.candidate_id: profile_text(c) for c in candidates})
        hits: list[SearchHit] = []
        for c in candidates:
            if not self._passes(c, query):
                continue
            have = {s.lower() for s in c.skills}
            matched = [s for s in query.skills if s.lower() in have]
            coverage = len(matched) / len(query.skills) if query.skills else 0.0
            rel = index.similarity(query.text or " ".join(query.skills), c.candidate_id) if (query.text or query.skills) else 0.0
            score = round(0.7 * coverage + 0.3 * min(1.0, rel * 2), 4) if query.skills else round(min(1.0, rel * 2), 4)
            if query.skills and not matched:
                continue
            if not query.skills and query.text and rel == 0 and not self._has_structured_filter(query):
                continue
            reason_bits = []
            if matched:
                reason_bits.append(f"skills: {', '.join(matched)}")
            reason_bits.append(f"{c.total_experience_years:g} yrs")
            if c.location:
                reason_bits.append(c.location)
            hits.append(SearchHit(candidate_id=c.candidate_id, full_name=c.full_name, score=score, current_title=c.current_title,
                                  location=c.location, total_experience_years=c.total_experience_years, matched_skills=matched,
                                  reason="; ".join(reason_bits)))
        hits.sort(key=lambda h: (-h.score, -h.total_experience_years, h.full_name))
        return hits[: query.limit]

    @staticmethod
    def _has_structured_filter(q: SearchQuery) -> bool:
        return any([q.location, q.min_experience_years, q.max_experience_years, q.min_education_level, q.certifications, q.status])

    @staticmethod
    def _passes(c: CandidateProfile, q: SearchQuery) -> bool:
        if q.min_experience_years is not None and c.total_experience_years < q.min_experience_years:
            return False
        if q.max_experience_years is not None and c.total_experience_years > q.max_experience_years:
            return False
        if q.location and (c.location or "").lower() != q.location.lower():
            return False
        if q.min_education_level and c.highest_education_level < q.min_education_level:
            return False
        if q.certifications:
            have = {x.lower() for x in c.certifications}
            if not all(x.lower() in have for x in q.certifications):
                return False
        if q.status and c.status != q.status:
            return False
        return True
