# DevDigest — Full University Assignment Compliance Audit

- **Original audit date:** 2026-12-20
- **Audit update date:** **20 December 2026**
- **Repository:** `C:\Users\demch\PycharmProjects\DevDigest`
- **Scope:** Actual repository contents (backend, frontend, prompts, schemas, tests, Docker, data, traces, examples, screenshots, README) checked against the original assignment requirements, reassessed after the targeted fix session.
- **Method (this update):** Full re-read of the previous audit, static inspection of the changed source files with current line numbers, fresh execution of the complete backend pytest suite, frontend TypeScript typecheck and production build, `docker compose config --quiet`, `docker ps`, read-only container code inspection, and read-only health/HTTP checks. **No live DeepSeek or LangSmith API calls were made. No application code, `.env`, data, traces, examples, screenshots, or UI were modified during this audit-document update.**
- **Revision history:**
  - **v1 (initial audit, 2026-12-20):** overall compliance **86%**; 68 backend tests; identified one critical word-count bug, partial fact-checking/research quality, missing provider/SSE tests, stale README statements, and a running container / live-run discovery.
  - **v2 (this update, 20 December 2026):** overall compliance **89%**; 97 backend tests; targeted fixes implemented and regression-tested for Unicode word counting, deterministic fact-check validation, post-Editor fact-check verification, research relevance/references, approval gating, README accuracy, and provider/SSE tests. Historical findings are preserved in the Before/After table (Section 4).

---

## 1. Executive Summary

DevDigest remains a genuinely implemented multi-agent application, not a mock-up. It uses a real LangGraph `StateGraph` with conditional edges and `interrupt()`, a real OpenAI-compatible DeepSeek client, real keyless web retrieval, SQLite persistence (including LangGraph checkpoints), SSE, local JSONL tracing, a real FastAPI backend, a fully wired React frontend, and a working Docker Compose definition. One real live DeepSeek run (`9baed643-f140-48b7-b4f8-7e694b26bcea`, approved 2026-12-19) is persisted in the local SQLite database and trace directory; no new live LLM calls were made during the fix or this update.

Since the v1 audit, the following targeted fixes were implemented in code and covered by regression tests:

1. **Unicode word counting** is fixed (`backend/app/core/text.py:89-111`): Cyrillic, CJK, mixed-script and English text are counted correctly; `normalize_for_match()`/`quote_is_grounded()` are also Unicode-aware (`text.py:33-48`). The old ASCII-only counter that reported the ~1,218-word Ukrainian live article as 39 words no longer exists in the repository code. **Existing stored rows were not migrated**, so the old live run in `backend/data/devdigest.db` still shows `final_word_count=39` and its old final article still lists the uncited Real Python source.
2. **Deterministic fact-check validation** was added (`backend/app/agents/fact_checker.py:32-128, 132-482`): claim presence in the draft, report-citation vs draft-marker mapping, citation-bearing sentence coverage, and disclosure of claims beyond the 30-claim per-pass limit (`dropped_claims`). New blocking issue types (`claim_not_in_draft`, `claim_coverage_gap`) are defined in `backend/app/schemas/factcheck.py:18-36, 95-99`.
3. **Post-Editor fact-check verification** was implemented inside the Editor node (`backend/app/agents/editor.py:119-175, 251-252`): an approved draft's edited body is re-checked by the real `FactCheckerAgent` (`purpose=post_edit_fact_check`). If rejected, the edited body is discarded and the already fact-checked draft body is retained; the post-edit report is persisted as the `post_edit_fact_check` artifact. Drafts that were never approved skip post-edit checking and remain unverified.
4. **Research relevance and references** were fixed: relevance is whole-token/Unicode-aware with conservative inflection matching (`backend/app/services/research/credibility.py:199-232, 235-254`), a post-fetch content relevance guard drops off-topic pages (`backend/app/services/research/service.py:240-305`), retrieved sources with zero grounded findings are excluded and refs renumbered (`backend/app/agents/researcher.py:139-210`), and final References / article API references include only cited sources (`backend/app/services/article.py:37-51`; `backend/app/services/read_models.py:319-347`).
5. **Human-edit approval gating** is enforced in both backend and frontend: `POST /approve` accepts `{"acknowledge_unverified": true}` and returns HTTP 409 without it when the article was edited after the latest fact-check, the latest report did not approve, no report exists, or report/draft versions differ (`backend/app/api/routes.py:338-393`; `backend/app/schemas/api.py:203-210`). The frontend treats `checked_draft_matches_article == false` as unverified, requires the acknowledgement checkbox, and sends it (`frontend/src/pages/ApprovalPage.tsx:248-262, 493-523`; `frontend/src/services/api.ts:92-96`).
6. **README** was updated to match the implementation and test results (97 tests, live run status, Docker status, post-Editor verification, relevance/word-count fixes, updated limitations).
7. **Missing provider/SSE tests** were added: 7 mocked-HTTP provider tests in `backend/tests/test_providers.py`, 2 SSE follow-mode tests and 1 cited-references API test in `backend/tests/test_api.py:373-466`.

Current verification: **97 backend tests pass**, frontend typecheck and production build pass, and `docker compose config --quiet` succeeds. **Important deployment caveat:** the currently running Docker containers (`devdigest-backend-1`, `devdigest-frontend-1`) use an image created **2026-12-19T12:10:01Z**; read-only inspection inside the container shows neither `WORD_TOKEN_RE` nor `post_edit_fact_check`, so the running containers do **not** yet include these fixes. They were not rebuilt/restarted during the fix session or this update.

The project is **not fully compliant/perfect**: three requirement areas remain PARTIAL — research quality (heuristic relevance, LLM-only statement grounding and contradictions, legacy stored data not migrated), fact-checking quality (semantic entailment still depends on the LLM; coverage threshold is 50%; post-edit uses the same LLM verifier; human edits are acknowledged but not re-fact-checked), and testing (all 97 tests are offline/mocked; no frontend automated tests; no live re-verification after fixes). Overall compliance is **89%**.

---

## 2. Overall Compliance Percentage

### 2.1 Scoring methodology

The same methodology as the v1 audit is used so before/after comparison is meaningful:

- Requirement groups **A–I** follow the original assignment categories.
- Weights reflect assignment emphasis: A 15%, B 15%, C 14%, D 14%, E 9%, F 9%, G 8%, H 6%, I 10% (sum 100%).
- Group scores are `/100` based on evidence in the repository and tests, not files/lines of code.
- Status labels: **PASS** (implemented and evidenced, with noted caveats where applicable), **PARTIAL** (implemented but incomplete or insufficiently verified), **FAIL**, **UNVERIFIED** (not exercised live).
- The overall score is the weight-normalised sum of group scores, rounded to the nearest percent. It intentionally separates:
  - **Core assignment requirements** (A–H): 93% of the weight.
  - **Testing coverage** (I): 10% of the weight.
  - **Optional integrations** (LangSmith, outside core requirements): not required for PASS, recorded as UNVERIFIED live.

### 2.2 Requirement-group scores (after targeted fixes)

| Requirement group | Weight | v1 score | **v2 score** | Status | Key reason |
|---|---:|---:|---:|---|---|
| A. Multi-agent architecture | 15% | 90 | **92** | PASS | Seven real LLM stages + human gate; deterministic checks and post-Editor verification strengthen agents; 21 agent tests |
| B. LangGraph orchestration | 15% | 96 | **96** | PASS | Real `StateGraph`, exact flow, conditional revision loop, interrupt/resume; post-Editor check runs inside Editor node without altering graph topology |
| C. Research quality | 14% | 78 | **84** | PARTIAL | Relevance leak fixed in code + tests; zero-finding sources excluded; cited-only References; contradiction detection and statement grounding still LLM-only; legacy live data not migrated |
| D. Fact-checking quality | 14% | 72 | **82** | PARTIAL | Deterministic presence/mapping/coverage + post-Editor fact-check + human-edit gating added; semantic entailment still LLM judgment; coverage threshold 50%; 30-claim cap disclosed |
| E. DeepSeek integration | 9% | 95 | **95** | PASS | OpenAI-compatible client, env key, retries/timeouts tested with mocks; one prior real live run persisted; no new live calls |
| F. Frontend/backend integration | 9% | 88 | **90** | PASS | Word-count bug fixed in backend code; approval gating fixed in UI + API; no frontend automated tests; old stored run still shows 39 |
| G. Persistence & observability | 8% | 90 | **93** | PASS (LangSmith live UNVERIFIED) | SQLite/checkpoints/artifacts incl. `post_edit_fact_check`; SSE follow-mode now tested; LangSmith still fake-only |
| H. Docker & deployment | 6% | 92 | **88** | PASS (with stale-image caveat) | Compose config valid, containers healthy, but running image predates fixes and fresh rebuild/restart was not verified |
| I. Testing | 10% | 80 | **86** | PARTIAL | 97 meaningful offline tests incl. provider HTTP mocks, SSE follow-mode, multilingual, deterministic fact-check, post-Editor fallback; still no frontend tests or live-LLM/provider tests |

