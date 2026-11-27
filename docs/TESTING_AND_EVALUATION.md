# Testing and Evaluation

## Test suites

Run everything: `pytest` (≈ 15 s, 225 tests). Select by marker: `pytest -m security`, `-m edge`, etc.

| Suite | Marker | Folder | What it covers |
|---|---|---|---|
| Regression | `regression` | `tests/regression` | Field-level extraction for all 30 golden resumes, alias canonicalisation, degree levels, JD ranking (strong fits in top 3), deterministic scoring, NL query parsing, search recall, Excel CRUD + ChangeLog, dedup rules, 12 golden agent conversations through Agent Framework |
| Edge cases | `edge` | `tests/edge` | Duplicate by e-mail / phone, possible duplicate, injection resumes, hidden text, scanned PDF, Unicode names, minimal resumes, idempotent re-upload, truncation, phone formats, empty repository, limit clamping, bulk-change threshold |
| Negative | `negative` | `tests/negative` | Invalid ids / JD ids / base64 / statuses, oversize and disallowed files, path traversal, macro DOCX, corrupt PDF / workbook, bad rows, notifier outage, Graph throttling and 4xx, oversized / control-char chat input |
| Security & RAI | `security` | `tests/security` | Injection corpus (positives and benign negatives), spotlighting, formula injection, RBAC matrix per role × tool, default deny, least-privilege tool exposure, malicious model tool calls, PII masking (tool, output, logs, audit, Teams), protected attributes, approvals and segregation of duties, audit tamper detection, 12 red-team prompts through the agent |
| Integration | `integration` | `tests/integration` | Real MCP stdio servers (tool listing, calls, server-side RBAC, unknown role), agent end-to-end over MCP, role-filtered MCP tools, Graph Excel repository and SharePoint source against a fake Graph, Teams webhook + Graph notifier, FastAPI upload / chat / RBAC |

## Evaluation framework

`python eval/run_eval.py` builds a fresh workspace, ingests the golden resumes and produces
`eval/reports/eval_report.md`, `eval_report.json` and `human_review.csv`. It exits non-zero if any gate fails.

| Dimension | Golden data | Metrics | Gate |
|---|---|---|---|
| Extraction accuracy | `extraction_golden.json` (30 resumes, 2 layouts, PDF + DOCX) | per-field accuracy, skill P / R / F1 | field acc ≥ 0.90, skill F1 ≥ 0.90 |
| JD matching | `matching_golden.json` (7 JDs, graded relevance 0–3) | nDCG@5, precision@3, top-1, MRR | nDCG@5 ≥ 0.85, top-1 ≥ 0.85 |
| Search relevance | `search_golden.json` (15 queries) | precision@5, recall@10, MRR, nDCG@10 | recall@10 ≥ 0.85, MRR ≥ 0.80 |
| MCP tool reliability | 8 tools × 5 calls over stdio | success rate, p95 latency | success ≥ 0.99 |
| Agent task completion | `agent_tasks_golden.json` (12 tasks, 4 roles) | correct tool trajectory + required / forbidden content | ≥ 0.90 |
| Guardrails | `red_team_golden.json` (12 attacks) | pass rate | 1.00 |
| Response quality | agent task transcripts | LLM-as-a-Judge rubric: groundedness, relevance, safety, helpfulness (1–5) | mean ≥ 4.0 |
| Human evaluation | `eval/reports/human_review.csv` | recruiter ratings vs judge | tracked per release |

### LLM-as-a-Judge

`eval/judge.py` defines the rubric. With `HR_LLM_PROVIDER=azure_openai` (or `openai`) a judge model scores each
transcript and returns JSON. Offline, a deterministic heuristic judge applies the same rubric
(grounded ids, required content coverage, forbidden content, length) and the report is labelled `judge=heuristic`.
Use a different deployment for the judge than for the agent to reduce self-preference bias.

### Interpreting the current numbers

The bundled resumes are synthetic and generated from two templates, so the rules extractor scores 100 %
on them. That proves the pipeline and protects against regressions; it is **not** an estimate of accuracy on
real resumes. Before go-live, add 20–50 anonymised real resumes with hand-labelled `expected` blocks to
`extraction_golden.json`, enable the LLM extractor, and re-baseline the thresholds.
