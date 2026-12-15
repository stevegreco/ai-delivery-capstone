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

*Records W8-05 decisions D1, D4 and D5, approved by Steve on 2026-12-15.*

The app started as a viewer. It now records reviews of AC drafts, test drafts and golden matches.

- **The UI still decides nothing.** Approve, edit and reject call the functions behind `uv run review`, and the golden rules live in `golden_match.py`.
- **The reviewer types a name,** and the browser remembers it. There is no sign-in, so the name is a claim and the page says so. Real accounts would be needed before more than one machine used it.
- **Only the app's own pages can post.** A POST whose `Origin` isn't the app is refused, and the app answers only to `localhost` and `127.0.0.1`. This also protects the paid answer button.
