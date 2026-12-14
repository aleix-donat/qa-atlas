# QA Atlas — quality cartography

QA Atlas answers: *what changed, what is risky, what should we test, what failed and why, and what can we trust?* It combines change-impact analysis, test execution, evidence-based failure investigation, flaky-test analytics, exploratory testing, accessibility/visual checks and human-approved AI test generation — with a security-first design.

**Want to try it?** Jump to the [Quick start](#quick-start-docker): five steps, only Docker required, and the sign-in token is generated for you.

**Just want to see it?** Watch the [2-minute guided demo](docs/demo/qa-atlas-demo.mp4) (annotated walkthrough: requirement, risk-based test selection, safe execution, failure investigation).

![Overview](docs/screenshots/overview.png)
![Failure investigation](docs/screenshots/failure-investigation.png)
![Change impact](docs/screenshots/change-impact.png)

Command palette: `Ctrl K`. Dark theme: [failure analysis](docs/screenshots/failure-investigation-dark.png) · mobile: [failure analysis](docs/screenshots/failure-investigation-mobile.png) · design system: [docs/design/DESIGN_SYSTEM.md](docs/design/DESIGN_SYSTEM.md)

More: [execution center](docs/screenshots/execution-center.png), [flaky](docs/screenshots/flaky.png), [generation](docs/screenshots/generation.png), [tests](docs/screenshots/tests.png).

## Highlights
- Explainable risk scoring over a diff, with included **and excluded** tests and reasons.
- Investigation separates *confirmed observations*, *probable explanations* and *unverified hypotheses*; the AI can never upgrade a tier.
- Tests are declarative data — generated tests are never executed as code.
- SSRF-safe target policy, four-eyes approval for allowlist/limit changes, full audit trail.
- Demo app with 10 switchable defects; real backend data on all 11 screens (seeded history is labelled).

## Quick start (Docker)
You only need [Docker Desktop](https://www.docker.com/products/docker-desktop/) (or Docker Engine with Compose). From the repository root:

**1. Create your `.env`** — this generates random tokens and prints the one you will sign in with:
```powershell
powershell -ExecutionPolicy Bypass -File scripts/init-env.ps1
```
On macOS / Linux use `sh scripts/init-env.sh` instead.

**2. Start everything** (the first build takes a few minutes):
```powershell
docker compose up --build
```

**3. Open <http://127.0.0.1:8080>** (if that port is busy, add `FRONTEND_PORT=8081` to `.env` and use that port instead).

**4. Sign in:** paste the **admin token** printed in step 1 into the *API token* field and press *Sign in*. It is also in your `.env`, in the line `QA_ATLAS_TOKENS=admin:<token>,...` — the token is the part after `admin:`. (Roles: `viewer` reads, `engineer` runs and approves tests, `admin` also changes settings.)

**5. Load the sample data:** open **Settings → Demo lab** and click **Load demo project**. Then follow the demo flow below.

> Without an Anthropic API key, test proposals come from a deterministic mock provider instead of Claude (it is labelled `mock` in the UI). Set `QA_ATLAS_ANTHROPIC_API_KEY` in `.env` to use Claude.

To stop: `Ctrl+C`, then `docker compose down`. Without Docker see [DEVELOPMENT.md](DEVELOPMENT.md).

## Demo flow
Settings → Demo lab → Load demo project → Overview → Change Impact: choose **Simulate on demo app**, simulate the scenario *Refactor checkout and payment totals* → **Run prioritised plan** → Failure investigation: open the failed checkout test → confirm as defect → Flaky intelligence → Test generation: propose and approve → Accessibility & visual → Settings & audit.

## Configuration
Environment variables prefixed `QA_ATLAS_` (see `.env.example` and `backend/app/core/config.py`). AI: set `QA_ATLAS_ANTHROPIC_API_KEY` for Claude; otherwise the labelled mock provider or degraded mode is used.

## Tests
See [TESTING.md](TESTING.md). Docs: [ARCHITECTURE](ARCHITECTURE.md) · [SECURITY](SECURITY.md) · [API](API_DOCUMENTATION.md) · [DECISIONS](DESIGN_DECISIONS.md) · [HANDOFF](HANDOFF.md).

## Limitations
Demo-grade authentication; DNS rebinding not fully mitigated; exploration cannot be hard-killed; Chromium only; the anthropic provider path is tested with mocks, not a live key. See [SECURITY.md](SECURITY.md).

## Roadmap
SSO/OIDC, queue-based workers, Firefox/WebKit, real repo connectors, egress network policy.

## License
MIT, see [LICENSE](LICENSE). The ShopLite demo app and all demo data are synthetic.
