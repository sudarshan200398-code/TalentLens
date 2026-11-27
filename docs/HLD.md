# HR Recruitment Intelligence Agent — High-Level Design

## 1. Purpose and scope

Recruiters spend hours reading resumes, re-typing details into Excel trackers and searching for
people when a new role opens. This solution:

* accepts PDF / DOCX resumes (web uploader, CLI, or a SharePoint / OneDrive folder),
* extracts a structured candidate profile (contact, skills, experience, education, certifications, location),
* stores and updates the profile in an Excel candidate tracker, detecting duplicates by e-mail and phone,
* ranks candidates against job descriptions with an explainable relevance score,
* answers natural-language search and recruitment questions through a conversational HR assistant,
* posts processing events to Microsoft Teams,

while enforcing Responsible AI guardrails at the model, agent, tool and application layers.

**Out of scope (v1):** interview scheduling, offer management, ATS replacement, OCR of scanned resumes
(they are rejected and routed to manual review).

## 2. Architecture overview

```mermaid
flowchart LR
    subgraph Users["Users (Entra ID app roles)"]
        R[Recruiter]
        HM[Hiring manager]
        A[HR admin / approver]
    end

    subgraph App["Application layer"]
        UI[Web uploader + chat<br/>FastAPI]
        CLI[CLI]
        TEAMSBOT[Teams / Copilot channel<br/>future]
    end

    subgraph Agent["Microsoft Agent Framework"]
        IN[Input guardrail<br/>agent middleware]
        AG[HRRecruitmentAssistant<br/>Agent + AgentSession]
        OUT[Output guardrail<br/>agent middleware]
        TG[Tool guardrail<br/>function middleware]
        LLM[(Chat client:<br/>Azure OpenAI / local planner)]
    end

    subgraph MCP["MCP tool servers (stdio / streamable HTTP)"]
        M1[hr-candidates]
        M2[hr-matching]
        M3[hr-notifications]
    end

    subgraph Core["Domain services"]
        ING[Ingestion pipeline]
        EXT[Extractor<br/>rules + LLM]
        DED[Duplicate detector]
        MAT[JD matcher]
        SRC[NL search]
        SEC[RBAC · approvals · audit]
    end

    subgraph MS["Microsoft 365 via Microsoft Graph"]
        XL[(Excel workbook<br/>SharePoint / OneDrive)]
        SP[(Resume library<br/>SharePoint)]
        TM[Teams channel]
        ENTRA[Entra ID]
    end

    R & HM & A --> UI & CLI
    UI --> IN --> AG --> OUT --> UI
    AG <--> LLM
    AG --> TG --> M1 & M2 & M3
    UI -- resume upload --> ING
    M1 --> ING & SRC
    M2 --> MAT
    M3 --> TM
    ING --> EXT --> DED --> XL
    ING --> TM
    SP --> ING
    M1 & M2 & M3 --> SEC
    UI --> ENTRA
```

### Key decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | **Microsoft Agent Framework** (`agent-framework-core` 1.26) for orchestration | Required by guidelines; gives Agent, sessions, middleware pipeline, MCP client and OpenTelemetry out of the box. |
| D2 | **Three MCP servers** split by bounded context (candidates, matching, notifications) | Least privilege per server, independent scaling and deployment, reusable from Copilot Studio / other agents. |
| D3 | **Deterministic scoring** for matching, LLM only for language | Scores are explainable, reproducible and cannot be manipulated by text inside a resume. |
| D4 | **Rules-first extraction with LLM enrichment** | Works offline, cheap, injection-proof; the LLM adds recall for unusual layouts and is grounding-checked. |
| D5 | **Excel table as system of record** via Graph workbook API | Matches the recruiters' existing tracker; Power Automate / Power BI can consume the same table. |
| D6 | **Defence in depth** — every guardrail is enforced in at least two layers | A bypass of one layer (e.g. a compromised prompt) does not grant access. |
| D7 | **Local adapters for every Microsoft dependency** | Entire system runs and is testable without a tenant; switching is configuration only. |

## 3. Components

