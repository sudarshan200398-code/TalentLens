"""Command-line interface.

Examples::

    hr-agent ingest data/resumes                 # bulk upload resumes into the Excel tracker
    hr-agent search "python developers in Bangalore with 5+ years"
    hr-agent match JD-001 --top 5
    hr-agent ask "top 3 candidates for JD-002" --role recruiter
    hr-agent chat --role hiring_manager          # conversational assistant (MCP tools)
    hr-agent approvals list | approve APR-XXXX --as admin01
    hr-agent audit verify
    hr-agent reset --yes                         # empty the tracker for a fresh demo
    hr-agent serve                               # FastAPI uploader + chat API
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from .config import get_settings
from .observability.logging_setup import configure_logging
from .observability.metrics import metrics
from .security.rbac import Principal, Role
from .services.container import build_container
from .services.tools import HRToolService


def _principal(args: argparse.Namespace) -> Principal:
    return Principal(user_id=getattr(args, "user", None) or f"{args.role}-user", role=Role(args.role), display_name=args.role.replace("_", " ").title())


def cmd_ingest(args: argparse.Namespace) -> int:
    c = build_container()
    paths: list[Path] = []
    for p in args.paths:
        p = Path(p)
        paths += sorted(x for x in p.iterdir() if x.is_file()) if p.is_dir() else [p]
    svc = HRToolService(c, _principal(args))
    summary: dict[str, int] = {}
    for path in paths:
        import base64

        res = svc.ingest_resume(file_name=path.name, content_base64=base64.b64encode(path.read_bytes()).decode())
        outcome = res.get("outcome", res.get("status"))
        summary[outcome] = summary.get(outcome, 0) + 1
        extra = f" dup_of={res.get('duplicate_of')}" if res.get("duplicate_of") else ""
        warn = f" warnings={res.get('warnings')}" if res.get("warnings") else ""
        err = f" error={res.get('error')}" if res.get("error") else ""
        print(f"{path.name:45s} {outcome:18s} {res.get('candidate_id') or '':16s}{extra}{warn}{err}")
    print("\nSummary:", json.dumps(summary))
    metrics.persist(c.settings.metrics_path)
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    svc = HRToolService(build_container(), _principal(args))
    print(json.dumps(svc.search_candidates(query=args.query, limit=args.limit), indent=2))
    return 0


def cmd_match(args: argparse.Namespace) -> int:
    svc = HRToolService(build_container(), _principal(args))
    res = svc.match_candidates_to_jd(jd_id=args.jd_id, top_k=args.top)
    if res.get("status") != "ok":
        print(json.dumps(res, indent=2))
        return 1
    print(f"Top matches for {res['jd']['title']} ({res['jd']['jd_id']})")
    for i, r in enumerate(res["results"], 1):
        print(f"{i:2d}. {r['score']:5.1f}  {r['full_name']:25s} {r['candidate_id']}  {r['explanation']}")
    return 0


async def _ask(args: argparse.Namespace, prompts: list[str] | None) -> int:
    from .agents.hr_assistant import HRAssistant

    async with HRAssistant(_principal(args), transport=args.transport) as assistant:
        if prompts:
            for p in prompts:
                print(await assistant.ask(p))
            return 0
        print(f"HR assistant ready (role={args.role}, tools via {assistant.transport}). Type 'exit' to quit.")
        while True:
            try:
                text = input("you> ").strip()
            except EOFError:
                break
            if text.lower() in {"exit", "quit"}:
                break
            if text:
                print("assistant>", await assistant.ask(text), "\n")
    return 0


def cmd_approvals(args: argparse.Namespace) -> int:
    c = build_container()
    if args.action == "list":
        for r in c.approvals.list(status=None if args.all else "pending"):
            print(f"{r.approval_id}  {r.status:9s} {r.tool_name:24s} by {r.requested_by:15s} {r.reason}")
        return 0
    approver = Principal(user_id=args.as_user, role=Role(args.role), display_name=args.as_user)
    res = HRToolService(c, approver).decide_approval(args.approval_id, approve=args.action == "approve")
    print(json.dumps(res, indent=2))
    return 0 if res.get("status") in ("ok", "rejected") else 1


def cmd_audit(args: argparse.Namespace) -> int:
    c = build_container()
    if args.action == "verify":
        ok, idx = c.audit.verify()
        print("audit log OK" if ok else f"audit log TAMPERED at entry {idx}")
        return 0 if ok else 2
    for e in c.audit.read(limit=args.limit):
        print(f"{e['ts']} {e['actor']:18s} {e['role']:15s} {e['action']:32s} {e['outcome']}")
    return 0


def reset_demo_data(settings, include_audit: bool = False) -> list[str]:
    """Remove candidate data so the app starts empty. Keeps job descriptions, the employee
    directory, the session secret and the sample resume files."""
    import shutil

    targets = [settings.excel_path, settings.excel_path.with_suffix(".lock"), settings.resume_store_dir,
               settings.approvals_path, settings.outbox_path,
               settings.metrics_path, settings.feedback_path, settings.runtime_dir / "sync_state.json"]
    if include_audit:
        targets.append(settings.audit_log_path)
    removed = []
    for t in targets:
        t = Path(t)
        if t.is_dir():
            shutil.rmtree(t)
            removed.append(str(t))
        elif t.exists():
            t.unlink()
            removed.append(str(t))
    return removed


def cmd_reset(args: argparse.Namespace) -> int:
    settings = get_settings()
    if not args.yes:
        print("This deletes every candidate in the tracker, stored resumes, pending approvals and Teams outbox"
              + (" and the audit log" if args.audit else "") + ".\nRun again with --yes to confirm.")
        return 1
    removed = reset_demo_data(settings, include_audit=args.audit)
    print("Removed:\n  " + "\n  ".join(removed) if removed else "Nothing to remove: the tracker is already empty.")
    print("Restart `hr-agent serve` and upload resumes from data/resumes to start a fresh demo.")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("hr_agent.api.app:app", host=args.host, port=args.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    configure_logging(settings.log_level if "--verbose" in (argv or sys.argv) else "WARNING", settings.log_json)
    ap = argparse.ArgumentParser(prog="hr-agent", description="HR Recruitment Intelligence Agent")
    ap.add_argument("--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    roles = [r.value for r in Role]

    p = sub.add_parser("ingest", help="ingest resume files or folders")
    p.add_argument("paths", nargs="+")
    p.add_argument("--role", default="recruiter", choices=roles)
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("search", help="natural-language candidate search")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--role", default="recruiter", choices=roles)
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("match", help="rank candidates for a job description")
    p.add_argument("jd_id")
    p.add_argument("--top", type=int, default=5)
    p.add_argument("--role", default="recruiter", choices=roles)
    p.set_defaults(func=cmd_match)

    for name in ("ask", "chat"):
        p = sub.add_parser(name, help="ask the HR assistant" if name == "ask" else "interactive HR assistant")
        if name == "ask":
            p.add_argument("prompt", nargs="+")
        p.add_argument("--role", default="recruiter", choices=roles)
        p.add_argument("--user", default=None)
        p.add_argument("--transport", default=None, choices=["mcp", "inprocess"])
        p.set_defaults(func=lambda a: asyncio.run(_ask(a, getattr(a, "prompt", None) and [" ".join(a.prompt)])))

    p = sub.add_parser("approvals", help="human-in-the-loop approvals")
    p.add_argument("action", choices=["list", "approve", "reject"])
    p.add_argument("approval_id", nargs="?")
    p.add_argument("--as", dest="as_user", default="hr-admin-01")
    p.add_argument("--role", default="hr_admin", choices=roles)
    p.add_argument("--all", action="store_true")
    p.set_defaults(func=cmd_approvals)

    p = sub.add_parser("audit", help="show or verify the audit log")
    p.add_argument("action", choices=["show", "verify"])
    p.add_argument("--limit", type=int, default=30)
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("reset", help="clear all candidate data for a fresh demo (keeps JDs, users, sample files)")
    p.add_argument("--yes", action="store_true", help="confirm the deletion")
    p.add_argument("--audit", action="store_true", help="also clear the audit log")
    p.set_defaults(func=cmd_reset)

    p = sub.add_parser("serve", help="run the web API")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.set_defaults(func=cmd_serve)

    args = ap.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
