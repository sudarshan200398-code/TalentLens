"""FastAPI application: resume uploader, chat, search, matching, approvals and monitoring.

Authentication: in production put the API behind Entra ID (App Service Authentication or
validate the bearer JWT and call :func:`principal_from_claims`). For local development the
``X-User-Id`` / ``X-User-Role`` headers are accepted when ``HR_DEV_AUTH=true`` (default).
"""

from __future__ import annotations

import base64
import os
from typing import Any

from pathlib import Path

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..agents.hr_assistant import HRAssistant
from ..config import get_settings
from ..observability.logging_setup import configure_logging, new_correlation_id
from ..observability.metrics import metrics
from ..security.rbac import ROLE_PERMISSIONS, Permission, Principal, Role
from ..services.container import build_container
from ..services.tools import HRToolService

settings = get_settings()
configure_logging(settings.log_level, settings.log_json)
container = build_container(settings)
app = FastAPI(title="HR Recruitment Intelligence Agent", version="0.1.0")
_assistants: dict[tuple[str, str], HRAssistant] = {}
FRONTEND_DIST = Path(os.getenv("HR_FRONTEND_DIST", str(Path(__file__).resolve().parents[3] / "frontend" / "dist")))
# Vite dev server only; production serves the built SPA from the same origin.
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["*"], allow_headers=["*"])
MAX_FILES_PER_UPLOAD = 25


def current_principal(x_user_id: str = Header("dev-recruiter"), x_user_role: str = Header("recruiter")) -> Principal:
    if os.getenv("HR_DEV_AUTH", "true").lower() != "true":
        raise HTTPException(401, "Entra ID authentication required")
    try:
        role = Role(x_user_role)
    except ValueError as exc:
        raise HTTPException(403, "Unknown role") from exc
    new_correlation_id()
    return Principal(user_id=x_user_id[:64], role=role, display_name=x_user_id[:64])


def tools(p: Principal = Depends(current_principal)) -> HRToolService:
    return HRToolService(container, p)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class Decision(BaseModel):
    approve: bool


class StatusChange(BaseModel):
    status: str = Field(min_length=1, max_length=20)
    note: str = Field("", max_length=200)


class DeleteRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=200)


class JDText(BaseModel):
    jd_text: str = Field(min_length=1, max_length=8000)
    top_k: int = Field(5, ge=1, le=50)


@app.get("/api/me")
def me(p: Principal = Depends(current_principal)) -> dict[str, Any]:
    return {"user_id": p.user_id, "role": p.role.value, "permissions": sorted(x.value for x in ROLE_PERMISSIONS[p.role])}


