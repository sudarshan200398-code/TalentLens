"""FastAPI application: resume uploader, chat, search, matching, approvals and monitoring.

Authentication:

* The web app signs in with an Employee ID from the SQLite directory (``data/runtime/users.db``):
  ``POST /api/auth/login/auth-code`` (6-digit code), ``/api/auth/easy-auth/initiate`` + ``/verify``
  (number matching) or ``/api/auth/demo-login``. Only HR admins, recruiters and hiring managers
  get in; other employees get 403. The API answers with a signed JWT, both in the body (for
  ``Authorization: Bearer``) and as an HttpOnly, SameSite=Strict cookie.
* Every ``/api`` route except health, login and the demo-account list needs a valid token.
* ``HR_DEV_AUTH=true`` also accepts ``X-User-Id`` / ``X-User-Role`` headers when no token is
  sent, for automated tests and scripts. It is off by default; never enable it on a public server.
* In production, put Entra ID in front and map app roles with :func:`principal_from_claims`.
"""

from __future__ import annotations

import base64
import json
import re
import secrets
from collections import OrderedDict
import os
from typing import Any

from pathlib import Path

from datetime import datetime, timezone

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..agents.hr_assistant import HRAssistant
from ..config import get_settings
from ..observability.logging_setup import configure_logging, new_correlation_id
from ..observability.metrics import metrics
from ..security.auth import COOKIE_NAME, AuthError, AuthService, principal_for
from ..security.users_db import ALLOWED_LOGIN_ROLES, Employee
from ..security.rbac import ROLE_PERMISSIONS, Permission, Principal, Role
from ..services.container import build_container
from ..services.tools import HRToolService

settings = get_settings()
configure_logging(settings.log_level, settings.log_json)
container = build_container(settings)
auth = AuthService.from_env(settings.runtime_dir, directory=container.users)
app = FastAPI(title="HR Recruitment Intelligence Agent", version="0.2.0")
_assistants: dict[tuple[str, str], HRAssistant] = {}
_chat_sessions: dict[tuple[str, str], str] = {}
_recent_replies: "OrderedDict[tuple[tuple[str, str], str], tuple[str, str]]" = OrderedDict()
_ROOT = Path(__file__).resolve().parents[3]
DESIGN_GUIDE = Path(os.getenv("HR_DESIGN_GUIDE", str(_ROOT / "docs" / "TalentLens-Design-Guide.html")))
EVAL_REPORTS = Path(os.getenv("HR_EVAL_REPORTS", str(_ROOT / "eval" / "reports")))
FRONTEND_DIST = Path(os.getenv("HR_FRONTEND_DIST", str(Path(__file__).resolve().parents[3] / "frontend" / "dist")))
# Vite dev server only; production serves the built SPA from the same origin.
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["*"], allow_headers=["*"], allow_credentials=True)
MAX_FILES_PER_UPLOAD = 25


def dev_auth_enabled() -> bool:
    return os.getenv("HR_DEV_AUTH", "false").strip().lower() == "true"


def _request_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip() or None
    return request.cookies.get(COOKIE_NAME) or None


def current_principal(request: Request, x_user_id: str | None = Header(None), x_user_role: str | None = Header(None)) -> Principal:
    new_correlation_id()
    token = _request_token(request)
    if token:
        try:
            return auth.principal_from_token(token)
        except AuthError as exc:
            raise HTTPException(exc.status, str(exc), headers={"WWW-Authenticate": "Bearer"}) from exc
    if dev_auth_enabled():
        try:
            role = Role(x_user_role or "recruiter")
        except ValueError as exc:
            raise HTTPException(403, "Unknown role") from exc
        uid = (x_user_id or f"dev-{role.value}")[:64]
        return Principal(user_id=uid, role=role, display_name=uid)
    raise HTTPException(401, "Please sign in.", headers={"WWW-Authenticate": "Bearer"})


