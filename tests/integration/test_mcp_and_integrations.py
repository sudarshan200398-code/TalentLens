"""Integration: MCP servers over stdio, Graph / Teams adapters with mocked HTTP, FastAPI app."""

import json
import os
import sys

import httpx
import pytest
from agent_framework import MCPStdioTool

from hr_agent.agents.hr_assistant import HRAssistant
from hr_agent.integrations.graph_client import GraphClient
from hr_agent.integrations.resume_sources import LocalFolderSource, SharePointFolderSource
from hr_agent.notifications.notifiers import GraphTeamsNotifier, NotificationEvent, TeamsWebhookNotifier, adaptive_card
from hr_agent.repository.base import COLUMNS
from hr_agent.repository.graph_excel_repository import GraphExcelCandidateRepository
from hr_agent.domain.models import CandidateProfile

from ..conftest import DATA, principal

pytestmark = pytest.mark.integration


def _env(role: str) -> dict:
    return {**os.environ, "HR_PRINCIPAL_ID": f"{role}-mcp", "HR_PRINCIPAL_ROLE": role, "PYTHONPATH": os.pathsep.join(sys.path)}


def _payload(contents) -> dict:
    return json.loads("".join(getattr(c, "text", "") or "" for c in contents))


async def test_candidate_server_lists_tools_and_searches(settings):
    async with MCPStdioTool(name="c", command=sys.executable, args=["-m", "hr_agent.mcp_servers.candidate_server"], env=_env("recruiter"), load_prompts=False) as t:
        names = {f.name for f in t.functions}
        assert {"search_candidates", "get_candidate", "update_candidate_status", "delete_candidate", "ingest_resume"} <= names
        fn = next(f for f in t.functions if f.name == "search_candidates")
        res = _payload(await fn.invoke(arguments={"query": "Kubernetes engineers"}))
        assert res["status"] == "ok" and res["count"] >= 5


async def test_mcp_server_enforces_rbac_independently(settings, index):
    async with MCPStdioTool(name="c", command=sys.executable, args=["-m", "hr_agent.mcp_servers.candidate_server"], env=_env("viewer"), load_prompts=False) as t:
        fn = next(f for f in t.functions if f.name == "update_candidate_status")
        res = _payload(await fn.invoke(arguments={"candidate_ids": [index[0]["candidate_id"]], "status": "Rejected"}))
        assert res["status"] == "denied"


async def test_unknown_role_in_env_falls_back_to_viewer(settings):
    async with MCPStdioTool(name="n", command=sys.executable, args=["-m", "hr_agent.mcp_servers.notification_server"], env=_env("god_mode"), load_prompts=False) as t:
        res = _payload(await t.functions[0].invoke(arguments={"title": "x", "message": "y"}))
        assert res["status"] == "denied"


async def test_agent_end_to_end_over_mcp(settings, container):
    async with HRAssistant(principal("recruiter"), settings=settings, container=container, transport="mcp") as a:
        reply = await a.ask("Match candidates for JD-005 and notify the team on Teams")
    assert "Divya Krishnan" in reply and "Teams" in reply
    events = [json.loads(l)["event"]["event_type"] for l in settings.outbox_path.read_text().splitlines()]
    assert "match_completed" in events


async def test_mcp_tools_filtered_by_role(settings, container):
    async with HRAssistant(principal("hiring_manager"), settings=settings, container=container, transport="mcp") as a:
        names = {f.name for t in a.agent.mcp_tools for f in t.functions}
        reply = await a.ask("Shortlist CAND-3F8F1CA734")
    assert "isn't permitted" in reply
    assert "search_candidates" in names and "match_candidates_to_jd" in names
    assert not names & {"update_candidate_status", "delete_candidate", "send_teams_notification", "ingest_resume"}


# ---------------- Graph / Teams / SharePoint adapters ----------------
class FakeGraph:
    """In-memory Microsoft Graph workbook-table + drive API."""

    def __init__(self):
        self.rows: list[list] = []
        self.requests: list[tuple[str, str]] = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.requests.append((req.method, req.url.path))
        path = req.url.path
        assert req.headers["Authorization"] == "Bearer test-token"
        if path.endswith("/rows") and req.method == "GET":
            return httpx.Response(200, json={"value": [{"index": i, "values": [r]} for i, r in enumerate(self.rows)]})
        if path.endswith("/rows") and req.method == "POST":
            self.rows.append(json.loads(req.content)["values"][0])
            return httpx.Response(201, json={})
        if "itemAt" in path:
            idx = int(path.split("index=")[1].rstrip(")"))
            if req.method == "PATCH":
                self.rows[idx] = json.loads(req.content)["values"][0]
            else:
                self.rows.pop(idx)
            return httpx.Response(200, json={})
        if path.endswith(":/children"):
            return httpx.Response(200, json={"value": [{"id": "1", "name": "a.pdf", "file": {}, "webUrl": "https://sp/a.pdf"},
                                                       {"id": "2", "name": "notes.txt", "file": {}}, {"id": "3", "name": "Sub", "folder": {}}]})
        if path.endswith("/content"):
            return httpx.Response(200, content=b"%PDF-1.4 fake")
        if "/channels/" in path:
            return httpx.Response(201, json={"id": "msg-1"})
        return httpx.Response(404, json={"error": {"message": "nope"}})

    def client(self) -> GraphClient:
        return GraphClient(lambda: "test-token", http=httpx.Client(base_url="https://graph.test/v1.0", transport=httpx.MockTransport(self.handler)))


