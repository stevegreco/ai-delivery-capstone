# ADR 0008: UI stack for the reviewer view

- **Status:** Accepted (2026-12-15)
- **Date:** 2026-12-08
- **Decider:** Steve Greco
- **Issue:** W8-01 (coverage and readiness view)
- **Builds on:** [ADR 0001](0001-stack.md) (stack; names FastAPI as a later dependency)

## Context

Everything built so far is reached through CLI commands (`readiness`, `coverage-report`, `ground`, `gen-ac`, …) that print Markdown. That works for checking one answer. It makes it hard to see how the parts fit, to follow a decision down to its evidence, or to demo the end-to-end scenario (§26).

W8-01 asks for a view where a reviewer goes from "BLOCKED" to the exact defect or run in two clicks. The owner maintains a design system, published under `@taproot-ds` on npm as framework-agnostic web components plus design tokens.

## Options

| Option | Upside | Downside |
|---|---|---|
| **Streamlit** | Least code; pure Python; buttons can call the LLM directly | Draws its own widgets. Using the design system needs a custom bridge per component. Not what a team would ship |
| **FastAPI + server-rendered HTML + `@taproot-ds` web components** | Already named in ADR 0001. Drill-down is plain links. Each page is a Python function calling existing modules. Web components need no framework or bundler | About 1.5–2× the code of Streamlit. Adds a small Node piece for static files |
| React (or another SPA) + JSON API | Richest interaction | Adds an API layer, a JS framework and a build step: twice the surface to explain, for a read-mostly evidence viewer |
| Static HTML report | No server, no new dependency | Read-only: cannot run grounding or AC checks from the page |

## Decision

**FastAPI serving server-rendered HTML (Jinja templates), styled and built with `@taproot-ds` web components and tokens.**

- Python dependencies: `fastapi`, `uvicorn` (the server process), `jinja2` (templates).
- Node: `@taproot-ds/web-components` and `@taproot-ds/tokens`, installed with `pnpm` and served as static files. No bundler.
- Pages call the existing modules (`readiness`, `traceability`, `grounding`, …). The UI decides nothing; it only shows what the deterministic rules and cited LLM outputs already return.

## Consequences

- The UI follows the stack and the rule "keep deterministic logic separate from LLM logic": routes are thin, and every number on a page comes from a function the CLI and tests already use.
- Drill-down is navigation between URLs, so every view is linkable and reproducible from its address.
- The design system has no web implementation of `component.table` yet, so tables are plain `<table>` elements styled with tokens.
- Any page that triggers an LLM call makes one call per click and shows model, tokens and cost, never a loop.
- The repo now has a second `package.json` (beside `site/`), used only to supply static assets.

## Amendment, 2026-12-15: the app records decisions (W8-05)

*Approved by Steve, 2026-12-15. Records W8-05 decisions D1, D4 and D5.*

The app started as a viewer. It now records reviews of AC drafts, test drafts and golden matches.

- **The UI still decides nothing.** Approve, edit and reject call the functions behind `uv run review`, and the golden rules live in `golden_match.py`.
- **The reviewer types a name,** and the browser remembers it. There is no sign-in, so the name is a claim and the page says so. Real accounts would be needed before more than one machine used it.
- **Only the app's own pages can post.** A POST whose `Origin` isn't the app is refused, and the app answers only to `localhost` and `127.0.0.1`. This also protects the paid answer button.

## Amendment, 2026-12-15: the app starts paid drafting runs (W8-06)

*Approved by Steve, 2026-12-15. Records W8-06 decisions D1 to D6.*

This replaces "one call per click" above. One click now starts one **run** for one AC: up to five calls for AC drafts, two for tests.

- **See it, then pay.** A free page shows the evidence, the estimated cost and the undecided drafts a run would replace. The paid step is a separate button.
- **The page waits,** for up to about a minute. There is no job queue, so closing the tab doesn't stop a run, but its result has to be found in the review queue.
- **One click pays once.** A finished run redirects, a page older than the AC's latest run is refused, and only one run per AC and kind goes at a time. That last check lives in the app's memory, so it covers one server process and not the command line.
- **Runs only write drafts.** The review gate is unchanged.

## Amendment, 2026-12-17: plain-language redesign (#47, #51)

*Approved by Steve, 2026-12-17. Records what the redesign changed; the design choices were Steve's, made while building it.*

The app was rebuilt for people who don't know the data model: release managers and requirement owners, not only the person who built it.

- **Taproot moved to web components 0.4 and tokens 0.5.** `ui/pnpm-workspace.yaml` exempts the two packages from pnpm's minimum release age, because they were published the same day. Remove the exemption once that age has passed. A palette picker sits beside the theme picker.
- **Pages are organised around what to do next.** Readiness reasons and coverage gaps are rows with a next step (`web/reasons.py`); the review queue is two steps, criteria first and then tests, with drafts for release-blocking requirements first; drafting work is grouped by requirement in a Draft with AI hub; Explore data is a browsable tree of the whole graph (`web/explore.py`). Technical detail (rule names, IDs, model calls) is folded rather than removed.
- **The rule modules changed only to say what an edit can't fix** (`NOT_EDITABLE` in `review.py` and `review_tests.py`), and to list which requirements block a release by calling the readiness rule itself (`review_queue.requirement_standing`).

**Consequence: a deviation to fix.** Explore data labels each requirement Blocked, Needs attention or Covered and passing with its own Python (`explore.py`), not with the readiness rules. That repeats the rules in a second place, against "the UI decides nothing" above, and the two can disagree: Explore marks a requirement release-blocking if it is blocking in *any* release, not only the chosen one, flags every uncovered requirement whatever its priority, counts an open S3 or S4 defect as needing attention, and reads each test's latest run overall. The rules consider only P0, P1 and release-blocking requirements of the chosen release, treat S3 and S4 defects as information, and read the latest run in the chosen release. Explore should take its labels from the readiness rule rows, the way `requirement_standing` does, with a test that compares the two. The fix is part of W6-02.

## Amendment, 2026-12-18: Explore deviation fixed (W6-02)

The deviation above is fixed. Explore takes its labels from `readiness.assess` for the chosen release: the worst impact a requirement gets is Blocked, Needs attention or Risk accepted, and a requirement with none reads "No issues found by the rules". Across all releases it shows no readiness label. A test checks that the labels match the rule rows for each release. See [ADR 0010](0010-readiness-explanation.md) D9.

## Amendment, 2026-12-28: one look, with a sidebar (W8-13)

*Approved by Steve, 2026-12-28.*

- **Tidal is the only palette.** The palette picker is gone and the app loads one palette file.
- **Light is the default.** One button switches between light and dark, and the browser remembers it. A saved "system" choice or an old palette now gives the light Tidal page.
- **A sidebar holds the navigation,** in three groups: Release work, Find out and System. The links are one list, `web/nav.py`. On a phone they become a row under the name. The release picker moved to the release pages.
- **Changes to Taproot are in one file,** `static/taproot-overrides.css`: a neutral page, sans headings, tighter corners, the link color and a 44px touch height on phones. Delete each block when Taproot has its own answer. The app's layout and patterns are in `static/app.css`.
- **Violet means an AI wrote it,** always with a "Written by AI" label. No status uses that color.
