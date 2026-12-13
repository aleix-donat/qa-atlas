# Architecture

```
React SPA ──/api/v1──► FastAPI ──► services ──► SQLAlchemy ──► PostgreSQL (SQLite for dev/tests)
                          │            │
                          │            ├─ risk engine (diff parse → factors → plan)
                          │            ├─ execution manager ─► child process per browser test (Playwright)
                          │            │                      └► in-process httpx for API tests
                          │            ├─ investigation / flaky / visual / a11y / exploration engines
                          │            └─ AI service (Anthropic | Mock | none) — advisory only
                          └─ TargetPolicy guards every outbound request
Demo app "ShopLite" (separate FastAPI app, 10 toggleable defects) is the system under test.
```

## Key flows
1. **Change impact**: a diff is parsed into files/hunks; each file maps to components; five factors (change magnitude, sensitivity, criticality, history, dependency with 0.6/hop decay) are combined as `score = 100·Σ wᵢfᵢ` with project-configurable normalised weights. Tests linked to affected components above the threshold are selected; others are excluded **with a reason**. Everything shown is derived from stored factors, so each score is explainable.
2. **Execution**: orchestrator creates an Execution, schedules tests on a bounded pool; browser tests run in a child process (JSON in, `RESULT:` line out) that is hard-killed on timeout/cancel; evidence (screenshot, DOM, trace, console, network, app logs) is stored and redacted.
3. **Investigation**: rules build findings in three tiers — *confirmed observation*, *probable explanation*, *unverified hypothesis* — and classify the likely cause with a confidence that is a relative weight, not a probability. The AI may add hypotheses (always unverified, evidence ids validated) and a summary. A human confirms or dismisses.
4. **Flaky intelligence**: rolling window of 30 runs, minimum 5; retry recoveries count as half a failure; same-version mixed results flagged.
5. **Generation**: AI proposes DSL tests from a route/component; schema validation + lint + safety check; stored as pending; human approval required before it joins the suite.
6. **Governance**: audit log for every mutation; allowlist/limit changes via four-eyes change requests.

## Data model
~27 tables (Alembic migration `0001_initial_schema`): project/application/version/route/component, git change + risk assessment, test case/suite, execution/result/evidence, investigation + human review, flaky metric, proposals, exploration runs/steps/findings, a11y scans, visual baselines/comparisons, AI usage, audit, allowlist, change requests, runtime settings.

## Honesty about data
Seeded history is marked `trigger="seed"` and the UI labels it. AI output is labelled with provider/model; mock output is labelled "mock".
