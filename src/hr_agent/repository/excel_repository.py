"""Local Excel (.xlsx) candidate tracker.

Writes are atomic (temp file + rename) and guarded by a process-level lock and a lock file
so the MCP server and the API cannot corrupt the workbook with concurrent writes. A
``ChangeLog`` sheet records every create / update / delete for traceability.
"""

from __future__ import annotations

import json
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo

from ..domain.models import CandidateProfile, utcnow
from ..observability.logging_setup import get_logger
from .base import CHANGELOG_COLUMNS, COLUMNS, changelog_extra, profile_to_row, row_to_profile

log = get_logger("repository.excel")
SHEET = "Candidates"
CHANGELOG = "ChangeLog"


class RepositoryError(RuntimeError):
    pass


class ExcelCandidateRepository:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        if not self.path.exists():
            self._init_workbook()

    # -- infrastructure -----------------------------------------------------------------
    def _init_workbook(self) -> None:
        wb = Workbook()
        ws = wb.active
        ws.title = SHEET
        ws.append(COLUMNS)
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1F4E79")
        ws.freeze_panes = "A2"
        cl = wb.create_sheet(CHANGELOG)
        cl.append(CHANGELOG_COLUMNS)
        self._save(wb)

    @contextmanager
    def _file_lock(self) -> Iterator[None]:
        lock_path = self.path.with_suffix(".lock")
        deadline = time.time() + 10
        while True:
            try:
                fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                break
            except FileExistsError:
                if time.time() - lock_path.stat().st_mtime > 30:  # stale lock
                    lock_path.unlink(missing_ok=True)
                    continue
                if time.time() > deadline:
                    raise RepositoryError("Timed out waiting for workbook lock")
                time.sleep(0.05)
        try:
            yield
        finally:
            os.close(fd)
            lock_path.unlink(missing_ok=True)

    def _load(self):  # type: ignore[no-untyped-def]
        try:
            return load_workbook(self.path)
        except Exception as exc:
            raise RepositoryError(f"Cannot open workbook {self.path.name}: {type(exc).__name__}") from exc

    def _save(self, wb) -> None:  # type: ignore[no-untyped-def]
        ws = wb[SHEET]
        # Keep an Excel Table over the data so Power Automate / Graph can address it by name.
        for name in list(ws.tables):
            del ws.tables[name]
        if ws.max_row > 1:
            ref = f"A1:{ws.cell(row=1, column=len(COLUMNS)).column_letter}{ws.max_row}"
            table = Table(displayName="CandidatesTable", ref=ref)
            table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
            ws.add_table(table)
        tmp = self.path.with_name(self.path.stem + ".tmp.xlsx")
        wb.save(tmp)
        tmp.replace(self.path)

    @staticmethod
    def _rows(ws) -> Iterator[tuple[int, dict]]:  # type: ignore[no-untyped-def]
        header = [c.value for c in ws[1]]
        for idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            if row and row[0]:
                yield idx, dict(zip(header, row))

    @staticmethod
    def _log(wb, row: list) -> None:  # type: ignore[no-untyped-def]
        cl = wb[CHANGELOG]
        if cl.max_column < len(CHANGELOG_COLUMNS):  # workbooks created before the extra columns existed
            for i, name in enumerate(CHANGELOG_COLUMNS, start=1):
                cl.cell(row=1, column=i, value=name)
        from ..security.guardrails import sanitize_for_storage

        cl.append(row + [sanitize_for_storage(v) for v in changelog_extra()])

    def history(self, candidate_id: str) -> list[dict]:
        """ChangeLog rows for one candidate, oldest first."""
        with self._lock:
            wb = self._load()
            cl = wb[CHANGELOG]
            header = [c.value for c in cl[1]]
            out = []
            for row in cl.iter_rows(min_row=2, values_only=True):
                rec = dict(zip(header, row))
                if rec.get("candidate_id") != candidate_id:
                    continue
                details = rec.get("details") or ""
                if isinstance(details, str) and details.startswith("'"):
                    details = details[1:]
                try:
                    rec["details"] = json.loads(details) if details else {}
                except ValueError:
                    rec["details"] = {"note": str(details)[:200]}
                out.append({k: rec.get(k) for k in CHANGELOG_COLUMNS})
            return out

    # -- CandidateRepository -------------------------------------------------------------
    def list_all(self) -> list[CandidateProfile]:
        with self._lock:
            wb = self._load()
            out = []
            for _, row in self._rows(wb[SHEET]):
                try:
                    out.append(row_to_profile(row))
                except Exception as exc:  # a hand-edited bad row must not break the whole tracker
                    log.warning("skipping invalid row", extra={"fields": {"candidate_id": row.get("candidate_id"), "error": str(exc)[:120]}})
            return out

    def get(self, candidate_id: str) -> CandidateProfile | None:
        return next((p for p in self.list_all() if p.candidate_id == candidate_id), None)

    def upsert(self, profile: CandidateProfile) -> CandidateProfile:
        profile.ensure_id()
        with self._lock, self._file_lock():
            wb = self._load()
            ws = wb[SHEET]
            existing_row = next((i for i, r in self._rows(ws) if r["candidate_id"] == profile.candidate_id), None)
            profile.updated_at = utcnow()
            if existing_row:
                old = row_to_profile(dict(zip([c.value for c in ws[1]], [c.value for c in ws[existing_row]])))
                profile.version = old.version + 1
                profile.created_at = old.created_at
                for col, value in enumerate(profile_to_row(profile), start=1):
                    ws.cell(row=existing_row, column=col, value=value)
                action = "update"
            else:
                ws.append(profile_to_row(profile))
                action = "create"
            self._log(wb, [utcnow(), profile.candidate_id, action, profile.version, "; ".join(profile.source_files)[-200:]])
            self._save(wb)
        log.info("candidate saved", extra={"fields": {"candidate_id": profile.candidate_id, "action": action}})
        return profile

    def delete(self, candidate_id: str) -> bool:
        with self._lock, self._file_lock():
            wb = self._load()
            ws = wb[SHEET]
            row = next((i for i, r in self._rows(ws) if r["candidate_id"] == candidate_id), None)
            if not row:
                return False
            ws.delete_rows(row)
            self._log(wb, [utcnow(), candidate_id, "delete", None, ""])
            self._save(wb)
            return True
