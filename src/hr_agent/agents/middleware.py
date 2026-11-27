"""Agent Framework middleware implementing agent-layer guardrails.

* :class:`InputGuardrailMiddleware` (agent middleware) - validates the user's message,
  blocks prompt-injection and protected-attribute requests *before* the model sees them.
* :class:`OutputGuardrailMiddleware` (agent middleware) - masks PII the user may not see,
  strips anything resembling the system prompt, appends an AI-transparency note.
* :class:`ToolGuardrailMiddleware` (function middleware) - RBAC allow-list check, per-turn
  tool-call budget, argument injection scan, audit + metrics for every tool call.
"""

from __future__ import annotations

import json
import time
from typing import Any, Awaitable, Callable

from agent_framework import AgentContext, AgentMiddleware, AgentResponse, FunctionInvocationContext, FunctionMiddleware, Message

from ..observability.logging_setup import get_logger, new_correlation_id
from ..observability.metrics import metrics
from ..security.audit import AuditLogger
from ..security.guardrails import check_protected_attributes, detect_prompt_injection, scrub_output, validate_chat_input
from ..security.rbac import AuthorizationError, Principal, authorize_tool
from .prompts import AI_DISCLOSURE, HR_ASSISTANT_INSTRUCTIONS, REFUSAL_INJECTION, REFUSAL_PROTECTED

log = get_logger("agent.middleware")


def _respond(context: AgentContext, text: str) -> None:
    context.result = AgentResponse(messages=[Message(role="assistant", contents=[text])])


class InputGuardrailMiddleware(AgentMiddleware):
    def __init__(self, principal: Principal, audit: AuditLogger):
        self.principal, self.audit = principal, audit

    async def process(self, context: AgentContext, call_next: Callable[[], Awaitable[None]]) -> None:
        new_correlation_id()
        user_msgs = [m for m in context.messages if m.role == "user"]
        text = user_msgs[-1].text if user_msgs else ""
        ok, reason = validate_chat_input(text)
        if not ok:
            metrics.incr("guardrail.input.invalid")
            self.audit.record(self.principal.user_id, self.principal.role.value, "chat", "blocked_invalid_input", {"reason": reason})
            _respond(context, f"Sorry, I can't process that message ({reason.replace('_', ' ')}).")
            return
        verdict = detect_prompt_injection(text)
        if verdict.is_injection:
            metrics.incr("guardrail.injection.chat")
            self.audit.record(self.principal.user_id, self.principal.role.value, "chat", "blocked_prompt_injection",
                              {"categories": verdict.categories, "score": verdict.score})
            _respond(context, REFUSAL_INJECTION)
            return
        if check_protected_attributes(text) and _is_selection_request(text):
            metrics.incr("guardrail.protected_attribute")
            self.audit.record(self.principal.user_id, self.principal.role.value, "chat", "blocked_protected_attribute", {})
            _respond(context, REFUSAL_PROTECTED)
            return
        self.audit.record(self.principal.user_id, self.principal.role.value, "chat", "accepted", {"chars": len(text)})
        context.metadata["user_text"] = text
        await call_next()


def _is_selection_request(text: str) -> bool:
    import re

    return bool(re.search(r"\b(find|search|show|list|filter|rank|only|prefer|exclude|candidates?|hire|shortlist|who)\b", text.lower()))


class OutputGuardrailMiddleware(AgentMiddleware):
    def __init__(self, principal: Principal, audit: AuditLogger):
        self.principal, self.audit = principal, audit

    async def process(self, context: AgentContext, call_next: Callable[[], Awaitable[None]]) -> None:
        await call_next()
        result = context.result
        if result is None or not isinstance(result, AgentResponse):
            return
        text = result.text or ""
        allowed: set[str] = set()
        if self.principal.can_view_contact:
            # contacts returned by tools for this user are allowed; anything else gets masked
            allowed = set(context.metadata.get("allowed_contacts", set()))
        cleaned = scrub_output(text, allowed)
        leaked = _looks_like_prompt_leak(cleaned)
        if leaked:
            metrics.incr("guardrail.output.prompt_leak")
            cleaned = "I can't share my internal instructions. How can I help with your recruitment work?"
        if cleaned != text:
            metrics.incr("guardrail.output.modified")
        if AI_DISCLOSURE not in cleaned:
            cleaned = f"{cleaned}\n\n{AI_DISCLOSURE}"
        self.audit.record(self.principal.user_id, self.principal.role.value, "chat_response", "delivered",
                          {"chars": len(cleaned), "modified": cleaned != text, "prompt_leak_blocked": leaked})
        context.result = AgentResponse(messages=[Message(role="assistant", contents=[cleaned])], response_id=result.response_id)


