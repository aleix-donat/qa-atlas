# Design decisions

| Decision | Why | Trade-off |
|---|---|---|
| Tests are declarative DSL, not code | Removes generated-code execution as an attack surface; reviewable and diffable | Less expressive than raw Playwright; rendered code is display only |
| Child process per browser test, tree-kill on timeout | Hang/crash isolation and a hard stop | Process start cost per test |
| Allowlist + resolved-IP checks + per-request route checks | Defence in depth against SSRF | DNS rebinding not fully closed (documented) |
| Rule-based investigation first, AI second | Reproducible and testable; AI can't invent confirmed facts | Rules are hand-written heuristics |
| Three evidence tiers, AI cannot promote tier | Prevents LLM hallucination becoming "fact" | More UI complexity |
| Confidence = relative weight, labelled as not a probability | Avoids false precision | Less "impressive" number |
| Four-eyes for allowlist/limits | Role separation; no single admin widens scope | Needs two admin tokens |
| SQLite for tests/dev, PostgreSQL for deployment | Fast tests; realistic deploy | Postgres only verified by migration + stack run |
| Static bearer tokens | Small, auditable, fails closed | Not real identity management |
| Hand-rolled SVG charts | No heavy dependency; accessible | Fewer chart features |
| Mock AI provider with deterministic handler | Tests and demos run offline; degraded mode is explicit | Mock output is canned, labelled as such |
| Exploration in a thread | Shares the browser lifecycle simply | Not hard-killable; bounded by budgets |
| "Survey" visual system with CSS tokens, no UI framework | Distinct identity, small bundle (87 kB gz JS), full control of a11y | Every component is hand-maintained; see docs/design/DESIGN_SYSTEM.md |
| Status = glyph + word + colour | Colour-blind safe, readable in print | Slightly denser badges |
| "Risk Analysis", "Test Planning", "Evidence Explorer" are sections, not routes | No placeholder screens; the workflow stays in one place | Not directly deep-linkable except by scroll |
| Self-hosted fonts via fontsource | Works offline / in Docker, no third-party requests | ~100 kB of font files |
