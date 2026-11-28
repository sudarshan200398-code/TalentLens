"""Natural-language candidate search.

``parse_query`` turns "senior python developers in Bangalore with 5+ years and AWS" into a
structured :class:`SearchQuery` (skills, min years, location, education, certifications);
``CandidateSearchService.search`` filters on hard constraints and ranks by skill coverage +
TF-IDF relevance. With an LLM configured, the agent can also call the search tool with
structured arguments directly - both paths end in the same validated query object.
"""

from __future__ import annotations

import re
import unicodedata

from rapidfuzz import fuzz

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


FUZZY_NAME_THRESHOLD = 75
DIRECT_MATCH = 0.85  # scores at or above this come from an exact ID / e-mail / name substring


def _prefer_direct(scored: list[tuple[CandidateProfile, float]]) -> list[tuple[CandidateProfile, float]]:
    """Typo-tolerant matches are a fallback: once any direct match exists, drop the fuzzy-only ones."""
    if any(s >= DIRECT_MATCH for _, s in scored):
        return [(c, s) for c, s in scored if s >= DIRECT_MATCH]
    return scored
_ID_LIKE = re.compile(r"^cand-?[a-z0-9]*$", re.I)


def _fold(text: str) -> str:
    """Lower-case, strip accents and squeeze spaces, so "jose alvarez" finds "José Álvarez"."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    return " ".join("".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower().split())


def identity_score(c: CandidateProfile, text: str, match_contacts: bool = True, fuzzy: bool = True) -> float:
    """How well ``text`` names this candidate: by candidate ID, name or e-mail.

    1.0 exact ID / e-mail, 0.95 name substring (case-insensitive, so "AAR" finds "Aarav"),
    otherwise RapidFuzz ``partial_ratio`` on the name scaled to 0..0.9 when it reaches 75.
    E-mail is only searched for roles that may see contact details, so masked roles cannot
    probe for addresses.
    """
    t = _fold(text)
    if len(t) < 2:
        return 0.0
    cid = c.candidate_id.lower()
    if t == cid or (_ID_LIKE.match(t) and len(t) >= 6 and t in cid):
        return 1.0
    if match_contacts and c.email:
        email = c.email.lower()
        if t == email:
            return 1.0
        if ("@" in t or len(t) >= 4) and t in email:
            return 0.9
    if "@" in t:  # an e-mail-shaped query is only ever matched against e-mails
        return 0.0
    name = _fold(c.full_name)
    if t in name:
        return 0.95 if (name.startswith(t) or f" {t}" in name) else 0.85
    if fuzzy and len(t) >= 4:
        ratio = fuzz.partial_ratio(t, name)
        if ratio >= FUZZY_NAME_THRESHOLD:
            return round(0.9 * ratio / 100, 4)
    return 0.0


class CandidateSearchService:
    def __init__(self, repository: CandidateRepository):
        self.repo = repository

    def suggest(self, prefix: str, limit: int = 8, match_contacts: bool = True) -> list[tuple[CandidateProfile, float]]:
        """Typeahead: candidates whose ID, name (or e-mail) match the typed text."""
        scored = [(c, identity_score(c, prefix, match_contacts)) for c in self.repo.list_all()]
        scored = _prefer_direct([(c, s) for c, s in scored if s > 0])
        scored.sort(key=lambda cs: (-cs[1], cs[0].full_name))
        return scored[: max(1, min(limit, 20))]

    def search(self, query: SearchQuery | str, match_contacts: bool = True) -> list[SearchHit]:
        if isinstance(query, str):
            query = parse_query(query)
        elif check_protected_attributes(query.text):
            raise ProtectedAttributeError("Search on protected characteristics is not allowed.")
        candidates = self.repo.list_all()
        # A query with no skills or filters may be a person's name, ID or e-mail ("Aarav Sharma", "AAR").
        # Fuzzy name matching is limited to those queries so "java" does not pull in "Javed".
        free_text = bool(query.text) and not query.skills and not self._has_structured_filter(query)
        identity: dict[str, float] = {}
        if free_text:
            for c in candidates:
                s = identity_score(c, query.text, match_contacts)
                if s > 0:
                    identity[c.candidate_id] = s
        if identity:
            kept = _prefer_direct([(c, identity[c.candidate_id]) for c in candidates if c.candidate_id in identity])
            hits = [self._identity_hit(c, s) for c, s in kept]
            hits.sort(key=lambda h: (-h.score, h.full_name))
            return hits[: query.limit]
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
    def _identity_hit(c: CandidateProfile, score: float) -> SearchHit:
        how = "exact match" if score >= 1.0 else "name match" if score >= 0.85 else "similar name"
        bits = [how, f"{c.total_experience_years:g} yrs"] + ([c.location] if c.location else [])
        return SearchHit(candidate_id=c.candidate_id, full_name=c.full_name, score=score, current_title=c.current_title,
                         location=c.location, total_experience_years=c.total_experience_years, matched_skills=[],
                         reason="; ".join(bits))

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
