"""Microsoft Teams notifications for candidate processing events.

Implementations of :class:`Notifier`:

* :class:`OutboxNotifier` - default/mock; appends Adaptive Card payloads to a JSONL outbox.
* :class:`TeamsWebhookNotifier` - posts an Adaptive Card to a Teams *Workflows* webhook.
* :class:`GraphTeamsNotifier` - posts a channel message through Microsoft Graph.

Notifications contain only minimal candidate data (name, id, outcome) - never contact
details - so channel members without contact permission do not see PII.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import httpx

from ..domain.models import utcnow
from ..observability.logging_setup import get_logger, scrub
from ..observability.metrics import metrics

log = get_logger("notifications")

EVENT_TYPES = {
    "resume_processed", "duplicate_detected", "possible_duplicate", "processing_failed", "injection_flagged",
    "candidate_shortlisted", "status_changed", "approval_required", "match_completed", "custom",
}


@dataclass
class NotificationEvent:
    event_type: str
    title: str
    facts: dict[str, str] = field(default_factory=dict)
    severity: str = "info"  # info | warning | critical
    ts: str = field(default_factory=utcnow)

    def __post_init__(self) -> None:
        if self.event_type not in EVENT_TYPES:
            raise ValueError(f"Unknown event type '{self.event_type}'")
        self.title = scrub(self.title)[:200]
        self.facts = {str(k)[:40]: scrub(str(v))[:300] for k, v in list(self.facts.items())[:12]}


def adaptive_card(event: NotificationEvent) -> dict[str, Any]:
    colour = {"info": "Accent", "warning": "Warning", "critical": "Attention"}.get(event.severity, "Default")
    return {
        "type": "message",
        "attachments": [{
            "contentType": "application/vnd.microsoft.card.adaptive",
            "content": {
                "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                "type": "AdaptiveCard",
                "version": "1.5",
                "body": [
                    {"type": "TextBlock", "text": event.title, "weight": "Bolder", "size": "Medium", "color": colour, "wrap": True},
                    {"type": "FactSet", "facts": [{"title": k, "value": v} for k, v in event.facts.items()]},
                    {"type": "TextBlock", "text": f"HR Recruitment Agent · {event.event_type} · {event.ts}", "isSubtle": True, "size": "Small"},
                ],
            },
        }],
    }


class Notifier(Protocol):
    def send(self, event: NotificationEvent) -> dict[str, Any]: ...


class OutboxNotifier:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def send(self, event: NotificationEvent) -> dict[str, Any]:
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"event": event.__dict__, "card": adaptive_card(event)}) + "\n")
        metrics.incr(f"notify.{event.event_type}")
        return {"delivered": True, "channel": "outbox", "path": str(self.path)}

    def read(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [json.loads(ln) for ln in self.path.read_text(encoding="utf-8").splitlines() if ln.strip()]


class TeamsWebhookNotifier:
    def __init__(self, url: str, http: httpx.Client | None = None):
        if not url.startswith("https://"):
            raise ValueError("Teams webhook URL must be https")
        self.url = url
        self._http = http or httpx.Client(timeout=15)

    def send(self, event: NotificationEvent) -> dict[str, Any]:
        resp = self._http.post(self.url, json=adaptive_card(event))
        ok = resp.status_code < 300
        metrics.incr("notify.webhook." + ("ok" if ok else "error"))
        if not ok:
            log.warning("teams webhook failed", extra={"fields": {"status": resp.status_code}})
        return {"delivered": ok, "channel": "teams_webhook", "status": resp.status_code}


class GraphTeamsNotifier:
    def __init__(self, graph_client, team_id: str, channel_id: str):  # type: ignore[no-untyped-def]
        self._g, self.team_id, self.channel_id = graph_client, team_id, channel_id

    def send(self, event: NotificationEvent) -> dict[str, Any]:
        from html import escape

        rows = "".join(f"<li><b>{escape(k)}</b>: {escape(v)}</li>" for k, v in event.facts.items())
        msg = self._g.post_channel_message(self.team_id, self.channel_id, f"<h3>{escape(event.title)}</h3><ul>{rows}</ul>")
        return {"delivered": True, "channel": "graph", "message_id": msg.get("id") if msg else None}


class SafeNotifier:
    """Decorator: a notification failure must never fail resume ingestion (falls back to outbox)."""

    def __init__(self, primary: Notifier, fallback: OutboxNotifier):
        self.primary, self.fallback = primary, fallback

    def send(self, event: NotificationEvent) -> dict[str, Any]:
        try:
            result = self.primary.send(event)
            if result.get("delivered"):
                return result
        except Exception as exc:
            log.warning("notifier failed, using outbox", extra={"fields": {"error": type(exc).__name__}})
        metrics.incr("notify.fallback")
        return self.fallback.send(event)


def build_notifier(settings) -> Notifier:  # type: ignore[no-untyped-def]
    outbox = OutboxNotifier(settings.outbox_path)
    if settings.notifier_backend == "webhook" and settings.teams_webhook_url:
        return SafeNotifier(TeamsWebhookNotifier(settings.teams_webhook_url), outbox)
    if settings.notifier_backend == "graph" and settings.graph_enabled and settings.teams_team_id and settings.teams_channel_id:
        from ..integrations.graph_client import build_graph_client

        return SafeNotifier(GraphTeamsNotifier(build_graph_client(settings), settings.teams_team_id, settings.teams_channel_id), outbox)
    return outbox
