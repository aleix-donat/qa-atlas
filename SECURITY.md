# Security

QA Atlas drives real browsers and HTTP clients against configured targets and feeds untrusted content to an LLM. This document states what is protected, how, and — equally important — what is **not**. No claim of perfect security is made.

## Threat model

| Asset | Threat | Mitigation |
|---|---|---|
| Internal network / cloud metadata | SSRF through targets, redirects, browser sub-requests | `TargetPolicy`: http/https only, no URL credentials, host:port allowlist, metadata hosts/IPs always blocked, private/loopback/link-local blocked unless the allowlist entry sets `allow_private`, resolved IPs checked, API client never follows redirects, Playwright `route` re-checks every browser request |
| Host running Atlas | Execution of generated code | Tests are declarative DSL data validated by Pydantic. Rendered Playwright code is display-only and never executed. `security/codecheck.py` (AST) rejects dangerous constructs in any code shown for review |
| LLM behaviour | Prompt injection from page content, diffs, logs | Untrusted data wrapped in `<untrusted_data>` with sanitised delimiters; injection-pattern detection flags content; model output must pass schema validation; the model cannot upgrade a finding's evidential tier; hypotheses citing non-existent evidence ids are dropped; AI output never executes anything |
| Secrets | Leakage via logs, evidence, prompts | Redaction layer (`security/redact.py`) on logs, stored network/console evidence and prompt inputs; `.env` ignored by git; `.env.example` has placeholders only |
| Configuration integrity | Silent widening of scope or limits | Allowlist and limit changes are *change requests* approved by a **different admin** (four-eyes); every decision is audited |
| API | Unauthenticated use, privilege escalation, abuse | Bearer tokens with roles viewer < engineer < admin; empty token config means the API refuses everything (fail closed); rate limiting on POST/PATCH; uniform error envelope without stack traces |
| Generated tests | Unreviewed AI content entering the suite | Proposals are `pending` until a human approves; approval and rejection are audited and attributed |
| Evidence store | Unbounded growth, stale sensitive data | Retention purge (`POST /maintenance/retention`); artifacts served only through authenticated endpoints |

## Role separation
User permissions (roles) are distinct from system limits (concurrency, timeouts, exploration budgets). Users cannot exceed system limits; changing them requires an approved change request.

## Known limitations (be honest about these)
- **DNS rebinding / TOCTOU**: hostnames are resolved and checked, but the browser or HTTP client resolves again when connecting. A hostile DNS server could return a different address. Mitigation in production: network-level egress controls (container network policy), which this repo does not ship.
- **Browser in a container uses `--no-sandbox`** (`QA_ATLAS_BROWSER_NO_SANDBOX`, enabled in the Docker image) because Chromium's sandbox needs privileges containers normally lack. The container is then the only isolation boundary. Do not point Atlas at hostile sites.
- **Exploration runs in a thread** and cannot be hard-killed like test child processes; it is bounded by page/action/time budgets and cooperative cancellation.
- **Token auth is deliberately simple** (static bearer tokens from the environment, hashed in the actor id). There is no user database, SSO, token rotation or per-token expiry. Put it behind a real identity-aware proxy for anything beyond a demo.
- **No TLS termination** in the compose stack; the frontend binds to 127.0.0.1 only.
- Injection detection is heuristic; the structural defences (schema validation, no code execution, tier immutability, human approval) are the real controls.
- Demo credentials in `.env` for local runs are placeholders and must not be reused.
- Dependency auditing runs advisory-only in CI (`pip-audit`, `npm audit`); findings need manual triage.

## Reporting
This is a portfolio project; open an issue or contact the maintainer privately for vulnerabilities.
