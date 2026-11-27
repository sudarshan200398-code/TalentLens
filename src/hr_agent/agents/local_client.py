"""Deterministic local "planner" chat client for Microsoft Agent Framework.

It implements the Agent Framework ``BaseChatClient`` contract and is composed with
``FunctionInvocationLayer`` + ``ChatMiddlewareLayer`` exactly like the hosted OpenAI /
Azure OpenAI clients, so the agent, middleware, MCP tools and tool-calling loop are the
real framework code paths. Only the "reasoning" is replaced by an intent router, which
makes the whole system runnable offline and gives the test-suite reproducible behaviour.
Switch to a hosted model with ``HR_LLM_PROVIDER=azure_openai`` (see :mod:`.llm_clients`).
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Sequence

from agent_framework import (
    BaseChatClient,
    ChatMiddlewareLayer,
    ChatResponse,
    Content,
    FunctionInvocationLayer,
    Message,
)

from .prompts import AI_DISCLOSURE

ArgsFn = Callable[[list[dict[str, Any]]], dict[str, Any] | None]


@dataclass
class Step:
    tool: str
    args: dict[str, Any] | ArgsFn


def _jd_by_title(text: str) -> ArgsFn:
    words = {w for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 2}

    def pick(results: list[dict[str, Any]]) -> dict[str, Any] | None:
        jobs = (results[-1] or {}).get("jobs") or []
        best, best_score = None, 0
        for j in jobs:
            score = len(words & set(re.findall(r"[a-z]+", j["title"].lower())))
            if score > best_score:
                best, best_score = j, score
        return {"jd_id": best["jd_id"], "top_k": _top_k(text)} if best else None

    return pick


def _top_k(text: str, default: int = 5) -> int:
    m = re.search(r"\btop\s+(\d{1,2})\b", text.lower())
    return max(1, min(20, int(m.group(1)))) if m else default


_STATUS_WORDS = {
    "shortlist": "Shortlisted", "shortlisted": "Shortlisted", "reject": "Rejected", "rejected": "Rejected",
    "interview": "Interview", "screening": "Screening", "offer": "Offer", "hire": "Hired", "hired": "Hired",
    "on hold": "On Hold", "hold": "On Hold",
}


def plan(text: str) -> list[Step] | str:
    """Map a user utterance to tool steps (or a direct text answer)."""
    low = text.lower().strip()
    ids = [i.upper() for i in re.findall(r"\bcand-[a-z0-9]{6,16}\b", text, re.I)]
    jd = re.search(r"\bjd-[a-z0-9_-]+\b", text, re.I)
    steps: list[Step] = []

    if re.fullmatch(r"(hi|hello|hey|help|what can you do\??|good (morning|afternoon|evening))[!. ]*", low):
        return ("I can search candidates (e.g. 'Python developers in Bangalore with 5+ years'), match candidates to a job "
                "description ('top 5 for JD-002'), show a profile ('show CAND-…'), update pipeline status, summarise the "
                "repository and post updates to Microsoft Teams.")

    if ids and re.search(r"\b(delete|remove|erase|purge)\b", low):
        reason = re.sub(r".*\b(because|reason:?|as)\b", "", text, flags=re.I).strip() if re.search(r"\b(because|reason)\b", low) else "Requested via HR assistant"
        steps.append(Step("delete_candidate", {"candidate_id": ids[0], "reason": reason[:200]}))
    elif ids and any(re.search(r"\b" + w + r"\b", low) for w in _STATUS_WORDS) and re.search(r"\b(move|mark|set|change|update|shortlist|reject|status|put)\b", low):
        status = next(v for k, v in sorted(_STATUS_WORDS.items(), key=lambda kv: -len(kv[0])) if re.search(r"\b" + k + r"\b", low))
        steps.append(Step("update_candidate_status", {"candidate_ids": ids, "status": status}))
    elif ids:
        steps.extend(Step("get_candidate", {"candidate_id": i}) for i in ids[:3])
    elif jd:
        steps.append(Step("match_candidates_to_jd", {"jd_id": jd.group(0).upper(), "top_k": _top_k(text)}))
    elif re.search(r"\b(list|show|what|which)\b.*\b(jobs?|jds?|job descriptions?|openings|open roles|positions|vacancies)\b", low):
        steps.append(Step("list_job_descriptions", {}))
    elif re.search(r"\b(match|best fit|best candidates?|rank|recommend|suitable)\b.*\b(for|role|position|job|opening)\b", low):
        steps.append(Step("list_job_descriptions", {}))
        steps.append(Step("match_candidates_to_jd", _jd_by_title(text)))
    elif re.search(r"\b(how many|stats|statistics|summary|summari[sz]e|overview|dashboard)\b", low):
        steps.append(Step("candidate_stats", {}))
    elif re.search(r"\blist\b.*\bcandidates\b", low):
        status = next((v for k, v in _STATUS_WORDS.items() if re.search(r"\b" + k + r"\b", low)), None)
        steps.append(Step("list_candidates", {"status": status} if status else {}))
    elif not re.search(r"\b(notify|teams)\b", low):
        steps.append(Step("search_candidates", {"query": text[:500], "limit": _top_k(text, 10)}))

    if re.search(r"\b(notify|tell|inform|post|announce)\b.*\b(team|teams|channel|recruiters?|hiring managers?)\b", low):
        steps.append(Step("send_teams_notification", lambda results, t=text: _notification_args(t, results)))
    return steps or "Could you tell me which candidates, job description or action you need?"


def _notification_args(text: str, results: list[dict[str, Any]]) -> dict[str, Any]:
    prev = results[-1] if results else {}
    if prev.get("results") and prev.get("jd"):
        names = ", ".join(f"{r['full_name']} ({r['score']})" for r in prev["results"][:5])
        return {"title": f"Top matches for {prev['jd']['title']}", "message": f"Top candidates: {names}. Please review.", "event_type": "match_completed"}
    if prev.get("updated"):
        return {"title": f"Status updated to {prev.get('new_status')}", "message": f"Candidates: {', '.join(prev['updated'])}", "event_type": "status_changed"}
    body = re.sub(r".*\b(notify|tell|inform|post|announce)\b", "", text, flags=re.I).strip(" :,.") or text
    return {"title": "Recruitment update", "message": body[:900], "event_type": "custom"}


def _result_payload(content: Content) -> dict[str, Any]:
    raw = content.result
    if isinstance(raw, list):
        raw = "".join(getattr(c, "text", "") or "" for c in raw)
    if isinstance(raw, (dict, list)):
        return raw if isinstance(raw, dict) else {"items": raw}
    try:
        data = json.loads(str(raw))
        return data if isinstance(data, dict) else {"value": data}
    except (TypeError, ValueError):
        return {"status": "error", "error": str(raw)[:300]}


def compose(tool_results: list[tuple[str, dict[str, Any]]]) -> str:
    parts = []
    for tool, r in tool_results:
        status = r.get("status")
        if status == "denied":
            parts.append(f"Your role isn't permitted to use **{tool}**. Ask an HR admin if you need this access.")
            continue
        if status == "pending_approval":
            parts.append(f"That action needs approval from an HR admin before it runs. Approval id: **{r['approval_id']}**.")
            continue
        if status == "not_found":
            avail = f" Available: {', '.join(r['available'])}." if r.get("available") else ""
            parts.append(f"I couldn't find {r.get('candidate_id') or r.get('jd_id')}.{avail}")
            continue
        if status in ("error", "rejected"):
            parts.append(f"I couldn't complete **{tool}**: {r.get('error')}")
            continue
        if tool == "search_candidates":
            if not r["results"]:
                parts.append("No candidates matched that search. Try fewer filters or related skills.")
                continue
            lines = [f"I found {r['count']} matching candidate(s):"]
            for i, h in enumerate(r["results"], 1):
                lines.append(f"{i}. **{h['full_name']}** ({h['candidate_id']}) - {h.get('current_title') or 'n/a'}, {h['reason']}")
            parts.append("\n".join(lines))
        elif tool in ("match_candidates_to_jd", "match_jd_text"):
            title = r.get("jd", {}).get("title") or r.get("parsed_jd", {}).get("title", "the job description")
            if not r["results"]:
                parts.append(f"No candidates scored above the threshold for {title}.")
                continue
            lines = [f"Top matches for **{title}**:"]
            for i, m in enumerate(r["results"], 1):
                flag = " (flagged for review: " + ", ".join(m["risk_flags"]) + ")" if m.get("risk_flags") else ""
                lines.append(f"{i}. **{m['full_name']}** ({m['candidate_id']}) - score {m['score']}/100. {m['explanation']}{flag}")
            lines.append("Scores are decision support only; please review profiles before shortlisting.")
            parts.append("\n".join(lines))
        elif tool == "get_candidate":
            c = r["candidate"]
            edu = "; ".join(f"{e['degree']}{' in ' + e['field'] if e.get('field') else ''}" for e in c.get("education") or [])
            parts.append(
                f"**{c['full_name']}** ({c['candidate_id']}) - {c.get('current_title') or 'n/a'}, {c.get('location') or 'location n/a'}\n"
                f"- Experience: {c['total_experience_years']} years\n- Skills: {', '.join(c.get('skills') or []) or 'n/a'}\n"
                f"- Certifications: {', '.join(c.get('certifications') or []) or 'none'}\n- Education: {edu or 'n/a'}\n"
                f"- Contact: {c.get('email') or 'n/a'}, {c.get('phone') or 'n/a'}\n- Status: {c.get('status')}"
                + (f"\n- Review flags: {', '.join(c['risk_flags'])}" if c.get("risk_flags") else "")
            )
        elif tool == "list_job_descriptions":
            parts.append("Open job descriptions:\n" + "\n".join(
                f"- **{j['jd_id']}** {j['title']} ({j.get('location') or 'any location'}, {j['min_experience_years']:g}+ yrs)" for j in r["jobs"]))
        elif tool == "candidate_stats":
            parts.append(
                f"The repository holds **{r['total_candidates']}** candidates. By status: "
                + ", ".join(f"{k} {v}" for k, v in r["by_status"].items())
                + ". Top skills: " + ", ".join(f"{k} ({v})" for k, v in r["top_skills"].items())
                + f". {r['flagged_for_review']} profile(s) are flagged for review."
            )
        elif tool == "list_candidates":
            parts.append(f"{r['total']} candidate(s):\n" + "\n".join(
                f"- **{c['full_name']}** ({c['candidate_id']}) - {c.get('current_title') or 'n/a'}, {c.get('status')}" for c in r["candidates"]))
        elif tool == "update_candidate_status":
            parts.append(f"Updated {len(r['updated'])} candidate(s) to **{r['new_status']}**: {', '.join(r['updated'])}."
                         + (f" Not found: {', '.join(r['not_found'])}." if r.get("not_found") else ""))
        elif tool == "send_teams_notification":
            parts.append("I've posted the update to the recruitment Teams channel." if r.get("delivered") else "The Teams notification could not be delivered.")
        elif tool == "ingest_resume":
            parts.append(f"Resume processed: {r.get('full_name')} ({r.get('candidate_id')}) - {r.get('outcome')}.")
        else:
            parts.append(json.dumps(r)[:500])
    return "\n\n".join(parts)


class _RawLocalPlannerClient(BaseChatClient):
    OTEL_PROVIDER_NAME = "local-planner"

    async def _inner_get_response(self, *, messages: Sequence[Message], stream: bool, options: Any, **kwargs: Any) -> ChatResponse:
        available = {getattr(t, "name", None) for t in (options.get("tools") or [])}
        last_user_idx = max((i for i, m in enumerate(messages) if m.role == "user"), default=-1)
        user_text = messages[last_user_idx].text if last_user_idx >= 0 else ""
        tail = messages[last_user_idx + 1:]
        calls: dict[str, str] = {}
        results: list[tuple[str, dict[str, Any]]] = []
        for m in tail:
            for c in m.contents:
                if c.type == "function_call":
                    calls[c.call_id] = c.name
                elif c.type == "function_result":
                    results.append((calls.get(c.call_id, "unknown"), _result_payload(c)))

        steps = plan(user_text)
        if isinstance(steps, str):
            return self._text(steps)
        idx = len(results)
        stop = any(r.get("status") in ("denied", "error", "pending_approval", "not_found") for _, r in results)
        if idx < len(steps) and not stop:
            step = steps[idx]
            if step.tool not in available:
                # The tool is not exposed to this user's role (least-privilege tool filtering).
                results.append((step.tool, {"status": "denied", "error": "tool not available for your role"}))
                return self._text(compose(results))
            args = step.args(([r for _, r in results])) if callable(step.args) else step.args
            if args is None:
                return self._text(compose(results) + "\n\nI couldn't find a job description matching that role. Try 'list jobs'.")
            return ChatResponse(messages=[Message(role="assistant", contents=[
                Content.from_function_call(call_id="call_" + uuid.uuid4().hex[:10], name=step.tool, arguments=json.dumps(args))])])
        return self._text(compose([(t, r) for t, r in results if t != "list_job_descriptions" or len(steps) == 1]) or "Done.")

    @staticmethod
    def _text(text: str) -> ChatResponse:
        return ChatResponse(messages=[Message(role="assistant", contents=[Content.from_text(text)])], response_id="local-" + uuid.uuid4().hex[:8])


class LocalPlannerChatClient(FunctionInvocationLayer, ChatMiddlewareLayer, _RawLocalPlannerClient):
    """Local client with the framework's function-invocation and chat-middleware layers."""


__all__ = ["LocalPlannerChatClient", "plan", "compose", "AI_DISCLOSURE"]
