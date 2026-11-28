"""Pull new resumes from SharePoint / OneDrive (or a local inbox folder offline) and ingest them.

Each file goes through the normal upload pipeline (``HRToolService.ingest_resume``), so the
same checks, duplicate rules, Teams cards and audit entries apply. A small state file
remembers the content hash of every file already processed, so a sync only picks up files
that are new or have changed since the last run.
"""

from __future__ import annotations

import base64
import hashlib
import json
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..integrations.resume_sources import LocalFolderSource, ResumeSource, SharePointFolderSource
from ..observability.logging_setup import get_logger
from .container import Container

if TYPE_CHECKING:
    from .tools import HRToolService

log = get_logger("sync")
MAX_FILES_PER_SYNC = 100
_LOCK = threading.Lock()
INBOX_README = (
    "Drop PDF or DOCX resumes here, then press 'Sync from SharePoint / OneDrive' on the Upload page.\n"
    "This folder stands in for the SharePoint resume library when HR_REPOSITORY is not 'graph'.\n"
)


class ResumeSync:
    def __init__(self, container: Container):
        self.c = container
        self.state_path = container.settings.runtime_dir / "sync_state.json"

    def source(self) -> tuple[ResumeSource, str, str]:
        s = self.c.settings
        if s.repository_backend == "graph":
            from ..integrations.graph_client import build_graph_client

            if not s.graph_drive_id:
                raise ValueError("GRAPH_DRIVE_ID is required to sync from SharePoint / OneDrive")
            return (SharePointFolderSource(build_graph_client(s), s.graph_drive_id, s.graph_resume_folder),
                    "sharepoint", f"SharePoint / OneDrive folder '{s.graph_resume_folder}'")
        inbox = Path(s.sync_inbox_dir)
        inbox.mkdir(parents=True, exist_ok=True)
        readme = inbox / "README.txt"
        if not readme.exists():
            readme.write_text(INBOX_README, encoding="utf-8")
        return LocalFolderSource(inbox), "local_inbox", f"local inbox {inbox}"

    def _load_state(self) -> dict[str, str]:
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_state(self, state: dict[str, str]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1, sort_keys=True), encoding="utf-8")
        tmp.replace(self.state_path)

    def run(self, tools: "HRToolService") -> dict[str, Any]:
        if not _LOCK.acquire(blocking=False):
            return {"status": "error", "error": "A sync is already running. Try again in a moment."}
        try:
            source, mode, label = self.source()
            state = self._load_state()
            summary = {"added": 0, "updated": 0, "duplicate_merged": 0, "possible_duplicate": 0, "rejected": 0, "flagged": 0, "skipped": 0}
            results: list[dict[str, Any]] = []
            for f in source.iter_resumes():
                digest = hashlib.sha256(f.data).hexdigest()
                key = f.source_uri or f.name
                if state.get(key) == digest:
                    summary["skipped"] += 1
                    continue
                if len(results) >= MAX_FILES_PER_SYNC:
                    break
                res = tools.ingest_resume(file_name=f.name, content_base64=base64.b64encode(f.data).decode())
                if res.get("status") == "denied":
                    return res
                outcome = res.get("outcome") or res.get("status")
                summary[{"created": "added"}.get(outcome, outcome)] = summary.get({"created": "added"}.get(outcome, outcome), 0) + 1
                flags = (res.get("profile") or {}).get("risk_flags") or []
                if outcome == "possible_duplicate" or any(fl in ("prompt_injection", "hidden_text") for fl in flags):
                    summary["flagged"] += 1
                state[key] = digest
                results.append(res)
            self._save_state(state)
            log.info("resume sync finished", extra={"fields": {"mode": mode, **summary}})
            return {"status": "ok", "source": mode, "source_label": label, "summary": summary, "results": results}
        finally:
            _LOCK.release()