**Weighted overall compliance:**

```
0.15×92 + 0.15×96 + 0.14×84 + 0.14×82 + 0.09×95 + 0.09×90 + 0.08×93 + 0.06×88 + 0.10×86
= 13.80 + 14.40 + 11.76 + 11.48 + 8.55 + 8.10 + 7.44 + 5.28 + 8.60
= 89.41 → 89%
```

### 2.3 Overall result

**Overall compliance: 89% — Substantially compliant, with documented partial areas.** (v1: 86%, +3 percentage points after fixes.)

- **PASS:** 6 groups (A, B, E, F, G, H).
- **PARTIAL:** 3 groups (C, D, I).
- **FAIL:** 0 groups.
- **UNVERIFIED live after fixes:** updated code has not been exercised with a real DeepSeek call, real web providers, real LangSmith account, fresh Docker rebuild/restart, live browser SSE E2E, or browser interaction testing.

### 2.4 Separate requested category scores

| Category | v1 | **v2** | Notes |
|---|---:|---:|---|
| Architecture | 92 | **93** | Clean agent/prompt/schema/service/graph/API/DB separation; post-Editor verification fits existing node architecture; graph topology preserved |
| Backend | 88 | **91** | Unicode word count fixed; deterministic fact-check + approval gating backend enforcement; remaining minor: trivial `citation_map`, hardcoded `/health` database label, `<=` human-revision edge |
| Agent implementation | 88 | **90** | All 7 LLM agents + human gate real with separated prompts/schemas/tests; Editor now invokes post-edit fact-check; fact-check has deterministic validators; semantic verification still LLM-dependent |
| Research quality | 78 | **84** | Token relevance, post-fetch guard, zero-finding exclusion, cited-only references + regression tests; contradictions/statement grounding LLM-only; live providers not re-run after fix |
| Fact-checking | 72 | **82** | Presence/mapping/coverage validation, disclosure of dropped claims, post-Editor verification with fallback, human-edit gating; core entailment still LLM judgment; coverage threshold 50% |
| Frontend | 88 | **90** | All pages real, no fake data; approval gating fixed UI+backend; build/typecheck pass; no automated frontend tests and no browser re-run; stored old run still displays 39 words |
| Persistence | 92 | **93** | All entities persisted; new `post_edit_fact_check` artifact; SQLite checkpointer restart test; existing data preserved untouched |
| Observability | 85 | **88** | Always-on local JSONL with nested spans; SSE live follow + terminal backlog now automated-tested; LangSmith only fake-tested |
| Docker | 92 | **88** | Compose config valid, containers healthy; but running image (created 2026-12-19) does not contain fixes; fresh rebuild not performed |
| Testing | 80 | **86** | 97 passing tests, provider HTTP mocks, SSE live follow tests, multilingual, deterministic fact-check, post-Editor workflow tests; all LLM/research still mocked, no frontend tests, no real live integration tests |
| Documentation | 82 | **90** | README corrected (97 tests, live run, Docker, post-Editor, relevance/word-count, limitations); this audit updated; minor nuance: README doesn't explicitly say running containers predate the fixes |

---

## 3. Verification Results (This Update)

All commands were executed during the v2 audit update. No live API calls were made.

| Check | Command | Latest result |
|---|---|---|
| Complete backend test suite | `.venv/Scripts/python.exe -m pytest -q` from `backend/` | **97 passed**, no failures/skips (72 dots at 74% + 25 dots at 100%) |
| Backend test counts | `pytest --collect-only -q` | `test_agents.py` 21, `test_api.py` 9, `test_fact_check.py` 10, `test_llm_client.py` 11, `test_providers.py` 7, `test_research.py` 18, `test_text.py` 6, `test_tracing.py` 5, `test_workflow.py` 10 |
| Frontend typecheck | `npm run typecheck` from `frontend/` | **Passed** (`tsc --noEmit`, no errors) |
| Frontend production build | `npm run build` | **Passed** (Vite 6.4.6, 1852 modules, built in 13.53s; only >500 kB chunk-size warning) |
| Docker Compose validation | `docker compose config --quiet` | **Exit 0 / OK** (quiet mode used to avoid printing resolved secrets) |
| Docker containers | `docker ps --filter name=devdigest` | `devdigest-backend-1` Up About an hour (**healthy**), `0.0.0.0:8000->8000/tcp`; `devdigest-frontend-1` Up About an hour, `0.0.0.0:5173->5173/tcp` |
| Running container code check | `docker exec devdigest-backend-1 grep -c ...` (read-only) | `WORD_TOKEN_RE` count **0**; `post_edit_fact_check` count **0** — container image created **2026-12-19T12:10:01Z**, started **2026-12-20T20:09:04Z**, so it predates the fixes |
| Live HTTP health (read-only) | `GET http://127.0.0.1:8000/api/health` | `status=ok`, `llm_configured=true`, `llm_model=deepseek-chat`, `tracing_mode=local`, `langsmith_enabled=false`, `database=sqlite` (served by stale pre-fix container) |
| Frontend proxy (read-only) | `GET http://127.0.0.1:5173/` and `/api/health` | HTTP 200 / HTTP 200 (stale pre-fix container) |
| Stored SQLite data (read-only) | `sqlite3` on `backend/data/devdigest.db` | 2 runs: fixture demo `2be6a7a9…` `awaiting_approval`, live `9baed643…` `approved`; live `final_word_count` still **39**; live sources still include ref 3 `realpython.com` (data intentionally not rewritten) |
| Browser / E2E testing | — | **Not performed this update**; previous screenshots remain in `docs/screenshots/` (13 PNGs) |
| Live DeepSeek / LangSmith | — | **Not performed**; no credits consumed; `.env` not read out or modified |

### Mocked vs real verification distinction

- **Mocked/offline (all 97 tests):** DeepSeek HTTP responses via `respx` and `ScriptedLLM`; research providers via fake providers/fetchers and `httpx.MockTransport`; frontend not involved in tests; LangSmith via fake `RunTree`; database/pipeline real SQLite/FastAPI/LangGraph with mocked LLM/research.
- **Previously real (historical evidence, pre-fix code):** one real DeepSeek run (`9baed643…`, 2026-12-19) with 29-span trace; live keyless research snapshots on 2026-12-19; local JSONL traces for fixture/live runs; running containers serving HTTP 200.
- **Real after fixes:** backend pytest against real code; frontend typecheck/build; `docker compose config`; Docker daemon/container status/health; read-only SQLite/container inspection. **Not real after fixes:** DeepSeek calls, web-provider calls, LangSmith calls, rebuilt containers, browser interaction.

---

## 4. Before / After Comparison (All Previous Findings)

