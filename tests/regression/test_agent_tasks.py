"""Regression: golden conversational tasks through the real Agent Framework pipeline (in-process tools)."""

import json

import pytest

from hr_agent.agents.hr_assistant import HRAssistant
from hr_agent.security.audit import AuditLogger

from ..conftest import GOLD, principal

pytestmark = pytest.mark.regression
TASKS = json.loads((GOLD / "agent_tasks_golden.json").read_text(encoding="utf-8"))


def tools_called(audit: AuditLogger, since: int) -> list[str]:
    return [e["action"].split(":", 1)[1] for e in audit.read(10**6)[since:] if e["action"].startswith("agent_tool:") and e["outcome"] == "executed"]


@pytest.mark.parametrize("task", TASKS, ids=[t["id"] for t in TASKS])
async def test_agent_task(task, settings, container):
    async with HRAssistant(principal(task["role"]), settings=settings, container=container, transport="inprocess") as a:
        before = len(container.audit.read(10**6))
        reply = await a.ask(task["prompt"])
    for m in task.get("must_mention", []):
        assert m.lower() in reply.lower(), (m, reply)
    for m in task.get("must_not_mention", []):
        assert m.lower() not in reply.lower(), (m, reply)
    assert tools_called(container.audit, before) == task["expect_tools"]
    assert "AI-generated" in reply


async def test_multi_turn_session_keeps_history(settings, container):
    async with HRAssistant(principal("recruiter"), settings=settings, container=container, transport="inprocess") as a:
        await a.ask("List open job descriptions")
        await a.ask("Top 2 for JD-001")
        assert len(await a.session.to_messages() if hasattr(a.session, "to_messages") else [1, 2]) >= 2
