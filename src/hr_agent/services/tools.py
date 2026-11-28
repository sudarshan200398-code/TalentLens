"""HR tool service: the single implementation behind every MCP tool.

Each public method is one tool. The tool layer enforces its own guardrails independent of
the agent (defence in depth):

* RBAC - :func:`authorize_tool` (default deny);
* argument validation via pydantic / explicit checks;
* PII minimisation - contact fields masked for roles without ``candidate:read_contact``;
* human approval - critical actions return ``pending_approval`` instead of executing;
* audit - every call, allowed or denied, is written to the hash-chained audit log;
* metrics - success / failure counters per tool feed the reliability evaluation.

Results are plain JSON-serialisable dicts so they travel unchanged over MCP.
"""

from __future__ import annotations

import base64
import binascii
import functools
import re
from typing import Any, Callable

from ..domain.models import CandidateStatus, SearchQuery
from ..notifications.notifiers import EVENT_TYPES, NotificationEvent
from ..observability.logging_setup import get_logger
from ..observability.metrics import metrics
from ..search.search_service import ProtectedAttributeError
from ..security.approvals import ApprovalError
from ..security.guardrails import check_protected_attributes, detect_prompt_injection, redact_for_role
from ..security.rbac import (
    BULK_STATUS_THRESHOLD,
    AuthorizationError,
    Permission,
    TOOL_PERMISSIONS,
    Principal,
    authorize_tool,
)
from .container import Container

log = get_logger("tools")
_ID_RE = re.compile(r"^CAND-[A-Z0-9]{6,16}$")


class ToolInputError(ValueError):
    pass


