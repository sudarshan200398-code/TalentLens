"""Role-based access control.

Roles map to Entra ID app roles in production (the ``roles`` claim of the user's token).
Each MCP tool declares the permission it needs; the agent middleware **and** the MCP
server check it independently (defence in depth), so a compromised or confused model
cannot reach a tool the signed-in user is not entitled to.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Role(str, Enum):
    ADMIN = "hr_admin"
    RECRUITER = "recruiter"
    HIRING_MANAGER = "hiring_manager"
    VIEWER = "viewer"


class Permission(str, Enum):
    CANDIDATE_READ = "candidate:read"
    CANDIDATE_READ_CONTACT = "candidate:read_contact"
    CANDIDATE_WRITE = "candidate:write"
    CANDIDATE_DELETE = "candidate:delete"
    RESUME_INGEST = "resume:ingest"
    MATCH_RUN = "match:run"
    NOTIFY_SEND = "notify:send"
    AUDIT_READ = "audit:read"
    APPROVAL_DECIDE = "approval:decide"
    JD_MANAGE = "jd:manage"
    USER_MANAGE = "user:manage"  # HR admin only (admin holds every permission)


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.ADMIN: frozenset(Permission),
    Role.RECRUITER: frozenset({
        Permission.CANDIDATE_READ, Permission.CANDIDATE_READ_CONTACT, Permission.CANDIDATE_WRITE,
        Permission.CANDIDATE_DELETE,  # request only: every delete is approval-gated by an HR admin
        Permission.RESUME_INGEST, Permission.MATCH_RUN, Permission.NOTIFY_SEND, Permission.JD_MANAGE,
    }),
    Role.HIRING_MANAGER: frozenset({Permission.CANDIDATE_READ, Permission.MATCH_RUN}),
    Role.VIEWER: frozenset({Permission.CANDIDATE_READ}),
}

# Tool -> required permission. Tools missing from this map are denied (default deny).
TOOL_PERMISSIONS: dict[str, Permission] = {
    "search_candidates": Permission.CANDIDATE_READ,
    "get_candidate": Permission.CANDIDATE_READ,
    "list_candidates": Permission.CANDIDATE_READ,
    "candidate_stats": Permission.CANDIDATE_READ,
    "ingest_resume": Permission.RESUME_INGEST,
    "update_candidate_status": Permission.CANDIDATE_WRITE,
    "delete_candidate": Permission.CANDIDATE_DELETE,
    "list_job_descriptions": Permission.CANDIDATE_READ,
    "match_candidates_to_jd": Permission.MATCH_RUN,
    "match_jd_text": Permission.MATCH_RUN,
    "send_teams_notification": Permission.NOTIFY_SEND,
}

# Web-app actions that are never offered to the language model, guarded the same way (default deny).
APP_ACTION_PERMISSIONS: dict[str, Permission] = {
    "suggest_candidates": Permission.CANDIDATE_READ,
    "export_candidates": Permission.CANDIDATE_READ,
    "update_candidate_profile": Permission.CANDIDATE_WRITE,
    "sync_resume_source": Permission.RESUME_INGEST,
    "bulk_update_status": Permission.CANDIDATE_WRITE,
    "get_candidate_review": Permission.CANDIDATE_READ,
    "resolve_candidate_flag": Permission.CANDIDATE_WRITE,
    "create_candidate_manual": Permission.RESUME_INGEST,
    "get_candidate_history": Permission.CANDIDATE_READ,
    "get_candidate_resume": Permission.CANDIDATE_READ_CONTACT,  # resumes carry contact details
    "create_job_description": Permission.JD_MANAGE,
    "update_job_description": Permission.JD_MANAGE,
    "archive_job_description": Permission.JD_MANAGE,
    "run_match": Permission.MATCH_RUN,
    "record_chat_feedback": Permission.CANDIDATE_READ,  # every signed-in role can use the assistant
    "list_users": Permission.USER_MANAGE,
    "add_user": Permission.USER_MANAGE,
    "update_user": Permission.USER_MANAGE,
}

# Critical tools: executed only after a human with approval:decide approves.
APPROVAL_REQUIRED_TOOLS = {"delete_candidate", "send_teams_notification_bulk"}
BULK_STATUS_THRESHOLD = 5  # update_candidate_status on more ids than this needs approval


@dataclass(frozen=True)
class Principal:
    user_id: str
    role: Role
    display_name: str = ""
    groups: tuple[str, ...] = field(default_factory=tuple)

    def has(self, permission: Permission) -> bool:
        return permission in ROLE_PERMISSIONS.get(self.role, frozenset())

    @property
    def can_view_contact(self) -> bool:
        return self.has(Permission.CANDIDATE_READ_CONTACT)


class AuthorizationError(PermissionError):
    pass


def authorize_tool(principal: Principal, tool_name: str) -> None:
    required = TOOL_PERMISSIONS.get(tool_name) or APP_ACTION_PERMISSIONS.get(tool_name)
    if required is None:
        raise AuthorizationError(f"Tool '{tool_name}' is not on the allow-list")
    if not principal.has(required):
        raise AuthorizationError(f"Role '{principal.role.value}' lacks permission '{required.value}' for tool '{tool_name}'")


def principal_from_claims(claims: dict) -> Principal:
    """Build a principal from validated Entra ID token claims (highest-privilege role wins)."""
    order = [Role.ADMIN, Role.RECRUITER, Role.HIRING_MANAGER, Role.VIEWER]
    roles = set(claims.get("roles") or [])
    role = next((r for r in order if r.value in roles), Role.VIEWER)
    return Principal(user_id=claims.get("oid") or claims.get("sub") or "unknown", role=role, display_name=claims.get("name", ""))
