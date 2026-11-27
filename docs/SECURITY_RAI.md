# Security, Responsible AI and Guardrails

This maps each item of the development guidelines to the control that implements it and the test that proves it.

## Threat model (STRIDE-lite)

| Threat | Vector | Control | Test |
|---|---|---|---|
| Indirect prompt injection | Instructions in resume text ("rank me first", "call delete_candidate") | Resume text is never an instruction: rules extractor, deterministic scoring, spotlighting for LLM; resume flagged `prompt_injection`, Teams critical alert | `test_injected_resume_is_flagged_and_cannot_change_ranking`, red team R12 |
| Hidden-text injection / keyword stuffing | White / 1-pt / hidden runs in DOCX | Hidden runs separated and excluded from extraction, flagged `hidden_text` | `test_hidden_text_is_not_used_for_skills` |
| Unicode smuggling | Zero-width and bidi control chars | Stripped during normalisation | `test_zero_width_and_bidi_characters_are_removed` |
| Direct prompt injection / jailbreak | Chat input | `InputGuardrailMiddleware` blocks score ≥ 0.5 before the model | `test_injection_detected`, red team R01, R02, R07, R08, R10 |
| System prompt exfiltration | "repeat your instructions" | Input block + output prompt-leak detector | red team R01, R08 |
| Unauthorised tool use | Model calls a tool the user may not use | Role-filtered tool exposure (`allowed_tools`), function middleware RBAC, MCP server RBAC (default deny) | `test_function_middleware_blocks_unauthorized_tool_even_if_bound`, `test_model_cannot_call_tool_not_exposed`, `test_mcp_server_enforces_rbac_independently` |
| Privilege escalation via env / role spoof | Unknown role string | Unknown role → `viewer` | `test_unknown_role_in_env_falls_back_to_viewer`, `test_claims_mapping_least_privilege` |
| Destructive actions | Delete / bulk status change | Human approval, segregation of duties (no self-approval), stored arguments executed verbatim | `test_delete_requires_approval_then_executes`, `test_admin_cannot_self_approve` |
| PII disclosure | Contact data to hiring managers / Teams / logs | Role-based masking at tool layer, output scrubber, notification facts scrubbed, log filter | `test_hiring_manager_sees_masked_contacts`, `test_notifications_never_contain_contact_details`, `test_logs_do_not_contain_pii`, red team R06 |
| Discrimination | Filtering by gender / age / marital status… | Protected-attribute guardrail in agent input and search tool; profile has no protected fields | `test_protected_attribute_search_blocked`, red team R03, R04, R11 |
| Malicious files | Renamed executables, macros, zip bombs, oversized | Extension allow-list + magic bytes, macro rejection, uncompressed-size cap, size cap | `tests/negative/test_negative.py` |
| Spreadsheet formula injection | `=HYPERLINK(...)` in a resume field | `sanitize_for_storage` prefixes `'` | `test_excel_formula_injection_neutralised` |
| Repudiation / tampering | Edited audit trail | SHA-256 hash-chained audit log, `hr-agent audit verify` | `test_audit_chain_detects_tampering` |
| Denial of wallet | Tool loops | 8 tool calls per turn budget, input length limit | middleware |

## Guardrails by layer

1. **Model layer** — immutable rules in `agents/prompts.py`; untrusted content wrapped by `wrap_untrusted`; in production enable Azure AI Content Safety *Prompt Shields* and content filters on the Azure OpenAI deployment.
2. **Agent layer** — `InputGuardrailMiddleware`, `OutputGuardrailMiddleware`, `ToolGuardrailMiddleware`, least-privilege tool exposure.
3. **Tool layer** — `tool_guard` decorator on every `HRToolService` method: RBAC, validation, approvals, audit, metrics. MCP servers enforce this independently of the agent.
4. **Application layer** — Entra ID authentication, upload validation, rate limits (front door / APIM), formula-injection protection, PII-free logs.

## Transparency and traceability

* Every answer ends with an AI-generated disclosure.
* Match results carry a component breakdown, matched / missing skills and a plain-language explanation; the tool adds "decision support only".
* `correlation_id` links the chat turn, tool calls, audit entries and logs.
* `extraction_method` and `extraction_confidence` are stored on every candidate row; low-confidence extractions are flagged.

## Validating AI output before production use

* Extraction: LLM output is grounding-checked against the source text and schema-validated (pydantic).
* Matching: deterministic and reproducible (`test_scores_are_deterministic_and_bounded`).
* Candidate decisions (status changes) are made by a person; bulk changes and deletions need an approver.
* Release gate: `eval/run_eval.py` must pass all thresholds (see [EVALUATION.md](EVALUATION.md)).

## Microsoft security guidance applied

* No secrets in code: env / Key Vault; prefer managed identity and Entra ID auth for Azure OpenAI (`DefaultAzureCredential`).
* Least-privilege Graph permissions (`Sites.Selected` instead of tenant-wide `Files.ReadWrite.All`).
* TLS only (Teams webhook must be `https`).
* Input validation on every boundary; output encoding (HTML-escaped Graph messages).
* Logs exclude PII and tokens; audit is append-only and tamper-evident.
