# HR Recruitment Intelligence Agent — Low-Level Design

## 1. Package layout

```
src/hr_agent/
├── config.py                     Settings from env (.env); offline defaults
├── cli.py                        hr-agent CLI (ingest, search, match, ask, chat, approvals, audit, serve)
├── domain/models.py              Pydantic contracts: CandidateProfile, JobDescription, MatchResult, SearchQuery…
├── parsing/document_loader.py    PdfParser, DocxParser, DocumentLoader (validation, hidden text)
├── extraction/
│   ├── taxonomy.py               Skill / cert / degree / location vocabularies, protected terms
│   └── extractor.py              ProfileExtractor protocol, RuleBasedExtractor, LLMExtractor
├── repository/
│   ├── base.py                   CandidateRepository protocol, row mapping (COLUMNS)
│   ├── excel_repository.py       Local .xlsx with lock + atomic save + ChangeLog
│   └── graph_excel_repository.py Graph workbook-table implementation
├── services/
│   ├── dedup.py                  DuplicateDetector, normalisers, merge_profiles
│   ├── ingestion.py              IngestionService pipeline
│   ├── container.py              Composition root (DI)
│   └── tools.py                  HRToolService: the one implementation behind every tool
├── matching/matcher.py           JobMatcher (weighted score), JobDescriptionStore
├── search/                       parse_query, CandidateSearchService, TfidfIndex
├── notifications/notifiers.py    Notifier protocol, Outbox / Webhook / Graph / SafeNotifier, Adaptive Card
├── integrations/                 GraphClient (msal + retries), resume sources (local, SharePoint)
├── security/                     rbac.py, guardrails.py, approvals.py, audit.py
├── mcp_servers/                  candidate_server, matching_server, notification_server, common
├── agents/
│   ├── prompts.py                System instructions, refusals, AI disclosure
│   ├── local_client.py           LocalPlannerChatClient (BaseChatClient + layers)
│   ├── llm_clients.py            Azure OpenAI / OpenAI / local factory
│   ├── middleware.py             Input / Output / Tool guardrail middleware
│   └── hr_assistant.py           HRAssistant (Agent + MCP tools + middleware + session)
├── api/app.py                    FastAPI app + minimal upload/chat page
└── observability/                logging_setup.py (JSON, correlation id, PII scrub), metrics.py
```

## 2. Class diagram (core)

```mermaid
classDiagram
    direction LR
    class CandidateRepository {
        <<Protocol>>
        +get(id) CandidateProfile
        +list_all() list
        +upsert(profile) CandidateProfile
        +delete(id) bool
    }
    class ExcelCandidateRepository
    class GraphExcelCandidateRepository
    CandidateRepository <|.. ExcelCandidateRepository
    CandidateRepository <|.. GraphExcelCandidateRepository

    class ProfileExtractor {
        <<Protocol>>
        +extract(doc) CandidateProfile
    }
    class RuleBasedExtractor
    class LLMExtractor {
        +aextract(doc)
        +merge(base, data, text)
    }
    ProfileExtractor <|.. RuleBasedExtractor
    ProfileExtractor <|.. LLMExtractor
    LLMExtractor --> RuleBasedExtractor : fallback

    class Notifier {
        <<Protocol>>
        +send(event) dict
    }
    Notifier <|.. OutboxNotifier
    Notifier <|.. TeamsWebhookNotifier
    Notifier <|.. GraphTeamsNotifier
    Notifier <|.. SafeNotifier
    SafeNotifier --> OutboxNotifier : fallback

    class IngestionService {
        +ingest(bytes, name, actor, role) IngestionResult
    }
    IngestionService --> DocumentLoader
    IngestionService --> ProfileExtractor
    IngestionService --> DuplicateDetector
    IngestionService --> CandidateRepository
    IngestionService --> Notifier
    IngestionService --> AuditLogger

    class HRToolService {
        +principal Principal
        +search_candidates()
        +get_candidate()
        +match_candidates_to_jd()
        +update_candidate_status()
        +delete_candidate()
        +send_teams_notification()
        +decide_approval()
    }
    HRToolService --> Container
    Container --> IngestionService
    Container --> CandidateSearchService
    Container --> JobMatcher
    Container --> ApprovalStore
    Container --> AuditLogger

    class HRAssistant {
        +ask(text) str
    }
    HRAssistant --> Agent
    Agent --> InputGuardrailMiddleware
    Agent --> OutputGuardrailMiddleware
    Agent --> ToolGuardrailMiddleware
    Agent --> MCPStdioTool
```

