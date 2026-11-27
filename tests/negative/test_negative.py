"""Negative tests: invalid input, failures in dependencies, misuse."""

import base64
import io
import zipfile

import httpx
import pytest

from hr_agent.integrations.graph_client import GraphClient, GraphError
from hr_agent.notifications.notifiers import NotificationEvent, OutboxNotifier, SafeNotifier, TeamsWebhookNotifier
from hr_agent.parsing.document_loader import DocumentError, DocumentLoader
from hr_agent.repository.excel_repository import ExcelCandidateRepository, RepositoryError

pytestmark = pytest.mark.negative


@pytest.mark.parametrize("cid", ["", "123", "CAND-", "cand-xyz", "CAND-'; DROP TABLE", "../../etc/passwd"])
def test_invalid_candidate_ids(recruiter, cid):
    assert recruiter.get_candidate(candidate_id=cid)["status"] == "error"


def test_unknown_candidate_returns_not_found(recruiter):
    assert recruiter.get_candidate(candidate_id="CAND-0000000000")["status"] == "not_found"


def test_unknown_jd(recruiter):
    res = recruiter.match_candidates_to_jd(jd_id="JD-999")
    assert res["status"] == "not_found" and "JD-001" in res["available"]


@pytest.mark.parametrize("jd", ["", "JD 1; rm -rf", "x" * 100])
def test_invalid_jd_id(recruiter, jd):
    assert recruiter.match_candidates_to_jd(jd_id=jd)["status"] == "error"


def test_bad_base64(recruiter):
    assert recruiter.ingest_resume(file_name="a.pdf", content_base64="***not-base64***")["status"] == "error"


def test_unknown_status(recruiter, index):
    res = recruiter.update_candidate_status(candidate_ids=[index[0]["candidate_id"]], status="promoted")
    assert res["status"] == "error" and "Allowed" in res["error"]


def test_empty_candidate_ids(recruiter):
    assert recruiter.update_candidate_status(candidate_ids=[], status="Shortlisted")["status"] == "error"


def test_query_too_long(recruiter):
    assert recruiter.search_candidates(query="python " * 100)["status"] == "error"


def test_delete_requires_reason(recruiter, index):
    assert recruiter.delete_candidate(candidate_id=index[0]["candidate_id"], reason="")["status"] == "error"


def test_oversized_file_rejected():
    with pytest.raises(DocumentError, match="limit"):
        DocumentLoader(max_bytes=10).load_bytes(b"%PDF-" + b"0" * 100, "big.pdf")


@pytest.mark.parametrize("name", ["a.exe", "a.docm", "a", "a.pdf.exe", "resume.html"])
def test_disallowed_extensions(name):
    with pytest.raises(DocumentError, match="Unsupported"):
        DocumentLoader().load_bytes(b"data", name)


def test_path_traversal_file_name_is_neutralised():
    with pytest.raises(DocumentError):
        DocumentLoader().load_bytes(b"not a pdf", "../../etc/passwd.pdf")


def _zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, d in files.items():
            z.writestr(n, d)
    return buf.getvalue()


def test_macro_enabled_docx_rejected():
    with pytest.raises(DocumentError, match="Macro"):
        DocumentLoader().load_bytes(_zip({"word/document.xml": b"<x/>", "word/vbaProject.bin": b"x"}), "m.docx")


def test_docx_missing_document_part_rejected():
    with pytest.raises(DocumentError, match="missing"):
        DocumentLoader().load_bytes(_zip({"foo.xml": b"x"}), "m.docx")


def test_encrypted_or_garbage_pdf_rejected():
    with pytest.raises(DocumentError):
        DocumentLoader().load_bytes(b"%PDF-1.7\n" + bytes(range(256)) * 4, "g.pdf")


def test_corrupt_workbook_raises_repository_error(tmp_path):
    path = tmp_path / "bad.xlsx"
    path.write_bytes(b"not an xlsx")
    with pytest.raises(RepositoryError):
        ExcelCandidateRepository(path).list_all()


def test_invalid_row_in_workbook_is_skipped(container):
    from openpyxl import load_workbook

    wb = load_workbook(container.settings.excel_path)
    wb["Candidates"].append(["CAND-BROKEN0001", "", None, None, None, None, "not-a-number"])
    wb.save(container.settings.excel_path)
    assert len(container.repository.list_all()) == 30


def test_notification_unknown_event_type():
    with pytest.raises(ValueError):
        NotificationEvent("hack", "t")


def test_teams_webhook_requires_https():
    with pytest.raises(ValueError):
        TeamsWebhookNotifier("http://example.com/hook")


def test_failing_webhook_falls_back_to_outbox(tmp_path):
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    outbox = OutboxNotifier(tmp_path / "o.jsonl")
    res = SafeNotifier(TeamsWebhookNotifier("https://example.com/hook", http=http), outbox).send(NotificationEvent("custom", "hi"))
    assert res["channel"] == "outbox" and len(outbox.read()) == 1


def test_notifier_crash_does_not_fail_ingestion(container, monkeypatch):
    from hr_agent.services.tools import HRToolService

    from ..conftest import DATA, b64, principal

    class Boom:
        def send(self, e):
            raise RuntimeError("teams down")

    container.__dict__["notifier"] = Boom()
    container.__dict__.pop("ingestion", None)
    svc = HRToolService(container, principal("recruiter"))
    p = DATA / "edge_cases" / "unicode_zoe_muller.docx"
    assert svc.ingest_resume(file_name=p.name, content_base64=b64(p))["outcome"] == "created"


def test_graph_retries_then_raises(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(429, headers={"Retry-After": "0"})

    g = GraphClient(lambda: "t", http=httpx.Client(base_url="https://graph.test", transport=httpx.MockTransport(handler)), max_retries=2)
    with pytest.raises(GraphError) as ei:
        g.request("GET", "/me")
    assert ei.value.status == 429 and calls["n"] == 3


def test_graph_4xx_not_retried():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(403, json={"error": {"message": "Forbidden"}})

    g = GraphClient(lambda: "t", http=httpx.Client(base_url="https://graph.test", transport=httpx.MockTransport(handler)))
    with pytest.raises(GraphError, match="Forbidden"):
        g.request("GET", "/drives/x")
    assert calls["n"] == 1


async def test_agent_rejects_empty_and_oversized_input(settings, container):
    from hr_agent.agents.hr_assistant import HRAssistant

    from ..conftest import principal

    async with HRAssistant(principal("recruiter"), settings=settings, container=container, transport="inprocess") as a:
        assert "input too long" in await a.ask("x" * 2500)
        assert "control characters" in await a.ask("find\x00 python")