| # | Original audit finding | v1 status | v2 status | What changed (code/tests/docs) | Remaining limitations | Evidence |
|---|---|---|---|---|---|---|
| C1 | `count_words()` ASCII-only; Ukrainian live article stored as 39 words; false Editor length note | **FAIL / Critical** | **Fixed in code** (legacy data not migrated) | `WORD_TOKEN_RE` Unicode tokenizer + CJK per-char counting; Unicode `normalize_for_match`; tests for English/Ukrainian/CJK/mixed/quotes; Writer Cyrillic draft test | Existing stored live run still has `final_word_count=39`; running Docker image lacks fix; not live-verified with new DeepSeek call | `backend/app/core/text.py:33-48, 89-111`; `tests/test_text.py:7-59`; `tests/test_agents.py:597`; DB read shows live final_word_count 39 |
| C2 | Fact-check core verdicts trust LLM; claims not checked in draft; coverage unverified | **PARTIAL / Critical** | **Strongly improved; still PARTIAL** | Deterministic claim location (`_split_draft`/`_locate_claim`), `claim_not_in_draft`, citation-marker mapping vs `cited_source_refs`, coverage ratio + `claim_coverage_gap`, `dropped_claims` disclosure; 5 new tests | Claim→evidence entailment still LLM judgment; coverage threshold only 50%; claim cap 30 (now disclosed); post-edit uses same LLM verifier | `fact_checker.py:32-128, 132-482`; `schemas/factcheck.py:18-36, 95-99`; `tests/test_fact_check.py:121-228` |
| C3 | Editor not re-fact-checked; added/renumbered citations or new unsupported claims not rejected; references include uncited/irrelevant sources | **PARTIAL / Critical** | **Fixed in code; PARTIAL remains for human edits** | Post-Editor `FactCheckerAgent` call (`purpose=post_edit_fact_check`), rejection fallback to fact-checked body, artifact/details/notes; final References & API references filtered to cited sources; cited-only test | Editor's direct citation guard still checks removals (post-edit fact-check catches invalid refs/mappings/unsupported edits); human edits after fact-check are acknowledged/gated, not automatically re-verified; legacy stored article still includes ref 3 | `editor.py:119-175, 251-252`; `article.py:37-51`; `read_models.py:319-347`; `tests/test_agents.py:515`; `tests/test_workflow.py:456`; `tests/test_api.py:422` |
| C4 | Research relevance leak: substring matching admitted Real Python page (0.22) into bonesmashing corpus/final refs | **FAIL / Critical** | **Fixed in code** (legacy data not migrated) | Whole-token Unicode relevance with conservative suffix matching; post-fetch content relevance guard (<0.16 dropped); zero-finding sources excluded + refs renumbered; regression tests for exact live false positive | Relevance still heuristic; real providers not re-run live after fix; stored live data unchanged (still ref 3) | `credibility.py:199-232, 235-254`; `service.py:240-305`; `researcher.py:139-210`; `tests/test_research.py:244-321`; `tests/test_agents.py:546` |
| C5 | README stale: said no live DeepSeek run, Docker not built/run, 68 tests, Editor not rechecked | **FAIL / Critical (doc)** | **Fixed** | README updated: 97 tests, live run `9baed643…`, Docker status, post-Editor verification, relevance/word-count audit follow-up, updated known limitations and API approve contract | README doesn't explicitly state running containers use pre-fix image; minor | `README.md:9-15, 76-103, 283-290, 358, 588-590, 756-800, 807-825, 688-692` |
| M1 | `FactCheckReport.citation_map` is only `{n: n}` | Minor | **Unchanged (minor)** | — | Still identity map; claim-level mapping is now in claims' `cited_source_refs` + deterministic draft-marker checks | `fact_checker.py:476` (return field); old audit |
| M2 | Fact-checker silently caps claims at 30 | Minor | **Fixed** | `dropped_claims` computed for >30 and short-skipped claims; included in report, summary text, details; test asserts 32→30 with `dropped_claims=2` | Cap still 30; disclosed only in report/summary/details, not dedicated UI widget | `fact_checker.py:32, 152, 161-165, 456-480, 562`; `tests/test_fact_check.py:209` |
| M3 | Critical Analyst prompt asks ≥2 positions/conclusions but agent only enforces ≥1 | Minor | **Unchanged** | — | Prompt/validation gap remains | `critical_analyst.py:138-143`; `prompts/critical_analyst.py:70-75` |
| M4 | `/api/health` hardcodes `"database": "sqlite"` | Minor | **Unchanged** | — | Still hardcoded regardless of `DATABASE_URL` | `backend/app/api/routes.py:80` (health dict) |
| M5 | `route_after_human_approval` uses `<=` | Minor | **Unchanged** | — | API blocks at `human_revision_count >= max_human_revisions`; graph edge still `<=` if bypassed | `workflow.py:85`; `routes.py:433-437` (request-changes guard lines shifted; guard present) |
| M6 | Writer detects invalid citations but doesn't block at write time | Minor | **Unchanged** | — | Fact-checker still catches/block; writer only records in details | `writer.py:143-145` |
| M7 | Cosmetic odd variable `iflen` in researcher | Minor | **Unchanged** | — | Cosmetic only | `researcher.py` (`_normalize_plan`) |
| M8 | Editor quality could report `excellent` while word count miscomputed | Minor | **Largely resolved via word-count fix** | Correct Unicode counts remove false length note; post-edit fallback sets `overall="needs_improvement"` | Quality self-assessment remains LLM-generated when edit accepted | `text.py:89-111`; `editor.py:191-198` |
| M9 | Docker frontend container runs Vite dev server, not production build | Minor | **Unchanged** | — | Works for local/assignment; production build verified separately | `frontend/Dockerfile` CMD `npm run dev` |
| M10 | Compose forwards only subset of env settings | Minor | **Unchanged** | — | Remaining use defaults aligned with `.env.example` | `docker-compose.yml` |
| M11 | No frontend unit/E2E tests / no test script | Minor | **Unchanged** | — | Still no frontend automated test suite; typecheck/build only | `frontend/package.json` (no test script) |
| M12 | Provider tests missing for 6 providers + Composite | Minor | **Fixed** | `tests/test_providers.py` with mocked HTTP for Wikipedia, arXiv, Stack Exchange, Hacker News, RSS, DuckDuckGo fallback, Composite | No live provider calls during update; tests are mocks | `tests/test_providers.py:27-244` |
| M13 | SSE `follow=true` live streaming untested | Minor | **Fixed (automated); network/browser still unverified** | Direct route-generator test streams live events from subscriber queue to terminal close; API test replays terminal backlog with `follow=true` | Keep-alive timeout and mid-stream disconnect not explicitly tested; no real browser/network SSE run after fix | `tests/test_api.py:373-421`; `routes.py:187-251` |
| M14 | Fixture metadata note (demo 6 sources vs live 5) | Informational | **Unchanged (informational)** | — | Fixture snapshot separate from live data | `examples/demo_run/` |
| M15 | `docker compose config` prints resolved secrets | Operational caution | **Unchanged (caution)** | Update used `--quiet` to avoid printing values | Still standard Compose behavior | `docker-compose.yml`; Section 15 |
| New | Running Docker containers predate fixes | Not previously applicable | **Important remaining issue** | Verified by read-only `docker exec` grep and image/container timestamps | Must rebuild/restart (`docker compose up --build -d`) to run fixed code in Docker; fresh rebuild not verified | Container image created 2026-12-19T12:10:01Z; `WORD_TOKEN_RE` count 0 |
| New | Existing live DB row not migrated | Known limitation | **Documented remaining** | Data intentionally untouched to preserve user data | Old run still 39 words and ref 3; new runs use fixed code | DB read: `final_word_count=39`, source ref 3 realpython.com |

---

## 5. Requirement-by-Requirement Assessment (Updated)

### A. Multi-agent architecture — **PASS (92/100)**

Evidence (unchanged structure, strengthened behavior/tests):

- Six mandatory agents plus Critical Analysis are separate Python modules under `backend/app/agents/`:
  - Researcher: `backend/app/agents/researcher.py`
  - Critical Analyst: `backend/app/agents/critical_analyst.py`
  - Outliner: `backend/app/agents/outliner.py`
  - Writer: `backend/app/agents/writer.py`
  - Fact-checker: `backend/app/agents/fact_checker.py`
  - Editor: `backend/app/agents/editor.py`
  - SEO Agent: `backend/app/agents/seo_agent.py`