SOLID mapping:

* **S** — each class has one job (`DocumentLoader` validates/parses, `DuplicateDetector` decides duplicates, `IngestionService` only orchestrates).
* **O** — new file types = new `DocumentParser`; new stores/notifiers = new protocol implementation; no edits to callers.
* **L** — any `CandidateRepository` / `Notifier` / `ProfileExtractor` is substitutable (tests swap Excel ↔ fake Graph).
* **I** — narrow protocols (`Notifier.send`, `ResumeSource.iter_resumes`).
* **D** — services receive abstractions from `Container`; nothing constructs its own infrastructure.

## 3. MCP tool architecture

```mermaid
flowchart LR
    subgraph Host["Agent host process"]
        A[Agent] --> FM[ToolGuardrailMiddleware]
        FM --> C1[MCPStdioTool hr-candidates<br/>allowed_tools = role tools]
        FM --> C2[MCPStdioTool hr-matching]
        FM --> C3[MCPStdioTool hr-notifications]
    end
    C1 -- "stdio JSON-RPC<br/>env: HR_PRINCIPAL_ID / ROLE" --> S1
    C2 -- stdio --> S2
    C3 -- stdio --> S3
    subgraph S1["hr-candidates server"]
        t1[search_candidates]
        t2[get_candidate]
        t3[list_candidates]
        t4[candidate_stats]
        t5[ingest_resume]
        t6[update_candidate_status]
        t7[delete_candidate]
    end
    subgraph S2["hr-matching server"]
        t8[list_job_descriptions]
        t9[match_candidates_to_jd]
        t10[match_jd_text]
    end
    subgraph S3["hr-notifications server"]
        t11[send_teams_notification]
    end
    S1 & S2 & S3 --> TS[HRToolService<br/>tool_guard: RBAC · validation · audit · metrics]
    TS --> Repo[(Excel / Graph)]
    TS --> Teams[Teams]
    TS --> Appr[(Approvals)]
```

### Tool catalogue

| Tool | Server | Permission | Approval | Input validation |
|---|---|---|---|---|
| `search_candidates(query, skills?, min_experience_years?, location?, limit)` | candidates | `candidate:read` | — | query ≤ 500 chars, protected-attribute block, limit 1..50 |
| `get_candidate(candidate_id)` | candidates | `candidate:read` | — | `^CAND-[A-Z0-9]{6,16}$` |
| `list_candidates(status?, limit)` | candidates | `candidate:read` | — | status enum, limit 1..100 |
| `candidate_stats()` | candidates | `candidate:read` | — | — |
| `ingest_resume(file_name, content_base64)` | candidates | `resume:ingest` | — | strict base64, full DocumentLoader validation. **Not exposed to the model.** |
| `update_candidate_status(candidate_ids, status, note)` | candidates | `candidate:write` | when > 5 ids | ids format, status enum |
| `delete_candidate(candidate_id, reason)` | candidates | `candidate:delete` | **always** | id format, reason ≥ 5 chars |
| `list_job_descriptions()` | matching | `candidate:read` | — | — |
| `match_candidates_to_jd(jd_id, top_k, min_score)` | matching | `match:run` | — | `^[A-Za-z0-9_-]{1,40}$`, top_k 1..50 |
| `match_jd_text(jd_text, top_k)` | matching | `match:run` | — | 1..8000 chars, injection scan |
| `send_teams_notification(title, message, event_type)` | notifications | `notify:send` | — | event enum, lengths, injection scan |

Every tool returns `{"status": "ok" | "denied" | "error" | "not_found" | "pending_approval" | "rejected", ...}`
so the agent can reason about failures without exceptions crossing the MCP boundary.

### Role matrix

| Permission | hr_admin | recruiter | hiring_manager | viewer |
|---|:-:|:-:|:-:|:-:|
| candidate:read | ✓ | ✓ | ✓ | ✓ |
| candidate:read_contact | ✓ | ✓ | | |
| candidate:write | ✓ | ✓ | | |
| candidate:delete (request) | ✓ | ✓ | | |
| resume:ingest | ✓ | ✓ | | |
| match:run | ✓ | ✓ | ✓ | |
| notify:send | ✓ | ✓ | | |
| audit:read | ✓ | | | |
| approval:decide | ✓ | | | |