def tools(p: Principal = Depends(current_principal)) -> HRToolService:
    return HRToolService(container, p)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class ChatFeedback(BaseModel):
    message_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    rating: str = Field(pattern=r"^(up|down)$")
    comment: str | None = Field(None, max_length=500)


class MatchRequest(BaseModel):
    jd_id: str | None = Field(None, max_length=40)
    jd_text: str | None = Field(None, max_length=8000)
    top_k: int = Field(5, ge=1, le=50)
    weights: dict[str, float] | None = None


class Decision(BaseModel):
    approve: bool


class StatusChange(BaseModel):
    status: str = Field(min_length=1, max_length=20)
    note: str = Field("", max_length=200)


class DeleteRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=200)


EMPLOYEE_ID = r"^[A-Za-z0-9]{3,20}$"


class AuthCodeLogin(BaseModel):
    employee_id: str = Field(pattern=EMPLOYEE_ID)
    auth_code: str = Field(pattern=r"^\d{6}$")


class EmployeeIdOnly(BaseModel):
    employee_id: str = Field(pattern=EMPLOYEE_ID)


class EasyAuthVerify(BaseModel):
    challenge_id: str = Field(min_length=10, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    selected_number: int = Field(ge=10, le=99)


class NewUser(BaseModel):
    employee_id: str = Field(pattern=EMPLOYEE_ID)
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=254)
    designation: str = Field(min_length=2, max_length=100)
    role: str = Field(pattern=r"^(hr_admin|recruiter|hiring_manager)$")


class UserChange(BaseModel):
    role: str | None = Field(None, pattern=r"^(hr_admin|recruiter|hiring_manager|employee)$")
    is_active: bool | None = None


class ProfileUpdate(BaseModel):
    name: str | None = Field(None, max_length=120)
    email: str | None = Field(None, max_length=254)
    phone: str | None = Field(None, max_length=30)
    location: str | None = Field(None, max_length=80)
    current_title: str | None = Field(None, max_length=120)
    experience_years: float | None = Field(None, ge=0, le=60)
    skills: list[str] | None = Field(None, max_length=60)
    education: list[Any] | None = Field(None, max_length=20)
    certifications: list[str] | None = Field(None, max_length=60)


class BulkStatus(BaseModel):
    candidate_ids: list[str] = Field(min_length=1, max_length=100)
    stage: str = Field(min_length=1, max_length=20)
    note: str = Field("", max_length=200)


class ResolveFlag(BaseModel):
    action: str = Field(pattern="^(clear_flag|mark_distinct|merge_into)$")
    flag: str | None = Field(None, max_length=80)
    target_candidate_id: str | None = Field(None, max_length=20)
    note: str = Field("", max_length=200)


class ManualProfile(ProfileUpdate):
    name: str = Field(min_length=1, max_length=120)
    source_file: str | None = Field(None, max_length=160)


class JDFields(BaseModel):
    title: str | None = Field(None, max_length=120)
    department: str | None = Field(None, max_length=80)
    location: str | None = Field(None, max_length=80)
    remote_ok: bool | None = None
    min_experience_years: float | None = Field(None, ge=0, le=40)
    max_experience_years: float | None = Field(None, ge=0, le=40)
    required_skills: list[str] | None = Field(None, max_length=30)
    preferred_skills: list[str] | None = Field(None, max_length=30)
    certifications: list[str] | None = Field(None, max_length=30)
    min_education_level: int | None = Field(None, ge=0, le=4)
    description: str | None = Field(None, max_length=8000)


class JDText(BaseModel):
    jd_text: str = Field(min_length=1, max_length=8000)
    top_k: int = Field(5, ge=1, le=50)


def _user_view(p: Principal) -> dict[str, Any]:
    e = container.users.get(p.user_id)
    return {"user_id": p.user_id, "employee_id": e.employee_id if e else None, "name": (e.name if e else None) or p.display_name or p.user_id,
            "email": e.email if e else (p.user_id if "@" in p.user_id else None), "designation": e.designation if e else None,
            "role": p.role.value, "permissions": sorted(x.value for x in ROLE_PERMISSIONS[p.role])}


