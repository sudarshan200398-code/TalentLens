"""Application configuration.

All settings come from environment variables (optionally a ``.env`` file) so that
secrets never live in code. Defaults run the whole system offline:

* the candidate repository is a local ``.xlsx`` workbook,
* Teams notifications go to a local JSONL outbox,
* the agent uses a deterministic local planner instead of an LLM.

Setting the Azure / Graph variables switches each integration to the real service.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # optional
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover - dotenv is optional
    pass

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _env(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    return value if value not in (None, "") else default


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))  # type: ignore[arg-type]
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("HR_DATA_DIR", str(PROJECT_ROOT / "data"))))  # type: ignore[arg-type]

    # Candidate repository
    repository_backend: str = field(default_factory=lambda: _env("HR_REPOSITORY", "excel"))  # excel | graph
    excel_path: Path = field(
        default_factory=lambda: Path(_env("HR_EXCEL_PATH", str(PROJECT_ROOT / "data" / "tracker" / "candidates.xlsx")))  # type: ignore[arg-type]
    )

    # Notifications
    notifier_backend: str = field(default_factory=lambda: _env("HR_NOTIFIER", "outbox"))  # outbox | webhook | graph
    teams_webhook_url: str | None = field(default_factory=lambda: _env("TEAMS_WEBHOOK_URL"))
    teams_team_id: str | None = field(default_factory=lambda: _env("TEAMS_TEAM_ID"))
    teams_channel_id: str | None = field(default_factory=lambda: _env("TEAMS_CHANNEL_ID"))

    # Microsoft Graph (app registration, client-credentials flow)
    graph_tenant_id: str | None = field(default_factory=lambda: _env("GRAPH_TENANT_ID"))
    graph_client_id: str | None = field(default_factory=lambda: _env("GRAPH_CLIENT_ID"))
    graph_client_secret: str | None = field(default_factory=lambda: _env("GRAPH_CLIENT_SECRET"))
    graph_drive_id: str | None = field(default_factory=lambda: _env("GRAPH_DRIVE_ID"))
    graph_workbook_item_id: str | None = field(default_factory=lambda: _env("GRAPH_WORKBOOK_ITEM_ID"))
    graph_table_name: str = field(default_factory=lambda: _env("GRAPH_TABLE_NAME", "Candidates"))  # type: ignore[arg-type]
    graph_resume_folder: str = field(default_factory=lambda: _env("GRAPH_RESUME_FOLDER", "Resumes"))  # type: ignore[arg-type]

    # LLM
    llm_provider: str = field(default_factory=lambda: _env("HR_LLM_PROVIDER", "local"))  # local | azure_openai | openai | groq
    azure_openai_endpoint: str | None = field(default_factory=lambda: _env("AZURE_OPENAI_ENDPOINT"))
    azure_openai_deployment: str | None = field(default_factory=lambda: _env("AZURE_OPENAI_DEPLOYMENT"))
    azure_openai_api_key: str | None = field(default_factory=lambda: _env("AZURE_OPENAI_API_KEY"))
    azure_openai_api_version: str = field(default_factory=lambda: _env("AZURE_OPENAI_API_VERSION", "2024-10-21"))  # type: ignore[arg-type]
    openai_api_key: str | None = field(default_factory=lambda: _env("OPENAI_API_KEY"))
    openai_model: str = field(default_factory=lambda: _env("OPENAI_MODEL", "gpt-4o-mini"))  # type: ignore[arg-type]
    # Groq (OpenAI-compatible API) - handy for demos and testing
    groq_api_key: str | None = field(default_factory=lambda: _env("GROQ_API_KEY"))
    groq_model: str = field(default_factory=lambda: _env("GROQ_MODEL", "llama-3.3-70b-versatile"))  # type: ignore[arg-type]
    groq_base_url: str = field(default_factory=lambda: _env("GROQ_BASE_URL", "https://api.groq.com/openai/v1"))  # type: ignore[arg-type]

    # Tool transport for the agent: "mcp" spawns MCP servers over stdio; "inprocess" binds the same tools directly.
    tool_transport: str = field(default_factory=lambda: _env("HR_TOOL_TRANSPORT", "mcp"))

    # Upload limits
    max_upload_bytes: int = field(default_factory=lambda: _env_int("HR_MAX_UPLOAD_BYTES", 5 * 1024 * 1024))
    max_resume_chars: int = field(default_factory=lambda: _env_int("HR_MAX_RESUME_CHARS", 60_000))

    # Logs, audit, approvals, metrics
    log_level: str = field(default_factory=lambda: _env("HR_LOG_LEVEL", "INFO"))  # type: ignore[arg-type]
    log_json: bool = field(default_factory=lambda: _env("HR_LOG_JSON", "true").lower() == "true")  # type: ignore[union-attr]

    @property
    def runtime_dir(self) -> Path:
        return Path(_env("HR_RUNTIME_DIR", str(self.data_dir / "runtime")))  # type: ignore[arg-type]

    @property
    def users_db_path(self) -> Path:
        """SQLite employee directory used for web sign-in."""
        return Path(_env("HR_USERS_DB", str(self.runtime_dir / "users.db")))  # type: ignore[arg-type]

    @property
    def feedback_path(self) -> Path:
        return self.runtime_dir / "human_feedback.jsonl"

    @property
    def sync_inbox_dir(self) -> Path:
        """Local stand-in for the SharePoint / OneDrive resume folder (offline sync)."""
        return Path(_env("HR_SYNC_INBOX", str(self.data_dir / "sharepoint_inbox")))  # type: ignore[arg-type]

    @property
    def audit_log_path(self) -> Path:
        return self.runtime_dir / "audit.jsonl"

    @property
    def approvals_path(self) -> Path:
        return self.runtime_dir / "approvals.json"

    @property
    def outbox_path(self) -> Path:
        return self.runtime_dir / "teams_outbox.jsonl"

    @property
    def metrics_path(self) -> Path:
        return self.runtime_dir / "metrics.json"

    @property
    def jd_dir(self) -> Path:
        return Path(_env("HR_JD_DIR", str(self.data_dir / "jds")))  # type: ignore[arg-type]

    @property
    def resume_store_dir(self) -> Path:
        """Where original uploaded resume files are kept for preview / download."""
        return Path(_env("HR_RESUME_STORE", str(self.data_dir / "resume_store")))  # type: ignore[arg-type]

    @property
    def resume_lookup_dirs(self) -> list[Path]:
        """Folders searched for a resume that was ingested before files were stored (sample data)."""
        return [self.data_dir / "resumes", self.data_dir / "edge_cases", self.sync_inbox_dir]

    @property
    def graph_enabled(self) -> bool:
        return bool(self.graph_tenant_id and self.graph_client_id and self.graph_client_secret)


def get_settings() -> Settings:
    """Return fresh settings (cheap; re-reads the environment so tests can override)."""
    return Settings()
