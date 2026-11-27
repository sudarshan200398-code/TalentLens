"""Regression: extraction accuracy on the golden resumes must not degrade."""

import json
import re

import pytest

from hr_agent.extraction.extractor import RuleBasedExtractor, split_sections
from hr_agent.extraction.taxonomy import canonical_location, degree_level, find_certifications, find_skills
from hr_agent.parsing.document_loader import DocumentLoader

from ..conftest import DATA, GOLD

pytestmark = pytest.mark.regression
GOLDEN = json.loads((GOLD / "extraction_golden.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", GOLDEN, ids=[g["file"] for g in GOLDEN])
def test_golden_resume_fields(case):
    doc = DocumentLoader().load_path(DATA / case["file"])
    p = RuleBasedExtractor(reference_year=2026).extract(doc)
    e = case["expected"]
    assert p.full_name == e["full_name"]
    assert p.email == e["email"]
    assert re.sub(r"\D", "", p.phone or "") == e["phone_digits"]
    assert p.location == e["location"]
    assert p.current_title == e["current_title"]
    assert p.total_experience_years == e["total_experience_years"]
    assert set(p.skills) == set(e["skills"])
    assert set(p.certifications) == set(e["certifications"])
    assert p.highest_education_level == e["highest_education_level"]
    assert p.candidate_id == case["candidate_id"]
    assert p.extraction_confidence >= 0.8


def test_skill_aliases_are_canonicalised():
    assert set(find_skills("k8s, Postgres, sklearn, RESTful APIs, golang, C#, .NET Core")) == {
        "Kubernetes", "PostgreSQL", "scikit-learn", "REST APIs", "Go", "C#", ".NET"}


def test_ambiguous_words_are_not_skills_in_documents():
    text = "I excel at teamwork. We go to the rest of the meetings in spring."
    assert find_skills(text) == []


def test_lenient_mode_for_typed_queries():
    assert set(find_skills("react and excel people", strict=False)) == {"React", "Excel"}


def test_certification_detection():
    assert set(find_certifications("Certified: AZ-104, CKA and PMP")) == {"AZ-104 Azure Administrator", "CKA", "PMP"}


@pytest.mark.parametrize("text,level", [
    ("Ph.D in Physics", 4), ("M.Tech in AI", 3), ("MBA", 3), ("B.Sc, Mumbai University", 2), ("BCA, Mumbai University", 2),
    ("Diploma in Mechanical", 1), ("High school", 0)])
def test_degree_levels(text, level):
    assert degree_level(text) == level


def test_location_synonyms():
    assert canonical_location("Bengaluru, Karnataka") == "Bangalore"
    assert canonical_location("Gurugram") == "Gurgaon"


def test_section_splitter_handles_heading_variants():
    s = split_sections("Jane Doe\nTechnical Skills:\nPython\nWORK EXPERIENCE\nDev | X | 2020 - 2022\nEducation\nB.Tech")
    assert s["skills"] == "Python" and "Dev" in s["experience"] and s["education"] == "B.Tech"


def test_experience_years_computed_from_ranges_when_not_stated():
    from hr_agent.parsing.document_loader import ParsedDocument

    doc = ParsedDocument("x.pdf", "Jane Doe\njane@example.com\nExperience\nDev | A | 2015 - 2018\nLead | B | 2017 - 2021\n")
    assert RuleBasedExtractor(2026).extract(doc).total_experience_years == 6
