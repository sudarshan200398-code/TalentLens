# HR Recruitment Intelligence Agent

An AI recruitment assistant on the Microsoft stack: it reads PDF / DOCX resumes, builds structured candidate
profiles in an Excel tracker, detects duplicates, ranks candidates against job descriptions, answers
natural-language questions and posts events to Microsoft Teams, with guardrails at the model, agent, tool and
application layers.

* **Orchestration:** Microsoft Agent Framework (`agent-framework-core` 1.26): `Agent`, `AgentSession`, agent and function middleware, `MCPStdioTool`
* **Tools:** three Model Context Protocol servers: `hr-candidates`, `hr-matching`, `hr-notifications`
* **Microsoft 365:** Excel workbook tables, SharePoint / OneDrive resume library, Teams (Graph / Workflows webhook)
* **Runs offline by default:** local `.xlsx`, Teams outbox, and a deterministic local planner in place of the LLM. Switch to Azure OpenAI / Graph through `.env`

**Design guide:** open [docs/TalentLens-Design-Guide.html](docs/TalentLens-Design-Guide.html) in a browser (or the [PDF](docs/TalentLens-Design-Guide.pdf)). It covers architecture, the upload and chat flows, MCP tools, matching, search, duplicates, the Excel tracker, safety and RAI, approvals, Microsoft 365 connections, testing and evaluation, all with diagrams.

| Doc | Contents |
|---|---|
| [eval/reports/eval_report.md](eval/reports/eval_report.md) | Latest evaluation run |

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[llm,graph,api,dev]"

python scripts/generate_sample_data.py      # 30 resumes, 7 JDs, edge cases, golden sets (already committed)
hr-agent ingest data/resumes                # build data/tracker/candidates.xlsx
hr-agent ingest data/edge_cases             # duplicates, injection, corrupt files…

hr-agent search "python developers in Bangalore with 5+ years"
hr-agent match JD-002 --top 5
hr-agent ask "Recommend the best candidates for the data scientist role" --role hiring_manager
hr-agent ask "Delete CAND-0DF4287FAF because they withdrew"     # -> approval id
hr-agent approvals list
hr-agent approvals approve APR-XXXXXXXX --as hr-admin-01
hr-agent chat --role recruiter               # interactive; tools run as MCP servers
hr-agent audit verify

hr-agent serve                               # http://127.0.0.1:8000 : web app
pytest                                       # 229 tests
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

The role switcher in the top bar (Recruiter, Hiring manager, Viewer, HR admin) uses dev header auth, so you can see RBAC and PII masking change live. Light and dark themes and mobile layouts are supported.

```bash
hr-agent serve                    # serves the prebuilt UI at http://127.0.0.1:8000
cd frontend && npm install && npm run dev   # hot-reload UI on :5173, proxies /api to :8000
npm run build                     # rebuild frontend/dist after UI changes
```

![Dashboard](docs/screenshots/dashboard.png)
![Job matching](docs/screenshots/matching.png)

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
5. Map Entra app roles `hr_admin`, `recruiter`, `hiring_manager`, `viewer` to groups. Set `HR_DEV_AUTH=false` and validate tokens in front of the API.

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