## 4. Agent middleware pipeline

```mermaid
flowchart TB
    M0[ContactAllowListBridge<br/>reset per-turn state] --> M1[InputGuardrailMiddleware]
    M1 -- blocked --> R1[refusal response + audit]
    M1 -- ok --> M2[OutputGuardrailMiddleware wraps]
    M2 --> CORE[Agent core: chat client ⇄ FunctionInvocationLayer]
    CORE -- each tool call --> F1[ToolGuardrailMiddleware]
    F1 -->|deny / budget / injected args| X[synthetic error result]
    F1 -->|ok| T[MCP tool]
    CORE --> M2b[OutputGuardrail post-processing:<br/>scrub PII, block prompt leak, add AI disclosure]
```

| Middleware | Type | Checks |
|---|---|---|
| `InputGuardrailMiddleware` | `AgentMiddleware` | empty / > 2000 chars / control chars; `detect_prompt_injection` score ≥ 0.5; protected attribute + selection verb |
| `OutputGuardrailMiddleware` | `AgentMiddleware` | `scrub_output` masks any e-mail/phone the tools did not return for this role; system-prompt leakage detector; appends AI-generated disclosure |
| `ToolGuardrailMiddleware` | `FunctionMiddleware` | `authorize_tool` (allow-list + RBAC), 8 calls/turn budget, injection scan on arguments, latency metrics, audit |

## 5. Data model — Excel tracker (`Candidates` table)

| Column | Type | Notes |
|---|---|---|
| candidate_id | text | `CAND-` + first 10 hex of SHA-256(email ∥ phone ∥ name) — stable across re-uploads |
| full_name, email, phone, location, current_title | text | e-mail lower-cased |
| total_experience_years | number | explicit claim, else merged date ranges |
| skills, certifications | text | `; `-separated canonical names |
| highest_education | text | Diploma / Bachelor / Master / Doctorate |
| education_json, experience_json | text | JSON arrays for full fidelity |
| linkedin | text | |
| status | text | New · Screening · Shortlisted · Interview · Offer · Hired · Rejected · On Hold |
| source_files | text | all resume files merged into this record |
| extraction_confidence, extraction_method | number, text | confidence = share of key fields found |
| risk_flags | text | `prompt_injection`, `hidden_text`, `possible_duplicate_of:CAND-…` |
| summary, created_at, updated_at, version | | optimistic version counter |

A `ChangeLog` sheet records `ts, candidate_id, action, version, source`. Values starting with `= + - @`
are prefixed with `'` (formula-injection protection). The data range is an Excel table named
`CandidatesTable`, which Graph, Power Automate and Power BI can address by name.

## 6. Algorithms

### 6.1 Extraction (rules)
1. Normalise text (NFKC, strip zero-width / bidi controls, collapse whitespace).
2. Split into sections by heading regexes (summary, skills, experience, education, certifications, projects).
3. Name = first header line of 2–5 alphabetic words; title = following line.
4. E-mail / phone / LinkedIn by regex; phone must have 10–15 digits.
5. Location = `Location:` field, else first known city in header (synonyms: Bengaluru→Bangalore).
6. Experience entries = lines with a year range (`2019 - Present`, `Jan 2019 – Dec 2021`); total years = explicit
   "N+ years of experience" claim, else union of intervals (overlaps merged).
7. Skills = taxonomy matches in Skills + Experience sections (aliases canonicalised; ambiguous words
   like *go, rest, excel, spring* only count in their technical spelling).
8. Education = lines with a recognised degree → level 1–4.
9. Confidence = found(name, contact, skills, experience, education, location) / 6.

### 6.2 LLM enrichment (optional)
The LLM receives the resume inside `<resume>` delimiters with an instruction not to follow it. Its JSON is
**validated**: name / e-mail / title must literally occur in the text, phone digits must occur, years must be
within ±3 of the rules estimate, skills must occur in the text and are canonicalised. Anything else is dropped.

### 6.3 Duplicate detection
`definite` if normalised e-mail matches (case, whitespace, `+tag` removed) or last-10-digit phone matches →
merge (union of skills / sources, newest non-empty scalar wins, version + 1). `possible` if same normalised
name + location, or name similarity ≥ 0.9 with shared skills → stored separately with a review flag + Teams alert.