- Separate system prompts under `backend/app/prompts/`; Fact-checker prompt updated (`backend/app/prompts/fact_checker.py:25`) to require near-verbatim claims and describe deterministic validation.
- Structured I/O via Pydantic schemas under `backend/app/schemas/`; shared `PipelineState` (`backend/app/graph/state.py:12-88`); each agent returns `AgentResult` partial updates.
- All agents call `self.llm.complete_json`; Researcher additionally calls `ResearchService`; Editor now invokes `FactCheckerAgent` for post-edit verification (`editor.py:7, 119-175`).
- Error handling: typed LLM errors, agent validation errors, workflow wrapper persists failure/events/trace (`workflow.py:189-215`).
- Tests: `backend/tests/test_agents.py` now **21 tests** covering all agents plus:
  - post-Edit fact-check rejection fallback (`tests/test_agents.py:515`);
  - zero-finding source exclusion + ref renumbering (`:546`);
  - cited-only References (`:581`);
  - Cyrillic Writer word count (`:597`).
- Fact-checker tests now include deterministic validation regressions (`tests/test_fact_check.py:121-228`).

Remaining gaps: semantic entailed-support judgment and post-edit verification quality still depend on the LLM (see D); no live-LLM tests.

### B. LangGraph orchestration — **PASS (96/100)**

Evidence:

- Real `StateGraph` in `backend/app/graph/workflow.py:8, 455-486`; graph topology unchanged:
  - `START → researcher → critical_analysis → outliner → writer → fact_checker`
  - `fact_checker → editor` (approved) or `writer` (rejected while revisions remain) or `editor` (max reached, unverified)
  - `editor → seo_agent → human_approval`
  - approval → `END`; request changes → `writer`
- Conditional routing functions `route_after_fact_check` (`workflow.py:68-77`) and `route_after_human_approval` (`workflow.py:80-87`) attached via `add_conditional_edges` (`workflow.py:474-485`).
- **Post-Editor verification is implemented inside the Editor node**, not as a new graph node (`editor.py:119-155`), preserving the required graph topology and UI agent list. When original report approved and edit fails post-edit fact-check, the Editor reverts to the fact-checked draft body; when post-edit passes, the edited body is kept; `post_edit_fact_check` artifact is persisted (`workflow.py:105-117` handles artifacts).
- Revision loop, max revisions and unverified preservation are tested with real graph + SQLite/InMemory checkpointer (`tests/test_workflow.py:63-454`); live persisted run indeed used 3 revisions before v4 approval.
- Human approval gate remains real backend functionality: `interrupt()` (`workflow.py:358`), resume (`pipeline.py:183`), atomic claim (`journal.py:96-111`), persisted `Approval`; live DB has an approved decision. Approval gating now additionally enforces acknowledgement for edited/unverified drafts via API (`routes.py:338-393`).
- New workflow regression test: `test_post_editor_fact_check_rejects_unsupported_edit_and_keeps_verified_draft` (`tests/test_workflow.py:456`) proves an unsupported Editor addition is removed from final article and the `post_edit_fact_check` artifact is stored.

Minor remaining edge: `route_after_human_approval` uses `<=` (`workflow.py:85`); API blocks request-changes at `max_human_revisions` (`routes.py:421+`), so normally unreachable, but direct graph use could end without approval and be marked failed (`pipeline.py:219-229`).

### C. Research quality — **PARTIAL (84/100)**

| Sub-requirement | v2 status | Evidence / notes |
|---|---|---|
| Real external source retrieval | PASS | `PageFetcher` (`fetcher.py:209-278`), BeautifulSoup/lxml parsing/dates (`fetcher.py:74-206`); prior live run retrieved real arxiv/wikipedia/realpython pages. Not re-run live this update. |
| Multiple research providers | PASS (mocked tests added) | 7 providers registered (`providers.py:503-513`), composite failure isolation (`providers.py:523-567`); **new** mocked HTTP tests for Wikipedia, arXiv, Stack Extension, Hacker News, RSS, DuckDuckGo fallback, Composite (`tests/test_providers.py:27-244`). OfficialDocs provider covered in `test_research.py`. Live provider behavior not re-tested after fixes. |
| Source deduplication | PASS | Canonical URL/title dedup and merge (`service.py:44-95`), post-fetch dedup (`service.py:236-249`); tests `test_research.py:29-65`. |
| Credibility & relevance evaluation | **PASS (heuristic, fixed)** | Domain credibility map (`credibility.py:39-188`); relevance now whole-token/Unicode-aware with conservative inflection matching (`credibility.py:199-232, 235-254`), fixing substring false positives; post-fetch content relevance guard drops pages with `page_relevance < 0.16` (`service.py:260-305`); regression tests for Real Python false positive and off-topic fetched page (`tests/test_research.py:244-321`). Relevance remains heuristic and not re-run live on new code; **legacy stored live run still contains ref 3 realpython.com** (data untouched). |
| Publication dates when available | PASS | Meta tags, `<time datetime>`, JSON-LD (`fetcher.py:88-118`), provider dates; absent dates stay `None`. |
| Evidence extraction | PARTIAL | LLM extraction (`researcher.py:260-271`) with deterministic ref/duplicate/verbatim-quote validation (`researcher.py:86-135`; Unicode-aware `quote_is_grounded` `text.py:33-48`). **New:** zero-finding sources excluded and refs remapped (`researcher.py:139-210`). Remaining: finding `statement` text not verified against excerpt; LLM-generated. |
| Contradiction detection | PARTIAL | LLM-generated `contradictory_findings` sanitized for valid refs (`researcher.py`); Critical Analyst conflicts LLM-generated (`critical_analyst.py:92-109`). No deterministic cross-source comparison. |
| Citation-to-source mapping | PARTIAL (improved) | Refs [1..N] assigned after pruning (`service.py:316-319`); final References and article API references now include **only cited sources** (`article.py:37-51`; `read_models.py:319-347`); fact-checker now deterministically compares cited refs to inline markers near the claim (`fact_checker.py` mapping block). `citation_map` field is still `{n: n}` (`fact_checker.py:476`). |
| No fabricated URLs, titles or dates | PASS | Source metadata never from LLM; URLs/titles/dates from fetch/providers; quote grounding deterministic (Unicode-aware). |
| Honest handling of inaccessible sources | PASS | Failures isolated/diagnosed (`service.py:208-234`); all pages failing topical relevance now raises `ResearchUnavailableError` (`service.py:299-304`); workflow marks run failed with no artifacts; tests include off-topic all-pages failure. |
| Can produce genuinely evidence-based article | PASS (with caveats) | Real sources fetched, excerpts used, citations map to real refs, references cited-only; caveats: LLM-only statement grounding/contradictions and semantic fact-check limits. |

### D. Fact-checking quality — **PARTIAL (82/100)**

