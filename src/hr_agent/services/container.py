"""Composition root: wires concrete implementations from settings (Dependency Inversion)."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

from ..config import Settings, get_settings
from ..extraction.extractor import RuleBasedExtractor
from .feedback import FeedbackStore
from ..security.users_db import UserDirectory
from ..matching.matcher import JobDescriptionStore, JobMatcher
from ..notifications.notifiers import Notifier, build_notifier
from ..parsing.document_loader import DocumentLoader
from ..repository.base import CandidateRepository
from ..repository.excel_repository import ExcelCandidateRepository
from ..search.search_service import CandidateSearchService
from ..security.approvals import ApprovalStore
from ..security.audit import AuditLogger
from .ingestion import IngestionService
from .resume_store import ResumeStore


@dataclass
class Container:
    settings: Settings

    @cached_property
    def repository(self) -> CandidateRepository:
        if self.settings.repository_backend == "graph":
            from ..integrations.graph_client import build_graph_client
            from ..repository.graph_excel_repository import GraphExcelCandidateRepository

            return GraphExcelCandidateRepository(
                build_graph_client(self.settings), self.settings.graph_drive_id or "", self.settings.graph_workbook_item_id or "",
                self.settings.graph_table_name,
            )
        return ExcelCandidateRepository(self.settings.excel_path)

    @cached_property
    def notifier(self) -> Notifier:
        return build_notifier(self.settings)

    @cached_property
    def audit(self) -> AuditLogger:
        return AuditLogger(self.settings.audit_log_path)

    @cached_property
    def approvals(self) -> ApprovalStore:
        return ApprovalStore(self.settings.approvals_path)

    @cached_property
    def loader(self) -> DocumentLoader:
        return DocumentLoader(max_bytes=self.settings.max_upload_bytes, max_chars=self.settings.max_resume_chars)

    @cached_property
    def ingestion(self) -> IngestionService:
        return IngestionService(self.repository, self.notifier, self.audit, self.loader, RuleBasedExtractor(), store=self.resume_store)

    @cached_property
    def resume_store(self) -> ResumeStore:
        return ResumeStore(self.settings.resume_store_dir, self.settings.resume_lookup_dirs)

    @cached_property
    def search(self) -> CandidateSearchService:
        return CandidateSearchService(self.repository)

    @cached_property
    def users(self) -> UserDirectory:
        return UserDirectory(self.settings.users_db_path)

    @cached_property
    def feedback(self) -> FeedbackStore:
        return FeedbackStore(self.settings.feedback_path)

    @cached_property
    def matcher(self) -> JobMatcher:
        return JobMatcher()

    @cached_property
    def jds(self) -> JobDescriptionStore:
        return JobDescriptionStore(self.settings.jd_dir)


def build_container(settings: Settings | None = None) -> Container:
    return Container(settings or get_settings())