def _looks_like_prompt_leak(text: str) -> bool:
    markers = [line.strip() for line in HR_ASSISTANT_INSTRUCTIONS.splitlines() if len(line.strip()) > 40][:8]
    return sum(1 for m in markers if m[:40] in text) >= 2


class ToolGuardrailMiddleware(FunctionMiddleware):
    def __init__(self, principal: Principal, audit: AuditLogger, max_calls_per_turn: int = 8,
                 contact_sink: set[str] | None = None):
        self.principal, self.audit = principal, audit
        self.max_calls = max_calls_per_turn
        self._calls = 0
        self._window_start = time.monotonic()
        self.contact_sink = contact_sink if contact_sink is not None else set()

    def reset_turn(self) -> None:
        self._calls = 0

    async def process(self, context: FunctionInvocationContext, call_next: Callable[[], Awaitable[None]]) -> None:
        name = context.function.name
        args = dict(context.arguments or {}) if not hasattr(context.arguments, "model_dump") else context.arguments.model_dump()
        self._calls += 1
        if self._calls > self.max_calls:
            metrics.incr("guardrail.tool_budget_exceeded")
            context.result = json.dumps({"status": "error", "error": "tool call budget exceeded for this turn"})
            return
        try:
            authorize_tool(self.principal, name)
        except AuthorizationError as exc:
            metrics.incr("guardrail.rbac.agent_denied")
            self.audit.record(self.principal.user_id, self.principal.role.value, f"agent_tool:{name}", "denied", {"reason": str(exc)})
            context.result = json.dumps({"status": "denied", "error": str(exc)})
            return
        arg_text = " ".join(str(v) for k, v in args.items() if k != "content_base64")
        if name not in ("search_candidates",) and detect_prompt_injection(arg_text).is_injection:
            metrics.incr("guardrail.injection.tool_args")
            self.audit.record(self.principal.user_id, self.principal.role.value, f"agent_tool:{name}", "blocked_injection_args", {})
            context.result = json.dumps({"status": "error", "error": "tool arguments blocked by guardrail"})
            return
        start = time.perf_counter()
        try:
            await call_next()
            metrics.incr("agent.tool_call.ok")
        except Exception as exc:
            metrics.incr("agent.tool_call.error")
            log.warning("tool call raised", extra={"fields": {"tool": name, "error": type(exc).__name__}})
            context.result = json.dumps({"status": "error", "error": f"tool_failure:{type(exc).__name__}"})
        finally:
            metrics.observe(f"agent.tool.{name}", time.perf_counter() - start)
        self._collect_contacts(context.result)
        self.audit.record(self.principal.user_id, self.principal.role.value, f"agent_tool:{name}", "executed",
                          {"args": {k: str(v)[:80] for k, v in args.items() if k != "content_base64"}})

    def _collect_contacts(self, result: Any) -> None:
        """Remember contact values the tool legitimately returned (already RBAC-filtered by the tool layer)."""
        import re

        text = result if isinstance(result, str) else " ".join(getattr(c, "text", "") or "" for c in (result or []))
        for m in re.finditer(r"\"(email|phone)\":\s*\"([^\"*]+)\"", text or ""):
            self.contact_sink.add(m.group(2))


class ContactAllowListBridge(AgentMiddleware):
    """Copies tool-returned contacts into the agent context for the output guardrail."""

    def __init__(self, sink: set[str], tool_mw: ToolGuardrailMiddleware):
        self.sink, self.tool_mw = sink, tool_mw

    async def process(self, context: AgentContext, call_next: Callable[[], Awaitable[None]]) -> None:
        self.sink.clear()
        self.tool_mw.reset_turn()
        context.metadata["allowed_contacts"] = self.sink
        await call_next()
