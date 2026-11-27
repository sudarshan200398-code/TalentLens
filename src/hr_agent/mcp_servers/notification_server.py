"""MCP server: Microsoft Teams notification tool.

Run: ``python -m hr_agent.mcp_servers.notification_server`` (stdio transport).
"""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from ..services.tools import TOOL_DESCRIPTIONS
from .common import build_service

server = MCPServer("hr-notifications", instructions="Send recruitment notifications to Microsoft Teams.")
_svc = None


def svc():
    global _svc
    if _svc is None:
        _svc = build_service()
    return _svc


@server.tool(description=TOOL_DESCRIPTIONS["send_teams_notification"])
def send_teams_notification(title: str, message: str, event_type: str = "custom") -> dict[str, Any]:
    return svc().send_teams_notification(title=title, message=message, event_type=event_type)


if __name__ == "__main__":
    server.run()
