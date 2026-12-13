# Changelog

## 1.5.0 - no default-looking patterns
- Status badges are solid cut-corner chips (no outline-and-tint boxes); tags are plain `#text`, AI tags a solid chip.
- Notices are ruled bands with a run-in label; buttons are key-style blocks; the accent panel uses a double border.
- All side stripes removed (exploration path, metrics, palette, vertical tabs, selected table rows, toasts).
- Square corners everywhere; findings are ruled ledger rows with square tier indexes C / P / H.
- Type: Schibsted Grotesk replaces Plus Jakarta Sans.
- Fix: long status text no longer widens Settings on mobile.
- Fix (backend): request sessions committed after the response was sent, so a fast GET right after a POST (for example "Load demo project", then the project list) could miss the write. Routes now use `Depends(get_db, scope="function")`; requires FastAPI >= 0.121.
- Fix (frontend): only the newest project refresh may update state; the "ready" toast now appears after the data has reloaded.
- Docs: DESIGN_SYSTEM.md rewritten for the current identity; screenshots regenerated.

## 1.4.0 — sky & white
- Palette: white surfaces, sky-blue accent and chrome, slate text; teal/amber/crimson status; dark theme in deep sky navy.
- Type: Plus Jakarta Sans only (code blocks keep a system monospace); sentence-case labels, no letter-spaced uppercase.
- Soft cards (radius 8-14px), pill buttons and status pills, round-icon callouts. Supersedes the hard-geometry, underline-pattern badges and vertical-tab notices of 1.3.0.

## 1.3.0 — new identity
- Palette: cold blueprint paper, ink navy, cobalt accent, signal lime; teal/amber/crimson status colours (light and dark designed separately). The warm cream/orange scheme is gone.
- Type: Plus Jakarta Sans, self-hosted.
- Status badges: no glyphs or boxes; text with a patterned underline (solid, dashed, dotted, double, striped) so state never depends on colour; failures and critical are solid blocks.
- Notices: framed panels with a vertical label tab (NOTE / CAUTION / DEMO / OK) instead of a tinted box with a left stripe.

## 1.2.1 — benches for the remaining screens
- Exploratory (path / page capture + findings / page register), Test Generation (review queue / spec + code / validation + decision), Visual Regression and Accessibility (registers + inspectors) rebuilt as split benches; run/scan/proposal selection published to the context strip.

## 1.2.0 — instrument architecture
- Sidebar replaced by command bar + section strip + contextual strip; command palette (`Ctrl K`, `/`, `#id` jumps); live system status from `/health`.
- Hard geometry (radius 0), offset-shadow controls, uppercase technical titles; no rounded cards.
- Screens recomposed as split workspaces: forensic Failure Analysis workstation with resizable reasoning panel, dependency graph for Change Impact, register + inspector for Test Suites, instrument-style Live Executions, reliability laboratory, operations board, console-style Settings and Applications.
- Table: sorting, arrow-key selection. Drawer-based detail replaced by inline inspectors on Tests and Executions.
- Quality screens no longer duplicate the section strip with in-page tabs.
- Tests: 28 frontend tests; UI e2e and screenshot script updated.

## 1.1.0 — visual redesign ("Survey")
- New original identity: warm-mineral light and graphite dark themes, signal-orange accent, IBM Plex (self-hosted), QA/ATLAS mark and wordmark.
- Navigation regrouped by workflow (6 groups, 13 entries); breadcrumbs, skip link, off-canvas rail below 900px.
- All 11 screens redesigned with per-screen layouts; Failure Analysis now has a verdict, diagnosis, clickable evidence workbench, three-tier findings and a human-decision block.
- New primitives: Dialog/confirm, Drawer, Toasts, Segmented, keyboard Tabs, Panel tones, status glyphs; tables become record lists on mobile; tab state in the URL.
- Charts rebuilt with real-data readouts, seeded history hatched, low confidence hatched.
- No API, backend or workflow changes. Only new dependencies: three `@fontsource` font packages.
- Tests: 23 frontend tests (was 15); UI e2e and screenshot script updated; screenshots regenerated (incl. dark and mobile).

## 1.0.0 — initial release
- Change-impact engine with explainable risk scores and configurable weights.
- Execution center (browser + API tests, retries, cancel, evidence capture).
- Failure investigation with evidence tiers and human review.
- Flaky-test intelligence; exploratory testing under safety policy.
- Accessibility (axe-core) and visual regression.
- AI-assisted test generation with validation and approval; mock/degraded modes.
- ShopLite demo app with 10 defects; 11-screen SPA; audit + four-eyes change requests.
- Docker/compose and GitHub Actions workflows (not yet run on GitHub).