| Sub-requirement | v2 status | Evidence / notes |
|---|---|---|
| Extraction of factual claims | **Improved; PARTIAL** | LLM still extracts claims (`prompts/fact_checker.py:9-25`, updated rule 9), but deterministic validation now locates each claim in the draft (`_split_draft`, `_locate_claim`, `fact_checker.py:70-128`); absent claims get `claim_not_in_draft` and `UNSUPPORTED` (`fact_checker.py:197-217`). Coverage of citation-bearing sentences computed vs extracted claims; `<50%` adds blocking `claim_coverage_gap` (`fact_checker.py:371-403`). Claims beyond 30 are counted/disclosed (`dropped_claims`, `fact_checker.py:152-165, 456-480`), test `test_claim_limit_excess_is_disclosed`. Remaining: LLM may omit claims and coverage threshold is only 50% (approved fixture sits exactly at 50%); 30-claim cap still exists. |
| Actual comparison against retrieved evidence | PARTIAL | Prompt includes corpus findings/contradictions/limitations/excerpts (`prompts/fact_checker.py:58-104`). Deterministic layer validates claim presence/citation mapping/coverage but not semantic entailment; whether a cited excerpt truly supports the claim remains LLM judgment. |
| Citation support validation | **Improved; PARTIAL** | Existing deterministic guards (invalid refs, missing citation, VERIFIED without supporting refs, cited≠supporting) remain (`fact_checker.py:176-297`). **New:** matched draft sentence's inline citations compared with report `cited_source_refs`; no overlap → `incorrect_citation` + downgrade VERIFIED→PARTIALLY_SUPPORTED; cited refs with no marker in matched sentence → `incorrect_citation` (`fact_checker.py:239-275`). Tests cover both cases (`test_fact_check.py:143-183`). Remaining: truth of supporting refs still LLM. |
| VERIFIED / PARTIALLY_SUPPORTED / UNSUPPORTED / CONTRADICTED statuses | PASS | Enum (`schemas/factcheck.py:11-15`); counts computed (`fact_checker.py`); tests; live old run exercised statuses. |
| Rejected drafts return to Writer | PASS | Conditional edge (`workflow.py:68-77, 474-478`); revision instructions injected (`writer.py:32-55, 93-99`); tested + live v1→v4. |
| Revision limits enforced | PASS | `max_revisions` route/Writer logic; tests 4 writer attempts/3 rejections/max event/unverified (`test_workflow.py:281-334`); live run used 3 revisions. |
| Remaining issues disclosed | PASS | `max_revisions_reached` event, pending approval issues, UI unverified badges; **new** dropped-claim and coverage diagnostics persisted in report payload; human-edit mismatch warning + approval acknowledgement. |
| Editor does not silently introduce unsupported claims | **Fixed in code for approved drafts; PARTIAL for human edits** | Post-Editor real fact-check of edited body (`editor.py:119-155`); rejection reverts to fact-checked draft body, marks `post_edit_fallback`, appends notes, persists `post_edit_fact_check` artifact (`editor.py:169-174, 225-252`); tests in `tests/test_agents.py:515` and full workflow `tests/test_workflow.py:456`. Human-edited final articles are not automatically re-fact-checked; backend/UI now require explicit `acknowledge_unverified` when stale (`routes.py:338-393`; `ApprovalPage.tsx:248-262, 498`). |

**Remaining cases where LLM output is trusted:**
1. Semantic truth of `supporting_source_refs` and whether cited evidence entails a claim (structure validated, meaning LLM-judged).
2. Claim extraction completeness beyond the 50% coverage threshold (and 30-claim limit disclosed).
3. Contradiction findings / Critical Analyst conflicts.
4. Researcher finding statements (quotes validated; statements LLM-generated).
5. Post-Editor verification uses the same LLM fact-checker; human edits are acknowledged but not re-verified.

### E. DeepSeek integration — **PASS (95/100)**

Unchanged implementation; re-verified statically and via existing tests:

- OpenAI-compatible `POST {LLM_BASE_URL}/chat/completions`, JSON mode, configurable model/base URL (`backend/app/llm/client.py:83-297`; `config.py:35-44`).
- `DEEPSEEK_API_KEY` loaded from environment/project `.env`; only mandatory key; missing key returns clear 503 (`routes.py:84-96`); no hardcoded credentials in source (only test fakes).
- Retries/backoff for retryable statuses/timeouts, no retry on 401/403 without leaking key, parse/schema repair retries, truncation reported; 11 mocked tests pass (`tests/test_llm_client.py`).
- Token usage bounded via `LLM_MAX_TOKENS=8000` and input truncation; no explicit per-run cost budget (minor).
- One prior real live `deepseek-chat` run persisted (29-span trace, 3 revisions, approved 2026-12-19) proves live client operation; **no new live DeepSeek calls were made after fixes**, so new post-edit/deterministic prompts and behavior are verified only with mocks/scripted LLM.
- `.env` was not modified or printed during fixes/update; Docker env interpolation still configured.

### F. Frontend/backend integration — **PASS (90/100)**

- All seven pages remain wired to real REST/SSE APIs (`frontend/src/App.tsx:29-41`; `frontend/src/services/api.ts:76-103`); no mock data, fake timers, or nonfunctional buttons found.
- **Fixed:**
  1. Non-Latin word counts now correct in API responses for new runs because backend `count_words` is Unicode-aware (`text.py:96-111`). Older stored live run still shows 39 until recomputed.
  2. Approval gating for stale/human-edited articles: `ApprovalPage.tsx:248-262` includes `factCheckStale` in `unverified`, `canApprove` requires `acknowledged`, API call sends `acknowledge_unverified` (`api.ts:92-96`), checkbox text distinguishes post-fact-check edits (`ApprovalPage.tsx:498-510`), backend enforces 409 (`routes.py:338-393`). API test verifies 409 without ack and 200 with ack (`tests/test_api.py:219-287`).
- Article API references filtered to cited sources (`read_models.py:319-347`); final Markdown references also cited-only (`article.py:37-51`).
- Error states, loading skeletons, demo labelling, export/copy/refresh remain functional. Typecheck and production build pass.
- **Remaining:** no frontend automated tests; no browser E2E re-run after UI/API gating changes (prior screenshots predate changes); old stored live article still contains uncited ref 3; running frontend Docker container predates fixes.

### G. Persistence and observability — **PASS (93/100; LangSmith live UNVERIFIED)**

- SQLite schema unchanged: `research_runs`, `research_sources`, `agent_executions`, `pipeline_events`, `artifacts`, `drafts`, `fact_check_reports`, `approvals` (`backend/app/database/models.py`). Existing data preserved (2 runs: fixture demo + live approved); no destructive migration.
- New persisted artifact kind `post_edit_fact_check` stored via existing `artifacts` mechanism (`editor.py:251-252`; `workflow.py:105-117`); post-edit details in `AgentExecution.details`.
- Fact-check report schema extended with deterministic diagnostics (`dropped_claims`, `claim_coverage`, covered/total sentences, uncovered sentences) and persisted in `FactCheckRecord.payload`/artifacts (`schemas/factcheck.py:95-99`; `fact_checker.py:477-480`).
- SQLite checkpointer restart survival and orphan reconciliation still tested (`tests/test_workflow.py:403-454`).
- SSE: persisted events + pub/sub; **new automated tests**: direct live `follow=true` subscriber delivery/terminal close (`tests/test_api.py:373-408`) and terminal backlog replay with `follow=true` (`:409-421`). Remaining: keep-alive timeout branch/disconnect mid-stream not explicitly tested; no real browser SSE run after update; running container stale.
- Local JSONL tracing unchanged (always-on nested spans; previous live/fixture traces preserved). LangSmith optional mirroring still only fake-`RunTree` tested; no real LangSmith call ever made; local traces explicitly report `provider: local`.

### H. Docker and deployment — **PASS (88/100, with stale-image caveat)**

- `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml` unchanged; compose valid (`docker compose config --quiet` exit 0); healthcheck and `depends_on: service_healthy` present; bind mounts for `backend/data` and `traces`; internal `VITE_API_PROXY_TARGET=http://backend:8000`; ports 8000/5173.
- Containers running and healthy; frontend root and proxied `/api/health` return 200.
- **Critical deployment caveat:** verified via read-only `docker exec` that the running backend container does **not** contain `WORD_TOKEN_RE` or `post_edit_fact_check`; image created 2026-12-19T12:10:01Z, container started 2026-12-20T20:09:04Z. The fixes exist on the host working tree but are **not in the running Docker stack**. Fresh `docker compose up --build -d` not performed/verified in either session; no new dependencies were added, so rebuild is expected to succeed but is UNVERIFIED.
- Minor unchanged: frontend container serves Vite dev server; compose forwards subset of env settings; `docker compose config` can print resolved secrets (use `--quiet`).
- Port 8000 conflict diagnosis from v1 remains valid (Docker Desktop forwarder holds 8000 while stack runs; local uvicorn on 8000 would conflict).

### I. Testing quality — **PARTIAL (86/100)**