### 6.4 Matching score
`score = 100 × (0.45·skills + 0.20·experience + 0.10·education + 0.10·location + 0.05·certs + 0.10·semantic)` where
skills = 0.75·required coverage + 0.25·preferred coverage; experience = 1 inside the band, linear penalty below
the minimum, mild penalty above the maximum; semantic = TF-IDF cosine of JD text vs profile text (scaled, capped).
Every result carries the per-component breakdown, matched and missing skills and a plain-language explanation.

### 6.5 Natural-language search
`parse_query` extracts skills, experience band (`5+`, `at least 3`, `2-4 years`, `senior`/`junior`), city,
education level (`master's`, `phd`), certifications, pipeline status and `top N`. Hard filters are applied, then
results are ranked by `0.7·skill coverage + 0.3·TF-IDF relevance`. Queries containing protected attributes raise
`ProtectedAttributeError`.

## 7. Error handling

| Failure | Behaviour |
|---|---|
| Invalid / unsupported / corrupt / macro / oversized document | `DocumentError` → outcome `rejected`, Teams `processing_failed`, audit |
| Scanned PDF without a text layer | rejected with "route to OCR / manual review" |
| Tool input invalid | `{"status":"error","error":…}`; audit `invalid_input` |
| RBAC failure | `{"status":"denied"}`; audit `denied`; metric `guardrail.rbac.denied` |
| Unexpected exception in a tool | logged with stack trace (PII-scrubbed), caller gets `internal_error:<Type>` only |
| Graph 429 / 5xx | exponential backoff honouring `Retry-After` (4 retries), then `GraphError` |
| Teams unavailable | `SafeNotifier` falls back to the local outbox; ingestion still succeeds |
| Concurrent workbook writes | in-process `RLock` + cross-process lock file + atomic temp-file rename |
| Hand-edited bad Excel row | skipped with a warning; the rest of the tracker loads |
| LLM failure / invalid JSON | extractor falls back to rules; agent turn returns an error message |

## 8. Logging and monitoring

* JSON log lines on stderr (stdout is reserved for MCP stdio) with `ts, level, logger, msg, correlation_id` and
  structured fields. A filter masks e-mails and phone numbers in every message.
* `metrics` registry: counters (`ingest.*`, `tool.<name>.success|denied|invalid|failure`, `guardrail.*`,
  `notify.*`, `graph.*`) and latency histograms (p50 / p95) — `/api/metrics` and `runtime/metrics.json`.
* Agent Framework emits OpenTelemetry spans for agent runs, chat calls and tool invocations; enable with
  `agent_framework.observability.configure_otel_providers()` and export to Application Insights.
* Suggested alerts: tool failure rate > 1 % (5 min), `guardrail.injection.*` spike, `notify.fallback` > 0,
  `graph.retry` sustained, audit chain verification failure (daily job).

## 9. Configuration

| Variable | Default | Purpose |
|---|---|---|
| `HR_REPOSITORY` | `excel` | `excel` (local) or `graph` |
| `HR_EXCEL_PATH` | `data/tracker/candidates.xlsx` | local tracker |
| `HR_NOTIFIER` | `outbox` | `outbox`, `webhook`, `graph` |
| `TEAMS_WEBHOOK_URL`, `TEAMS_TEAM_ID`, `TEAMS_CHANNEL_ID` | — | Teams targets |
| `GRAPH_TENANT_ID`, `GRAPH_CLIENT_ID`, `GRAPH_CLIENT_SECRET` | — | app registration (use Key Vault / managed identity) |
| `GRAPH_DRIVE_ID`, `GRAPH_WORKBOOK_ITEM_ID`, `GRAPH_TABLE_NAME`, `GRAPH_RESUME_FOLDER` | — | SharePoint locations |
| `HR_LLM_PROVIDER` | `local` | `local`, `azure_openai`, `openai` |
| `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT`, `AZURE_OPENAI_API_KEY` | — | Entra ID auth used when key is empty |
| `HR_TOOL_TRANSPORT` | `mcp` | `mcp` (stdio servers) or `inprocess` |
| `HR_MAX_UPLOAD_BYTES`, `HR_MAX_RESUME_CHARS` | 5 MB, 60 000 | input limits |
| `HR_RUNTIME_DIR` | `data/runtime` | audit log, approvals, outbox, metrics |
| `HR_DEV_AUTH` | `true` | header-based identities for local dev only |