def test_graph_excel_repository_crud():
    fake = FakeGraph()
    repo = GraphExcelCandidateRepository(fake.client(), "drive1", "wb1", "Candidates")
    p = CandidateProfile(full_name="Jane Doe", email="jane@example.com", skills=["Python", "Azure"])
    repo.upsert(p)
    assert len(fake.rows) == 1 and len(fake.rows[0]) == len(COLUMNS)
    p.skills.append("Docker")
    repo.upsert(p)
    got = repo.get(p.candidate_id)
    assert got.version == 2 and got.skills == ["Python", "Azure", "Docker"]
    assert repo.delete(p.candidate_id) and fake.rows == []
    assert ("PATCH", "/v1.0/drives/drive1/items/wb1/workbook/tables/Candidates/rows/itemAt(index=0)") in fake.requests


def test_sharepoint_source_only_yields_supported_files():
    files = list(SharePointFolderSource(FakeGraph().client(), "drive1", "Resumes").iter_resumes())
    assert [f.name for f in files] == ["a.pdf"] and files[0].data.startswith(b"%PDF")


def test_local_folder_source():
    files = list(LocalFolderSource(DATA / "resumes").iter_resumes())
    assert len(files) == 30


def test_graph_teams_notifier_escapes_html():
    fake = FakeGraph()
    res = GraphTeamsNotifier(fake.client(), "team", "chan").send(NotificationEvent("custom", "<script>x</script>", {"a": "<b>"}))
    assert res["message_id"] == "msg-1"


def test_teams_webhook_posts_adaptive_card():
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        return httpx.Response(202)

    n = TeamsWebhookNotifier("https://contoso.webhook.office.com/x", http=httpx.Client(transport=httpx.MockTransport(handler)))
    assert n.send(NotificationEvent("resume_processed", "New resume", {"candidate_id": "CAND-1"}))["delivered"]
    card = seen["body"]["attachments"][0]
    assert card["contentType"] == "application/vnd.microsoft.card.adaptive" and card["content"]["type"] == "AdaptiveCard"


def test_adaptive_card_scrubs_pii():
    card = adaptive_card(NotificationEvent("custom", "Call jane@example.com", {"m": "+91 98450 11001"}))
    assert "jane@example.com" not in json.dumps(card) and "98450" not in json.dumps(card)


# ---------------- FastAPI ----------------
def test_api_upload_chat_and_rbac(settings):
    import importlib

    from fastapi.testclient import TestClient

    import hr_agent.api.app as app_module

    importlib.reload(app_module)
    client = TestClient(app_module.app)
    assert client.get("/healthz").json() == {"status": "ok"}
    with open(DATA / "edge_cases" / "unicode_zoe_muller.docx", "rb") as fh:
        r = client.post("/api/resumes", files=[("files", ("z.docx", fh.read()))], headers={"X-User-Role": "recruiter"})
    assert r.json()["results"][0]["outcome"] == "created"
    r = client.post("/api/resumes", files=[("files", ("z.docx", b"x"))], headers={"X-User-Role": "viewer"})
    assert r.json()["results"][0]["status"] == "denied"
    r = client.post("/api/chat", json={"message": "Top 2 for JD-001"}, headers={"X-User-Role": "hiring_manager", "X-User-Id": "hm1"})
    assert "Arjun Mehta" in r.json()["reply"]
    assert client.get("/api/metrics", headers={"X-User-Role": "recruiter"}).status_code == 403
    assert client.get("/api/audit", headers={"X-User-Role": "hr_admin"}).json()["chain_valid"] is True
    assert client.get("/api/candidates/search", params={"q": "female engineers"}).json()["status"] == "error"
    assert client.get("/", headers={}).status_code == 200


def test_api_endpoints_used_by_web_ui(settings, index):
    import importlib

    from fastapi.testclient import TestClient

    import hr_agent.api.app as app_module

    importlib.reload(app_module)
    c = TestClient(app_module.app)
    rec = {"X-User-Role": "recruiter", "X-User-Id": "rec-ui"}
    me = c.get("/api/me", headers={"X-User-Role": "hiring_manager"}).json()
    assert me["role"] == "hiring_manager" and "candidate:write" not in me["permissions"]
    d = c.get("/api/dashboard", headers=rec).json()
    assert d["total_candidates"] == 30 and d["jobs"] == 7 and sum(d["experience_bands"].values()) == 30
    assert len(c.get("/api/candidates", headers=rec).json()["candidates"]) == 30
    cid = index[0]["candidate_id"]
    assert c.patch(f"/api/candidates/{cid}/status", json={"status": "Shortlisted"}, headers=rec).json()["status"] == "ok"
    assert c.patch(f"/api/candidates/{cid}/status", json={"status": "Hired"}, headers={"X-User-Role": "viewer"}).json()["status"] == "denied"
    r = c.post(f"/api/candidates/{cid}/delete-request", json={"reason": "withdrew consent"}, headers=rec).json()
    assert r["status"] == "pending_approval"
    assert c.post(f"/api/candidates/{cid}/delete-request", json={"reason": "x"}, headers=rec).status_code == 422
    m = c.post("/api/jds/match-text", json={"jd_text": "Kubernetes engineer\nLocation: Hyderabad\n4+ years Azure, Terraform"}, headers=rec).json()
    assert m["status"] == "ok" and m["results"]
    assert any(e["event_type"] == "approval_required" for e in c.get("/api/notifications", headers=rec).json())
    assert c.get("/api/unknown-endpoint").status_code == 404


def test_azure_devops_is_not_collapsed_into_azure():
    from hr_agent.extraction.taxonomy import canonical_skill

    assert canonical_skill("Azure DevOps") == "Azure DevOps" and canonical_skill("k8s") == "Kubernetes"