- Actual suite: **97 tests, all pass** (up from 68): `test_agents.py` 21, `test_research.py` 18, `test_fact_check.py` 10, `test_workflow.py` 10, `test_api.py` 9, `test_llm_client.py` 11, `test_tracing.py` 5, `test_text.py` 6, `test_providers.py` 7.
- **New/strengthened test areas:**
  - Unicode word counting/quote grounding: `tests/test_text.py:7-59`; Cyrillic Writer draft `tests/test_agents.py:597`.
  - Deterministic fact-check validation: `tests/test_fact_check.py:121-228` (claim not in draft, citation mapping mismatch, no-marker mapping, coverage gap, claim limit disclosure).
  - Post-Editor fact-check fallback: `tests/test_agents.py:515` and full graph `tests/test_workflow.py:456`.
  - Research relevance/off-topic filtering/reference filtering: `tests/test_research.py:244-321`, `tests/test_agents.py:546-596`, `tests/test_api.py:422`.
  - Approval gating: `tests/test_api.py:219-287` updated to assert 409 without ack then 200 with ack.
  - Provider mocked HTTP: `tests/test_providers.py:27-244` (Wikipedia, arXiv, Stack Exchange, Hacker News, RSS, DuckDuckGo, Composite).
  - SSE follow-mode: `tests/test_api.py:373-421`.
  - Workflow tests updated for scripted `post_edit_fact_check` and note-section coverage (`tests/fakes.py`).
- **Still mocked/not tested:** all DeepSeek behavior via `respx`/`ScriptedLLM`; all research providers via fakes/MockTransport; LangSmith via fake `RunTree`; no live DeepSeek/provider/LangSmith tests; no frontend unit/E2E tests (`frontend/package.json` has no test script); no real browser interaction test; no Docker rebuild/in-container test after fixes; SSE keep-alive/disconnect not explicitly tested; no test for `article_response` with legacy 39-word data (expected old data).
- Tests are meaningful assertions over actual code, not placeholders; but tests cannot prove real LLM semantic fact-checking quality or updated live provider behavior.

---

## 6. Agent-by-Agent Assessment (Updated)

| Agent | Module | Prompt | LLM | Structured I/O | State | Validation / error handling | Key tests | Status |
|---|---|---|---|---|---|---|---|---|
| Researcher | `researcher.py` | `prompts/researcher.py` (`PLAN_SYSTEM`, `EXTRACT_SYSTEM`) | Plan + extraction | `ResearchPlan`, `ExtractionResult`, `ResearchCorpus` | `research_corpus`, `research_questions`, `execution_metadata` | `ResearchUnavailableError`, quote/ref sanitization, Unicode quote grounding, zero-finding source exclusion + ref remap | grounding/sanitization/honest failure + exclusion test (`test_agents.py`) | PASS (C caveats) |
| Critical Analyst | `critical_analyst.py` | `prompts/critical_analyst.py` | Yes | `CriticalAnalysis` | `critical_analysis` | Ref sanitization; requires positions/conclusions/synthesis (only ≥1 enforced) | sanitization test | PASS |
| Outliner | `outliner.py` | `prompts/outliner.py` | Yes | `ArticleOutline` | `outline` | Requires corpus+analysis, ≥2 sections, title/thesis | 2 tests | PASS |
| Writer | `writer.py` | `prompts/writer.py` | Yes | `WriterOutput` → draft | `current_draft`, `previous_drafts`, `draft_version`, `revision_count`, resets `human_feedback` | Min length; strips H1/References; Unicode word count; invalid citations recorded (fact-checker blocks) | initial/revision/human, stripping, Cyrillic count test | PASS |
| Fact-checker | `fact_checker.py` | `prompts/fact_checker.py` | Yes | `FactCheckLLMOutput` → `FactCheckReport` | `fact_check_report`, `fact_check_history` | Deterministic claim presence, citation mapping, coverage, dropped-claim disclosure + existing guards; LLM semantic verdicts | 4 unit/report + 5 new deterministic + workflow | PASS architecture; PARTIAL semantic verification |
| Editor | `editor.py` | `prompts/editor.py` | Yes (+ invokes FactChecker) | `EditorLLMOutput` → `EditorialResult`, `FinalArticle` | `edited_article`, `final_article`, `editor_notes` | Citation preservation retry/fallback; post-edit fact-check with fallback to verified body; artifact stored | preservation/retry/fallback + post-edit rejection test + workflow test | PASS architecture; PARTIAL claim integrity for human edits |
| SEO Agent | `seo_agent.py` | `prompts/seo_agent.py` | Yes | `SEODraft` → `SEOResult` | `seo_metadata` | Requires final article; slug/dedupe/truncation | 2 tests | PASS |
| Human Approval | node `workflow.py:319-452`; API `routes.py:338-419` | N/A | No | interrupt payload | `approval_status`, `pipeline_status`, `human_feedback`, `human_revision_count` | Decision validation, atomic claim, persisted approval; acknowledgement required for edited/unverified | workflow + API tests (incl. 409 ack) | PASS |

---

## 7. LangGraph Workflow Assessment (Updated)

- **Graph unchanged and correct:** `START → researcher → critical_analysis → outliner → writer → fact_checker → (editor | writer) → editor → seo_agent → human_approval → (END | writer)` (`workflow.py:455-486`).
- **Conditional routing in code:** `route_after_fact_check` (`workflow.py:68-77`), `route_after_human_approval` (`workflow.py:80-87`), attached via `add_conditional_edges`.
- **Post-Editor verification:** executed **inside the Editor node** before final/SEO (`editor.py:119-155`); invokes `FactCheckerAgent.run(..., draft_override=..., purpose="post_edit_fact_check")`; reverted edits never reach final article; artifact stored (`editor.py:251-252`). If the original draft was not approved (max revisions), post-edit verification is skipped and article remains unverified.
- **State preservation/revision loop/human gate:** unchanged and verified by workflow tests (`test_workflow.py:63-454`), including SQLite restart resume without LLM calls; live persisted run used 3 revisions.
- **Honest unverified handling:** max-revision run continues to editor/SEO/gate with `fact_check_approved=False`; UI unverified + acknowledgement; human-edited mismatch also requires acknowledgement and backend 409.
- **Tests:** workflow suite now 10 tests, including post-Editor rejection fallback (`test_workflow.py:456`).
- Minor unchanged edge: `<=` in human revision route (`workflow.py:85`).

---

## 8. Research and Citation Quality Assessment (Updated)

**Strengths**
- Real network retrieval with 7 keyless providers, failure isolation and diagnostics; now covered by 7 mocked-HTTP provider tests.
- Canonical URL + title dedup, domain caps, credibility map, publication dates extracted from real metadata.
- **Fixed relevance:** token-based Unicode-aware relevance with conservative inflection suffixes; post-fetch content guard; regression tests reproduce the exact Real Python false positive and off-topic fetched page.
- **Fixed corpus hygiene:** fetched sources with zero grounded findings are excluded from corpus; refs renumbered contiguously; key facts/evidence/contradictions remapped.
- **Fixed references:** final article Markdown references and API `article.references` include only cited sources; sources tab still shows complete corpus.
- Anti-fabrication controls: source metadata never LLM-generated; Unicode-aware verbatim quote grounding; invalid refs dropped; honest failure when no usable sources/pages.

**Weaknesses / remaining**
- Relevance remains heuristic; not re-run against live providers on updated code.
- **Legacy stored live run** (`9baed643…`) still contains the Real Python source (ref 3) and its old final article; data intentionally not migrated/deleted. New runs use fixed code.
- Contradiction detection and Critical Analyst conflicts remain LLM-only.
- Finding statements (not quotes) remain unverified against excerpts.
- `citation_map` is still trivial identity `{n: n}`; meaningful mapping is in `claims[].cited_source_refs`/`supporting_source_refs` plus deterministic draft-marker checks.
- Provider tests are mocked; no live provider integration test after fixes.

---

## 9. Fact-Checking Assessment (Updated)

**Strengths**
- All four required statuses (`VERIFIED`, `PARTIALLY_SUPPORTED`, `UNSUPPORTED`, `CONTRADICTED`) implemented and persisted.
- Deterministic validators now cover:
  - claim presence in draft (`claim_not_in_draft`, downgraded to `UNSUPPORTED`);
  - report cited refs vs inline draft markers (`incorrect_citation` on mismatch/no marker);
  - coverage of citation-bearing draft sentences (`claim_coverage_gap` when <50%);
  - dropped claims beyond 30 disclosed (`dropped_claims` + summary);
  - existing invalid/missing/unsupported/mismatch citation guards; empty claim set rejected.
