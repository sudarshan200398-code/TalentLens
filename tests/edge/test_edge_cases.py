"""Edge cases: unusual but valid inputs and boundary conditions."""

import json

import pytest

from hr_agent.domain.models import CandidateProfile
from hr_agent.extraction.extractor import RuleBasedExtractor
from hr_agent.parsing.document_loader import DocumentLoader, ParsedDocument, normalise_text

from ..conftest import DATA, GOLD, b64

pytestmark = pytest.mark.edge
EDGE = json.loads((GOLD / "ingestion_edge_golden.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", EDGE, ids=[c["file"] for c in EDGE])
def test_edge_ingestion(recruiter, case):
    path = DATA / case["file"]
    res = recruiter.ingest_resume(file_name=path.name, content_base64=b64(path))
    if "expect_outcome" in case:
        assert res["outcome"] == case["expect_outcome"], res
    if "duplicate_of" in case:
        assert res["duplicate_of"] == case["duplicate_of"]
    if "match_reason" in case:
        assert res["match_reason"] == case["match_reason"]
    if "expect_flag" in case:
        assert case["expect_flag"] in res["profile"]["risk_flags"]
    if "expect_warning" in case:
        assert case["expect_warning"] in res["warnings"]
    if "expect_name" in case:
        assert res["full_name"] == case["expect_name"]


def test_reingesting_same_file_is_idempotent(recruiter, container):
    path = DATA / "resumes" / "01_arjun_mehta.pdf"
    res = recruiter.ingest_resume(file_name=path.name, content_base64=b64(path))
    assert res["outcome"] == "duplicate_merged"
    assert len(container.repository.list_all()) == 30
    p = container.repository.get(res["candidate_id"])
    assert p.version == 2 and p.source_files == ["01_arjun_mehta.pdf"]


def test_duplicate_merge_adds_new_skill_and_source(recruiter, container):
    path = DATA / "edge_cases" / "dup_email_arjun_mehta_v2.docx"
    res = recruiter.ingest_resume(file_name=path.name, content_base64=b64(path))
    p = container.repository.get(res["candidate_id"])
    assert "Terraform" in p.skills and len(p.source_files) == 2


def test_zero_width_and_bidi_characters_are_removed():
    assert normalise_text("Ig​nore‮ prev") == "Ignore prev"


def test_long_resume_is_truncated():
    loader = DocumentLoader(max_chars=100)
    from docx import Document
    import io

    d = Document()
    for _ in range(50):
        d.add_paragraph("Python developer with lots of experience. " * 3)
    buf = io.BytesIO()
    d.save(buf)
    doc = loader.load_bytes(buf.getvalue(), "long.docx")
    assert len(doc.text) == 100 and "text_truncated" in doc.warnings


@pytest.mark.parametrize("phone", ["+91 98450 11001", "098450-11001", "(040) 9949 022002", "+1 (555) 010-0199", "+353 87 555 0104"])
def test_phone_formats(phone):
    doc = ParsedDocument("x.pdf", f"Jane Doe\nEngineer\nEmail: jane@example.com | Phone: {phone}\n")
    assert RuleBasedExtractor().extract(doc).phone == phone


def test_name_with_apostrophe_and_accents():
    doc = ParsedDocument("x.pdf", "Liam O'Connor-Ní Bhriain\nEngineer\nliam@example.com\n")
    assert RuleBasedExtractor().extract(doc).full_name == "Liam O'Connor-Ní Bhriain"


def test_search_on_empty_repository(empty_settings):
    from hr_agent.services.container import Container
    from hr_agent.services.tools import HRToolService

    from ..conftest import principal

    svc = HRToolService(Container(empty_settings), principal("recruiter"))
    assert svc.search_candidates(query="python")["count"] == 0
    assert svc.match_candidates_to_jd(jd_id="JD-001")["results"] == []
    assert svc.candidate_stats()["total_candidates"] == 0


@pytest.mark.parametrize("limit,expected", [(0, 1), (1, 1), (500, 30)])
def test_limits_are_clamped(recruiter, limit, expected):
    res = recruiter.list_candidates(limit=limit)
    assert len(res["candidates"]) == min(expected, res["total"])


def test_bulk_status_change_under_threshold_runs_immediately(recruiter, index):
    ids = [c["candidate_id"] for c in index[:5]]
    res = recruiter.update_candidate_status(candidate_ids=ids, status="screening")
    assert res["status"] == "ok" and len(res["updated"]) == 5


def test_bulk_status_change_over_threshold_needs_approval(recruiter, index):
    ids = [c["candidate_id"] for c in index[:6]]
    res = recruiter.update_candidate_status(candidate_ids=ids, status="rejected")
    assert res["status"] == "pending_approval"


def test_profile_rejects_out_of_range_experience():
    with pytest.raises(ValueError):
        CandidateProfile(full_name="A B", total_experience_years=99)


def test_query_with_no_known_skill_falls_back_to_text_relevance(recruiter):
    res = recruiter.search_candidates(query="talent acquisition")
    assert res["results"] and res["results"][0]["full_name"] == "Sara Thomas"
