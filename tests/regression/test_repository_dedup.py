"""Regression: Excel repository persistence and duplicate detection."""

import pytest
from openpyxl import load_workbook

from hr_agent.domain.models import CandidateProfile, CandidateStatus
from hr_agent.repository.excel_repository import ExcelCandidateRepository
from hr_agent.services.dedup import DuplicateDetector, merge_profiles, normalise_email, normalise_phone_key

pytestmark = pytest.mark.regression


def test_upsert_create_update_delete(tmp_path):
    repo = ExcelCandidateRepository(tmp_path / "t.xlsx")
    p = CandidateProfile(full_name="Jane Doe", email="jane@example.com", skills=["Python"])
    repo.upsert(p)
    assert repo.get(p.candidate_id).version == 1
    p.status = CandidateStatus.SHORTLISTED
    repo.upsert(p)
    got = repo.get(p.candidate_id)
    assert got.version == 2 and got.status == CandidateStatus.SHORTLISTED and got.skills == ["Python"]
    assert repo.delete(p.candidate_id) and repo.get(p.candidate_id) is None
    wb = load_workbook(tmp_path / "t.xlsx")
    assert [r[2] for r in wb["ChangeLog"].iter_rows(min_row=2, values_only=True)] == ["create", "update", "delete"]


def test_workbook_has_named_table(container):
    wb = load_workbook(container.settings.excel_path)
    assert "CandidatesTable" in wb["Candidates"].tables


def test_seeded_repository_has_30_candidates(container):
    assert len(container.repository.list_all()) == 30


@pytest.mark.parametrize("a,b", [("Jane.Doe@Example.com ", "jane.doe@example.com"), ("jane+jobs@example.com", "jane@example.com")])
def test_email_normalisation(a, b):
    assert normalise_email(a) == normalise_email(b)


@pytest.mark.parametrize("a,b", [("+91 98450 11001", "098450-11001"), ("(984) 501-1001", "9845011001")])
def test_phone_normalisation(a, b):
    assert normalise_phone_key(a) == normalise_phone_key(b)


def test_duplicate_strengths():
    existing = [CandidateProfile(full_name="Jane Doe", email="jane@example.com", phone="+1 555 010 0000", location="Pune", skills=["Python"])]
    d = DuplicateDetector()
    assert d.find(CandidateProfile(full_name="J Doe", email="JANE@example.com"), existing).reason == "email"
    assert d.find(CandidateProfile(full_name="J Doe", phone="555-010-0000"), existing).reason == "phone"
    m = d.find(CandidateProfile(full_name="Jane Doe", email="other@example.com", location="Pune"), existing)
    assert m.strength == "possible"
    assert d.find(CandidateProfile(full_name="Someone Else", email="x@example.com"), existing) is None


def test_merge_keeps_union_of_skills_and_sources():
    a = CandidateProfile(full_name="Jane Doe", email="j@example.com", skills=["Python"], source_files=["a.pdf"])
    b = CandidateProfile(full_name="Jane Doe", email="j@example.com", skills=["Docker"], source_files=["b.docx"])
    m = merge_profiles(a, b)
    assert m.skills == ["Python", "Docker"] and m.source_files == ["a.pdf", "b.docx"]
