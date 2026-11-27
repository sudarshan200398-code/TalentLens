"""MCP server: job description and candidate matching tools.

Run: ``python -m hr_agent.mcp_servers.matching_server`` (stdio transport).
"""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from ..services.tools import TOOL_DESCRIPTIONS
from .common import build_service

server = MCPServer("hr-matching", instructions="Job description matching tools with explainable scores.")
_svc = None


def svc():
    global _svc
    if _svc is None:
        _svc = build_service()
    return _svc


@server.tool(description=TOOL_DESCRIPTIONS["list_job_descriptions"])
def list_job_descriptions() -> dict[str, Any]:
    return svc().list_job_descriptions()


@server.tool(description=TOOL_DESCRIPTIONS["match_candidates_to_jd"])
def match_candidates_to_jd(jd_id: str, top_k: int = 5, min_score: float = 0.0) -> dict[str, Any]:
    return svc().match_candidates_to_jd(jd_id=jd_id, top_k=top_k, min_score=min_score)


@server.tool(description=TOOL_DESCRIPTIONS["match_jd_text"])
def match_jd_text(jd_text: str, top_k: int = 5) -> dict[str, Any]:
    return svc().match_jd_text(jd_text=jd_text, top_k=top_k)


if __name__ == "__main__":
    server.run()
