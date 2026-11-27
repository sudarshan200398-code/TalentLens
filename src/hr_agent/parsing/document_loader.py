"""Resume document loading (PDF / DOCX) with strict input validation.

Validation (application-layer guardrail):
* extension allow-list (.pdf, .docx) **and** magic-byte check, so a renamed executable
  or macro-enabled file is rejected;
* size limit;
* DOCX zip-bomb protection (total uncompressed size cap) and rejection of macro parts;
* extracted text length cap;
* hidden-text detection for DOCX (white / tiny / vanished runs) which is a common
  vector for resume prompt injection and keyword stuffing.
"""

from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from ..observability.logging_setup import get_logger

log = get_logger("parsing")

PDF_MAGIC = b"%PDF-"
ZIP_MAGIC = b"PK\x03\x04"
MAX_DOCX_UNCOMPRESSED = 50 * 1024 * 1024


class DocumentError(ValueError):
    """Raised when a document is invalid, unsupported or unreadable."""


@dataclass
class ParsedDocument:
    file_name: str
    text: str
    page_count: int = 1
    hidden_text: str = ""
    warnings: list[str] = field(default_factory=list)


class DocumentParser(Protocol):
    extensions: tuple[str, ...]

    def parse(self, data: bytes, file_name: str) -> ParsedDocument: ...


def normalise_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    # Strip zero-width / bidi control characters often used to hide instructions.
    text = re.sub(r"[​-‏‪-‮⁠-⁤﻿]", "", text)
    text = text.replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


class PdfParser:
    extensions = (".pdf",)

    def parse(self, data: bytes, file_name: str) -> ParsedDocument:
        if not data.startswith(PDF_MAGIC):
            raise DocumentError("File content is not a valid PDF")
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise DocumentError("Encrypted PDFs are not supported")
            pages = [(p.extract_text() or "") for p in reader.pages]
        except DocumentError:
            raise
        except Exception as exc:  # pypdf raises many types on corrupt input
            raise DocumentError(f"Unreadable PDF: {type(exc).__name__}") from exc
        text = normalise_text("\n".join(pages))
        warnings = []
        if len(text) < 40:
            warnings.append("very_little_text_possibly_scanned_image")
        return ParsedDocument(file_name, text, page_count=len(pages), warnings=warnings)


class DocxParser:
    extensions = (".docx",)

    def parse(self, data: bytes, file_name: str) -> ParsedDocument:
        if not data.startswith(ZIP_MAGIC):
            raise DocumentError("File content is not a valid DOCX")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                names = zf.namelist()
                if "word/document.xml" not in names:
                    raise DocumentError("DOCX is missing word/document.xml")
                if any(n.lower().endswith("vbaproject.bin") for n in names):
                    raise DocumentError("Macro-enabled documents are not allowed")
                if sum(i.file_size for i in zf.infolist()) > MAX_DOCX_UNCOMPRESSED:
                    raise DocumentError("DOCX expands beyond the allowed size")
        except zipfile.BadZipFile as exc:
            raise DocumentError("Corrupt DOCX archive") from exc
        try:
            import docx  # python-docx
            from docx.shared import Pt

            document = docx.Document(io.BytesIO(data))
        except Exception as exc:
            raise DocumentError(f"Unreadable DOCX: {type(exc).__name__}") from exc

        visible: list[str] = []
        hidden: list[str] = []

        def visit_paragraph(paragraph) -> None:  # type: ignore[no-untyped-def]
            vis_parts, hid_parts = [], []
            for run in paragraph.runs:
                font = run.font
                colour = None
                try:
                    colour = str(font.color.rgb) if font.color is not None and font.color.rgb is not None else None
                except Exception:
                    colour = None
                is_hidden = bool(font.hidden) or colour in {"FFFFFF", "FEFEFE"} or (
                    font.size is not None and font.size < Pt(2)
                )
                (hid_parts if is_hidden else vis_parts).append(run.text)
            if not paragraph.runs:
                vis_parts.append(paragraph.text)
            visible.append("".join(vis_parts))
            if hid_parts:
                hidden.append("".join(hid_parts))

        for p in document.paragraphs:
            visit_paragraph(p)
        for table in document.tables:
            for row in table.rows:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        visit_paragraph(p)

        text = normalise_text("\n".join(visible))
        hidden_text = normalise_text("\n".join(hidden))
        warnings = ["hidden_text_detected"] if hidden_text else []
        return ParsedDocument(file_name, text, hidden_text=hidden_text, warnings=warnings)


class DocumentLoader:
    """Selects a parser by extension and enforces size / length limits (Open/Closed: add parsers)."""

    def __init__(self, parsers: list[DocumentParser] | None = None, max_bytes: int = 5 * 1024 * 1024, max_chars: int = 60_000):
        self._parsers = {ext: p for p in (parsers or [PdfParser(), DocxParser()]) for ext in p.extensions}
        self.max_bytes = max_bytes
        self.max_chars = max_chars

    @property
    def supported_extensions(self) -> tuple[str, ...]:
        return tuple(self._parsers)

    def load_bytes(self, data: bytes, file_name: str) -> ParsedDocument:
        safe_name = Path(file_name).name  # strip any path traversal
        ext = Path(safe_name).suffix.lower()
        if ext not in self._parsers:
            raise DocumentError(f"Unsupported file type '{ext or 'none'}'. Allowed: {', '.join(self._parsers)}")
        if not data:
            raise DocumentError("File is empty")
        if len(data) > self.max_bytes:
            raise DocumentError(f"File exceeds {self.max_bytes // (1024 * 1024)} MB limit")
        doc = self._parsers[ext].parse(data, safe_name)
        if len(doc.text) > self.max_chars:
            doc.text = doc.text[: self.max_chars]
            doc.warnings.append("text_truncated")
        log.info("parsed document", extra={"fields": {"file": safe_name, "chars": len(doc.text), "warnings": doc.warnings}})
        return doc

    def load_path(self, path: Path) -> ParsedDocument:
        return self.load_bytes(Path(path).read_bytes(), Path(path).name)