| Component | Responsibility | Tech |
|---|---|---|
| Web uploader / API | Upload resumes (multi-file), chat, search, matches, approvals, metrics, audit | FastAPI |
| HR assistant agent | Understand requests, call tools, compose grounded answers | `agent_framework.Agent`, `AgentSession` |
| Chat client | Reasoning / language | Azure OpenAI (`OpenAIChatCompletionClient`) or offline `LocalPlannerChatClient` |
| Guardrail middleware | Input validation, injection & fairness blocking, tool RBAC, PII scrubbing, AI disclosure | Agent + function middleware |
| MCP servers | Expose tools with server-side RBAC | `mcp` Python SDK (`MCPServer`) over stdio |
| Ingestion pipeline | Parse → scan → extract → validate → dedupe → store → notify → audit | Python service |
| Candidate repository | CRUD over Excel tracker | openpyxl (local) / Graph workbook API |
| Matcher | Weighted, explainable JD-candidate score | Python |
| Search | NL query → structured filters + TF-IDF ranking | Python (pluggable with Azure AI Search) |
| Notifier | Teams Adaptive Cards | Workflows webhook / Graph / local outbox |
| Security services | RBAC, approvals, hash-chained audit log | Python |
| Observability | JSON logs with correlation ids, metrics, OTel spans | logging, Agent Framework observability |
| Evaluation | Golden datasets, metrics, LLM-as-judge, human review sheet | `eval/` |

## 4. Agent orchestration and tool communication flow

```mermaid
sequenceDiagram
    autonumber
    actor U as Recruiter
    participant API as FastAPI / CLI
    participant IG as Input guardrail
    participant AG as Agent (MAF)
    participant LLM as Chat client
    participant TG as Tool guardrail
    participant MCP as MCP server (hr-matching)
    participant SVC as HRToolService
    participant XL as Excel / Graph
    participant OG as Output guardrail

    U->>API: "Top 3 candidates for JD-002"
    API->>IG: run(message, session)
    IG->>IG: validate length/chars, injection score, protected attributes
    alt blocked
        IG-->>API: refusal + audit(blocked)
    else accepted
        IG->>AG: call_next()
        AG->>LLM: instructions + history + tool schemas (role-filtered)
        LLM-->>AG: function_call match_candidates_to_jd(jd_id=JD-002, top_k=3)
        AG->>TG: invoke tool
        TG->>TG: allow-list + RBAC + call budget + arg injection scan
        TG->>MCP: tools/call (JSON-RPC over stdio)
        MCP->>SVC: match_candidates_to_jd() [server-side RBAC]
        SVC->>XL: read candidates
        SVC-->>MCP: ranked results + explanations
        MCP-->>TG: CallToolResult
        TG->>TG: audit(executed), metrics, capture allowed contacts
        TG-->>AG: function_result
        AG->>LLM: tool result
        LLM-->>AG: grounded answer citing candidate ids
        AG->>OG: response
        OG->>OG: mask PII not returned for this role, block prompt leakage, add AI disclosure
        OG-->>API: final answer
    end
    API-->>U: answer
```

## 5. Resume ingestion flow

```mermaid
sequenceDiagram
    autonumber
    actor R as Recruiter
    participant UP as Uploader (API / CLI / SharePoint poller)
    participant T as HRToolService.ingest_resume
    participant L as DocumentLoader
    participant G as Injection scanner
    participant E as Extractor
    participant D as DuplicateDetector
    participant X as Excel repository
    participant N as Teams notifier
    participant AU as Audit log

    R->>UP: upload resume.pdf / .docx
    UP->>T: file_name + base64 (RBAC resume:ingest)
    T->>L: validate extension, magic bytes, size, macros, zip bomb
    L-->>T: text + hidden text + warnings
    T->>E: extract profile (rules [+ LLM, grounded])
    T->>G: scan visible + hidden text
    G-->>T: flags (prompt_injection, hidden_text)
    T->>D: compare e-mail / phone / name
    alt definite duplicate (email or phone)
        D-->>T: existing candidate
        T->>X: merge + upsert (version+1)
        T->>N: duplicate_detected
    else possible duplicate (name+location)
        T->>X: insert new record flagged possible_duplicate_of
        T->>N: possible_duplicate (needs review)
    else new
        T->>X: insert
        T->>N: resume_processed
    end
    opt injection flagged
        T->>N: injection_flagged (critical)
    end
    T->>AU: ingest_resume outcome
    T-->>R: outcome, candidate_id, warnings (contacts masked per role)
```

## 6. Microsoft Graph integration points