def _signed_in(e: Employee, method: str, request: Request, response: Response) -> dict[str, Any]:
    token, ttl = auth.issue_token(e)
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https"
    response.set_cookie(COOKIE_NAME, token, max_age=ttl, httponly=True, secure=secure, samesite="strict", path="/")
    container.audit.record(e.employee_id, e.role, "auth.login", "ok", {"method": method})
    return {"token": token, "token_type": "bearer", "expires_in": ttl, "user": _user_view(principal_for(e))}


def _denied(employee_id: str, method: str, exc: AuthError) -> HTTPException:
    """Every refused sign-in goes to the audit log; designation blocks are tagged for review."""
    reason = "designation_not_authorized" if exc.status == 403 and exc.employee else str(exc)
    details: dict[str, Any] = {"method": method, "reason": reason}
    if exc.employee:
        details["designation"] = exc.employee.designation
    container.audit.record(employee_id[:20], "anonymous", "auth.login", "denied", details)
    return HTTPException(exc.status, str(exc))


@app.get("/api/auth/demo-accounts")
def demo_accounts() -> dict[str, Any]:
    """Public: the one-click demo buttons (HR admin, recruiter, hiring manager). Empty when HR_DEMO_ACCOUNTS=false."""
    return {"accounts": auth.demo_accounts(), "allowed_roles": sorted(ALLOWED_LOGIN_ROLES)}


@app.post("/api/auth/login/auth-code")
def login_auth_code(body: AuthCodeLogin, request: Request, response: Response) -> dict[str, Any]:
    new_correlation_id()
    try:
        e = auth.login_with_code(body.employee_id, body.auth_code)
    except AuthError as exc:
        raise _denied(body.employee_id, "auth_code", exc) from exc
    return _signed_in(e, "auth_code", request, response)


@app.post("/api/auth/easy-auth/initiate")
def easy_auth_initiate(body: EmployeeIdOnly) -> dict[str, Any]:
    """Checks the directory and the allowed roles first; only then is a number-matching challenge issued."""
    new_correlation_id()
    try:
        ch = auth.easy_auth_initiate(body.employee_id)
    except AuthError as exc:
        raise _denied(body.employee_id, "easy_auth", exc) from exc
    container.audit.record(body.employee_id, "anonymous", "auth.easy_auth.challenge", "ok", {})
    return ch


@app.post("/api/auth/easy-auth/verify")
def easy_auth_verify(body: EasyAuthVerify, request: Request, response: Response) -> dict[str, Any]:
    new_correlation_id()
    try:
        e = auth.easy_auth_verify(body.challenge_id, body.selected_number)
    except AuthError as exc:
        raise _denied(exc.employee.employee_id if exc.employee else "unknown", "easy_auth", exc) from exc
    return _signed_in(e, "easy_auth", request, response)


@app.post("/api/auth/demo-login")
def demo_login(body: EmployeeIdOnly, request: Request, response: Response) -> dict[str, Any]:
    new_correlation_id()
    try:
        e = auth.demo_login(body.employee_id)
    except AuthError as exc:
        raise _denied(body.employee_id, "demo", exc) from exc
    return _signed_in(e, "demo", request, response)


