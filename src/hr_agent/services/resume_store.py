"""Keeps the original uploaded resume files so recruiters can preview or download them.

Files live under ``<store>/<candidate_id>/<file name>``. Resumes ingested before files were
kept (such as the bundled sample data) are found by name in the configured lookup folders.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

SAFE_NAME = re.compile(r"[^A-Za-z0-9._ -]+")
ALLOWED_SUFFIXES = {".pdf": "application/pdf",
                    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def safe_file_name(name: str) -> str:
    base = Path(name or "resume").name
    clean = SAFE_NAME.sub("_", base).strip(" .") or "resume"
    return clean[-120:]


class ResumeStore:
    def __init__(self, root: Path, lookup_dirs: list[Path] | None = None):
        self.root = Path(root)
        self.lookup_dirs = [Path(d) for d in (lookup_dirs or [])]

    def _dir(self, candidate_id: str) -> Path:
        if not re.fullmatch(r"CAND-[A-Z0-9]{6,16}", candidate_id):
            raise ValueError("invalid candidate id")
        return self.root / candidate_id

    def save(self, candidate_id: str, file_name: str, data: bytes) -> Path | None:
        name = safe_file_name(file_name)
        if Path(name).suffix.lower() not in ALLOWED_SUFFIXES:
            return None
        folder = self._dir(candidate_id)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        path.write_bytes(data)
        return path

    def files(self, candidate_id: str) -> list[Path]:
        folder = self._dir(candidate_id)
        if not folder.is_dir():
            return []
        return sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in ALLOWED_SUFFIXES),
                      key=lambda p: p.stat().st_mtime, reverse=True)

    def find(self, candidate_id: str, source_files: list[str], wanted: str | None = None) -> Path | None:
        """Newest stored file (or the one named ``wanted``), else a sample file with a matching name."""
        stored = self.files(candidate_id)
        if wanted:
            wanted_safe = safe_file_name(wanted)
            stored = [p for p in stored if p.name == wanted_safe]
        if stored:
            return stored[0]
        names = [wanted] if wanted else list(reversed(source_files))
        for name in names:
            if not name or Path(name).name != name or Path(name).suffix.lower() not in ALLOWED_SUFFIXES:
                continue  # only plain file names that the candidate's record lists: no paths
            if wanted and name not in source_files:
                continue
            for folder in self.lookup_dirs:
                candidate = folder / name
                if candidate.is_file():
                    return candidate
        return None

    def move_all(self, from_id: str, to_id: str) -> None:
        src, dst = self._dir(from_id), self._dir(to_id)
        if not src.is_dir():
            return
        dst.mkdir(parents=True, exist_ok=True)
        for p in src.iterdir():
            target = dst / p.name
            if target.exists():
                target = dst / f"{p.stem}-{from_id[-4:]}{p.suffix}"
            shutil.move(str(p), str(target))
        src.rmdir()

    def delete_all(self, candidate_id: str) -> None:
        folder = self._dir(candidate_id)
        if folder.is_dir():
            shutil.rmtree(folder)


def media_type(path: Path) -> str:
    return ALLOWED_SUFFIXES.get(path.suffix.lower(), "application/octet-stream")