| # | Capability | Graph endpoint | Permission (least privilege) | Module |
|---|---|---|---|---|
| G1 | List resumes in a SharePoint / OneDrive folder | `GET /drives/{drive-id}/root:/{folder}:/children` | `Sites.Selected` (app) | `integrations/resume_sources.py` |
| G2 | Download resume | `GET /drives/{drive-id}/items/{item-id}/content` | `Sites.Selected` | `integrations/resume_sources.py` |
| G3 | Read tracker rows | `GET /drives/{d}/items/{wb}/workbook/tables/{t}/rows` | `Sites.Selected` (write) | `repository/graph_excel_repository.py` |
| G4 | Add tracker row | `POST .../tables/{t}/rows` | `Sites.Selected` (write) | same |
| G5 | Update tracker row | `PATCH .../rows/itemAt(index={i})` | `Sites.Selected` (write) | same |
| G6 | Delete tracker row (approved erasure) | `DELETE .../rows/itemAt(index={i})` | `Sites.Selected` (write) | same |
| G7 | Post Teams channel message | `POST /teams/{team}/channels/{ch}/messages` | `ChannelMessage.Send` (delegated) | `notifications/notifiers.py` |
| G8 | Resolve user and app roles | `GET /users/{id}`, token `roles` claim | `User.Read` | `security/rbac.py` |
| G9 | (future) New-resume trigger | `POST /subscriptions` on drive item changes | `Sites.Selected` | — |

App-only access uses a confidential client (client-credentials, `msal`), with the secret in Azure Key
Vault or, preferably, a managed identity / federated credential. Because Graph channel posting is
delegated-only, app-only deployments use a Teams **Workflows** webhook (Adaptive Card), and the Graph
notifier is used when a delegated token is available.

## 7. Security and Responsible AI (summary)

Guardrails are applied in four layers (details in [SECURITY_RAI.md](SECURITY_RAI.md)):

| Layer | Controls |
|---|---|
| Model | System instructions with immutable rules; untrusted content spotlighted (`<resume trust="untrusted">`); deterministic scoring outside the model; Azure AI Content Safety / Prompt Shields in production |
| Agent | Input guardrail (validation, injection, protected-attribute requests), output guardrail (PII masking, prompt-leak block, AI disclosure), role-filtered tool exposure, per-turn tool budget |
| Tool (MCP) | Server-side RBAC (default deny), argument validation, approvals for destructive / bulk actions, audit of every call |
| Application | Entra ID auth, file validation (type, magic bytes, size, macros, zip bomb), Excel formula-injection neutralisation, PII-scrubbed logs, tamper-evident audit log |

## 8. Non-functional requirements

| Area | Target / approach |
|---|---|
| Throughput | ~30 resumes in < 10 s locally (rules extractor); horizontal scale by running ingestion workers off a queue |
| Latency | Chat turn p95 < 3 s with Azure OpenAI; tool calls p95 < 200 ms over local MCP |
| Availability | Stateless API + MCP servers on Azure Container Apps; Excel/Graph is the state |
| Reliability | Graph retries with backoff + `Retry-After`; notifier falls back to outbox; ingestion never fails because Teams is down |
| Observability | JSON logs with correlation id, metrics registry, OTel traces from Agent Framework → Application Insights |
| Privacy | Data minimisation by role, no PII in logs / notifications, deletion via approved erasure |
| Compliance | Audit trail with hash chain; human-in-the-loop for candidate decisions |

## 9. Deployment view (target)

```mermaid
flowchart TB
    subgraph Azure
        ACA1[Container App: API + Agent]
        ACA2[Container App: MCP servers<br/>streamable HTTP, Entra-protected]
        KV[Key Vault]
        AOAI[Azure OpenAI]
        CS[Azure AI Content Safety]
        AI[Application Insights]
        Q[Storage queue: ingestion jobs]
    end
    subgraph M365
        SPO[SharePoint: Resumes library + Tracker.xlsx]
        TEAMS[Teams: #recruitment]
    end
    ENTRA[Entra ID] --> ACA1
    ACA1 --> AOAI & CS & ACA2 & AI
    ACA2 --> SPO & TEAMS & KV
    SPO -- change notification --> Q --> ACA2
```

Locally all of this collapses into one process plus three stdio MCP subprocesses.
