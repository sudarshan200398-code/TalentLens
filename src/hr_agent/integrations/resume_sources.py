"""Where resumes come from: a local folder (default/mock) or a SharePoint / OneDrive folder via Graph."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Protocol

from .graph_client import GraphClient


@dataclass
class ResumeFile:
    name: str
    data: bytes
    source_uri: str


class ResumeSource(Protocol):
    def iter_resumes(self) -> Iterator[ResumeFile]: ...


class LocalFolderSource:
    def __init__(self, folder: Path, extensions: tuple[str, ...] = (".pdf", ".docx")):
        self.folder = Path(folder)
        self.extensions = extensions

    def iter_resumes(self) -> Iterator[ResumeFile]:
        for path in sorted(self.folder.iterdir()):
            if path.is_file() and path.suffix.lower() in self.extensions:
                yield ResumeFile(path.name, path.read_bytes(), path.as_uri())


class SharePointFolderSource:
    def __init__(self, client: GraphClient, drive_id: str, folder: str, extensions: tuple[str, ...] = (".pdf", ".docx")):
        self._g, self.drive_id, self.folder, self.extensions = client, drive_id, folder, extensions

    def iter_resumes(self) -> Iterator[ResumeFile]:
        for item in self._g.list_folder(self.drive_id, self.folder):
            name = item.get("name", "")
            if "file" in item and Path(name).suffix.lower() in self.extensions:
                yield ResumeFile(name, self._g.download(self.drive_id, item["id"]), item.get("webUrl", ""))
