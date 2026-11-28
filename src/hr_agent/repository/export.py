"""Excel export of the candidate tracker for download from the web app."""

from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo

from ..security.guardrails import mask_email, mask_phone
from .base import COLUMNS, CandidateRepository, profile_to_row
from .excel_repository import ExcelCandidateRepository


def build_workbook(repo: CandidateRepository, mask_contacts: bool) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Candidates"
    ws.append(COLUMNS)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E79")
    ws.freeze_panes = "A2"
    i_email, i_phone, i_linkedin = COLUMNS.index("email"), COLUMNS.index("phone"), COLUMNS.index("linkedin")
    for p in repo.list_all():
        row = profile_to_row(p)
        if mask_contacts:
            row[i_email] = mask_email(p.email)
            row[i_phone] = mask_phone(p.phone)
            row[i_linkedin] = None
        ws.append(row)
    if ws.max_row > 1:
        table = Table(displayName="CandidatesTable", ref=f"A1:{ws.cell(row=1, column=len(COLUMNS)).column_letter}{ws.max_row}")
        table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        ws.add_table(table)
    if mask_contacts:
        note = wb.create_sheet("About")
        note.append(["Contact details are masked for your role. Ask a recruiter for the full tracker."])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_workbook(repo: CandidateRepository, can_view_contact: bool) -> tuple[bytes, bool]:
    """Return (xlsx bytes, masked). Full-access roles get the live tracker file itself."""
    if can_view_contact and isinstance(repo, ExcelCandidateRepository) and repo.path.exists():
        with repo._lock:  # writes replace the file atomically; the lock avoids reading mid-save
            return repo.path.read_bytes(), False
    return build_workbook(repo, mask_contacts=not can_view_contact), not can_view_contact
