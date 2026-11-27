"""Microsoft Graph client (app-only, client-credentials flow).

Graph integration points used by the solution:

=============================  ===========================================================  ==========================
Capability                     Graph endpoint                                               Permission (application)
=============================  ===========================================================  ==========================
Read resumes from SharePoint   GET /drives/{drive}/root:/{folder}:/children                 Sites.Selected / Files.Read.All
Download a resume              GET /drives/{drive}/items/{id}/content                       Sites.Selected / Files.Read.All
Read candidate tracker rows    GET /drives/{drive}/items/{wb}/workbook/tables/{t}/rows      Sites.Selected / Files.ReadWrite.All
Add tracker row                POST .../workbook/tables/{t}/rows                            Sites.Selected / Files.ReadWrite.All
Update tracker row             PATCH .../workbook/tables/{t}/rows/itemAt(index={i})         Sites.Selected / Files.ReadWrite.All
Delete tracker row             DELETE .../workbook/tables/{t}/rows/itemAt(index={i})        Sites.Selected / Files.ReadWrite.All
Post Teams channel message     POST /teams/{team}/channels/{channel}/messages               ChannelMessage.Send (delegated) *
Look up user / roles           GET /users/{id}?$select=displayName,mail ; appRoleAssignments User.Read.All
=============================  ===========================================================  ==========================

\\* Graph only supports channel posts with delegated permissions (or Teamwork.Migrate for
import), so the default app-only notifier uses a Teams *Workflows* incoming webhook.

The client retries 429 / 5xx with exponential backoff honouring ``Retry-After`` and never
logs tokens or payloads. ``httpx.Client`` is injectable so tests use ``httpx.MockTransport``.
"""

from __future__ import annotations

import time
from typing import Any, Callable

import httpx

from ..observability.logging_setup import get_logger
from ..observability.metrics import metrics

log = get_logger("graph")
GRAPH_BASE = "https://graph.microsoft.com/v1.0"
SCOPE = ["https://graph.microsoft.com/.default"]


class GraphError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"Graph error {status}: {message}")
        self.status = status


def msal_token_provider(tenant_id: str, client_id: str, client_secret: str) -> Callable[[], str]:
    import msal  # optional dependency

    app = msal.ConfidentialClientApplication(
        client_id, authority=f"https://login.microsoftonline.com/{tenant_id}", client_credential=client_secret
    )

    def _token() -> str:
        result = app.acquire_token_for_client(scopes=SCOPE)  # msal caches and refreshes
        if "access_token" not in result:
            raise GraphError(401, result.get("error_description", "token acquisition failed"))
        return result["access_token"]

    return _token


class GraphClient:
    def __init__(self, token_provider: Callable[[], str], http: httpx.Client | None = None, max_retries: int = 4):
        self._token = token_provider
        self._http = http or httpx.Client(base_url=GRAPH_BASE, timeout=30)
        self._max_retries = max_retries

    def request(self, method: str, path: str, *, json: Any = None, raw: bool = False) -> Any:
        delay = 1.0
        for attempt in range(self._max_retries + 1):
            with metrics.timer("graph.request"):
                resp = self._http.request(method, path, json=json, headers={"Authorization": f"Bearer {self._token()}"})
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < self._max_retries:
                wait = float(resp.headers.get("Retry-After", delay))
                metrics.incr("graph.retry")
                log.warning("graph throttled, retrying", extra={"fields": {"status": resp.status_code, "attempt": attempt}})
                time.sleep(min(wait, 30))
                delay *= 2
                continue
            if resp.status_code >= 400:
                metrics.incr("graph.error")
                try:
                    msg = resp.json().get("error", {}).get("message", resp.text[:200])
                except Exception:
                    msg = resp.text[:200]
                raise GraphError(resp.status_code, msg)
            metrics.incr("graph.success")
            if raw:
                return resp.content
            return resp.json() if resp.content else None
        raise GraphError(503, "retries exhausted")  # pragma: no cover

    # Convenience wrappers -------------------------------------------------------------
    def list_folder(self, drive_id: str, folder: str) -> list[dict[str, Any]]:
        return self.request("GET", f"/drives/{drive_id}/root:/{folder}:/children")["value"]

    def download(self, drive_id: str, item_id: str) -> bytes:
        return self.request("GET", f"/drives/{drive_id}/items/{item_id}/content", raw=True)

    def post_channel_message(self, team_id: str, channel_id: str, html: str) -> dict[str, Any]:
        return self.request("POST", f"/teams/{team_id}/channels/{channel_id}/messages", json={"body": {"contentType": "html", "content": html}})


def build_graph_client(settings) -> GraphClient:  # type: ignore[no-untyped-def]
    if not settings.graph_enabled:
        raise GraphError(400, "Graph credentials are not configured (GRAPH_TENANT_ID / GRAPH_CLIENT_ID / GRAPH_CLIENT_SECRET)")
    return GraphClient(msal_token_provider(settings.graph_tenant_id, settings.graph_client_id, settings.graph_client_secret))
