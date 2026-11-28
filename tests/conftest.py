"""Shared fixtures: isolated data dirs, a pre-ingested candidate workbook, principals."""

from __future__ import annotations

import base64
import json
import shutil
from pathlib import Path

import pytest

from hr_agent.config import Settings
from hr_agent.observability.metrics import metrics
from hr_agent.security.rbac import Principal, Role
from hr_agent.services.container import Container
from hr_agent.services.tools import HRToolService

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
GOLD = ROOT / "eval" / "golden"


def make_settings(tmp: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("HR_EXCEL_PATH", str(tmp / "candidates.xlsx"))
    monkeypatch.setenv("HR_RUNTIME_DIR", str(tmp / "runtime"))
    monkeypatch.setenv("HR_DATA_DIR", str(DATA))
    monkeypatch.setenv("HR_NOTIFIER", "outbox")
    monkeypatch.setenv("HR_REPOSITORY", "excel")
    monkeypatch.setenv("HR_LLM_PROVIDER", "local")
    monkeypatch.setenv("HR_DEV_AUTH", "true")  # header auth for API tests; JWT login is tested separately
    monkeypatch.setenv("HR_SYNC_INBOX", str(tmp / "sharepoint_inbox"))
    monkeypatch.setenv("HR_RESUME_STORE", str(tmp / "resume_store"))
    jd_dir = tmp / "jds"
    if not jd_dir.exists():
        shutil.copytree(DATA / "jds", jd_dir)
    monkeypatch.setenv("HR_JD_DIR", str(jd_dir))
    return Settings()


def principal(role: str, user: str | None = None) -> Principal:
    return Principal(user_id=user or f"{role}-01", role=Role(role), display_name=role)


def b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode()


@pytest.fixture(scope="session")
def seeded_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Ingest the 30 sample resumes once per session into a template workbook."""
    tmp = tmp_path_factory.mktemp("seed")
    mp = pytest.MonkeyPatch()
    try:
        settings = make_settings(tmp, mp)
        svc = HRToolService(Container(settings), principal("recruiter"))
        for f in sorted((DATA / "resumes").iterdir()):
            res = svc.ingest_resume(file_name=f.name, content_base64=b64(f))
            assert res["outcome"] == "created", (f.name, res)
    finally:
        mp.undo()
    return tmp


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, seeded_dir: Path) -> Settings:
    shutil.copy(seeded_dir / "candidates.xlsx", tmp_path / "candidates.xlsx")
    metrics.reset()
    return make_settings(tmp_path, monkeypatch)


@pytest.fixture
def empty_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    metrics.reset()
    return make_settings(tmp_path, monkeypatch)


@pytest.fixture
def container(settings: Settings) -> Container:
    return Container(settings)


@pytest.fixture
def recruiter(container: Container) -> HRToolService:
    return HRToolService(container, principal("recruiter"))


@pytest.fixture
def index() -> list[dict]:
    return json.loads((GOLD / "candidates_index.json").read_text(encoding="utf-8"))
