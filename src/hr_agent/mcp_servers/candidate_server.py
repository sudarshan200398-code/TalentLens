"""MCP server: candidate repository tools (Excel / Graph backed).

Run: ``python -m hr_agent.mcp_servers.candidate_server`` (stdio transport).
"""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from ..services.tools import TOOL_DESCRIPTIONS
from .common import build_service

server = MCPServer("hr-candidates", instructions="Candidate repository tools for the HR Recruitment Intelligence Agent.")
_svc = None


def svc():  # lazy so importing the module (tests, docs) has no side effects
    global _svc
    if _svc is None:
        _svc = build_service()
    return _svc


@server.tool(description=TOOL_DESCRIPTIONS["search_candidates"])
def search_candidates(query: str = "", skills: list[str] | None = None, min_experience_years: float | None = None,
                      location: str | None = None, limit: int = 10) -> dict[str, Any]:
    return svc().search_candidates(query=query, skills=skills, min_experience_years=min_experience_years, location=location, limit=limit)


@server.tool(description=TOOL_DESCRIPTIONS["get_candidate"])
def get_candidate(candidate_id: str) -> dict[str, Any]:
    return svc().get_candidate(candidate_id=candidate_id)


@server.tool(description=TOOL_DESCRIPTIONS["list_candidates"])
def list_candidates(status: str | None = None, limit: int = 20) -> dict[str, Any]:
    return svc().list_candidates(status=status, limit=limit)


@server.tool(description=TOOL_DESCRIPTIONS["candidate_stats"])
def candidate_stats() -> dict[str, Any]:
    return svc().candidate_stats()


@server.tool(description=TOOL_DESCRIPTIONS["ingest_resume"])
def ingest_resume(file_name: str, content_base64: str) -> dict[str, Any]:
    return svc().ingest_resume(file_name=file_name, content_base64=content_base64)


@server.tool(description=TOOL_DESCRIPTIONS["update_candidate_status"])
def update_candidate_status(candidate_ids: list[str], status: str, note: str = "") -> dict[str, Any]:
    return svc().update_candidate_status(candidate_ids=candidate_ids, status=status, note=note)


@server.tool(description=TOOL_DESCRIPTIONS["delete_candidate"])
def delete_candidate(candidate_id: str, reason: str) -> dict[str, Any]:
    return svc().delete_candidate(candidate_id=candidate_id, reason=reason)


if __name__ == "__main__":
    server.run()
