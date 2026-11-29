# HR Recruitment Intelligence Agent

An AI recruitment assistant on the Microsoft stack: it reads PDF / DOCX resumes, builds structured candidate
profiles in an Excel tracker, detects duplicates, ranks candidates against job descriptions, answers
natural-language questions and posts events to Microsoft Teams, with guardrails at the model, agent, tool and
application layers.

* **Orchestration:** Microsoft Agent Framework (`agent-framework-core` 1.26): `Agent`, `AgentSession`, agent and function middleware, `MCPStdioTool`
* **Tools:** three Model Context Protocol servers: `hr-candidates`, `hr-matching`, `hr-notifications`
* **Microsoft 365:** Excel workbook tables, SharePoint / OneDrive resume library, Teams (Graph / Workflows webhook)
* **Runs offline by default:** local `.xlsx`, Teams outbox, and a deterministic local planner in place of the LLM. Switch to Azure OpenAI / Graph through `.env`

**Design guide:** open [docs/TalentLens-Design-Guide.html](docs/TalentLens-Design-Guide.html) in a browser (or the [PDF](docs/TalentLens-Design-Guide.pdf)). It covers architecture, Employee ID sign-in and role access, a tour of the screens, the upload and chat flows, MCP tools, matching (weights, comparison, job descriptions), search, duplicates, day-to-day recruiter work (bulk changes, review & resolve, history), the Excel tracker, safety and RAI, approvals, Microsoft 365 connections, testing, evaluation and feedback, all with diagrams.

| Doc | Contents |
|---|---|
| [eval/reports/eval_report.md](eval/reports/eval_report.md) | Latest evaluation run |

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[llm,graph,api,dev]"

hr-agent serve --host 0.0.0.0 --port 8000  # http://127.0.0.1:8000, sign in as 2001002 / 123456
```

The app starts with an **empty candidate tracker**, so you can demo by uploading resumes live on the Upload page. Sample files to upload are in the repo:

| Folder | What's in it |
|---|---|
| `data/resumes/` | 30 fictional resumes (PDF and DOCX) for the 7 sample roles |
| `data/edge_cases/` | tricky files: duplicates by email and by phone, a possible duplicate, hidden and visible prompt injection, a scanned PDF with no text, empty, corrupt and disguised files, an unsupported .txt, and an accented name |
| `data/jds/` | the 7 open job descriptions (loaded automatically) |

To start a demo again from scratch, stop the server and run `hr-agent reset --yes` (clears candidates, stored resumes, approvals and the Teams outbox; keeps job descriptions, users and the sample files; add `--audit` to clear the audit log too).

### Deploying on Render

`render.yaml` holds the settings. If you set the service up by hand, use exactly:

* **Build command:** `pip install -e ".[llm,api]"`
* **Start command:** `hr-agent serve --host 0.0.0.0 --port $PORT`
* **Environment:** `HR_JWT_SECRET` (any long random value), `HR_DEV_AUTH=false`, and optionally `HR_LLM_PROVIDER=groq` with `GROQ_API_KEY`

Don't add `hr-agent ingest …` to either command, or every deploy starts with the 35 sample candidates already loaded. On the free plan the disk resets on each deploy, so uploaded candidates last until the next deploy or restart.

Command-line extras (load the samples in bulk instead of uploading, search, match, chat):

```bash
python scripts/generate_sample_data.py      # regenerate the sample files (already committed)
hr-agent ingest data/resumes                # bulk-load the 30 sample resumes
hr-agent ingest data/edge_cases             # duplicates, injection, corrupt files…

hr-agent search "python developers in Bangalore with 5+ years"
hr-agent match JD-002 --top 5
hr-agent ask "Recommend the best candidates for the data scientist role" --role hiring_manager
hr-agent ask "Delete CAND-0DF4287FAF because they withdrew"     # -> approval id
hr-agent approvals list
hr-agent approvals approve APR-XXXXXXXX --as hr-admin-01
hr-agent chat --role recruiter               # interactive; tools run as MCP servers
hr-agent audit verify

