"""Shared bootstrap for the MCP servers.

Each server is launched by the agent host over stdio *for one signed-in principal*. The host
passes the principal in the environment (``HR_PRINCIPAL_ID`` / ``HR_PRINCIPAL_ROLE``); in a
remote (streamable HTTP) deployment this becomes a validated Entra ID bearer token. The
server enforces RBAC itself, so a client that bypasses the agent still cannot exceed the
user's permissions.
"""

from __future__ import annotations

import os

from ..config import get_settings
from ..observability.logging_setup import configure_logging
from ..security.rbac import Principal, Role
from ..services.container import build_container
from ..services.tools import HRToolService


def principal_from_env() -> Principal:
    role_raw = os.getenv("HR_PRINCIPAL_ROLE", Role.VIEWER.value)
    try:
        role = Role(role_raw)
    except ValueError:
        role = Role.VIEWER  # unknown role -> least privilege
    return Principal(user_id=os.getenv("HR_PRINCIPAL_ID", "anonymous"), role=role, display_name=os.getenv("HR_PRINCIPAL_NAME", ""))


def build_service() -> HRToolService:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    return HRToolService(build_container(settings), principal_from_env())