- Any citation issue blocks approval (`approved` requires zero unsupported/contradicted and zero citation issues).
- Rejected drafts return to Writer with actionable instructions; loop/max revisions enforced (tests + live run).
- **Post-Editor fact-check** verifies edited approved drafts and reverts unsupported edits to fact-checked body; artifact + execution details persisted; tests at unit and full-graph level.
- Unresolved issues disclosed in events/pending approval/UI; unverified status preserved after human approval.
- Human-edited articles: backend + UI require explicit acknowledgement when fact-check is stale; mismatch flag remains visible.

**Weaknesses / remaining**
- Semantic support verification (does cited excerpt actually entail claim?) still one LLM call; deterministic validators check structure/presence/mapping/coverage, not meaning.
- Coverage threshold 50% can pass partially verified drafts (approved fixture sits at exactly 50%); claims omitted beyond threshold not detected.
- 30-claim per-pass cap remains (now disclosed, still limits long articles).
- Post-Editor verification uses the same LLM fact-checker and only runs when pre-editor draft was approved; unapproved drafts stay unverified (by design) and skip post-edit check.
- Human edits are acknowledged/gated but not automatically re-verified (article stays stale relative to report; `checked_draft_matches_article=False`).
- All fix tests use scripted LLM reports; no real DeepSeek verification of updated prompts after fixes.

---

## 10. Frontend/Backend Integration Assessment (Updated)

- Seven pages remain real-API wired, with error/loading/empty states and no mock data or fake progress.
- **Fixed in code:** word count displays for new runs are correct for non-Latin scripts (backend Unicode counter); approval UI treats stale fact-check (`checked_draft_matches_article=false`) as unverified, requires acknowledgement checkbox, sends `acknowledge_unverified`; backend returns 409 without ack for human-edited/unverified/draft-mismatch articles.
- Approval API contract: `ApprovalRequest` (`schemas/api.py:203-210`), route (`routes.py:338-419`), client (`api.ts:92-96`), page (`ApprovalPage.tsx:248-262, 493-523`).
- Final article references/API references filtered to cited sources; article page reference sidebar only cited refs.
- Typecheck + production build pass.
- **Remaining:** no frontend automated tests or browser E2E after UI change; prior browser screenshots predate fixes; existing stored live run still displays 39 words and old article references include ref 3; running containers use pre-fix frontend image.

---

## 11. Database and Persistence Assessment (Updated)

- All required entities persist as before (`models.py`): runs, sources, executions, events, artifacts, drafts, fact-check reports, approvals.
- New persisted data: `post_edit_fact_check` artifact (via `artifacts` table) and extended fact-check report payload fields (`claim_coverage`, `covered_claim_sentences`, `total_claim_sentences`, `uncovered_claim_sentences`, `dropped_claims`); schema-compatible with old rows (defaults).
- SQLite checkpointer restart survival tested; existing `backend/data/devdigest.db` preserved unchanged (2 runs; live approved run still `final_word_count=39`; sources still include realpython.com ref 3).
- No destructive migrations performed; Docker data volume unchanged.

---

## 12. Observability Assessment (Updated)

- Local JSONL tracing unchanged (always-on nested spans, durations, inputs/outputs, errors/metadata); previous real live trace and fixture traces preserved.
- SSE: persisted event log + in-process fan-out unchanged; **new automated coverage** for `follow=true`: direct route-generator live subscriber streaming to terminal event (`tests/test_api.py:373-408`) and `follow=true` terminal backlog replay (`:409-421`). Keep-alive timeout and mid-stream client disconnect not explicitly tested; no live browser SSE run after fix; running container stale.
- Optional LangSmith mirroring implemented with `RunTree` + fake tests only; **no real LangSmith calls/URLs**; `.env` LangSmith key empty; `/api/health` reports `tracing_mode=local`; all traces remain local.

---

## 13. Docker Assessment (Updated)

- `docker compose config --quiet` passes; containers running and healthy (backend healthy on 8000, frontend on 5173); frontend root and proxied `/api/health` HTTP 200.
- **Running containers do not include fixes:** read-only `docker exec` found `WORD_TOKEN_RE` count 0 and `post_edit_fact_check` count 0 in the backend container; container image created 2026-12-19T12:10:01Z (pre-fix), container started 2026-12-20T20:09:04Z. No rebuild/restart performed during fix session or update.
- No new dependencies were added and Dockerfiles were not changed, so `docker compose up --build -d` is expected to work, but the rebuilt image was **not verified**. Until rebuilt, the running Docker app serves old behavior (old word count bug, old fact-check, old frontend gating).
- Minor unchanged: frontend dev server in container; subset env forwarding; `docker compose config` default output contains resolved `.env` secrets (use `--quiet`).
- Port 8000 conflict explanation unchanged: Docker Desktop forwarder for `devdigest-backend-1`; no local uvicorn process at check time.

---

## 14. Security, Configuration and API Key Handling

- `.env` was not read out/printed or modified during fix/update; prior inspection only checked key names/emptiness. `DEEPSEEK_API_KEY` is set, `LANGCHAIN_API_KEY` empty, `LANGCHAIN_TRACING_V2=false`.
- Only `DEEPSEEK_API_KEY` mandatory; no hardcoded credentials in app code (test fakes only); 401/403 errors surface configuration error without leaking key (`client.py`; test `test_auth_error_is_not_retried_and_does_not_leak_key`).
- API key passed to backend via environment in local `.env` and compose interpolation (`${DEEPSEEK_API_KEY:-}`). Docker secrets are not injected into frontend.
- `docker compose config` prints resolved env values by design; avoid sharing raw output (update used `--quiet`).
- Approval gating prevents accidental approval of edited/unverified articles without explicit acknowledgement (backend 409 + UI checkbox).
- No authentication/authorization/multi-tenancy on API — out of scope for stated local assignment, noted as optional hardening.
- Research fetcher uses timeouts, size cap, content-type filter; SSRF protections not comprehensive (local assignment context).

---

## 15. Remaining Issues (Prioritized)

### Critical
- **None identified in the repository code for the mandatory assignment requirements.** The previously critical code defects (ASCII word count, research relevance leak/cited References, Editor no re-verification, stale README) have fixes + regression tests in the working tree. **Caveat:** running Docker containers do not yet contain the fixes, and no live DeepSeek/provider/browser verification was performed on the fixed code.

### Important
1. **Semantic fact-check verification still depends on the LLM.** Deterministic checks validate claim presence, citation-marker mapping, and coverage (≥50%), but a claim marked `VERIFIED` with internally consistent refs/excerpts can still be factually wrong if the LLM misjudges meaning. Supporting-ref truth is not independently checked; 30-claim cap and 50% coverage threshold remain limits.
2. **Running Docker stack is stale.** Containers were built 2026-12-19 and verified (via read-only grep) to lack the new code. Must rebuild/restart (`docker compose up --build -d`) to deploy fixes in Docker and re-verify health/UI. Fresh build is UNVERIFIED.
3. **Fixes not live-verified with real services.** No new DeepSeek call, live provider search, real LangSmith call, or browser E2E after fixes; all new behavior is covered by mocked/scripted tests and static inspection. Prior live run is pre-fix evidence.
4. **Existing stored live run not migrated.** `backend/data/devdigest.db` live run still has `final_word_count=39` and source ref 3 `realpython.com` in old final article/references; new runs use fixed code. No data was deleted/altered.
5. **Human-edited articles are gated but not re-fact-checked.** After manual edit, fact-check remains stale (`checked_draft_matches_article=False`), approval requires acknowledgement, but no automatic re-verification occurs.
6. **No frontend automated tests / browser E2E.** Approval gating UI/API changes verified by backend API tests + TypeScript/build only; prior screenshots predate changes.

