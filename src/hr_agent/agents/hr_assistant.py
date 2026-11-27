"""HR assistant agent built on Microsoft Agent Framework.

``HRAssistant`` owns one ``agent_framework.Agent`` per signed-in principal:

* tools are the MCP servers (stdio) launched with the principal's identity, restricted with
  ``allowed_tools`` to what the role may call (least privilege - the model never even sees
  tools the user can't use); or the same tools bound in-process for fast tests;
* middleware pipeline: contact bridge -> input guardrail -> output guardrail (agent layer)
  and tool guardrail (function layer);
* an ``AgentSession`` keeps multi-turn conversation state.
"""

from __future__ import annotations

import os
import sys
from contextlib import AsyncExitStack
from typing import Any

from agent_framework import Agent, MCPStdioTool, tool

from ..config import Settings, get_settings
from ..observability.metrics import metrics
from ..security.rbac import TOOL_PERMISSIONS, Principal
from ..services.container import Container, build_container
from ..services.tools import TOOL_DESCRIPTIONS, HRToolService
from .llm_clients import build_chat_client
from .middleware import ContactAllowListBridge, InputGuardrailMiddleware, OutputGuardrailMiddleware, ToolGuardrailMiddleware
from .prompts import HR_ASSISTANT_INSTRUCTIONS

MCP_SERVERS = {
    "hr-candidates": ("hr_agent.mcp_servers.candidate_server",
                      ["search_candidates", "get_candidate", "list_candidates", "candidate_stats", "ingest_resume",
                       "update_candidate_status", "delete_candidate"]),
    "hr-matching": ("hr_agent.mcp_servers.matching_server", ["list_job_descriptions", "match_candidates_to_jd", "match_jd_text"]),
    "hr-notifications": ("hr_agent.mcp_servers.notification_server", ["send_teams_notification"]),
}
# The model is never given the raw-upload tool; uploads go through the API/CLI uploader.
AGENT_EXCLUDED_TOOLS = {"ingest_resume"}


def tools_for_principal(principal: Principal) -> list[str]:
    return [t for t, perm in TOOL_PERMISSIONS.items() if principal.has(perm) and t in TOOL_DESCRIPTIONS and t not in AGENT_EXCLUDED_TOOLS]


class HRAssistant:
    def __init__(self, principal: Principal, settings: Settings | None = None, container: Container | None = None,
                 transport: str | None = None, chat_client: Any = None):
        self.principal = principal
        self.settings = settings or get_settings()
        self.container = container or build_container(self.settings)
        self.transport = transport or self.settings.tool_transport
        self._client = chat_client or build_chat_client(self.settings)
        self._stack = AsyncExitStack()
        self.agent: Agent | None = None
        self.session = None

    async def __aenter__(self) -> "HRAssistant":
        allowed = tools_for_principal(self.principal)
        tools: list[Any] = []
        if self.transport == "mcp":
            env = {**os.environ, "HR_PRINCIPAL_ID": self.principal.user_id, "HR_PRINCIPAL_ROLE": self.principal.role.value,
                   "HR_PRINCIPAL_NAME": self.principal.display_name, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)}
            for name, (module, server_tools) in MCP_SERVERS.items():
                permitted = [t for t in server_tools if t in allowed]
                if not permitted:
                    continue
                mcp_tool = MCPStdioTool(name=name, command=sys.executable, args=["-m", module], env=env,
                                        allowed_tools=permitted, load_prompts=False, request_timeout=60)
                tools.append(await self._stack.enter_async_context(mcp_tool))
        else:
            svc = HRToolService(self.container, self.principal)
            for name in allowed:
                tools.append(tool(getattr(svc, name), name=name, description=TOOL_DESCRIPTIONS[name]))

        contacts: set[str] = set()
        tool_mw = ToolGuardrailMiddleware(self.principal, self.container.audit, contact_sink=contacts)
        self.agent = Agent(
            self._client,
            HR_ASSISTANT_INSTRUCTIONS,
            name="HRRecruitmentAssistant",
            description="Conversational assistant for candidate discovery and recruitment support",
            tools=tools,
            middleware=[
                ContactAllowListBridge(contacts, tool_mw),
                InputGuardrailMiddleware(self.principal, self.container.audit),
                OutputGuardrailMiddleware(self.principal, self.container.audit),
                tool_mw,
            ],
        )
        self.session = self.agent.create_session()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self._stack.aclose()

    async def ask(self, text: str) -> str:
        assert self.agent is not None, "use 'async with HRAssistant(...)'"
        metrics.incr("agent.turn")
        with metrics.timer("agent.turn"):
            response = await self.agent.run(text, session=self.session)
        return response.text
