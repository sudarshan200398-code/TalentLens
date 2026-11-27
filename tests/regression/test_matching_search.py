"""Regression: JD matching ranking quality and NL search behaviour."""

import json

import pytest

from hr_agent.domain.models import JobDescription
from hr_agent.matching.matcher import WEIGHTS, JobDescriptionStore, JobMatcher
from hr_agent.search.search_service import parse_query

from ..conftest import GOLD

pytestmark = pytest.mark.regression
MATCH_GOLD = json.loads((GOLD / "matching_golden.json").read_text())
SEARCH_GOLD = json.loads((GOLD / "search_golden.json").read_text())


@pytest.mark.parametrize("case", MATCH_GOLD, ids=[c["jd_id"] for c in MATCH_GOLD])
def test_strong_fits_rank_in_top3(recruiter, case):
    res = recruiter.match_candidates_to_jd(jd_id=case["jd_id"], top_k=3)
    top3 = [r["candidate_id"] for r in res["results"]]
    for cid in case["must_be_top3"]:
        assert cid in top3


def test_scores_are_deterministic_and_bounded(container):
    jd = container.jds.get("JD-001")
    cands = container.repository.list_all()
    a = [r.model_dump() for r in JobMatcher().rank(jd, cands, top_k=30)]
    b = [r.model_dump() for r in JobMatcher().rank(jd, cands, top_k=30)]
    assert a == b
    assert all(0 <= r["score"] <= 100 for r in a)
    assert a == sorted(a, key=lambda r: (-r["score"], r["full_name"]))


def test_weights_sum_to_one():
    assert abs(sum(WEIGHTS.values()) - 1) < 1e-9


def test_explanation_lists_missing_skills(container):
    jd = JobDescription(jd_id="JD-T", title="Go dev", required_skills=["Go", "Python"])
    cand = next(c for c in container.repository.list_all() if c.full_name == "Arjun Mehta")
    r = JobMatcher().score(jd, cand)
    assert "Go" in r.missing_skills and "missing: Go" in r.explanation


def test_free_text_jd_parsing():
    jd = JobDescriptionStore.from_text("Senior Kubernetes Engineer\nLocation: Hyderabad\nMust have 5+ years with Kubernetes, Terraform and Azure.\nNice to have: Docker")
    assert jd.location == "Hyderabad" and jd.min_experience_years == 5
    assert set(jd.required_skills) == {"Kubernetes", "Terraform", "Azure"} and jd.preferred_skills == ["Docker"]


@pytest.mark.parametrize("text,expect", [
    ("python developers in Bangalore with 5+ years", {"skills": ["Python"], "location": "Bangalore", "min_experience_years": 5}),
    ("at least 3 years of Selenium", {"skills": ["Selenium"], "min_experience_years": 3}),
    ("2-4 years SQL", {"min_experience_years": 2, "max_experience_years": 4}),
    ("junior react devs", {"skills": ["React"], "max_experience_years": 3}),
    ("phd machine learning", {"min_education_level": 4}),
    ("top 3 java", {"limit": 3}),
])
def test_parse_query(text, expect):
    q = parse_query(text).model_dump()
    for k, v in expect.items():
        assert q[k] == v, (k, q[k])


def test_search_golden_recall(recruiter):
    recalls = []
    for case in SEARCH_GOLD:
        got = {h["candidate_id"] for h in recruiter.search_candidates(query=case["query"], limit=50)["results"]}
        rel = set(case["relevant"])
        recalls.append(len(got & rel) / len(rel) if rel else 1.0)
    assert sum(recalls) / len(recalls) >= 0.9