@app.get("/api/dashboard")
def dashboard(svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    stats = svc.candidate_stats()
    if stats.get("status") != "ok":
        raise HTTPException(403, stats.get("error", "denied"))
    recent = sorted(container.repository.list_all(), key=lambda c: c.updated_at, reverse=True)[:6]
    notes = container.notifier.read()[-8:] if hasattr(container.notifier, "read") else []
    by_exp = {"0-2": 0, "3-5": 0, "6-9": 0, "10+": 0}
    by_loc: dict[str, int] = {}
    for c in container.repository.list_all():
        y = c.total_experience_years
        by_exp["0-2" if y <= 2 else "3-5" if y <= 5 else "6-9" if y <= 9 else "10+"] += 1
        by_loc[c.location or "Unknown"] = by_loc.get(c.location or "Unknown", 0) + 1
    return {
        **stats,
        "experience_bands": by_exp,
        "locations": dict(sorted(by_loc.items(), key=lambda kv: -kv[1])[:8]),
        "jobs": len(container.jds.list()),
        "pending_approvals": len(container.approvals.list("pending")),
        "recent_candidates": [svc._view(c.model_dump(mode="json")) | {"updated_at": c.updated_at} for c in recent],
        "recent_events": [{"type": n["event"]["event_type"], "title": n["event"]["title"], "severity": n["event"]["severity"], "ts": n["event"]["ts"]}
                          for n in reversed(notes)],
    }


@app.get("/api/candidates")
def list_candidates(status: str | None = None, limit: int = 100, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.list_candidates(status=status, limit=limit)


@app.patch("/api/candidates/{candidate_id}/status")
def change_status(candidate_id: str, body: StatusChange, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.update_candidate_status(candidate_ids=[candidate_id], status=body.status, note=body.note)


@app.post("/api/candidates/{candidate_id}/delete-request")
def request_delete(candidate_id: str, body: DeleteRequest, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.delete_candidate(candidate_id=candidate_id, reason=body.reason)


@app.post("/api/jds/match-text")
def match_text(body: JDText, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.match_jd_text(jd_text=body.jd_text, top_k=body.top_k)


@app.get("/api/notifications")
def notifications(limit: int = 30, p: Principal = Depends(current_principal)) -> list[dict[str, Any]]:
    notes = container.notifier.read() if hasattr(container.notifier, "read") else []
    return [n["event"] for n in reversed(notes[-max(1, min(limit, 200)):])]


@app.get("/healthz")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/resumes")
async def upload_resumes(files: list[UploadFile] = File(...), svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    if len(files) > MAX_FILES_PER_UPLOAD:
        raise HTTPException(413, f"At most {MAX_FILES_PER_UPLOAD} files per upload")
    results = []
    for f in files:
        data = await f.read(settings.max_upload_bytes + 1)
        results.append(svc.ingest_resume(file_name=f.filename or "upload", content_base64=base64.b64encode(data).decode()))
    return {"results": results}


@app.post("/api/chat")
async def chat(req: ChatRequest, p: Principal = Depends(current_principal)) -> dict[str, str]:
    key = (p.user_id, p.role.value)
    if key not in _assistants:
        assistant = HRAssistant(p, settings=settings, container=container, transport=os.getenv("HR_API_TOOL_TRANSPORT", "inprocess"))
        await assistant.__aenter__()
        _assistants[key] = assistant
    return {"reply": await _assistants[key].ask(req.message)}


@app.get("/api/candidates/search")
def search(q: str, limit: int = 10, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.search_candidates(query=q, limit=limit)


@app.get("/api/candidates/{candidate_id}")
def get_candidate(candidate_id: str, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.get_candidate(candidate_id=candidate_id)


@app.get("/api/jds")
def list_jds(svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.list_job_descriptions()


@app.get("/api/jds/{jd_id}/matches")
def matches(jd_id: str, top_k: int = 5, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.match_candidates_to_jd(jd_id=jd_id, top_k=top_k)


@app.get("/api/approvals")
def approvals(p: Principal = Depends(current_principal)) -> list[dict[str, Any]]:
    if not p.has(Permission.APPROVAL_DECIDE):
        raise HTTPException(403, "approval:decide required")
    return [r.__dict__ for r in container.approvals.list("pending")]


@app.post("/api/approvals/{approval_id}/decision")
def decide(approval_id: str, body: Decision, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.decide_approval(approval_id, body.approve)


@app.get("/api/metrics")
def get_metrics(p: Principal = Depends(current_principal)) -> dict[str, Any]:
    if not p.has(Permission.AUDIT_READ):
        raise HTTPException(403, "audit:read required")
    return metrics.snapshot()


@app.get("/api/audit")
def audit(limit: int = 50, p: Principal = Depends(current_principal)) -> dict[str, Any]:
    if not p.has(Permission.AUDIT_READ):
        raise HTTPException(403, "audit:read required")
    ok, idx = container.audit.verify()
    return {"chain_valid": ok, "first_bad_entry": idx, "entries": container.audit.read(limit)}


if (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def index():  # type: ignore[no-untyped-def]
    if (FRONTEND_DIST / "index.html").exists():
        return FileResponse(FRONTEND_DIST / "index.html")
    return _INDEX_HTML


@app.get("/{path:path}", include_in_schema=False)
def spa_fallback(path: str):  # type: ignore[no-untyped-def]
    """Client-side routes (/candidates, /matching, ...) resolve to the SPA; unknown API paths 404."""
    if path.startswith("api/") or not (FRONTEND_DIST / "index.html").exists():
        raise HTTPException(404, "Not found")
    candidate = (FRONTEND_DIST / path).resolve()
    if candidate.is_file() and FRONTEND_DIST.resolve() in candidate.parents:
        return FileResponse(candidate)
    return FileResponse(FRONTEND_DIST / "index.html")


_INDEX_HTML = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>HR Recruitment Agent</title><style>
body{font-family:Segoe UI,system-ui,sans-serif;max-width:900px;margin:24px auto;padding:0 16px;color:#1b1b1b;background:#fafafa}
h1{color:#1F4E79}section{background:#fff;border:1px solid #ddd;border-radius:8px;padding:16px;margin:16px 0}
pre{white-space:pre-wrap;background:#f3f3f3;padding:10px;border-radius:6px;max-height:360px;overflow:auto}
button{background:#1F4E79;color:#fff;border:0;padding:8px 14px;border-radius:6px;cursor:pointer}input,select{padding:6px}
</style></head><body><h1>HR Recruitment Intelligence Agent</h1>
<label>Role <select id="role"><option>recruiter</option><option>hiring_manager</option><option>viewer</option><option>hr_admin</option></select></label>
<section><h3>Upload resumes (PDF / DOCX)</h3><input type="file" id="files" multiple accept=".pdf,.docx">
<button onclick="up()">Upload</button><pre id="upout"></pre></section>
<section><h3>Ask the HR assistant</h3><input id="msg" style="width:75%" placeholder="e.g. top 5 candidates for JD-001">
<button onclick="ask()">Send</button><pre id="chat"></pre></section>
<script>
const h=()=>({'X-User-Id':'web-'+document.getElementById('role').value,'X-User-Role':document.getElementById('role').value});
async function up(){const fd=new FormData();for(const f of document.getElementById('files').files)fd.append('files',f);
const r=await fetch('/api/resumes',{method:'POST',body:fd,headers:h()});const j=await r.json();
document.getElementById('upout').textContent=(j.results||[]).map(x=>`${x.file_name}: ${x.outcome||x.status} ${x.candidate_id||''} ${x.error||''}`).join('\\n')||JSON.stringify(j)}
async function ask(){const m=document.getElementById('msg').value;const r=await fetch('/api/chat',{method:'POST',headers:{...h(),'Content-Type':'application/json'},body:JSON.stringify({message:m})});
const j=await r.json();const c=document.getElementById('chat');c.textContent=`you: ${m}\\n\\n${j.reply||JSON.stringify(j)}\\n\\n`+c.textContent}
</script></body></html>"""