pytest                                       # 295 tests
python eval/run_eval.py                      # metrics + quality gates
```

Example session:

```
you> Who are the top 3 candidates for JD-002?
assistant> Top matches for **Azure Cloud DevOps Engineer**:
1. **Vikram Reddy** (CAND-7BCD65D9DA) - score 100.0/100. Matches 4/4 required and 3/3 preferred skills; 6 yrs experience vs 4+ required; location fits
2. **Ananya Das** (CAND-B7BC9A5E08) - score 91.2/100. Matches 4/4 required and 2/3 preferred skills; …
3. **Mohammed Faisal** (CAND-B92B2586AC) - score 69.1/100. … missing: Azure
Scores are decision support only; please review profiles before shortlisting.

_AI-generated from the candidate repository; verify before making recruitment decisions._
```

## Web app

A React + TypeScript + Tailwind single-page app (`frontend/`) served by the FastAPI backend:

| Page | What you can do |
|---|---|
| Dashboard | KPIs, pipeline by stage, experience spread, top skills, recently updated candidates, Teams notification feed |
| Upload resumes | Drag and drop up to 25 PDF / DOCX files and see the result for each: added, duplicate merged, possible duplicate, rejected or flagged |
| Candidates | Plain-English search showing how the query was understood, stage filters, a "flagged only" view, and a profile drawer to change stage or request deletion |
| Job matching | Pick an open role or paste a JD, then see ranked candidates with a score ring, a per-component breakdown, matched and missing skills, and a shortlist button |
| HR assistant | Chat with the Agent Framework assistant, with suggested prompts and guardrails shown |
| Approvals | HR admins approve or reject deletions and bulk changes |
| Activity | Teams notification history and the audit log with chain verification |

### Signing in

The web app opens on an enterprise sign-in page. Enter an **Employee ID**, then either type the 6-digit **Auth Code** or use **Easy Auth** (number matching: the page shows a 2-digit number and the simulated Easy Auth prompt asks you to tap the same number; requests expire after 2 minutes). People come from a SQLite employee directory at `data/runtime/users.db` (`HR_USERS_DB` to move it), created and seeded on first start:

| Employee ID | Name | Designation | Role | Can sign in |
|---|---|---|---|---|
| `2001001` | Priya Nair | HR Admin | `hr_admin` | yes |
| `2001002` | Arjun Menon | Talent Acquisition Recruiter | `recruiter` | yes |
| `2001003` | Karthik Rao | Hiring Manager | `hiring_manager` (contacts masked) | yes |
| `2001004` | Rahul Verma | Systems Engineer | `employee` | **no**: 403, to test access denial |

The demo auth code is `123456` (`HR_DEMO_AUTH_CODE` changes it; codes are stored as salted PBKDF2 hashes). The login page also has one-click demo buttons for the three authorised IDs.

**Access policy:** only `hr_admin`, `recruiter` and `hiring_manager` may sign in (`ALLOWED_LOGIN_ROLES`). Unknown or inactive IDs get 401; any other designation gets 403 on Auth Code, Easy Auth (before a challenge is issued) and demo sign-in, and the attempt is written to the audit log. There is no self sign-up. HR admins manage the directory on the **Users** page (add people with one of the three roles, change roles, revoke or restore access); changes apply to open sessions straight away because each request re-reads the role from the directory. The web UI hides pages a role can't use and shows "Access Denied" if someone types the address (for example a hiring manager opening `/approvals`, `/upload` or `/users`).

Sign-in returns a signed JWT (HS256) with `sub` (Employee ID), `name`, `email`, `designation` and `role` from the directory, set as an HttpOnly, SameSite=Strict cookie and also returned for `Authorization: Bearer` use. Logout revokes the token, and five failed attempts lock an Employee ID for five minutes. Set `HR_JWT_SECRET` in production (otherwise a random secret is kept in `data/runtime/`) and `HR_DEMO_ACCOUNTS=false` to turn the demo buttons off. In production, Entra ID (with Microsoft Authenticator number matching) replaces the demo code. The `viewer` role still exists for the CLI and API scripts; `HR_DEV_AUTH=true` still accepts `X-User-Id` / `X-User-Role` headers without a token, for tests and scripts only; it is off by default.

### Other features

* **Search by name, ID or email:** the Candidates search bar finds people by name (case-insensitive substring, plus RapidFuzz `partial_ratio >= 75` for typos such as "Isita Sharma"), candidate ID or email, alongside the plain-English filters. A live autocomplete shows matches after 2 characters. Roles without contact access cannot search by email.
* **Export Excel (.xlsx):** on the Dashboard and Candidates pages. Recruiters and admins download the live tracker; hiring managers and viewers get a copy with email and phone masked and LinkedIn removed.
* **Edit profile:** recruiters and admins can fix misparsed fields in the profile drawer. Changes are validated, saved to Excel (version +1, ChangeLog row) and written to the audit log (field names only).
* **Bulk stage changes:** tick candidates (or "select all visible") and move them in one go. Up to 5 apply at once; more go to an HR admin as an approval request.
* **Review & resolve:** flagged profiles show why they were flagged. Clear a review flag after checking, or compare a possible duplicate side by side and merge or mark it distinct. Every decision lands in the ChangeLog sheet and the audit log.
* **History tab:** each profile's timeline (created, merged, edited, stage changes, flags resolved) with version, time and role.
* **Original resume:** recruiters and admins can preview the PDF or download the Word file. Files are kept in `data/resume_store/` (git-ignored) and removed when a deletion is approved.
* **Job descriptions:** create, edit, archive and restore roles on the Job matching page.
* **Compare candidates:** tick 2 or 3 ranked candidates and compare scores, each score part, skills, experience and flags side by side.
* **Scoring weights:** on Job matching, "Adjust scoring weights" has sliders that always add up to 100%, a remote-role preset (location 0%, skills +10%) and Reset defaults.
* **Assistant feedback:** thumbs up or down under each assistant reply, with an optional comment on thumbs down. Ratings are summarised in the evaluation report's human-evaluation section.
* **Manual profiles:** when a resume can't be read (for example a scanned image), "Create profile manually" opens a form; duplicate checks still run.
* **Sync from SharePoint / OneDrive:** on the Upload page. With `HR_REPOSITORY=graph` it pulls new PDF and DOCX files from `GRAPH_RESUME_FOLDER`; offline it reads `data/sharepoint_inbox/` (created on first use). Already-synced files are skipped.

| Endpoint | Who | Purpose |
|---|---|---|
| `POST /api/auth/login/auth-code`, `POST /api/auth/easy-auth/initiate`, `POST /api/auth/easy-auth/verify`, `POST /api/auth/demo-login` | anyone (3 roles get in) | Employee ID sign-in |
| `POST /api/auth/logout`, `GET /api/auth/me` | signed in | Sign out, current user |
| `GET /api/users`, `POST /api/users`, `PATCH /api/users/{employee_id}/role` | HR admin | Employee directory |
| `GET /api/candidates/suggest?q=` | all roles | Autocomplete |
| `GET /api/candidates/export` | all roles (masked for HM / viewer) | Excel download |
| `PATCH /api/candidates/{id}` | recruiter, HR admin | Edit profile |
| `POST /api/ingest/sync` | recruiter, HR admin | SharePoint / OneDrive sync |
| `POST /api/candidates/bulk-status` | recruiter, HR admin | Bulk stage change (more than 5 goes to HR admin approval) |
| `GET /api/candidates/{id}/review`, `POST /api/candidates/{id}/resolve-flag` | read: all roles; resolve: recruiter, HR admin | Review flags; `clear_flag`, `mark_distinct`, `merge_into` |
| `POST /api/candidates/manual` | recruiter, HR admin | Create a profile by hand (scanned or unreadable resumes) |
| `GET /api/candidates/{id}/history` | all roles | Version timeline from the ChangeLog sheet |
| `GET /api/candidates/{id}/resume` | recruiter, HR admin | Original PDF (inline) or DOCX (download) |
| `POST /api/match` | recruiter, hiring manager, HR admin | Rank for `jd_id` or `jd_text`, optional `weights` (percent, sum 100; default 45/20/10/10/10/5) |
| `POST /api/chat/feedback` | all roles | Thumbs up/down on an assistant reply, saved to `data/runtime/human_feedback.jsonl` |
| `GET/POST /api/jds`, `PATCH /api/jds/{id}`, `DELETE /api/jds/{id}`, `POST /api/jds/{id}/restore` | manage: recruiter, HR admin | Create, edit, archive and restore job descriptions |

Light and dark themes and mobile layouts are supported.

```bash
hr-agent serve                    # serves the prebuilt UI at http://127.0.0.1:8000
cd frontend && npm install && npm run dev   # hot-reload UI on :5173, proxies /api to :8000
npm run build                     # rebuild frontend/dist after UI changes
```

![Easy Auth sign-in](docs/screenshots/login-easy-auth.png)
![Dashboard](docs/screenshots/dashboard.png)
![Candidates and bulk stage change](docs/screenshots/candidates.png)
![Compare possible duplicates](docs/screenshots/duplicate-review.png)
![Job matching with scoring weights](docs/screenshots/weights.png)
![Compare candidates](docs/screenshots/compare.png)
![Users](docs/screenshots/users.png)

More screens are in `docs/screenshots/`.

## Using Groq for demos and testing

Copy `.env.example` to `.env` (it is git-ignored) and set:

```
HR_LLM_PROVIDER=groq
GROQ_API_KEY=gsk_...            # from https://console.groq.com/keys
GROQ_MODEL=llama-3.3-70b-versatile
```

Restart `hr-agent serve`. The HR assistant and the eval's LLM judge then use Groq; everything else stays local.

## Using real Microsoft services

1. Register an Entra ID app. Grant `Sites.Selected` and allow it on the recruitment site. Put the secret in Key Vault, or use a managed identity.
2. Create `Tracker.xlsx` with a table named `Candidates` whose headers are `repository.base.COLUMNS`.
3. Set `HR_REPOSITORY=graph`, `GRAPH_*`, and `HR_NOTIFIER=webhook` with a Teams Workflows webhook URL.
4. Set `HR_LLM_PROVIDER=azure_openai` with `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_DEPLOYMENT`. With no key it uses Entra ID.
5. Map Entra app roles `hr_admin`, `recruiter`, `hiring_manager`, `viewer` to groups. Keep `HR_DEV_AUTH=false`, set `HR_JWT_SECRET` and `HR_DEMO_ACCOUNTS=false`, and validate Entra tokens in front of the API.

## How the code fits together

* **`services/tools.py`: `HRToolService`.** This is the single implementation of every tool. The `@tool_guard` decorator applies RBAC, validation, audit and metrics, so CLI, API, MCP servers and the in-process agent share the same guardrails.
* **`mcp_servers/*`.** Thin MCP wrappers (`mcp.server.mcpserver.MCPServer`). Each server is launched per principal (`HR_PRINCIPAL_ROLE`) and enforces RBAC itself.
* **`agents/hr_assistant.py`.** Builds the Agent Framework `Agent`. It launches the MCP servers with `allowed_tools` limited to the user's role and installs the middleware pipeline.
* **`agents/local_client.py`.** A `BaseChatClient` composed with the framework's `FunctionInvocationLayer` and `ChatMiddlewareLayer`. It plans tool calls deterministically so the real framework loop runs offline and the tests are reproducible.
* **`services/ingestion.py`.** Runs the upload pipeline: parse, scan, extract, dedupe, store, notify, audit.
* **`matching/matcher.py`.** A weighted, explainable score. It is deterministic, so a resume cannot talk its way to the top.
* **`security/*`.** RBAC roles and permissions, prompt-injection and PII guardrails, approvals with segregation of duties, and a hash-chained audit log.

## Project layout

```
src/hr_agent/   application code (see the design guide, section 15)
data/           resumes/, edge_cases/, jds/, tracker/ (generated), runtime/ (audit, approvals, outbox)
eval/           golden/ datasets, run_eval.py, judge.py, reports/
tests/          regression/, edge/, negative/, security/, integration/
frontend/       React + Vite + Tailwind web app (dist/ is prebuilt)
scripts/        generate_sample_data.py
docs/           design guide (HTML + PDF), screenshots
```

All candidates in `data/` are fictional. E-mail addresses use reserved `example.*` domains.