def tool_guard(func: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
    name = func.__name__

    @functools.wraps(func)
    def wrapper(self: "HRToolService", *args: Any, **kwargs: Any) -> dict[str, Any]:
        p = self.principal
        with metrics.timer(f"tool.{name}"):
            try:
                authorize_tool(p, name)
                result = func(self, *args, **kwargs)
                outcome = result.get("status", "ok")
                metrics.incr(f"tool.{name}.success")
            except AuthorizationError as exc:
                metrics.incr(f"tool.{name}.denied")
                metrics.incr("guardrail.rbac.denied")
                self.c.audit.record(p.user_id, p.role.value, name, "denied", {"reason": str(exc)})
                return {"status": "denied", "error": str(exc)}
            except (ToolInputError, ProtectedAttributeError, ApprovalError, ValueError) as exc:
                metrics.incr(f"tool.{name}.invalid")
                self.c.audit.record(p.user_id, p.role.value, name, "invalid_input", {"reason": str(exc)[:200]})
                return {"status": "error", "error": str(exc)[:300]}
            except Exception as exc:
                metrics.incr(f"tool.{name}.failure")
                log.exception("tool failure")
                self.c.audit.record(p.user_id, p.role.value, name, "failure", {"error": type(exc).__name__})
                return {"status": "error", "error": f"internal_error:{type(exc).__name__}"}
        self.c.audit.record(p.user_id, p.role.value, name, outcome, {"args": _summarise_args(kwargs or {"args": args})})
        return result

    wrapper.__tool_name__ = name  # type: ignore[attr-defined]
    return wrapper


def _summarise_args(args: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for k, v in args.items():
        if k in {"content_base64"}:
            out[k] = f"<{len(str(v))} chars>"
        elif k == "changes" and isinstance(v, dict):
            out[k] = sorted(v)  # field names only: new contact values stay out of the audit log
        else:
            out[k] = str(v)[:120]
    return out


def _check_id(candidate_id: str) -> str:
    cid = (candidate_id or "").strip().upper()
    if not _ID_RE.match(cid):
        raise ToolInputError(f"Invalid candidate_id '{candidate_id[:30]}'. Expected format CAND-XXXXXXXXXX.")
    return cid


class HRToolService:
    def __init__(self, container: Container, principal: Principal):
        self.c = container
        self.principal = principal

    # -- presentation helpers -------------------------------------------------------------
    def _view(self, profile_dict: dict[str, Any], full: bool = False) -> dict[str, Any]:
        keep = ["candidate_id", "full_name", "email", "phone", "location", "current_title", "total_experience_years",
                "skills", "certifications", "status", "risk_flags", "extraction_confidence"]
        if full:
            keep += ["education", "experience", "summary", "linkedin", "source_files", "version", "updated_at"]
        data = {k: profile_dict.get(k) for k in keep if k in profile_dict}
        return redact_for_role(data, self.principal.can_view_contact)

    # -- read tools -------------------------------------------------------------------------
    @tool_guard
    def search_candidates(self, query: str = "", skills: list[str] | None = None, min_experience_years: float | None = None,
                          location: str | None = None, limit: int = 10) -> dict[str, Any]:
        if len(query) > 500:
            raise ToolInputError("query too long (max 500 chars)")
        if check_protected_attributes(query + " " + (location or "")):
            raise ProtectedAttributeError("Search on protected characteristics is not allowed.")
        from ..search.search_service import parse_query

        q: SearchQuery = parse_query(query) if query else SearchQuery()
        if skills:
            from ..extraction.taxonomy import canonical_skill

            q.skills = list(dict.fromkeys(q.skills + [canonical_skill(s) for s in skills][:20]))
        if min_experience_years is not None:
            q.min_experience_years = float(min_experience_years)
        if location:
            from ..extraction.taxonomy import canonical_location

            q.location = canonical_location(location)
        q.limit = max(1, min(int(limit or 10), 50))
        hits = self.c.search.search(q, match_contacts=self.principal.can_view_contact)
        return {"status": "ok", "query": q.model_dump(exclude_none=True, mode="json"), "count": len(hits),
                "results": [h.model_dump() for h in hits]}

    @tool_guard
    def get_candidate(self, candidate_id: str) -> dict[str, Any]:
        cid = _check_id(candidate_id)
        p = self.c.repository.get(cid)
        if not p:
            return {"status": "not_found", "candidate_id": cid}
        return {"status": "ok", "candidate": self._view(p.model_dump(mode="json"), full=True)}

    @tool_guard
    def list_candidates(self, status: str | None = None, limit: int = 20) -> dict[str, Any]:
        items = self.c.repository.list_all()
        if status:
            try:
                st = CandidateStatus(status.title() if status.lower() != "on hold" else "On Hold")
            except ValueError as exc:
                raise ToolInputError(f"Unknown status '{status}'") from exc
            items = [p for p in items if p.status == st]
        limit = max(1, min(int(limit), 100))
        return {"status": "ok", "total": len(items), "candidates": [self._view(p.model_dump(mode="json")) for p in items[:limit]]}

    @tool_guard
    def candidate_stats(self) -> dict[str, Any]:
        items = self.c.repository.list_all()
        by_status: dict[str, int] = {}
        skills: dict[str, int] = {}
        for p in items:
            by_status[p.status.value] = by_status.get(p.status.value, 0) + 1
            for s in p.skills:
                skills[s] = skills.get(s, 0) + 1
        top = sorted(skills.items(), key=lambda kv: -kv[1])[:10]
        flagged = sum(1 for p in items if p.risk_flags)
        return {"status": "ok", "total_candidates": len(items), "by_status": by_status, "top_skills": dict(top), "flagged_for_review": flagged}

    @tool_guard
    def list_job_descriptions(self) -> dict[str, Any]:
        return {"status": "ok", "jobs": [{"jd_id": j.jd_id, "title": j.title, "location": j.location,
                                           "min_experience_years": j.min_experience_years, "required_skills": j.required_skills}
                                          for j in self.c.jds.list()]}

    # -- matching -------------------------------------------------------------------------------
    @tool_guard
    def match_candidates_to_jd(self, jd_id: str, top_k: int = 5, min_score: float = 0.0) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", jd_id or ""):
            raise ToolInputError("Invalid jd_id")
        jd = self.c.jds.get(jd_id)
        if not jd:
            return {"status": "not_found", "jd_id": jd_id, "available": [j.jd_id for j in self.c.jds.list()]}
        ranked = self.c.matcher.rank(jd, self.c.repository.list_all(), top_k=max(1, min(int(top_k), 50)), min_score=float(min_score))
        return {"status": "ok", "jd": {"jd_id": jd.jd_id, "title": jd.title}, "results": [r.model_dump() for r in ranked],
                "note": "Scores are decision support only; a recruiter must review before any candidate decision."}

    @tool_guard
    def match_jd_text(self, jd_text: str, top_k: int = 5) -> dict[str, Any]:
        if not jd_text or len(jd_text) > 8000:
            raise ToolInputError("jd_text must be 1..8000 characters")
        if detect_prompt_injection(jd_text).is_injection:
            metrics.incr("guardrail.injection.jd")
            raise ToolInputError("The job description contains instructions that look like prompt injection; please remove them.")
        jd = self.c.jds.from_text(jd_text)
        ranked = self.c.matcher.rank(jd, self.c.repository.list_all(), top_k=max(1, min(int(top_k), 50)))
        return {"status": "ok", "parsed_jd": jd.model_dump(exclude={"description"}), "results": [r.model_dump() for r in ranked]}

    # -- write tools ------------------------------------------------------------------------------
    @tool_guard
    def ingest_resume(self, file_name: str, content_base64: str) -> dict[str, Any]:
        try:
            data = base64.b64decode(content_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ToolInputError("content_base64 is not valid base64") from exc
        res = self.c.ingestion.ingest(data, file_name, actor=self.principal.user_id, role=self.principal.role.value)
        out = res.model_dump(mode="json")
        out["status"] = "ok" if res.outcome.value != "rejected" else "rejected"
        if out.get("profile"):
            out["profile"] = self._view(out["profile"])
        return out

    @tool_guard
    def update_candidate_status(self, candidate_ids: list[str], status: str, note: str = "") -> dict[str, Any]:
        if not candidate_ids:
            raise ToolInputError("candidate_ids is required")
        ids = [_check_id(c) for c in candidate_ids][:100]
        try:
            st = CandidateStatus(status.title() if status.lower() != "on hold" else "On Hold")
        except ValueError as exc:
            raise ToolInputError(f"Unknown status '{status}'. Allowed: {', '.join(s.value for s in CandidateStatus)}") from exc
        if len(ids) > BULK_STATUS_THRESHOLD:
            return self._request_approval("update_candidate_status", {"candidate_ids": ids, "status": st.value, "note": note[:200]},
                                          f"Bulk status change of {len(ids)} candidates")
        return self._do_update_status(ids, st.value)

    def _do_update_status(self, ids: list[str], status: str) -> dict[str, Any]:
        updated, missing = [], []
        for cid in ids:
            p = self.c.repository.get(cid)
            if not p:
                missing.append(cid)
                continue
            p.status = CandidateStatus(status)
            self.c.repository.upsert(p)
            updated.append(cid)
            if p.status in (CandidateStatus.SHORTLISTED, CandidateStatus.OFFER, CandidateStatus.HIRED):
                self.c.notifier.send(NotificationEvent("candidate_shortlisted" if p.status == CandidateStatus.SHORTLISTED else "status_changed",
                                                       f"{p.full_name} moved to {status}", {"candidate_id": cid, "by": self.principal.display_name or self.principal.user_id}))
        return {"status": "ok", "updated": updated, "not_found": missing, "new_status": status}

    @tool_guard
    def delete_candidate(self, candidate_id: str, reason: str) -> dict[str, Any]:
        cid = _check_id(candidate_id)
        if not reason or len(reason) < 5:
            raise ToolInputError("A reason (min 5 characters) is required for deletion")
        if not self.c.repository.get(cid):
            return {"status": "not_found", "candidate_id": cid}
        return self._request_approval("delete_candidate", {"candidate_id": cid, "reason": reason[:200]}, f"Delete candidate {cid}: {reason[:100]}")

    @tool_guard
    def send_teams_notification(self, title: str, message: str, event_type: str = "custom") -> dict[str, Any]:
        if event_type not in EVENT_TYPES:
            raise ToolInputError(f"Unknown event_type. Allowed: {', '.join(sorted(EVENT_TYPES))}")
        if not title or len(title) > 200 or len(message) > 1000:
            raise ToolInputError("title 1..200 chars, message up to 1000 chars")
        if detect_prompt_injection(title + "\n" + message).is_injection:
            raise ToolInputError("Notification text was blocked by the content guardrail")
        result = self.c.notifier.send(NotificationEvent(event_type, title, {"message": message, "sent_by": self.principal.display_name or self.principal.user_id}))
        return {"status": "ok", **result}

    # -- web-app actions (never offered to the model) -------------------------------------------
    @tool_guard
    def suggest_candidates(self, q: str, limit: int = 8) -> dict[str, Any]:
        text = (q or "").strip()
        if len(text) > 100:
            raise ToolInputError("q too long (max 100 chars)")
        if len(text) < 2:
            return {"status": "ok", "suggestions": []}
        found = self.c.search.suggest(text, limit=int(limit or 8), match_contacts=self.principal.can_view_contact)
        return {"status": "ok", "suggestions": [
            {"candidate_id": c.candidate_id, "name": c.full_name, "current_role": c.current_title, "stage": c.status.value,
             "location": c.location, "score": score} for c, score in found]}

    @tool_guard
    def export_candidates(self) -> dict[str, Any]:
        """The live tracker as .xlsx bytes. Roles without contact access get a masked copy."""
        from ..repository.export import export_workbook

        data, masked = export_workbook(self.c.repository, self.principal.can_view_contact)
        return {"status": "ok", "content": data, "masked": masked, "rows": len(self.c.repository.list_all())}

    @tool_guard
    def update_candidate_profile(self, candidate_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        from .profile_edit import apply_profile_changes

        cid = _check_id(candidate_id)
        p = self.c.repository.get(cid)
        if not p:
            return {"status": "not_found", "candidate_id": cid}
        updated, changed = apply_profile_changes(p, changes, self.c.repository.list_all())
        if not changed:
            return {"status": "ok", "candidate_id": cid, "changed_fields": [], "candidate": self._view(p.model_dump(mode="json"), full=True)}
        self.c.repository.upsert(updated)
        self.c.audit.record(self.principal.user_id, self.principal.role.value, "update_candidate_profile:fields", "ok",
                            {"candidate_id": cid, "changed_fields": changed, "version": updated.version})
        fresh = self.c.repository.get(cid) or updated
        return {"status": "ok", "candidate_id": cid, "changed_fields": changed, "candidate": self._view(fresh.model_dump(mode="json"), full=True)}

    @tool_guard
    def sync_resume_source(self) -> dict[str, Any]:
        from .sync import ResumeSync

        return ResumeSync(self.c).run(self)

    # -- approvals ----------------------------------------------------------------------------------
    def _request_approval(self, tool: str, args: dict[str, Any], reason: str) -> dict[str, Any]:
        req = self.c.approvals.create(tool, args, self.principal.user_id, self.principal.role.value, reason)
        metrics.incr("approval.requested")
        try:
            self.c.notifier.send(NotificationEvent("approval_required", f"Approval needed: {reason[:120]}",
                                                   {"approval_id": req.approval_id, "requested_by": self.principal.user_id}, "warning"))
        except Exception:
            pass
        return {"status": "pending_approval", "approval_id": req.approval_id,
                "message": f"This action needs approval by an HR admin. Approval id {req.approval_id}."}

    def decide_approval(self, approval_id: str, approve: bool) -> dict[str, Any]:
        """Called by a human approver (CLI/API), never exposed to the model as a tool."""
        if not self.principal.has(Permission.APPROVAL_DECIDE):
            self.c.audit.record(self.principal.user_id, self.principal.role.value, "decide_approval", "denied", {"approval_id": approval_id})
            return {"status": "denied", "error": "approval:decide permission required"}
        req = self.c.approvals.decide(approval_id, self.principal.user_id, approve)
        self.c.audit.record(self.principal.user_id, self.principal.role.value, "decide_approval", req.status, {"approval_id": approval_id, "tool": req.tool_name})
        if not approve:
            return {"status": "rejected", "approval_id": approval_id}
        if req.tool_name == "delete_candidate":
            ok = self.c.repository.delete(req.arguments["candidate_id"])
            result: dict[str, Any] = {"status": "ok", "deleted": ok, "candidate_id": req.arguments["candidate_id"]}
        elif req.tool_name == "update_candidate_status":
            result = self._do_update_status(req.arguments["candidate_ids"], req.arguments["status"])
        else:
            result = {"status": "error", "error": f"no executor for {req.tool_name}"}
        self.c.approvals.mark_executed(approval_id, result)
        self.c.audit.record(self.principal.user_id, self.principal.role.value, f"execute_approved:{req.tool_name}", result["status"], {"approval_id": approval_id})
        return result


# Tool catalogue exposed to agents (name -> description). Used by MCP servers and in-process binding.
TOOL_DESCRIPTIONS = {
    "search_candidates": "Search the candidate repository using natural language and/or structured filters (skills, min years, location).",
    "get_candidate": "Get one candidate profile by candidate_id (format CAND-XXXXXXXXXX).",
    "list_candidates": "List candidates, optionally filtered by pipeline status.",
    "candidate_stats": "Summary statistics of the candidate repository (counts by status, top skills).",
    "list_job_descriptions": "List available job descriptions (jd_id, title, key requirements).",
    "match_candidates_to_jd": "Rank candidates against a stored job description by jd_id with explainable scores.",
    "match_jd_text": "Rank candidates against a job description supplied as free text.",
    "ingest_resume": "Ingest a PDF or DOCX resume (base64) into the Excel candidate repository with duplicate detection.",
    "update_candidate_status": "Change pipeline status for one or more candidates. More than 5 at once requires human approval.",
    "delete_candidate": "Request deletion of a candidate record. Always requires HR admin approval.",
    "send_teams_notification": "Post a notification to the recruitment Microsoft Teams channel.",
}
assert set(TOOL_DESCRIPTIONS) <= set(TOOL_PERMISSIONS), "every tool must declare a permission"
