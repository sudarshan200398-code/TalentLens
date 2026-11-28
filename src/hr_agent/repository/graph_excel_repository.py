"""Candidate repository backed by an Excel workbook in SharePoint / OneDrive via Microsoft Graph.

Uses the workbook *table* API so the tracker stays a normal Excel file recruiters can open,
filter and share. Column order is :data:`~hr_agent.repository.base.COLUMNS`.
"""

from __future__ import annotations

from typing import Any

from ..domain.models import CandidateProfile, utcnow
from ..integrations.graph_client import GraphClient
from .base import COLUMNS, profile_to_row, row_to_profile


class GraphExcelCandidateRepository:
    def __init__(self, client: GraphClient, drive_id: str, workbook_item_id: str, table: str = "Candidates"):
        self._g = client
        self._base = f"/drives/{drive_id}/items/{workbook_item_id}/workbook/tables/{table}"

    def _rows(self) -> list[tuple[int, dict[str, Any]]]:
        data = self._g.request("GET", f"{self._base}/rows")
        out = []
        for row in data.get("value", []):
            values = row["values"][0]
            out.append((row["index"], dict(zip(COLUMNS, values))))
        return out

    def list_all(self) -> list[CandidateProfile]:
        return [row_to_profile(r) for _, r in self._rows() if r.get("candidate_id")]

    def get(self, candidate_id: str) -> CandidateProfile | None:
        return next((row_to_profile(r) for _, r in self._rows() if r.get("candidate_id") == candidate_id), None)

    def upsert(self, profile: CandidateProfile) -> CandidateProfile:
        profile.ensure_id()
        profile.updated_at = utcnow()
        existing = next(((i, r) for i, r in self._rows() if r.get("candidate_id") == profile.candidate_id), None)
        if existing:
            idx, row = existing
            profile.version = int(row.get("version") or 1) + 1
            profile.created_at = str(row.get("created_at") or profile.created_at)
            self._g.request("PATCH", f"{self._base}/rows/itemAt(index={idx})", json={"values": [profile_to_row(profile)]})
        else:
            self._g.request("POST", f"{self._base}/rows", json={"values": [profile_to_row(profile)]})
        return profile

    def delete(self, candidate_id: str) -> bool:
        existing = next((i for i, r in self._rows() if r.get("candidate_id") == candidate_id), None)
        if existing is None:
            return False
        self._g.request("DELETE", f"{self._base}/rows/itemAt(index={existing})")
        return True

    def history(self, candidate_id: str) -> list[dict]:
        """The Graph workbook has no ChangeLog table yet; the audit log still records every change."""
        return []
