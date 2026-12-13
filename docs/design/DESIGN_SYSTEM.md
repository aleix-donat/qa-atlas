# QA Atlas design system (1.5.0)

Identity: a calm, light "sky & white" workstation. White work surfaces on a pale sky ground, deep navy ink, one sky-blue accent. Status is always carried by a word plus colour, never colour alone. The look deliberately avoids the common generated-UI patterns: no tinted boxes with a coloured outline, no side stripes, no pill badges with glyphs, no letter-spaced uppercase mono labels.

Everything lives in `frontend/src/styles.css` (tokens + components), `ui.tsx` (primitives), `charts.tsx` (data viz), `shell.tsx` / `App.tsx` (shell) and `brand.tsx` (mark, wordmark, login art).

## Shell
Three stacked, sticky horizontal bands:
1. **Command bar**: mark and wordmark on a solid sky block, project selector, target environment, command-palette trigger (`Ctrl K` or `/`), live system status from `/health`, role, theme toggle, sign-out.
2. **Section strip**: all screens in labelled groups, numbered, no dropdowns. The active link has a sky underline.
3. **Context strip**: project, target URL, latest version, plus items published by the active screen (`useStrip`).

**Command palette.** Anchored under the bar. Screens, projects, theme, sign-out and numeric jumps (`#42` opens execution 42, or the failure analysis of result 42). Arrow keys, Enter, Esc.

## Tokens
| Group | Tokens (CSS custom properties) |
|---|---|
| Surface | `--bg` `#eef7fd`, `--surface` `#fff`, `--surface-2`, `--dark` `#0b86d4` (sky panels with white text) |
| Ink | `--text` `#0c2a43`, `--text-2`, `--text-3`, `--line`, `--rule` `#c2dcf0` |
| Accent | `--accent` `#0b8fdc`, `--accent-ink` `#0369a1` (text-safe), `--accent-bg` |
| Semantic | `--ok` `#0b7a5e`, `--warn` (amber), `--bad` `#c2243f`, `--crit`, `--info`, `--idle` (+ `-fill` and `-bg` variants) |
| Type | **Schibsted Grotesk** 400-800 for everything, self-hosted through `@fontsource/schibsted-grotesk` (no CDN). Code, logs and diffs use the system monospace stack (`--font-code`). Sentence case throughout; tabular numerals on figures |
| Shape | Square corners everywhere (`--r: 2px`, `--r-lg: 3px`, panels 0), hairline rules instead of shadows. Only the loading spinner is round |
| Motion | `--t-fast --t-med`, `--ease`; all disabled under `prefers-reduced-motion` |
| Breakpoints | 1280 and 1180 (multi-column workstations collapse), 900 (shell and consoles stack), 720 (tables become record lists) |

The dark theme is a deliberate second palette under `[data-theme="dark"]` (deep sky navy, accent `#4cb8f5`), not an inversion. The toggle stores `qa-atlas-theme` in `localStorage` and defaults to `prefers-color-scheme`.

## Component language
| Element | Treatment |
|---|---|
| **Status badge** | Solid colour chip with light text and one cut corner (bottom right). State colours: ok teal, bad crimson, warn amber (dark text), running blue, hot orange, critical deep crimson, idle slate |
| **Tag** | Plain text with a leading accent `#`. The AI tag is a solid sky chip with the same cut corner. A "seed" tag marks seeded demo history |
| **Notice** | A band between two hairline rules with a bold run-in label ("Info -", "Warning -", "Demo data -", "Done -"), no box and no tint |
| **Buttons** | Key-style blocks: filled, no outline, thick bottom edge. Default is pale grey, primary is sky blue, danger is solid crimson, quiet has no fill |
| **Eyebrow** | Solid sky rectangle with a diagonal-cut right edge |
| **Panel** | White surface with a hairline border and square corners. The `accent` tone uses a double border instead of a side stripe |
| **Findings** | Ruled ledger rows. A square index marks the evidence tier: solid green `C` (confirmed), amber-outlined `P` (probable), dashed grey `H` (hypothesis). The source tag follows the tag rule above |
| **Exploration path** | Rows with a coloured square step number, not a side stripe |

Also: Field, Search, Segmented, Tabs (arrow/Home/End keys, URL-synced), Metric, Meter, Confidence, KV, Table (keyboard-activatable rows, `aria-sort`, `follow` mode, `stackable` records on narrow screens), Pager, Dialog + `useConfirm` (focus trap, Esc, focus return), toasts, skeletons and empty states.

Charts (real data only, each with an `aria-label` summary and a hover/focus readout): HistoryStrip, ScoreDial, ExecutionBars, RiskDistribution, FactorBars, RiskRanking, ReliabilityMap.

## Status language
Passed, failed, flaky, warning, high, running, idle and critical are each a word on a coloured chip. Seeded demo history is always hatched and tagged "seed". Confidence below 0.6 is drawn with a hatched meter and a "low" tag; it is labelled as relative evidence weight, not a probability.

## Navigation
Grouped by workflow. Every entry is a real screen; two names from the original brief are sections of a screen rather than separate routes, to avoid placeholder pages:
- *Risk Analysis* and *Test Planning* are numbered sections of **Change Impact**.
- *Evidence Explorer* is the evidence workbench inside **Failure Analysis**.

Workspace (Overview, Applications) · Quality Intelligence (Change Impact) · Testing (Test Suites, Exploratory, Live Executions, Test Generation) · Investigation (Failure Analysis, Flaky Tests) · Quality Assurance (Accessibility, Visual Regression) · Administration (Settings, Audit Log, admin only).

## Layout per screen
- **Overview**: three-column operations board (score and reliability, execution ledger and risk, critical failures and next actions).
- **Failure Analysis**: summary band; evidence timeline | inspector | reasoning with the three-tier findings and the human decision. The splitter is draggable and keyboard-resizable, persisted in `localStorage`.
- **Change Impact**: change register | dependency graph (files, components, tests, from real data) | risk inspector, with the test-selection register below.
- **Test Suites**: sortable register plus a sticky inspector (arrow keys select).
- **Live Executions**: control strip, instrument readouts, matrix | evidence | event stream.
- **Flaky Tests**: register, reliability map and inspector.
- **Exploratory**: path | page capture and findings | page register.
- **Test Generation**: requirement strip, review queue, and a bench with spec and code, validation checks and the human decision.
- **Visual Regression**: comparison register | compare view | measurements.
- **Accessibility**: scan register | violations and rule inspector | keyboard probe and capture.
- **Settings and Applications**: vertical console index.

## Mobile
Bands stay horizontal (the section strip scrolls); the user cluster collapses into the palette; workstations stack vertically; tables become labelled record lists. Long status text wraps instead of widening the page.

## Accessibility
Skip link, landmarks, `aria-current` on navigation, visible 2px focus ring, 44px touch targets on coarse pointers, `aria-live` for toasts and progress, no colour-only meaning, reduced-motion support, print stylesheet. Automated axe-core checks run in vitest (kit, charts, dialog). A formal contrast audit of the sky and white palette has not been done yet.
