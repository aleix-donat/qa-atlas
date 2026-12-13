# Design audit (pre-redesign, v1.0.0 UI)

Method: read every route and shared component, screenshotted all screens at desktop width, drove the demo workflow in a narrow pane.

| # | Finding | Impact |
|---|---|---|
| 1 | Every screen is a stack of identical bordered cards with an offset "paper" shadow | No hierarchy: a failing checkout looks the same as a settings block |
| 2 | Serif titles + parchment palette read as "bookish", not as an instrument; teal/amber accents are interchangeable with many templates | No recognisable identity |
| 3 | Navigation is 11 flat links with 5 ungrouped-looking headings; on narrow screens it becomes a 4-line wrapped blob above the content | Poor wayfinding, mobile unusable |
| 4 | Status is colour plus lowercase text only; failed/ok badges differ by hue | Fails "not colour alone" |
| 5 | Wide tables only scroll horizontally | Mobile investigation workflow breaks |
| 6 | Failure investigation lists evidence in three disconnected cards; findings cite "evidence #7" as plain text | Engineers cannot move from a claim to its evidence |
| 7 | Confidence bar looks equally authoritative at 0.3 and 0.9 | AI/heuristic output over-trusted |
| 8 | Charts: bars have no axis, no readout, seeded and real runs differ only by a tiny letter | Not interpretable, seed/real confusion |
| 9 | No dialogs for destructive actions (reset demo, reject, cancel), no success feedback | Unsafe, silent |
| 10 | Search/filter/pagination states and empty/loading/error states are inconsistent between pages | Inconsistent interaction language |
| 11 | No theme support; focus ring is the only a11y affordance beyond semantics | Limited |

Preserved on purpose: routes, API contracts, auth flow, all data wiring, the honesty labels (seeded demo, AI mock, not-a-probability).