@app.get("/api/users")
def list_users(svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    r = svc.list_users()
    if r.get("status") == "denied":
        raise HTTPException(403, "Only HR admins can manage users.")
    return r


@app.post("/api/users")
def add_user(body: NewUser, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    r = svc.add_user(employee_id=body.employee_id, name=body.name, email=body.email, designation=body.designation, role=body.role)
    if r.get("status") == "denied":
        raise HTTPException(403, "Only HR admins can manage users.")
    return r


@app.patch("/api/users/{employee_id}/role")
def update_user(employee_id: str, body: UserChange, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    r = svc.update_user(employee_id=employee_id, role=body.role, is_active=body.is_active)
    if r.get("status") == "denied":
        raise HTTPException(403, "Only HR admins can manage users.")
    return r


@app.post("/api/auth/logout")
def logout(request: Request, response: Response) -> dict[str, str]:
    token = _request_token(request)
    if token:
        try:
            p = auth.principal_from_token(token)
            container.audit.record(p.user_id, p.role.value, "auth.logout", "ok", {})
        except AuthError:
            pass
        auth.revoke(token)
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"status": "ok"}


@app.get("/api/auth/me")
def auth_me(p: Principal = Depends(current_principal)) -> dict[str, Any]:
    return _user_view(p)


@app.get("/api/me")
def me(p: Principal = Depends(current_principal)) -> dict[str, Any]:
    return _user_view(p)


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


@app.get("/api/candidates/suggest")
def suggest(q: str = "", limit: int = 8, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.suggest_candidates(q=q, limit=limit)


@app.get("/api/candidates/export")
def export_excel(svc: HRToolService = Depends(tools)) -> Response:
    res = svc.export_candidates()
    if res.get("status") != "ok":
        raise HTTPException(403 if res.get("status") == "denied" else 500, res.get("error", "export failed"))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    name = f"talentlens-candidates-{stamp}{'-masked' if res['masked'] else ''}.xlsx"
    return Response(res["content"], media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store",
                             "X-Export-Masked": str(res["masked"]).lower()})


@app.post("/api/candidates/bulk-status")
def bulk_status(body: BulkStatus, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.bulk_update_status(candidate_ids=body.candidate_ids, status=body.stage, note=body.note)


@app.post("/api/candidates/manual")
def manual_profile(body: ManualProfile, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    fields = body.model_dump(exclude_unset=True, exclude={"source_file"})
    return svc.create_candidate_manual(fields=fields, source_file=body.source_file)


@app.get("/api/candidates/{candidate_id}/review")
def candidate_review(candidate_id: str, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.get_candidate_review(candidate_id=candidate_id)


@app.post("/api/candidates/{candidate_id}/resolve-flag")
def resolve_flag(candidate_id: str, body: ResolveFlag, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.resolve_candidate_flag(candidate_id=candidate_id, action=body.action, flag=body.flag,
                                      target_candidate_id=body.target_candidate_id, note=body.note)


@app.get("/api/candidates/{candidate_id}/history")
def candidate_history(candidate_id: str, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.get_candidate_history(candidate_id=candidate_id)


@app.get("/api/candidates/{candidate_id}/resume")
def candidate_resume(candidate_id: str, file: str | None = None, svc: HRToolService = Depends(tools)) -> FileResponse:
    res = svc.get_candidate_resume(candidate_id=candidate_id, file_name=file)
    if res.get("status") != "ok":
        raise HTTPException({"denied": 403, "not_found": 404}.get(res.get("status", ""), 400), res.get("error", "Not available"))
    inline = res["media_type"] == "application/pdf"
    return FileResponse(res["path"], media_type=res["media_type"], filename=res["file_name"],
                        content_disposition_type="inline" if inline else "attachment",
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@app.post("/api/jds")
def create_jd(body: JDFields, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.create_job_description(fields=body.model_dump(exclude_unset=True))


@app.patch("/api/jds/{jd_id}")
def update_jd(jd_id: str, body: JDFields, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.update_job_description(jd_id=jd_id, fields=body.model_dump(exclude_unset=True))


@app.delete("/api/jds/{jd_id}")
def archive_jd(jd_id: str, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    """Archives (hides from matching lists and the assistant); the JSON file is kept for history."""
    return svc.archive_job_description(jd_id=jd_id, archived=True)


@app.post("/api/jds/{jd_id}/restore")
def restore_jd(jd_id: str, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.archive_job_description(jd_id=jd_id, archived=False)


@app.patch("/api/candidates/{candidate_id}")
def edit_profile(candidate_id: str, body: ProfileUpdate, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.update_candidate_profile(candidate_id=candidate_id, changes=body.model_dump(exclude_unset=True))


@app.post("/api/ingest/sync")
def sync_resumes(svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.sync_resume_source()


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
        _chat_sessions[key] = "s-" + secrets.token_hex(8)
    reply = await _assistants[key].ask(req.message)
    message_id = "m-" + secrets.token_hex(8)
    # Kept server side so a rating is stored with the exact question and answer it refers to.
    _recent_replies[(key, message_id)] = (req.message, reply)
    while len(_recent_replies) > 1000:
        _recent_replies.popitem(last=False)
    return {"reply": reply, "message_id": message_id, "session_id": _chat_sessions[key]}


@app.post("/api/chat/feedback")
def chat_feedback(body: ChatFeedback, p: Principal = Depends(current_principal)) -> dict[str, Any]:
    """Thumbs up / down on an assistant reply, appended to data/runtime/human_feedback.jsonl."""
    key = (p.user_id, p.role.value)
    exchange = _recent_replies.get((key, body.message_id))
    if exchange is None:
        raise HTTPException(404, "That reply is no longer available for rating.")
    return HRToolService(container, p).record_chat_feedback(
        message_id=body.message_id, rating=body.rating, session_id=_chat_sessions.get(key), comment=body.comment,
        question=exchange[0], response=exchange[1])


@app.get("/api/chat/feedback/summary")
def chat_feedback_summary(p: Principal = Depends(current_principal)) -> dict[str, Any]:
    if not p.has(Permission.AUDIT_READ):
        raise HTTPException(403, "audit:read required")
    return {"status": "ok", **container.feedback.summary()}


@app.post("/api/match")
def run_match(body: MatchRequest, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    """Rank candidates for a stored JD (jd_id) or pasted text (jd_text), with optional custom weights."""
    return svc.run_match(jd_id=body.jd_id, jd_text=body.jd_text, top_k=body.top_k, weights=body.weights)


@app.get("/api/eval/report")
def eval_report(p: Principal = Depends(current_principal)) -> dict[str, Any]:
    """Latest evaluation scorecard (gates and headline metrics) plus the Markdown report."""
    md = EVAL_REPORTS / "eval_report.md"
    js = EVAL_REPORTS / "eval_report.json"
    if not md.exists() and not js.exists():
        return {"status": "not_found", "error": "No evaluation report yet. Run `python -m eval.run_eval`."}
    data: dict[str, Any] = {}
    if js.exists():
        try:
            data = json.loads(js.read_text(encoding="utf-8"))
        except ValueError:
            data = {}
    text = md.read_text(encoding="utf-8") if md.exists() else ""
    m = re.search(r"Generated: ([^·\n]+)", text)
    raw_gates = data.get("gates") or {}
    gates = [{"metric": k, "value": v.get("value"), "threshold": v.get("threshold"), "pass": bool(v.get("pass"))}
             for k, v in raw_gates.items()] if isinstance(raw_gates, dict) else []
    return {"status": "ok", "generated": m.group(1).strip() if m else None, "gates": gates,
            "results": {k: v for k, v in (data.get("results") or {}).items() if k != "agent"},
            "markdown": text, "human_feedback": container.feedback.summary()}


@app.get("/docs-guide", include_in_schema=False)
def docs_guide(p: Principal = Depends(current_principal)):  # type: ignore[no-untyped-def]
    """The design guide (architecture, security, evaluation) as one self-contained page."""
    if not DESIGN_GUIDE.exists():
        raise HTTPException(404, "Design guide not found")
    return FileResponse(DESIGN_GUIDE, media_type="text/html", headers={"Cache-Control": "private, max-age=300"})


@app.get("/api/candidates/search")
def search(q: str, limit: int = 10, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.search_candidates(query=q, limit=limit)


@app.get("/api/candidates/{candidate_id}")
def get_candidate(candidate_id: str, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.get_candidate(candidate_id=candidate_id)


@app.get("/api/jds")
def list_jds(include_archived: bool = False, full: bool = False, svc: HRToolService = Depends(tools)) -> dict[str, Any]:
    return svc.list_job_descriptions(include_archived=include_archived, full=full)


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
