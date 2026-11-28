"""Resume ingestion pipeline (single responsibility: orchestrate, delegate the work).

parse -> scan for injection / hidden text -> extract -> validate -> de-duplicate ->
upsert into Excel -> notify Teams -> audit.
"""

from __future__ import annotations

from ..domain.models import CandidateProfile, IngestionOutcome, IngestionResult
from ..extraction.extractor import ProfileExtractor, RuleBasedExtractor
from ..notifications.notifiers import NotificationEvent, Notifier
from ..observability.logging_setup import get_logger
from ..observability.metrics import metrics
from ..parsing.document_loader import DocumentError, DocumentLoader
from ..repository.base import CandidateRepository, note_change
from ..security.audit import AuditLogger
from ..security.guardrails import detect_prompt_injection
from .dedup import DuplicateDetector, merge_profiles
from .resume_store import ResumeStore

log = get_logger("ingestion")


class IngestionService:
    def __init__(
        self,
        repository: CandidateRepository,
        notifier: Notifier,
        audit: AuditLogger,
        loader: DocumentLoader | None = None,
        extractor: ProfileExtractor | None = None,
        dedup: DuplicateDetector | None = None,
        store: ResumeStore | None = None,
    ):
        self.repo = repository
        self.notifier = notifier
        self.audit = audit
        self.loader = loader or DocumentLoader()
        self.extractor = extractor or RuleBasedExtractor()
        self.dedup = dedup or DuplicateDetector()
        self.store = store

    def ingest(self, data: bytes, file_name: str, actor: str = "system", role: str = "system") -> IngestionResult:
        metrics.incr("ingest.received")
        with metrics.timer("ingest.duration"):
            try:
                result = self._ingest(data, file_name)
            except DocumentError as exc:
                metrics.incr("ingest.rejected")
                result = IngestionResult(file_name=file_name, outcome=IngestionOutcome.REJECTED, error=str(exc))
                self._notify("processing_failed", f"Resume could not be processed: {file_name}", {"file": file_name, "reason": str(exc)}, "warning")
            except Exception as exc:  # unexpected - never leak internals to the caller
                metrics.incr("ingest.error")
                log.exception("ingestion failed")
                result = IngestionResult(file_name=file_name, outcome=IngestionOutcome.REJECTED, error=f"internal_error:{type(exc).__name__}")
                self._notify("processing_failed", f"Resume processing error: {file_name}", {"file": file_name}, "critical")
        self.audit.record(actor, role, "ingest_resume", result.outcome.value,
                          {"file": file_name, "candidate_id": result.candidate_id, "duplicate_of": result.duplicate_of, "warnings": result.warnings})
        return result

    def _ingest(self, data: bytes, file_name: str) -> IngestionResult:
        doc = self.loader.load_bytes(data, file_name)
        warnings = list(doc.warnings)
        profile: CandidateProfile = self.extractor.extract(doc)
        if profile.full_name == "Unknown Candidate" and not (profile.email or profile.phone):
            raise DocumentError("No candidate details could be extracted (possibly a scanned image). Route to OCR or manual review.")

        verdict = detect_prompt_injection(doc.text + "\n" + doc.hidden_text)
        if verdict.is_injection:
            profile.risk_flags.append("prompt_injection")
            warnings.append("prompt_injection:" + ",".join(verdict.categories))
            metrics.incr("guardrail.injection.resume")
        if doc.hidden_text:
            profile.risk_flags.append("hidden_text")
        if profile.extraction_confidence < 0.5:
            warnings.append("low_extraction_confidence")
            profile.risk_flags.append("low_confidence")
        if not (profile.email or profile.phone):
            warnings.append("no_contact_identifier")

        match = self.dedup.find(profile, self.repo.list_all())
        note_change(file=file_name, **({"matched": match.candidate.candidate_id, "match_reason": match.reason} if match else {}))
        if match and match.strength == "definite":
            merged = merge_profiles(match.candidate, profile)
            merged.candidate_id = match.candidate.candidate_id
            saved = self.repo.upsert(merged)
            outcome = IngestionOutcome.DUPLICATE_MERGED
            metrics.incr("ingest.duplicate")
            self._notify("duplicate_detected", f"Duplicate resume merged for {saved.full_name}",
                         {"candidate_id": saved.candidate_id, "matched_on": match.reason, "file": file_name, "version": str(saved.version)})
            res = IngestionResult(file_name=file_name, outcome=outcome, candidate_id=saved.candidate_id, full_name=saved.full_name,
                                  duplicate_of=match.candidate.candidate_id, match_reason=match.reason, warnings=warnings)
        else:
            existing = self.repo.get(profile.ensure_id())
            if match:  # possible duplicate -> store separately, flag for human review
                profile.risk_flags.append(f"possible_duplicate_of:{match.candidate.candidate_id}")
            saved = self.repo.upsert(profile)
            outcome = IngestionOutcome.UPDATED if existing else (IngestionOutcome.POSSIBLE_DUPLICATE if match else IngestionOutcome.CREATED)
            metrics.incr(f"ingest.{outcome.value}")
            if match:
                self._notify("possible_duplicate", f"Possible duplicate needs review: {saved.full_name}",
                             {"candidate_id": saved.candidate_id, "similar_to": match.candidate.candidate_id, "reason": match.reason}, "warning")
            self._notify("resume_processed", f"New resume processed: {saved.full_name}",
                         {"candidate_id": saved.candidate_id, "title": saved.current_title or "-", "experience": f"{saved.total_experience_years} yrs",
                          "top_skills": ", ".join(saved.skills[:6]), "confidence": f"{saved.extraction_confidence:.0%}"})
            res = IngestionResult(file_name=file_name, outcome=outcome, candidate_id=saved.candidate_id, full_name=saved.full_name,
                                  duplicate_of=match.candidate.candidate_id if match else None, match_reason=match.reason if match else None,
                                  warnings=warnings)
        if "prompt_injection" in saved.risk_flags and any(w.startswith("prompt_injection") for w in warnings):
            self._notify("injection_flagged", f"Suspicious instructions found in resume: {file_name}",
                         {"candidate_id": saved.candidate_id, "categories": ", ".join(verdict.categories)}, "critical")
        res.profile = saved.model_dump(mode="json", exclude={"email", "phone", "linkedin"})
        if self.store:
            try:
                self.store.save(saved.candidate_id, file_name, data)
            except OSError as exc:
                log.warning("could not keep original resume", extra={"fields": {"error": type(exc).__name__}})
        return res

    def _notify(self, event_type: str, title: str, facts: dict[str, str], severity: str = "info") -> None:
        try:
            self.notifier.send(NotificationEvent(event_type, title, facts, severity))
        except Exception as exc:
            log.warning("notification failed", extra={"fields": {"error": type(exc).__name__}})
