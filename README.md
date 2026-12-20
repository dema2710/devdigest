# DevDigest

**Research technology. Understand the arguments. Publish with confidence.**

DevDigest is a multi-agent AI technology research and analysis platform. A single technology question becomes a researched, source-grounded, fact-checked, edited and SEO-ready technical article — and nothing is finalized until a human approves it.

Built with **FastAPI + LangGraph + DeepSeek + SQLite** on the backend and **React + TypeScript + Vite + Tailwind CSS** on the frontend.

> ### Verification status (read this first)
>
> - **97 backend automated tests pass** (`pytest`), including a complete mocked-LLM integration test of the LangGraph workflow, the Fact-checker → Writer revision loop, deterministic claim-presence/citation-mapping/coverage validation, post-Editor fact-check verification, maximum-revision handling, the human approval / request-changes loop, approval gating for human-edited articles, multilingual word counting, provider HTTP mocks, SSE live streaming, persistence across a simulated backend restart, tracing and all REST endpoints.
> - **Frontend type-check and production build pass** (`npm run build`), and every page was exercised in a real headless Chromium browser against the running FastAPI backend with **zero console/page errors**. Screenshots in [`docs/screenshots/`](docs/screenshots) were captured from that running app.
> - **Live keyless web research was exercised** from this machine and retrieved real pages (snapshot saved in [`examples/demo_run/`](examples/demo_run)).
> - **Live DeepSeek execution:** the local SQLite database contains one real live run (`9baed643-f140-48b7-b4f8-7e694b26bcea`, `execution_mode=live`, 3 automatic revisions, approved 2026-12-19) with its trace at `traces/runs/9baed643-f140-48b7-b4f8-7e694b26bcea.jsonl`. That run is also what exposed the original ASCII-only word-count bug on Ukrainian text (fixed; see below). **LangSmith was not called against a real LangSmith account** — mirroring is implemented and tested with a fake `RunTree` only. The repository also includes a **clearly labelled fixture-backed demonstration run** that executes the *real* LangGraph pipeline, SQLite persistence and JSONL tracing with scripted LLM responses; it is never presented as a live DeepSeek run. See [Example Output](#example-output) and [Known Limitations](#known-limitations--what-was-not-verified).

---

## Table of Contents

1. [Project Overview](#project-overview)
2. [Features](#features)
3. [Architecture](#architecture)
4. [Agent Descriptions](#agent-descriptions)
5. [Shared State and LangGraph Workflow](#shared-state-and-langgraph-workflow)
6. [Model and Provider Choices](#model-and-provider-choices)
7. [Web Research Without Extra API Keys](#web-research-without-extra-api-keys)
8. [Observability](#observability)
9. [Repository Structure](#repository-structure)
10. [Installation (Windows PowerShell)](#installation-windows-powershell)
11. [Environment Variables](#environment-variables)
12. [Usage](#usage)
13. [REST API](#rest-api)
14. [Example Output (Demonstration Run)](#example-output)
15. [Testing](#testing)
16. [Screenshots](#screenshots)
17. [Known Limitations / What Was Not Verified](#known-limitations--what-was-not-verified)
18. [Retrospective](#retrospective)

---

## Project Overview

Most AI writing tools turn one prompt into one plausible-sounding article. DevDigest is built around a different premise: a defensible technical article requires **evidence gathering, structured disagreement, source-grounded drafting, independent verification, revision, and human judgment**.

DevDigest coordinates seven specialized AI stages in a real LangGraph state machine, plus one crucial non-AI gate:

1. **Researcher** — plans research questions, queries keyless public sources, retrieves real pages and extracts only quoted, grounded findings.
2. **Critical Analyst** — compares positions, identifies conflicts, evaluates evidence quality, separates facts from opinions and forms conditional conclusions.
3. **Outliner** — turns the corpus and analysis into a thesis-driven outline with source-linked claims.
4. **Writer** — writes the complete Markdown article with numbered inline citations mapped to real sources.
5. **Fact-checker** — extracts factual claims, checks each against the corpus, computes the verification status deterministically, and **sends rejected drafts back to the Writer**.
6. **Editor** — improves clarity, structure and flow while preserving every citation (enforced in code, with a retry and safety fallback).
7. **SEO Agent** — produces honest titles, meta descriptions, keywords, slug, tags and excerpt.
8. **Human approval gate** — a real LangGraph `interrupt()` that pauses the run until a person approves or requests changes.

**Target audience:** software developers, IT students, technology enthusiasts, technical bloggers, and anyone interested in software engineering and AI.

**What makes it more than a text generator**

- Every citation `[n]` maps to a **real retrieved source** numbered `1..N`.
- Research failure is reported honestly; the pipeline never fabricates sources, URLs, dates, quotations or statistics.
- Claim verification statuses (`VERIFIED`, `PARTIALLY_SUPPORTED`, `UNSUPPORTED`, `CONTRADICTED`) are computed from the Fact-checker's report **plus deterministic code guards** (invalid citation numbers, missing citations, unsupported "VERIFIED" claims, mismatched citations).
- The revision loop is implemented in the backend with LangGraph conditional edges and persists every draft, report, execution and event.
- If the maximum revision count is reached without approval, the run continues to editing but is stored and displayed as **unverified** — approval by a human never rewrites the fact-check result.
- The graph checkpoints to SQLite, so a run waiting at the human approval gate survives a backend restart.

---

## Features

### Multi-agent pipeline
- Real `langgraph.graph.StateGraph` with eight nodes: `researcher`, `critical_analysis`, `outliner`, `writer`, `fact_checker`, `editor`, `seo_agent`, `human_approval`.
- Conditional routing: `fact_checker → editor` (approved), `fact_checker → writer` (rejected, revisions remaining), `fact_checker → editor` (maximum revisions reached; stays unverified).
- Human-in-the-loop via LangGraph `interrupt()`: approve resumes to `END`; request-changes routes back to `writer`, then through fact-checking, editing, SEO and back to the gate.
- Maximum 3 automatic fact-check revisions and 3 human revision cycles (configurable), enforced in backend and API.
- **Post-Editor fact-check verification:** after editing an approved draft, the Editor runs the Fact-checker against the edited body. If the edited version fails verification (including newly introduced unsupported claims or missing citations), the workflow keeps the fact-checked draft body instead of publishing the unverified edit, and the outcome is persisted as a `post_edit_fact_check` artifact and execution detail. Drafts that were not approved by the fact-checker remain unverified.
- Every agent is a separate module with its own prompt module, Pydantic structured output schema, validation/sanitizing safety checks, tracing and error handling.
- Word counting is Unicode-aware (Latin, Cyrillic, Greek, CJK, etc.); the old ASCII-only counter that reported a ~1,200-word Ukrainian article as 39 words has been fixed.

### DeepSeek integration
- OpenAI-compatible `POST {LLM_BASE_URL}/chat/completions` with JSON mode (`response_format: json_object`).
- Configurable model, base URL, temperature, max tokens, timeout, HTTP retries with exponential backoff, and parse/validation repair retries.
- Friendly error handling: missing key, rejected key (401/403), rate limit/5xx retries, timeouts, truncated outputs, invalid JSON/schema.
- API keys never logged or stored in SQLite.

### Keyless web research
- Modular provider registry: curated official-documentation discovery, DuckDuckGo metasearch via `ddgs` (optional), Wikipedia API, arXiv API, Stack Exchange API, Hacker News Algolia API, RSS/Atom feeds, and direct page retrieval.
- HTML extraction with BeautifulSoup/lxml: removes navigation/scripts/chrome, extracts title, description, publication date and article text.
- Canonical URL normalization and deduplication (URL + title), domain credibility/type heuristics, per-domain diversity caps, source priority ordering (official docs → academic → engineering → publications → community).
- **Whole-token relevance scoring** (Unicode-aware, conservative inflection matching) instead of substring matching — fixes the false positive where topic term “work” matched “workflow”/“structure” matched “structured” and let an unrelated Real Python data-analysis page into a “bonesmashing” corpus. A second content-level relevance guard runs after fetching, and retrieved sources with no grounded findings are excluded from the corpus (remaining refs are renumbered contiguously).
- Verbatim evidence quotes are validated against the source excerpt with Unicode-aware matching; ungrounded quotes are removed and tracked.
- Final article References contain **only sources actually cited in the article body**; uncited corpus sources remain visible on the Sources tab but are not appended to the article.
- Honest failure (`ResearchUnavailableError`) with diagnostics when nothing usable can be retrieved.
- Adding a paid provider later only requires implementing `SearchProvider.search(...)` and registering it; agents and graph stay unchanged.

### Fact-checking and editing integrity
- Claim-level verification report with counts, citation issues, revision instructions, coverage diagnostics and summary.
- **Deterministic validation alongside the LLM verdict:** every extracted claim is located in the draft (Unicode-aware token matching); claims not present in the draft are marked `UNSUPPORTED` with a `claim_not_in_draft` issue. The report's `cited_source_refs` are compared with the inline citation markers actually attached to the matched draft sentence (`incorrect_citation` on mismatch), claims citing no marker in the draft are flagged, and citation-bearing draft sentences not covered by any extracted claim are reported as `claim_coverage_gap`. Claims beyond the per-pass limit (30) are counted and disclosed in `dropped_claims` and the report summary.
- Deterministic guards downgrade or block untrustworthy "VERIFIED" claims, flag missing/incorrect/unresolvable citations, and compute approval status (any issue blocks approval).
- Editor must preserve all citation markers: the backend compares citation sets before/after, retries once with a correction instruction, and falls back to the fact-checked body if citations are still lost.
- **Post-Editor fact-check:** a verified edited draft is re-checked by the FactChecker (`purpose=post_edit_fact_check`) against the corpus; if the edit is rejected, the fact-checked draft body is kept. The post-edit report is persisted as an artifact and shown in execution details. Unapproved drafts skip post-edit verification and remain unverified.
- Canonical References section is generated by code from the corpus and restricted to cited sources (title, clickable URL, domain, type, date when known).

### Persistence
- SQLite via SQLAlchemy: `research_runs`, `research_sources`, `agent_executions`, `pipeline_events`, `artifacts`, `drafts`, `fact_check_reports`, `approvals`.
- LangGraph `AsyncSqliteSaver` checkpointer in a separate SQLite file.
- Runs orphaned by a backend restart while queued/running are marked failed; runs at `awaiting_approval` remain resumable because graph state is checkpointed.
- Duplicate active-topic submissions return HTTP 409 with the existing run id.

### Real-time web app
- **Dashboard** — stats, recent runs with real statuses/progress/revision counts, article list, engine status, usage overview.
- **New Research** — topic, audience, length, writing style with defaults, suggested topics, pipeline preview, provider/key status and clear error recovery.
- **Pipeline Execution** — live agent cards (name, description, status, duration, attempts, summary), revision-loop visualization, live activity log and run facts driven by real SSE events and persisted execution records.
- **Research Sources** — research questions, contradictions, limitations, search queries, credibility/relevance metadata, clickable original URLs, extracted findings with verbatim quotes.
- **Article Editor** — rendered Markdown with clickable inline citations and reference anchors, table of contents, raw Markdown editing with live preview, save, copy, download `.md`, SEO metadata panel, fact-check summary, references.
- **Fact-check Report** — stat cards, filterable claims with status/citation/supporting refs, citation issues, revision instructions, verification passes, revision history and human decisions.
- **Human Approval** — evidence-based review screen with approve (explicit acknowledgment required for unverified articles and for articles edited after the latest fact-check; the backend also rejects unacknowledged approval with HTTP 409), request-changes feedback, approved state and download.
- Responsive dark SaaS-style UI built with reusable React components; verified at desktop and mobile widths without horizontal overflow.

### Observability
- Always-on local JSONL tracing (`traces/runs/{run_id}.jsonl`) recording nested spans: agent executions, tool calls, LLM calls, human decisions, durations, statuses, errors, inputs/outputs, tags and metadata.
- Optional LangSmith mirroring via the official `RunTree` API when `LANGCHAIN_API_KEY` and `LANGCHAIN_TRACING_V2=true`.
- LangSmith failures never break a run; they are recorded as `langsmith_error` on the local span.
- Local vs LangSmith tracing is explicitly distinguished in every trace record (`provider`, `ls_run_id`, `ls_url`, `langsmith_error`).

### Testing
- 97 pytest tests with mocked DeepSeek HTTP responses (`respx`), mocked provider HTTP transports (`httpx.MockTransport`) and scripted LLM responses — no API keys or network needed.
- Integration tests cover the complete workflow, revision loop, max revisions, approval gate (including acknowledgement gating for edited/unverified articles), request-changes loop, post-Editor fact-check fallback, deterministic fact-check validation, multilingual word counting, failures and SQLite checkpointer survival.

---

## Architecture

```mermaid
flowchart TB
  subgraph Client["Frontend — React + TypeScript + Vite + Tailwind"]
    UI["Dashboard · New Research · Pipeline · Sources · Article · Fact-check · Approval"]
    SSE["EventSource SSE client + REST fetch"]
  end

  subgraph API["FastAPI backend"]
    Routes["REST endpoints + SSE /events"]
    PipeSvc["PipelineService · EventBus · Journal"]
    Runtime["Runtime: Settings · CORS · startup reconciliation"]
  end

  State[("PipelineState — typed shared state, checkpointed after every node")]

  subgraph Graph["LangGraph StateGraph (AsyncSqliteSaver checkpointer)"]
    direction LR
    R["Researcher"] --> CA["Critical Analyst"] --> O["Outliner"] --> W["Writer"] --> FC["Fact-checker"]
    FC -->|approved| E["Editor"]
    FC -->|rejected, revisions left| W
    FC -->|max revisions reached, unverified| E
    E --> SEO["SEO Agent"] --> H{"Human approval gate — interrupt()"}
    H -->|approve| Done(["END — status approved"])
    H -->|request changes| W
  end

  subgraph External["External services"]
    DS["DeepSeek API — OpenAI-compatible JSON mode"]
    Web["Keyless web research: official docs · Wikipedia · arXiv · Stack Exchange · Hacker News · RSS · ddgs · direct fetch"]
  end

  subgraph Persist["SQLite persistence"]
    DB[("research_runs · research_sources · agent_executions · pipeline_events · artifacts · drafts · fact_check_reports · approvals")]
    CP[("LangGraph checkpoints SQLite")]
  end

  subgraph Obs["Observability"]
    Local["Local JSONL traces — always on"]
    LS["LangSmith RunTree mirror — optional"]
  end

  UI --> Routes
  SSE --> Routes
  Routes --> PipeSvc --> Graph
  Graph --- State
  Graph --> CP
  PipeSvc --> DB
  R --> Web
  R -.->|structured JSON| DS
  CA -.->|structured JSON| DS
  O -.->|structured JSON| DS
  W -.->|structured JSON| DS
  FC -.->|structured JSON| DS
  E -.->|structured JSON| DS
  SEO -.->|structured JSON| DS
  Graph -.->|spans| Local
  Graph -.->|optional mirror| LS
```

### Request flow (text view)

```
Browser (React)
  │  POST /api/research
  ▼
FastAPI ──► SQLite run row (queued) ──► PipelineService background task
                                              │
                                              ▼
START → researcher → critical_analysis → outliner → writer → fact_checker
                                                              │
                           ┌──────────────────────────────────┼─────────────────────────────┐
                           │ approved                         │ rejected, rev < max         │ rejected, rev == max
                           ▼                                  ▼                             ▼
                         editor ◄────────────────────────── writer ◄── ...          editor (unverified)
                           │
                           ▼
                       seo_agent → human_approval (interrupt; run = awaiting_approval)
                                        │
                     ┌──────────────────┴──────────────────┐
                     │ approve (POST /approve)             │ request changes (POST /request-changes)
                     ▼                                     ▼
                    END (approved, locked)               writer → fact_checker → editor → seo_agent → human_approval …
```

Every node writes persisted `agent_executions`, artifacts/drafts/reports, run state and `pipeline_events`. The frontend receives those events through SSE (`GET /api/research/{run_id}/events`) and re-reads persisted run state; there are no hardcoded progress indicators.

---

## Agent Descriptions

All prompts live in [`backend/app/prompts/`](backend/app/prompts) and are kept separate from business logic. All structured outputs are validated with Pydantic schemas in [`backend/app/schemas/`](backend/app/schemas).

| # | Agent | Module | Responsibility | Primary output |
|---|-------|--------|----------------|----------------|
| 1 | **Researcher** | `agents/researcher.py` | Plans 3–4 research questions and 4–5 search queries; runs keyless providers; fetches pages; extracts findings only from retrieved excerpts; validates verbatim quotes and source refs. | `ResearchCorpus` (questions, sources, findings, key facts, evidence, contradictions, limitations) |
| — | **Critical Analyst** | `agents/critical_analyst.py` | Steelmans each position; compares conflicts; assesses evidence quality; separates facts, benchmarks, opinions and predictions; produces conditional conclusions (no lazy universal winner). | `CriticalAnalysis` |
| 2 | **Outliner** | `agents/outliner.py` | Builds a thesis-driven, non-generic article outline grounded in the corpus and critical analysis, with per-section claims, source refs and word targets. | `ArticleOutline` |
| 3 | **Writer** | `agents/writer.py` | Writes and revises the full Markdown body with numbered inline citations; supports fact-check revisions and human feedback; preserves draft history. | `current_draft`, `previous_drafts`, `draft_version` |
| 4 | **Fact-checker** | `agents/fact_checker.py` | Extracts significant factual claims; verifies them against the corpus; enforces citation rules; produces revision instructions; can reject and return drafts to the Writer. Genuinely critical by prompt and by deterministic guards. | `FactCheckReport` |
| 5 | **Editor** | `agents/editor.py` | Improves grammar, clarity, transitions, repetition and structure without introducing claims or losing citations; enforces citation preservation in code; checks length tolerance. | `EditorialResult`, final article body + canonical references |
| 6 | **SEO Agent** | `agents/seo_agent.py` | Produces accurate, non-clickbait SEO title, meta description, keywords, slug, tags and excerpt; sanitizes slug/tags in code. | `SEOResult` |
| — | **Human Approval Gate** | `graph/workflow.py` (`human_approval_node`) | Real LangGraph `interrupt()` gate. Approve → approved/locked; Request changes → feedback goes to Writer and the pipeline loops back through fact-check/edit/SEO/gate. | approval record, execution entry, final status |

**Agent design notes**

- **Researcher**: sanitization drops findings with nonexistent source refs and quote-validation checks verbatim evidence against the source excerpt (normalized whitespace/punctuation). If no valid findings remain, it raises instead of producing a hollow corpus.
- **Critical Analyst**: arguments, conflicts, fact/opinion items and conditional conclusions without valid source refs are discarded; the stage fails validation if no grounded positions or conditional conclusions remain.
- **Writer**: removes any accidental top-level H1 or References section supplied by the model; tracks cited and invalid citation refs; revision prompts include the previous draft plus the Fact-checker's concrete instructions or the human reviewer's feedback.
- **Fact-checker guards** (deterministic, in addition to the LLM judgment):
  - Any inline citation number not present in the corpus is an `unresolvable_citation` blocking issue.
  - A factual claim with no citation receives a `missing_citation` issue and cannot remain `VERIFIED`.
  - A claim marked `VERIFIED` with no mapped supporting source is downgraded to `PARTIALLY_SUPPORTED`.
  - A `VERIFIED` claim whose cited source(s) do not overlap its supporting source(s) receives `incorrect_citation` and is downgraded.
  - Counts, overall status and approval are recomputed from the sanitized claims and citation issues. Approval requires ≥1 claim, zero `UNSUPPORTED`, zero `CONTRADICTED`, and zero citation issues.
- **Editor**: compares citation markers before/after editing. If any are lost, it retries once with an explicit correction; if still lost, it keeps the fact-checked draft body and records the safety fallback in editorial notes.

---

## Shared State and LangGraph Workflow

The central typed state is `PipelineState` in [`backend/app/graph/state.py`](backend/app/graph/state.py):

```python
run_id, user_topic, target_audience, target_word_count, writing_style,
max_revisions, max_human_revisions,
research_corpus, research_questions, critical_analysis, outline,
current_draft, previous_drafts, draft_version,
fact_check_report, fact_check_history,
revision_count, human_revision_count, human_feedback,
editor_notes, edited_article, seo_metadata, final_article,
approval_status, pipeline_status, failed_agent, error, execution_metadata
```

**Routing rules** (`backend/app/graph/workflow.py`)

- `route_after_fact_check(state)`
  - `report.approved == True` → `editor`
  - rejected and `revision_count < max_revisions` → `writer`
  - rejected and `revision_count >= max_revisions` → `editor` (article remains unverified)
- `route_after_human_approval(state)`
  - `approved` → `END`
  - `changes_requested` and `human_revision_count <= max_human_revisions` → `writer`
  - otherwise → `END`

**Revision counting**

- `revision_count` counts automatic fact-check → Writer revisions within the current cycle (0..`max_revisions`, default 3).
- `human_feedback` triggers a human revision: the gate increments `human_revision_count`, the Writer resets `revision_count` to 0 for the new cycle, and the revised draft is fact-checked, edited, SEO-processed and returned to the gate.
- When the automatic maximum is reached, the workflow emits `max_revisions_reached`, continues to Editor/SEO/Human Approval, and leaves `fact_check_approved=false`, `fact_check_status="requires_revision"` in the run record. The UI shows the article as **unverified**; the human approval page requires an explicit acknowledgment checkbox before allowing approval, and approval does not change the fact-check status.
- **Post-Editor fact-check (within the Editor node):** when the pre-editor draft was approved, the Editor passes the edited body to the real FactChecker (`purpose=post_edit_fact_check`). If that report is approved, the edited body becomes the final article and the report is stored as the `post_edit_fact_check` artifact. If it is rejected (for example, the edit introduced an unsupported claim), the Editor discards the edited body and uses the fact-checked draft body instead; the rejection is recorded in execution details, editor notes and the artifact. When the pre-editor draft was not approved, post-edit verification is skipped and the article remains unverified.

**Human approval gate**

- `human_approval_node` calls `ensure_approval_gate(...)` once per cycle, emits `approval_required` / `run_awaiting_approval`, then calls LangGraph `interrupt(payload)`.
- `POST /approve` resumes with `Command(resume={"decision": "approve", ...})`; `POST /request-changes` resumes with feedback in a background task.
- `POST /approve` accepts an optional JSON body `{"acknowledge_unverified": true}`. Approval returns HTTP 409 without it when the final article was edited manually after the latest fact-check, the latest fact-check did not approve the draft, no fact-check report exists, or the report refers to a different draft version. The UI sends the acknowledgement from its confirmation checkbox.
- Decisions atomically claim the run (`awaiting_approval → running`) so duplicate decisions are rejected.
- LangGraph checkpoints to `backend/data/checkpoints.sqlite`; an integration test closes the runtime, builds a fresh runtime against the same SQLite files, and successfully approves the waiting run without re-running any LLM call.

**Failure semantics**

- Any agent exception marks its `agent_executions` row `failed`, marks the run `failed` with a user-facing error, emits `agent_failed` + `run_failed`, records an error span in the trace and re-raises. Downstream agents never run and the UI never displays the failed agent as completed.
- Research failure (no usable sources/pages) is a first-class failure; no corpus, draft or citations are fabricated.
- On backend startup, runs stuck in `queued`/`running` from a previous process are marked failed; `awaiting_approval` runs are preserved.

---

## Model and Provider Choices

### DeepSeek (OpenAI-compatible API)

All seven LLM stages use one configurable DeepSeek integration in [`backend/app/llm/client.py`](backend/app/llm/client.py):

- Base URL default `https://api.deepseek.com` → `POST /chat/completions` (OpenAI-compatible).
- Model default `deepseek-chat`; configurable via `LLM_MODEL`.
- `response_format={"type": "json_object"}` plus schemas described in each system prompt.
- `DEEPSEEK_API_KEY` is the only mandatory credential.
- Request behavior: configurable timeout, up to `LLM_MAX_RETRIES` HTTP attempts on 408/409/425/429/5xx/timeouts/transport errors with exponential backoff and `Retry-After` support, non-retryable 401/403 surfaced as configuration errors without leaking the key, and up to `LLM_PARSE_RETRIES` parse/validation attempts where the second attempt tells the model exactly why the previous JSON failed.
- Structured outputs are Pydantic models; malformed or truncated responses raise clear errors rather than silently continuing.

**Why DeepSeek?** The assignment requires one affordable key, a strong JSON-mode instruction follower for multi-stage structured outputs, and an OpenAI-compatible interface. Keeping the client OpenAI-compatible also means the provider can be swapped via `LLM_BASE_URL`/`LLM_MODEL` without changing agents.

### Why LangGraph instead of n8n?

- **Typed shared state and code-first control flow.** DevDigest needs a rich `PipelineState` (corpus, drafts, history, reports, counters, approval status) passed between nodes with deterministic conditional routing. LangGraph expresses this directly in Python with a typed state and testable routing functions; n8n workflows are JSON graphs optimized for integrations, and complex state transformations/conditional loops become custom-code nodes and external data stores.
- **Real human-in-the-loop interrupts + checkpointing.** LangGraph's `interrupt()` and `AsyncSqliteSaver` let the workflow literally pause mid-graph and resume after a backend restart using the same state. Recreating durable wait/resume semantics in n8n requires its own execution store and external callbacks.
- **Testability.** Nodes are thin wrappers around plain async agent classes; the entire graph runs in pytest with a scripted LLM and in-memory checkpointer. There is no external workflow server to launch.
- **Observability.** Spans (agent → tool/LLM) are recorded consistently around nodes and LangSmith's `RunTree` mirrors them natively when configured.
- **No extra infrastructure.** LangGraph runs in-process inside FastAPI; n8n would add another service, database and deployment surface for a local university project.

### Observability approach

See [Observability](#observability). In short: local JSONL tracing is always on so the platform works with zero extra accounts; LangSmith mirroring is optional and layered on top using the same spans.

---

## Web Research Without Extra API Keys

`backend/app/services/research/` is modular so the Researcher never depends on a specific search vendor:

| Component | File | Notes |
|-----------|------|-------|
| Provider interface | `providers.py` (`SearchProvider`) | Implement `async search(query, max_results) -> list[SearchResult]`. |
| Official documentation discovery | `OfficialDocsProvider` | Curated index of real documentation URLs for 14 common technologies (FastAPI, Django, Flask, Python, Go, Rust, PostgreSQL, MongoDB, React, Node.js, TypeScript, Docker, Kubernetes, Redis). Pages are fetched live; 404/blocked pages are dropped. |
| DuckDuckGo metasearch | `DuckDuckGoProvider` | Uses `ddgs` across configurable backends (`auto,google,bing,yahoo,duckduckgo`). Public backends are rate-limited intermittently; failures are isolated and reported. Relative redirect URLs are discarded. |
| Wikipedia | `WikipediaProvider` | Public MediaWiki search API with a descriptive User-Agent accepted by Wikimedia. |
| arXiv | `ArxivProvider` | Public Atom API search for academic papers. |
| Stack Exchange | `StackExchangeProvider` | Public Stack Overflow search API. |
| Hacker News | `HackerNewsProvider` | Public Algolia API for community discussions. |
| RSS / Atom | `RSSProvider` | Fetches curated feeds once per run and matches topic terms. |
| Composite search | `CompositeSearchProvider` | Concurrent queries × providers, per-call timeouts, failure isolation and diagnostics. Paid providers (Tavily, SerpAPI, Brave, …) can simply be added to `build_providers`. |
| Page fetcher/parser | `fetcher.py` | Streams up to 2.5 MB, checks content type, follows redirects, detects HTML case-insensitively, strips navigation/scripts/footers/sidebars, extracts title/description/date/text via BeautifulSoup + lxml, rejects JS-only/too-short pages. |
| Orchestration | `service.py` | Dedup by canonical URL (tracking params removed, `www.` normalized, query sorted) and normalized title, whole-token Unicode-aware relevance scoring, post-fetch content relevance guard, exclusion of zero-finding sources, credibility classification, ranking, per-domain cap, selection, retries isolation, priority ordering and citation numbering. |

**Source credibility/type** is estimated from a curated domain map (`credibility.py`): official docs, academic, engineering blogs, technology publications, community and reference sources. Scores are shown in the Sources page with the reason (type/score). This metadata only ranks and classifies real pages — it never creates content.

**What the live smoke test showed (2026-12-19)** — see [`examples/demo_run/research_sources.json`](examples/demo_run/research_sources.json):

- Official docs discovery + fetch worked for `fastapi.tiangolo.com` and `docs.djangoproject.com` (Django 6.1 docs).
- `ddgs` succeeded intermittently (25 raw results on the successful run) and failed entirely on some runs; the pipeline continued using other providers.
- `realpython.com`, `medium.com` and `stackoverflow.com` returned HTTP 403 to direct page fetches; those candidates were skipped and reported in diagnostics.
- Wikipedia initially returned 429/403 with browser-like bot UA; a descriptive client User-Agent resolved it.
- A bug where uppercase `<!DOCTYPE html>` pages were treated as plain text was caught by the live smoke test, fixed (content-type + case-insensitive HTML detection) and covered by a regression test.

**Audit follow-up (2026-12-20):** the persisted live DeepSeek run (`9baed643…`, topic about bonesmashing) exposed two real defects that are now fixed and regression-tested: (1) substring-based relevance scoring let an unrelated Real Python data-analysis course into the corpus (its “structured workflow” matched topic terms “structure”/“work”), and it was still listed in the final References; (2) the ASCII-only word counter reported the ~1,200-word Ukrainian article as 39 words. Relevance is now token-based with a post-fetch content guard, zero-finding sources are excluded from the corpus, References include only cited sources, and word counting is Unicode-aware. Existing stored rows were not rewritten by the fix; new runs use the corrected logic.

No paid search keys, no scraping bypasses and no fabricated fallbacks are used.

---

## Observability

### Local tracing (default, always on)

Every run writes JSON Lines to `traces/runs/{run_id}.jsonl` regardless of LangSmith configuration. Example record fields:

```json
{
  "id": "span uuid",
  "trace_id": "run uuid",
  "parent_id": "parent span uuid or null",
  "name": "agent:fact_checker | llm:fact_check | tool:web_research | human_approval:decision",
  "run_type": "chain | llm | tool",
  "provider": "local | langsmith+local",
  "start_time": "ISO-8601 UTC",
  "end_time": "ISO-8601 UTC",
  "duration_ms": 19,
  "status": "success | error",
  "error": null,
  "inputs": { "...": "..." },
  "outputs": { "...": "..." },
  "tags": ["devdigest", "fact_checker"],
  "metadata": { "agent": "fact_checker", "attempt": 2 },
  "ls_run_id": null,
  "ls_url": null,
  "langsmith_error": null
}
```

- Spans are nested via context variables: `agent:*` → `tool:web_research` / `llm:*`; `human_approval:decision` is recorded when a decision is resumed.
- Agent/LLM errors are recorded with `status: "error"` and the error message. `llm:*` spans include parsed structured outputs, usage, model, attempts and latency.
- Logs are written with an async lock per file.

### Optional LangSmith mirroring

Set in `.env`:

```env
LANGCHAIN_API_KEY=lsv2_...
LANGCHAIN_TRACING_V2=true
LANGCHAIN_PROJECT=devdigest
LANGCHAIN_ENDPOINT=https://api.smith.langchain.com
```

When enabled, each span additionally creates a LangSmith `RunTree` run (child of the current span's `RunTree` when nested), calls `post()` at start and `end()` + `patch()` at completion. The local record then has `provider: "langsmith+local"`, `ls_run_id`, and `ls_url` (from `RunTree.get_url()`). If posting/patching fails, the failure is stored in `langsmith_error`, the span still completes, and the pipeline is unaffected. Without `LANGCHAIN_API_KEY`/`LANGCHAIN_TRACING_V2`, no LangSmith client is created.

**What was verified**

- Local tracing is verified by unit tests, integration tests and real demo runs. The example files are real local traces:
  - [`traces/example_run.jsonl`](traces/example_run.jsonl) — 20 spans from demo run `2be6a7a9…` (fixture-backed) up to the human approval gate. Includes two `agent:writer`/`llm:write_article` spans, two `agent:fact_checker`/`llm:fact_check` spans, `tool:web_research`, Editor and SEO spans.
  - [`traces/example_run_approved.jsonl`](traces/example_run_approved.jsonl) — 21 spans from demo run `234847f3…` after a real approval resume, including `human_approval:decision` (`status: success`, output `{"status": "approved", "next_route": "END"}`).
- **These traces are local JSONL, not LangSmith traces.** LLM spans in the demo traces are marked `scripted: true` / `model: "fixture-demo … NOT DeepSeek"` and have `duration_ms: 0` because they replay fixture responses instantly. Real agent spans show real orchestration durations (e.g. `agent:researcher` 44 ms, `agent:fact_checker` 6 ms in run `2be6a7a9…`).
- LangSmith mirroring code paths are covered by a unit test using a fake `RunTree` and by a failure-resilience test (LangSmith client raising). **No live LangSmith API call was made** because no LangSmith key/account was configured.

Example real span sequence from `traces/example_run.jsonl`:

| Span | Type | Duration | Notes |
|------|------|----------|-------|
| `llm:research_plan` | llm | 0 ms | scripted fixture; parent = `agent:researcher` |
| `tool:web_research` | tool | 8 ms | cached live snapshot replay; parent = `agent:researcher` |
| `agent:researcher` | chain | 44 ms | 6 sources, 25 findings, 24 verified verbatim quotes |
| `agent:critical_analysis` | chain | 7 ms | 3 positions, 3 conflicts, 4 conditional conclusions |
| `agent:outliner` | chain | 7 ms | 4 sections, 1500-word target |
| `agent:writer` (attempt 1) | chain | 8 ms | draft v1 (1129 words) |
| `agent:fact_checker` (attempt 1) | chain | 6 ms | rejected: 3 verified / 1 partial / 1 unsupported / 2 contradicted / 2 citation issues; `next_route=writer` |
| `agent:writer` (attempt 2) | chain | 9 ms | draft v2 revised after fact-check |
| `agent:fact_checker` (attempt 2) | chain | 6 ms | approved: 16/16 verified; `next_route=editor` |
| `agent:editor` | chain | 7 ms | 1513 words, citations preserved |
| `agent:seo_agent` | chain | 5 ms | slug `fastapi-vs-django-python-backend-framework` |

---

## Repository Structure

```
DevDigest/
├── backend/
│   ├── app/
│   │   ├── agents/            # researcher, critical_analyst, outliner, writer, fact_checker, editor, seo_agent, base
│   │   ├── api/               # deps.py, routes.py (REST + SSE)
│   │   ├── core/              # config.py, agents.py (metadata/weights), text.py (citations, counting, URLs)
│   │   ├── database/          # models.py (SQLAlchemy), session.py
│   │   ├── graph/             # state.py (PipelineState), workflow.py (LangGraph wiring + human gate)
│   │   ├── llm/               # client.py (DeepSeek OpenAI-compatible client)
│   │   ├── prompts/           # researcher, critical_analyst, outliner, writer, fact_checker, editor, seo_agent
│   │   ├── schemas/           # research, analysis, outline, article, factcheck, seo, api
│   │   ├── services/          # pipeline.py, journal.py, events.py, tracing.py, read_models.py, article.py
│   │   │   └── research/      # types.py, providers.py, fetcher.py, credibility.py, service.py
│   │   ├── main.py            # FastAPI app factory + lifespan
│   │   └── runtime.py         # runtime container builder (DB, checkpointer, tracer, pipeline)
│   ├── scripts/
│   │   ├── fixture_llm.py     # demo-only fixture LLM (never wired into production app)
│   │   └── seed_demo.py       # seeds the labelled fixture-backed demo run + example files/trace
│   ├── tests/                 # 97 tests (fakes.py, test_agents, test_research, test_providers, test_text, test_fact_check, test_workflow, test_api, test_llm_client, test_tracing)
│   ├── data/                  # SQLite DB + LangGraph checkpoints (gitignored; created at runtime)
│   ├── requirements.txt
│   ├── pytest.ini
│   ├── Dockerfile
│   └── .dockerignore
├── frontend/
│   ├── src/
│   │   ├── components/        # AppShell, Toast, MarkdownArticle, StatusBadge, AgentIcon
│   │   ├── pages/             # Dashboard, NewResearch, RunLayout, Pipeline, Sources, Article, FactCheck, Approval, NotFound
│   │   ├── hooks/             # useRun, useRunEvents (SSE), useRunOutlet
│   │   ├── services/api.ts    # typed REST client + ApiError
│   │   ├── lib/               # format.ts, markdown.ts (TOC/slug + citation plugins)
│   │   ├── types/index.ts
│   │   ├── App.tsx, main.tsx, index.css
│   ├── package.json, package-lock.json, vite.config.ts, tailwind.config.js, tsconfig.json
│   └── Dockerfile, .dockerignore
├── examples/
│   ├── fastapi_vs_django.md          # final example article (fixture-backed demo; real sources)
│   └── demo_run/
│       ├── research_sources.json     # raw live keyless retrieval snapshot (7 selected sources)
│       ├── demo_sources.json         # curated snapshot used by demo (6 real sources; Wikipedia reference dropped, renumbered)
│       ├── research_plan.json, extraction.json, critical_analysis.json, outline.json
│       ├── initial_draft.md, revised_draft.md, edited_draft.md
│       ├── fact_check_1_rejected.json, fact_check_2_approved.json
│       ├── editorial.json, seo.json
│       ├── run_bundle.json           # complete example run (all artifacts + event summary)
│       └── run_meta.json             # metadata for the currently seeded demo run
├── traces/
│   ├── example_run.jsonl             # real local trace to the approval gate (20 spans)
│   └── example_run_approved.jsonl    # real local trace including human_approval:decision (21 spans)
├── docs/screenshots/                 # real browser screenshots (desktop + mobile)
├── README.md
├── .env.example
├── .gitignore
└── docker-compose.yml                # optional; local execution does not require Docker
```

---

## Installation (Windows PowerShell)

**Prerequisites**

- Windows 10/11 with PowerShell
- Python **3.11+** (this build was developed and tested on Python **3.13.1**)
- Node.js **20+** and npm (tested on Node **22.17.0**, npm **10.9.2**)
- Internet access for web research and DeepSeek API calls
- Only one API key: **DeepSeek** (`DEEPSEEK_API_KEY`)

All commands below are PowerShell. The project path in this build is `C:\Users\demch\PycharmProjects\DevDigest`; replace it with your clone path if different.

### 1. Backend virtual environment and dependencies

```powershell
Set-Location C:\Users\demch\PycharmProjects\DevDigest
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

> If `python` is not on PATH, use `py -3.13 -m venv .venv`. Activating the venv is optional; the commands call `.venv\Scripts\python.exe` directly, which avoids PowerShell execution-policy issues.

### 2. Frontend dependencies

```powershell
Set-Location C:\Users\demch\PycharmProjects\DevDigest\frontend
npm install
Set-Location C:\Users\demch\PycharmProjects\DevDigest
```

### 3. Environment configuration

```powershell
Set-Location C:\Users\demch\PycharmProjects\DevDigest
Copy-Item .env.example .env
notepad .env
```

Set `DEEPSEEK_API_KEY=sk-...` in `.env` and save. Leave `LANGCHAIN_API_KEY` empty unless you want LangSmith tracing. Every other setting has a working default. Do **not** commit `.env` (it is gitignored).

### 4. Database initialization (and optional demo data)

Tables are created automatically on backend startup (`Base.metadata.create_all`). To initialize them explicitly:

```powershell
Set-Location C:\Users\demch\PycharmProjects\DevDigest\backend
..\.venv\Scripts\python.exe -c "from app.database.session import init_db; init_db()"
```

Optional: seed the clearly labelled, fixture-backed demonstration run (so the dashboard is populated even without an API key). Run this **before** starting the backend, or stop the backend first:

```powershell
Set-Location C:\Users\demch\PycharmProjects\DevDigest\backend
..\.venv\Scripts\python.exe scripts\seed_demo.py
```

This creates `backend/data/devdigest.db`, `backend/data/checkpoints.sqlite`, the demo run awaiting approval, [`examples/fastapi_vs_django.md`](examples/fastapi_vs_django.md), the demo bundle and the example trace files. Re-running the script replaces only `is_demo=true` runs and leaves live runs untouched.

### 5. Start the backend (terminal 1)

```powershell
Set-Location C:\Users\demch\PycharmProjects\DevDigest\backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- API: <http://127.0.0.1:8000>
- Interactive OpenAPI docs: <http://127.0.0.1:8000/docs>
- Health check: <http://127.0.0.1:8000/api/health>

### 6. Start the frontend (terminal 2)

```powershell
Set-Location C:\Users\demch\PycharmProjects\DevDigest\frontend
npm run dev -- --host=127.0.0.1 --port=5173
```

Open <http://127.0.0.1:5173>. Vite proxies `/api` (including SSE streams) to `http://127.0.0.1:8000`.

> If your npm/PowerShell combination mishandles forwarded flags, run Vite directly: `npx vite --host=127.0.0.1 --port=5173`.

### Optional: production build of the frontend

```powershell
Set-Location C:\Users\demch\PycharmProjects\DevDigest\frontend
npm run build
npm run preview -- --host=127.0.0.1 --port=4173
```

Note: `vite preview` does not proxy `/api` by default; use the dev server or a reverse proxy for local full-stack use.

### Optional: Docker Compose (not required)

`docker-compose.yml` and Dockerfiles are provided for convenience (`docker compose up --build`, then open <http://localhost:5173>). Local execution on Windows does **not** require Docker. During the 2026-12-20 verification the compose file passed `docker compose config`, the images were built, and both `devdigest-backend-1` (`Up (healthy)`, `0.0.0.0:8000->8000/tcp`) and `devdigest-frontend-1` (`0.0.0.0:5173->5173/tcp`) were running and serving the app and proxied `/api`. The frontend container runs the Vite dev server (not a production build), which is fine for local/assignment use. If you also start a local Uvicorn on port 8000 while the compose stack is running, the port will conflict because both are configured for 8000 — stop the stack first or change one port consistently.

---

## Environment Variables

Complete template: [`.env.example`](.env.example). Only `DEEPSEEK_API_KEY` is mandatory.

| Variable | Required | Default | Purpose |
|----------|----------|---------|---------|
| `DEEPSEEK_API_KEY` | **Yes** (for live runs) | — | DeepSeek API key. Without it, `POST /api/research` returns a clear 503; dashboard/demo run still work. |
| `LLM_BASE_URL` | No | `https://api.deepseek.com` | OpenAI-compatible base URL; client posts to `/chat/completions`. |
| `LLM_MODEL` | No | `deepseek-chat` | Model used by every agent. |
| `LLM_TEMPERATURE` | No | `0.3` | Default sampling temperature. |
| `LLM_MAX_TOKENS` | No | `8000` | Max completion tokens (Writer needs headroom for full drafts). |
| `LLM_TIMEOUT_SECONDS` | No | `180` | Per-request HTTP timeout. |
| `LLM_MAX_RETRIES` | No | `3` | Transient HTTP retry attempts (429/5xx/timeouts). |
| `LLM_PARSE_RETRIES` | No | `2` | JSON parse/validation attempts with correction feedback. |
| `LLM_RETRY_BACKOFF_SECONDS` | No | `1.5` | Base exponential backoff. |
| `MAX_REVISIONS` | No | `3` | Max automatic fact-check → Writer revisions. |
| `MAX_HUMAN_REVISIONS` | No | `3` | Max human request-changes cycles per run. |
| `RESEARCH_MAX_SOURCES` | No | `10` | Max sources in corpus. |
| `RESEARCH_MAX_QUERIES` | No | `5` | Max search queries from planning. |
| `RESEARCH_MAX_FETCH_CANDIDATES` | No | `16` | Candidate pages fetched per run. |
| `RESEARCH_FETCH_TIMEOUT_SECONDS` | No | `20` | Per-page fetch timeout. |
| `RESEARCH_SEARCH_TIMEOUT_SECONDS` | No | `20` | Per-provider search timeout. |
| `RESEARCH_MAX_CHARS_PER_SOURCE` | No | `6000` | Excerpt length passed to agents. |
| `RESEARCH_RESULTS_PER_QUERY` | No | `5` | Results requested per provider/query. |
| `RESEARCH_ENABLE_DDGS` / `RESEARCH_ENABLE_WIKIPEDIA` / `RESEARCH_ENABLE_ARXIV` / `RESEARCH_ENABLE_STACKEXCHANGE` / `RESEARCH_ENABLE_HACKERNEWS` / `RESEARCH_ENABLE_OFFICIAL_DOCS` / `RESEARCH_ENABLE_RSS` | No | `true` | Toggle individual keyless providers. |
| `RESEARCH_DDGS_BACKENDS` | No | `auto,google,bing,yahoo,duckduckgo` | Backend order attempted by `ddgs`. |
| `RESEARCH_RSS_FEEDS` | No | Real Python, GitHub Blog, InfoQ, Python Insider | Comma-separated RSS/Atom feeds. |
| `RESEARCH_USER_AGENT` | No | Browser-like DevDigest UA | Sent on search/fetch requests (Wikipedia uses a descriptive client UA). |
| `LANGCHAIN_API_KEY` | No | empty | Enables optional LangSmith mirroring. |
| `LANGCHAIN_TRACING_V2` | No | `false` | Must be `true` (with key) to send spans to LangSmith. |
| `LANGCHAIN_PROJECT` | No | `devdigest` | LangSmith project name. |
| `LANGCHAIN_ENDPOINT` | No | `https://api.smith.langchain.com` | LangSmith API endpoint. |
| `CORS_ORIGINS` | No | `http://localhost:5173,http://127.0.0.1:5173` | Allowed browser origins. |
| `DATABASE_URL` | No | `sqlite:///backend/data/devdigest.db` | SQLAlchemy URL (absolute `sqlite:///C:/...` recommended if overridden). |
| `CHECKPOINT_DB_PATH` | No | `backend/data/checkpoints.sqlite` | LangGraph checkpoint SQLite path. |
| `TRACES_DIR` | No | `<repo>/traces` | Local trace directory. |

The backend reads `.env` from the project root and, if present, `backend/.env`. Existing process environment variables take precedence.

---

## Usage

### Generate an article (live run)

1. Start backend and frontend (see [Installation](#installation-windows-powershell)). Ensure `.env` contains a valid `DEEPSEEK_API_KEY`; the sidebar shows **Key: configured** and the New Research button enables.
2. Open **New Research** and fill in:
   - **Topic / question** (10–500 chars), e.g. *Is FastAPI better than Django for building modern APIs?* — or click a suggestion.
   - **Target audience** (default `Software developers`).
   - **Desired length** (800 / 1200 / 1500 / 2000 / 2500 words; default 1500).
   - **Writing style** (default `Professional and analytical`).
3. Click **Start Research**. The run is created and you are taken to the **Pipeline** tab.
4. Watch real progress:
   - Agent cards show Waiting / Running / Completed / Failed / Needs revision / Awaiting your review, with attempts, durations and summaries.
   - The **Conditional revision loop** panel and **Live activity** log show rejections (`revision_requested`), writer retries and the final fact-check result. If the Fact-checker rejects, the Writer automatically revises (up to `MAX_REVISIONS`). If the maximum is reached, the run proceeds to editing but stays **unverified**.
   - The Sources, Article and Fact-check tabs populate as their stages complete.
5. When the pipeline reaches **Awaiting approval**, the run pauses at the LangGraph `interrupt()` gate. Review:
   - **Sources** — real URLs, domains, credibility/relevance, findings and verified quotes.
   - **Article** — rendered article, clickable citations, references, SEO metadata, fact-check summary. You can **Edit Markdown**, **Copy**, or **Download .md**. Saving edits marks the article as human-edited; the fact-check summary then warns that manual edits are not covered by the automated check.
   - **Fact-check** — claims with statuses, citation issues, revision instructions, verification passes, draft revision history and human decisions.
   - **Approval** — final decision screen.
6. Decide:
   - **Approve Article** → run status becomes `approved`; the article is locked; `run_completed` is emitted; fact-check status is preserved (if the article was unverified, approval requires an explicit acknowledgment checkbox and it remains marked unverified).
   - **Request changes** (feedback ≥ 5 characters) → feedback is recorded, the Writer revises, and the revised draft is fact-checked, edited, given SEO metadata and returned to the approval gate (up to `MAX_HUMAN_REVISIONS`).
7. Download the approved article from the Article tab or `GET /api/research/{run_id}/export`.

### Inspect the demo run without an API key

If you ran `scripts/seed_demo.py`, the dashboard shows a **Demo data** run in `Awaiting approval` state. Every page works; approving it exercises the real graph resume and status change. The UI displays a persistent banner stating that the run uses fixture-backed LLM responses and cached real research — it is never represented as a live DeepSeek run.

### Robustness behaviors to know

- **Duplicate submission**: starting a run with the same normalized topic while one is queued/running/awaiting approval returns HTTP 409 with the existing run id; the New Research page offers to open the existing run.
- **Missing key**: `POST /api/research` returns HTTP 503 explaining that `DEEPSEEK_API_KEY` is needed; no partial run is created.
- **Agent/API failure**: the failed agent is marked `failed`, the run becomes `failed`, an error banner appears with the message and the failed agent card shows the error. A failed run can never look completed.
- **Research unavailable**: the run fails in the Researcher with diagnostics; no sources, drafts or citations are generated.
- **Backend restart**: queued/running runs are marked failed; runs awaiting approval remain resumable.

---

## REST API

Base URL: `http://127.0.0.1:8000`. Interactive docs: `/docs`. All request/response bodies are validated with Pydantic; errors use standard HTTP status codes with `{"detail": ...}`.

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/health` | App/provider/tracing status (`llm_configured`, `llm_model`, `tracing_mode`, `max_revisions`, …). |
| `POST` | `/api/research` | Start a run. Body: `{topic, target_audience, target_word_count, writing_style}`. `201` on success, `422` validation, `409` duplicate active topic (header `X-Existing-Run-Id`), `503` missing DeepSeek key. |
| `GET` | `/api/research` | List runs (`?status=&limit=`). Returns `{runs, total}` with summaries. |
| `GET` | `/api/research/{run_id}` | Full run detail: summary + 8 agent cards + pending approval info. |
| `GET` | `/api/research/{run_id}/status` | Lightweight persisted pipeline status, progress, agent statuses, pending approval. |
| `GET` | `/api/research/{run_id}/events` | Server-Sent Events stream of persisted events. Supports `Last-Event-ID`, `after_id`, and `follow=false` for a finite backlog. |
| `GET` | `/api/research/{run_id}/sources` | Research corpus: sources, findings, questions, key facts, contradictions, limitations, diagnostics, queries. |
| `GET` | `/api/research/{run_id}/article` | Current final article (title, Markdown with references, word count, SEO, fact-check summary, references, citations used). `404` until generated. |
| `PUT` | `/api/research/{run_id}/article` | Save human Markdown edits while `awaiting_approval`. Marks article human-edited; `409` otherwise (approved articles are locked). |
| `GET` | `/api/research/{run_id}/fact-check` | Latest report, all verification passes, draft revision history, human approval history. |
| `GET` | `/api/research/{run_id}/seo` | SEO metadata (`404` until generated). |
| `POST` | `/api/research/{run_id}/approve` | Resume the interrupted graph with `approve`; returns `approved` status. Optional body `{"acknowledge_unverified": true}` is required (else `409`) when the article was edited after the latest fact-check, the latest fact-check did not approve, no report exists, or the report is for a different draft. `409` unless awaiting approval. |
| `POST` | `/api/research/{run_id}/request-changes` | Body `{feedback}` (5–3000 chars). Resumes the graph back to the Writer in the background. `409` unless awaiting approval or if max human revisions reached. |
| `GET` | `/api/research/{run_id}/export` | Download Markdown (`text/markdown`, `Content-Disposition: attachment`). |

**Event types** (`type` field in SSE/events table): `run_started`, `run_resumed`, `agent_started`, `agent_progress`, `agent_completed`, `agent_failed`, `revision_requested` (from `fact_checker` or `human_approval`), `max_revisions_reached`, `fact_check_completed`, `approval_required`, `run_awaiting_approval`, `approval_recorded`, `article_edited`, `run_completed`, `run_failed`.

**Agent statuses**: `waiting`, `running`, `completed`, `failed`, `needs_revision`, `awaiting_approval`. **Run statuses**: `queued`, `running`, `awaiting_approval`, `approved`, `failed`.

---

## Example Output

> **Demonstration data notice.** The included example run is **fixture-backed**. It was created when no `DEEPSEEK_API_KEY` was available in that build environment, so the example article and agent outputs were authored as fixtures and replayed through the **real** DevDigest LangGraph pipeline by [`backend/scripts/seed_demo.py`](backend/scripts/seed_demo.py). The run is stored with `is_demo=true`, `execution_mode="fixture_demo"` and is labelled throughout the UI and trace. **The sources are real pages** retrieved by DevDigest's keyless Researcher from the public web on 2026-12-19 and cached in [`examples/demo_run/demo_sources.json`](examples/demo_run/demo_sources.json). This example must not be read as evidence of a live DeepSeek execution; a separate real live DeepSeek run exists in the local database (`9baed643-f140-48b7-b4f8-7e694b26bcea`, approved 2026-12-19), with its local trace in `traces/runs/`.

### Final example article

- **[`examples/fastapi_vs_django.md`](examples/fastapi_vs_django.md)** — *FastAPI vs Django: Choosing the Right Python Framework for Modern Backend Development* (1,513 words, 6 real sources, inline citations `[1]`–`[6]`, canonical References section).
- Original research question: *“Is FastAPI better than Django for building modern APIs?”*
- Final SEO metadata: title *“FastAPI vs Django: Which Python Framework Fits Your Backend?”*, slug `fastapi-vs-django-python-backend-framework`, meta description (144 chars), 5 secondary keywords, 6 tags, excerpt.

### Complete run bundle

[`examples/demo_run/run_bundle.json`](examples/demo_run/run_bundle.json) contains every stage of the example run:

| Included | Details |
|----------|---------|
| Research question & planning | 4 research questions, 5 search queries (executed during live snapshot collection), diagnostics |
| Sources | 6 real pages: FastAPI docs, FastAPI Features, Django documentation, Django Asynchronous support, Better Stack comparison (published 2025-03-05), GitHub `AakarSharma/fastapi-vs-django-benchmark` |
| Findings | 25 grounded findings across the 6 sources (24 with verified verbatim quotes; one explicit limitation about the benchmark README not reporting numeric results) |
| Critical analysis | 3 positions, 3 conflicts, 6 fact-vs-opinion classifications, 4 conditional conclusions, evidence-quality assessment |
| Outline | 4 sections with subsections, claims, source refs and word targets |
| Initial draft (v1) | 1,129 words — deliberately contains two contradicted claims about Django (built-ins and async), one unsupported “always faster” claim misattributed to FastAPI's homepage, and one missing citation |
| Fact-check #1 | **Rejected**: 7 claims → 3 verified, 1 partially supported, 1 unsupported, 2 contradicted; 2 citation issues (missing + incorrect); 11 revision instructions |
| Revision | Writer receives the concrete instructions and produces draft v2 (1,506 words) |
| Fact-check #2 | **Approved**: 16/16 claims verified, 0 citation issues, overall `verified` |
| Editor | 1,513 words (target 1,500), all citations preserved, 3 light copy edits, quality assessment |
| SEO | Title, description, keywords, slug, tags, excerpt |
| Human approval | Paused at `interrupt()` waiting for the user (screenshots show the real Approve click → `approved`) |

Individual artifacts are also split into readable files in [`examples/demo_run/`](examples/demo_run): `research_plan.json`, `extraction.json`, `critical_analysis.json`, `outline.json`, `initial_draft.md`, `revised_draft.md`, `edited_draft.md`, `fact_check_1_rejected.json`, `fact_check_2_approved.json`, `editorial.json`, `seo.json`, `run_bundle.json`, `run_meta.json`.

### Reproduce the demo run

```powershell
Set-Location C:\Users\demch\PycharmProjects\DevDigest\backend
..\.venv\Scripts\python.exe scripts\seed_demo.py
```

### Trace evidence

- [`traces/example_run.jsonl`](traces/example_run.jsonl) — 20 real local spans from the seeded run (`2be6a7a9…`) up to the human approval gate.
- [`traces/example_run_approved.jsonl`](traces/example_run_approved.jsonl) — 21 real local spans from demo run `234847f3…` after a real approval resume, including `human_approval:decision` with `next_route: END`.
- These are **local JSONL traces**, not LangSmith traces. See [Observability](#observability).

---

## Testing

All backend tests use mocked DeepSeek responses or a scripted LLM and fake research providers/fetchers. **No API key and no network access are required.**

```powershell
Set-Location C:\Users\demch\PycharmProjects\DevDigest\backend
..\.venv\Scripts\python.exe -m pytest -q
```

**Result from the final run:** `97 passed` (no failures, no skips).

| Test file | Tests | Coverage |
|-----------|-------|----------|
| `tests/test_research.py` | 18 | URL canonicalization, provider dedup/merge, excluded domains, whole-token relevance/credibility (including the Real Python substring-false-positive regression), post-fetch off-topic content drop, domain caps, HTML extraction/date/title/noise removal, JS-only rejection, uppercase DOCTYPE regression, ResearchService collection/failure isolation/honest errors, official docs candidates |
| `tests/test_providers.py` | 7 | Mocked HTTP tests for Wikipedia, arXiv, Stack Exchange, Hacker News, RSS (cache/date/HTML cleanup), DuckDuckGo backend fallback, and CompositeSearchProvider failure isolation |
| `tests/test_text.py` | 6 | Unicode word counting (English, Ukrainian/Cyrillic, CJK, mixed scripts), Markdown/code/citation exclusion, Unicode quote grounding |
| `tests/test_llm_client.py` | 11 | JSON parsing (fences/prose), missing key without HTTP, request shape/response_format/auth header, 503 and timeout retries, retry exhaustion, non-retryable 401 without key leakage, invalid JSON repair, schema-repair retry, validation failure after retries, truncated output error |
| `tests/test_tracing.py` | 5 | Nested local spans + durations + parent ids, error spans, LangSmith failure resilience, LangSmith mirroring with mocked RunTree (child creation, post/patch/end, URLs), JSONL format |
| `tests/test_agents.py` | 21 | Each agent individually: Researcher grounding/quote & ref sanitization/honest failure/no-valid-findings/zero-finding source exclusion with ref renumbering; Critical Analyst sanitization; Outliner validation/sanitization; Writer initial/revision/human-feedback/H1+References stripping/Cyrillic word count; Fact-checker reject→approve, deterministic guards, empty-claim rejection; Editor citation preservation/retry/fallback/reference building, post-Edit fact-check pass and rejection fallback; SEO sanitization; cited-only References composition |
| `tests/test_fact_check.py` | 10 | Claim status enum, citation extraction/mapping, invalid citations, counts, `VERIFIED` vs `PARTIALLY_SUPPORTED` thresholds, `verified_with_caveats`, fully verified approval; deterministic claim-not-in-draft, citation-mapping mismatch, missing-marker mapping, coverage-gap and dropped-claim disclosure regressions |
| `tests/test_workflow.py` | 10 | Routing rules; full graph integration with real revision loop, persisted state/executions/artifacts/drafts/events/trace; approval resume; request-changes loop + second approval; max revisions (4 writer attempts, 3 rejections, `max_revisions_reached`, stays unverified after human approval); post-Editor fact-check rejection fallback; agent failure; research unavailable; awaiting approval survival across runtime restart with real SQLite checkpointer; orphan reconciliation |
| `tests/test_api.py` | 9 | Health & missing-key 503; validation/404s; full API flow (create, duplicate 409, list/detail/status, sources, article, fact-check, SEO, export, SSE backlog + pagination/Last-Event-ID); edit + unacknowledged 409 + acknowledged approve + lock + events; request-changes cycle via API + limits; not-ready endpoints; SSE live `follow=true` streaming with terminal close; cited-only article references |

**Frontend verification**

```powershell
Set-Location C:\Users\demch\PycharmProjects\DevDigest\frontend
npm run build
```

- `tsc --noEmit` passes with strict TypeScript; Vite production build succeeds (only the standard >500 kB chunk-size warning from bundling React Markdown + icons; no errors).
- Manual end-to-end browser verification (headless Chromium via Playwright) against the running servers: Dashboard, New Research, Pipeline, Sources, Article, Fact-check and Approval rendered with **0 console errors / 0 page errors / 0 failed requests**; clicking **Approve Article** on the demo run moved the run to `approved`, emitted `run_completed`, updated the pipeline view to 100% / 8/8 agents and locked the article. Mobile (390×844) checks showed no horizontal overflow on Dashboard, Pipeline, Article and Approval.

**Live web research smoke test (real network, 2026-12-19)**

- Executed the real `ResearchService` with five queries for the FastAPI vs Django topic: 13/16 candidate pages fetched successfully; 7 sources selected across `fastapi.tiangolo.com` (×2), `docs.djangoproject.com` (×2), `betterstack.com`, `en.wikipedia.org`, `github.com`; `realpython.com` (×2) and `medium.com` returned HTTP 403 and were skipped.
- Raw result saved at `examples/demo_run/research_sources.json`; the demo uses a curated subset (`demo_sources.json`, Wikipedia broad reference page dropped, refs renumbered).
- Provider diagnostics from that run: `ddgs=25`, `official_docs=22`, `rss=17`, `wikipedia=8`, `arxiv=1`, `hackernews=1`; a separate run had `ddgs` fail all backends. The pipeline degrades gracefully either way.

---

## Screenshots

All screenshots were captured with headless Chromium from the running app (`http://127.0.0.1:5173`) backed by FastAPI (`http://127.0.0.1:8000`). They show the **fixture-backed demo run** (banner visible). The short run id in the URL bar is the demo run that was approved during verification; re-running `seed_demo.py` creates a new awaiting-approval demo run.

| Page | Screenshot |
|------|------------|
| Dashboard | ![Dashboard](docs/screenshots/01-dashboard.png) |
| New Research | ![New Research](docs/screenshots/02-new-research.png) |
| Pipeline execution (live SSE, revision loop, all agents) | ![Pipeline](docs/screenshots/03-pipeline.png) |
| Research sources | ![Sources](docs/screenshots/04-sources.png) |
| Article editor (rendered Markdown, TOC, citations, SEO) | ![Article](docs/screenshots/05-article.png) |
| Fact-check report | ![Fact-check](docs/screenshots/06-fact-check.png) |
| Human approval gate | ![Approval](docs/screenshots/07-approval.png) |
| Approved state after real UI approval click | ![Approved](docs/screenshots/08-approved.png) |
| Pipeline after approval | ![Pipeline approved](docs/screenshots/09-pipeline-approved.png) |
| Mobile | [Dashboard](docs/screenshots/mobile-dashboard.png) · [Pipeline](docs/screenshots/mobile-pipeline.png) · [Article](docs/screenshots/mobile-article.png) · [Approval](docs/screenshots/mobile-approval.png) |

---

## Known Limitations / What Was Not Verified

1. **Live DeepSeek execution status.** The client is verified with mocked HTTP (success, retries, auth errors, malformed JSON/schema repair, truncation) and the full graph with scripted structured outputs. In addition, one real live DeepSeek run exists in the local database (`9baed643-f140-48b7-b4f8-7e694b26bcea`, `execution_mode=live`, 3 automatic revisions, approved 2026-12-19) with its trace in `traces/runs/`. That run was in Ukrainian (audience included Ukrainian speakers) and exposed the old ASCII word-count bug, which is now fixed; real-model behavior across many topics/lengths is still not exhaustively validated, and no new live API calls were made during the 2026-12-20 audit/fix work.
2. **LangSmith was not called against a live account.** Mirroring is implemented with the official `RunTree` API and tested with a fake `RunTree` plus failure-resilience tests; no real LangSmith run URL exists in this repository, and none is fabricated.
3. **The included example article and its agent outputs are demonstration fixtures**, not a DeepSeek generation. They are built from real retrieved source excerpts and clearly labelled (`is_demo`, `execution_mode="fixture_demo"`, UI banner, scripted trace metadata).
4. **Keyless public web research is inherently imperfect.**
   - `ddgs` backends are rate-limited and can fail completely depending on the network/IP; official docs, Wikipedia, arXiv, Stack Exchange, Hacker News and RSS remain as fallbacks, but results vary by topic.
   - Some reputable sites (`realpython.com`, `medium.com`, `stackoverflow.com` in the smoke test) block automated page fetches with HTTP 403; they are skipped, not bypassed. Stack Overflow search API results are therefore rarely fetchable as pages.
   - HTML extraction is heuristic. The live snapshot showed Wikipedia's Vector 2022 page includes navigation/table-of-contents noise in the excerpt; for the demo, that broad source was dropped. Extraction is good on documentation pages and many articles but not perfect on complex sites.
   - No JavaScript rendering/headless browser fetch is implemented; JS-only pages are skipped.
   - Publication dates are often unavailable and are stored as `null` rather than guessed.
   - RSS matching is keyword-based and can surface loosely related items; whole-token relevance scoring, the post-fetch content relevance guard and exclusion of zero-finding sources reduce this but cannot eliminate it.
5. **Fact-checking quality is bounded by both the corpus and the model.** The Fact-checker verifies claims only against the retrieved excerpts/findings, not the open web. Deterministic validators now check that each extracted claim actually appears in the draft, that its cited refs match the inline markers on the matched sentence, and that citation-bearing draft sentences are adequately covered by extracted claims; invalid/missing/contradicting citation refs and low coverage block approval. Semantic verification of nuanced claims still depends on the LLM, and claims beyond the 30-claim per-pass limit are counted/disclosed rather than checked. Grounded quotes are validated for the Researcher's extraction; the Fact-checker does not programmatically re-verify every paraphrase. Benchmark/vendor claims are the hardest class of claims.
6. **Post-Editor verification and human-edit gating.** For an approved draft, the Editor now runs a real post-edit fact-check and discards the edited body (keeping the already fact-checked draft body) if verification fails. Human edits made after the fact-check are not automatically re-verified; the UI warns about them and both UI and backend require an explicit `acknowledge_unverified` confirmation before approval, and the article keeps the stale/mismatch flag. Semantic limits of the LLM fact-checker still apply to the edited body. Human review remains the final gate.
7. **Single-process runtime.** Background pipeline tasks and the SSE pub/sub bus live in the Uvicorn process; there is no multi-worker/multi-instance support. If the backend restarts mid-run, in-flight runs are marked failed; only runs awaiting approval are resumable from the SQLite checkpointer.
8. **SQLite + single LangGraph checkpointer connection** is appropriate for local use, not concurrent high-volume multi-user traffic.
9. **Demo seeding while the backend is running** generally works with SQLite WAL (used here), but stopping the backend first is safer; the backend caches nothing about runs, so newly seeded runs are visible immediately.
10. **Docker Compose is optional.** `docker compose config` passes, images have been built, and the backend (healthy) and frontend containers were verified running on 2026-12-20 serving the app; the frontend container uses the Vite dev server rather than a production build. `vite preview` alone does not proxy `/api`.
11. **The demo traces show 0 ms for scripted LLM spans** and the cached web research tool span is replayed; they are real local traces of a fixture-backed run, not evidence of live network/LLM latency.
12. **Live DeepSeek prompts may need empirical tuning** (e.g., very long topics or articles at 2500 words could hit token limits even with `LLM_MAX_TOKENS=8000`; the client reports truncation clearly rather than silently continuing).
13. **No authentication/multi-tenancy** — DevDigest is designed to run locally for a single user, as appropriate for this assignment.

---

## Retrospective

### What worked well

- **LangGraph + checkpointed interrupts** fit the problem unusually well. The fact-check loop is a real conditional edge, and the human approval gate is a real `interrupt()`: pausing, persisting state, restarting the runtime and resuming to `approved` with zero LLM calls worked in an integration test on the first serious attempt.
- **Keeping deterministic checks next to LLM judgment.** The Fact-checker prompt asks for critical verification, but the code independently recomputes counts, flags nonexistent or missing citations, blocks "VERIFIED" claims without mapped support, and never allows a max-revision run to be recorded as verified. This made the verification behavior testable and predictable.
- **Separating prompts, schemas, agents, workflow and persistence** kept the project understandable and made unit testing each agent with scripted outputs straightforward. The thin workflow wrapper handled journaling/events/errors once instead of in every agent.
- **Event sourcing via SQLite + SSE** gave the frontend genuinely live statuses without WebSocket infrastructure. Persisted events also made reconnect/backlog, testing (`follow=false`) and auditability simple.
- **The live research smoke test was valuable.** It surfaced two real bugs that unit fakes never would have: a missing `Candidate` attribute in dedup merge and HTML pages with uppercase `<!DOCTYPE>` being treated as plain text because of a case-sensitive check. Both are fixed and regression-tested.
- **Screenshot-driven QA** caught layout and wording issues and confirmed the full approval flow in a real browser with zero console errors.

### What did not work / was harder than expected

- **Keyless web search reliability.** DuckDuckGo via `ddgs` was the least stable provider — sometimes returning 25 results, sometimes failing all backends. Public sites also blocked direct fetches (Real Python, Medium, Stack Overflow). The design had to treat every provider and page as best-effort with diagnostics, and lean more on official documentation discovery and direct retrieval than originally hoped.
- **HTML extraction quality.** Clean parsing required several iterations: case-insensitive HTML detection, title-tag priority, duplicate-brand cleanup, Django docs and Wikipedia extracting chrome/noise. Wikipedia's modern skin still leaks navigation into excerpts; the demo curation simply dropped that broad source.
- **Structuring the human revision loop cleanly.** Several bugs appeared only under real execution: the human approval node's counter updates bypassed the agent-wrapper persistence, the `run_started` event initially labelled demo runs with the configured DeepSeek model, and concurrent approval decisions needed an atomic `awaiting_approval → running` claim. Tests now pin all of these behaviors.
- **Editor citation preservation.** Trusting the prompt was not enough as a design; enforcing set inclusion in code, retrying once, and falling back to the fact-checked body was necessary to make the "preserve citations" guarantee real.
- **Length/scale of the demo content.** Authoring a 1,500-word source-grounded example article and consistent fact-check reports by hand took significant effort; automated checks (quote substring validation, citation set comparison, word counts) were essential to keep fixture data internally consistent.

### Multi-agent orchestration challenges

1. **Shared-state shape drift.** Agents return partial updates; without care, one agent (Researcher) overwrote `execution_metadata` and dropped the execution mode. The fix was merging metadata and treating routing-critical fields (revision counters, approval status) as explicit state transitions.
2. **Revision semantics across two loop types.** Automatic fact-check revisions and human-requested revisions share the Writer but need separate counters and reset rules. The chosen model — `revision_count` per automatic cycle, reset on human feedback, with `human_revision_count` tracked separately — keeps the max-attempts guarantee intact while allowing iterative human feedback.
3. **Observability across interrupts.** The approval node executes twice when resumed (once until `interrupt()`, once after). Gate setup and event emission therefore had to be idempotent per cycle, with the actual decision traced as its own `human_approval:decision` span.
4. **Failure boundaries.** Each agent failure needs to mark its execution failed, persist a user-safe message, emit events, trace the error, and propagate without letting the graph continue to a later "completed" state. Wrapping this once in the workflow layer kept agents clean.
5. **Concurrency and idempotency at the human gate.** Two approvals/change requests arriving together must not resume the graph twice. An atomic DB claim solved this; the UI additionally disables buttons while submitting.

### Fact-checking limitations and ideas for improvement

- **Limitations.** Verification is only as good as the retrieved excerpts; subtle overstatement, outdated documentation versions, and claims that require external knowledge outside the corpus can slip through the LLM's semantic check. The revised demo's claim about "no numeric outcomes in the retrieved README excerpt" shows how fact-checking depends on what was actually fetched. There is no post-Editor re-verification and no entailment model / quote-level evidence check for every claim.
- **Possible improvements.**
  - Add a lightweight second verification pass on the Editor's output focusing on citation preservation and claim drift (or run the Fact-checker after editing in a "verify edit" mode).
  - Require each `VERIFIED` claim to reference a specific finding/quote ID (not just source ref), and check that the quote actually entails the claim with a stricter rubric or NLI model.
  - Improve retrieval: full-text search over official docs sitemaps, per-domain rate-limit backoff, PDF/arXiv HTML parsing, JavaScript-rendered fallback for blocked-but-public pages (respecting robots/terms), and content-hash dedup.
  - Add cancellation/retry controls, budget/token usage accounting per run, and model-level cost display.
  - Add a second reviewer mode: side-by-side diff between the fact-checked draft and the Editor/human edits with citation-change highlighting.
  - Add Playwright-based E2E tests to CI, schema-level prompt regression tests, and golden evaluation fixtures for real DeepSeek runs once a key is available.
  - Multi-user auth and Postgres/Redis-backed event bus for deployment beyond local use.

---

*DevDigest was built as a university assignment demonstrating a genuine multi-agent research, verification and human-in-the-loop publishing workflow. No secrets are stored in the repository; `.env` is gitignored, and the demo run is clearly labelled fixture-backed data rather than a live model execution.*