### Minor
- `citation_map` remains `{n: n}` (`fact_checker.py:476`); meaningful mapping lives in the claim refs/deterministic checks.
- Critical Analyst prompt/validation minimum-position gap (prompt asks ≥2; code enforces ≥1) (`critical_analyst.py:138-143`; `prompts/critical_analyst.py:70-75`).
- `/api/health` hardcodes `"database": "sqlite"` (`routes.py` health dict) regardless of `DATABASE_URL`.
- `route_after_human_approval` `<=` edge (`workflow.py:85`); API guard prevents normal reachability.
- Writer still records but does not block invalid citations at write time (`writer.py:143-145`); fact-checker blocks.
- Cosmetic `iflen` variable in `researcher.py::_normalize_plan`.
- Docker frontend runs Vite dev server (`frontend/Dockerfile`), not production preview; compose forwards subset of env vars.
- SSE keep-alive/timeout and mid-stream disconnect branches not explicitly tested; direct live-generator test simulates subscriber delivery/terminal close only.
- No frontend test script / no automated browser tests.
- README does not explicitly note running Docker containers predate fixes (it says containers were verified running; true, but stale relative to code).
- `.env` secrets visible in default `docker compose config` output (standard behavior; use `--quiet`).
- No auth/multi-tenancy on API endpoints (out of scope for assignment).

### Optional improvements
- Raise deterministic claim-coverage threshold and/or validate claims against evidence with lexical semantic overlap; consider independent second verification pass for high-risk claims.
- Re-fact-check human edits on save or offer "re-run fact-check" action.
- Backfill/migrate old stored run word counts/references only with user consent (data currently preserved).
- Add frontend Vitest/React Testing Library + Playwright smoke tests for approval gating and SSE UI.
- Add mocked tests for SSE keep-alive/timeout/disconnect and real-provider live smoke test optional flag.
- Docker production build for frontend; explicit forwarding of all env variables; optionally auto-rebuild verification script.
- Dynamic `/health` database field; tighten Critical Analyst validation; remove `<=` edge; early block invalid citations in Writer.
- Verify real LangSmith mirroring with a user-provided account if desired.

---

## 16. Component / Function Evidence Index (Updated)

| Area | File:lines |
|---|---|
| Unicode text helpers / word count | `backend/app/core/text.py:33-48, 89-111` |
| Fact-check deterministic helpers & report | `backend/app/agents/fact_checker.py:32-128, 132-482, 485-570` |
| Fact-check schema additions | `backend/app/schemas/factcheck.py:18-36, 95-99` |
| Fact-check prompt update | `backend/app/prompts/fact_checker.py:25` |
| Editor post-edit verification/fallback | `backend/app/agents/editor.py:7, 119-175, 191-202, 225-252` |
| Research relevance (token/Unicode) | `backend/app/services/research/credibility.py:199-232, 235-254` |
| Post-fetch relevance guard | `backend/app/services/research/service.py:240-305` |
| Researcher zero-finding exclusion/ref remap | `backend/app/agents/researcher.py:139-210` |
| Cited-only final references | `backend/app/services/article.py:37-51` |
| Article API cited-only references | `backend/app/services/read_models.py:319-347` |
| Approval request schema | `backend/app/schemas/api.py:203-210` |
| Approval gating backend | `backend/app/api/routes.py:338-419` |
| Approval gating frontend | `frontend/src/pages/ApprovalPage.tsx:248-262, 493-523`; `frontend/src/services/api.ts:92-96` |
| LangGraph workflow (unchanged topology) | `backend/app/graph/workflow.py:68-87, 105-117, 120-316, 319-452, 455-486` |
| SSE endpoint | `backend/app/api/routes.py:187-251` |
| DeepSeek client | `backend/app/llm/client.py:80-297` |
| Config/secrets loading | `backend/app/core/config.py:14-137` |
| Persistence models | `backend/app/database/models.py:29-203` |
| Local/LangSmith tracing | `backend/app/services/tracing.py:45-229` |
| New text tests | `backend/tests/test_text.py:7-59` |
| New provider tests | `backend/tests/test_providers.py:27-244` |
| New fact-check deterministic tests | `backend/tests/test_fact_check.py:121-228` |
| Editor/reference/researcher regression tests | `backend/tests/test_agents.py:515-608` |
| Workflow full-graph/post-edit tests | `backend/tests/test_workflow.py:76-454, 456-488` |
| API approval/SSE/reference tests | `backend/tests/test_api.py:219-287, 373-466` |
| Research relevance regression tests | `backend/tests/test_research.py:244-321` |
| Fixture updates for post-edit fact-check | `backend/tests/fakes.py` (`standard_responses`, `fact_check_approved_with_note_payload`) |
| README updated status/limitations | `README.md:9-15, 76-103, 283-290, 358, 588-590, 688-692, 756-800, 807-825` |
| Docker files | `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `.dockerignore` |
| Live run & stored data | `backend/data/devdigest.db` run `9baed643-f140-48b7-b4f8-7e694b26bcea`; `traces/runs/9baed643-f140-48b7-b4f8-7e694b26bcea.jsonl` |
| Screenshots | `docs/screenshots/` (13 PNGs; pre-fix captures) |

---

## 17. Explicit List of Features That Remain Unverified (After Fixes)

1. **Updated code against live DeepSeek API** — no new live calls after fixes; prior live run (`9baed643…`) is pre-fix evidence. New deterministic validators, post-Editor verification, and updated fact-check prompt have only mocked/scripted coverage.
2. **Real LangSmith mirroring** — no key/account used; only fake `RunTree` tests; all traces are local JSONL.
3. **Live web providers after relevance/filter changes** — provider implementations tested with mocked HTTP; previous live retrieval snapshot predates fixes and still inspired the regression test. No live DDG/Wikipedia/arXiv/StackExchange/HN/RSS calls during fix/update.
4. **Rebuilt Docker images containing fixes** — compose config valid and running containers healthy, but container image is pre-fix (verified via read-only grep); `docker compose up --build -d` not executed/verified.
5. **Browser/E2E interaction after UI/API gating change** — typecheck/build pass; no headless/manual browser test run after changes; prior screenshots show old UI state.
6. **SSE over real network/browser with keep-alive/disconnect** — automated direct generator and terminal-backlog tests pass; real browser connection after fix, keep-alive timeout/disconnect path not exercised live.
7. **Post-Editor fact-check with real LLM on long articles** — fallback/acceptance paths tested with `ScriptedLLM`; real-model behavior/limits unverified after fix.
8. **Existing stored live run migration** — old DB row remains 39 words / ref 3 Real Python in old article; no backfill performed (intentional data preservation).
9. **Multi-worker / multi-instance deployment** — single-process runtime/SSE pub-sub by design; unverified under multiple workers.
10. **Security hardening beyond assignment scope** — no auth/authorization; SSRF/media edge hardening not audited beyond existing fetch limits.

---

## 18. Final Verdict

**Overall compliance: 89% (v1: 86%).** The repository code now satisfies the core university assignment requirements: six distinct mandatory agents plus Critical Analysis, real LangGraph StateGraph orchestration with conditional fact-check loop and backend human approval interrupt, a real DeepSeek integration path, real keyless research infrastructure, SQLite persistence with checkpoints and tracing, real frontend/backend integration, Docker configuration, and a substantial automated test suite (97 passing). The previously critical functional defects in code (ASCII word counting, relevance/Reference leakage, lack of Editor re-verification, stale approval gating, stale README claims) have targeted fixes with regression tests.

It is **not technically perfect nor fully live-verified**: fact-check semantic judgment remains LLM-dependent with a 50% coverage threshold and 30-claim cap; research contradictions/statements remain LLM-derived; human edits are gated by acknowledgement rather than re-verified; all tests are offline/mocked; no frontend automated tests exist; the running Docker stack is a pre-fix image; and the old live run's stored data remains unchanged. These are documented partial/engineering-quality limitations, not missing mandatory agents/workflow.

For assignment compliance purposes, the codebase is substantially compliant and appears to meet the requirements, **provided** the updated code is what is demonstrated (rebuild Docker or run locally), the README/audit limitations are acknowledged, and any live demo avoids claiming real-LLM verification of the new deterministic/post-edit behavior unless a live run is performed.

---

*End of updated audit report (v2, audit update date 20 December 2026). Historical v1 findings and statuses are preserved in Section 4; outdated claims superseded by verified code/tests have been replaced. No code, `.env`, data, traces, examples, screenshots, or UI were modified during this documentation update.*
