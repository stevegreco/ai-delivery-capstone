# ADR 0016: One simple app

- **Status:** Accepted by Steve, 2026-12-29: decisions 1–7 before the build, B1–B4 (choices Claude made while building) and this text after it. Drafted by Claude
- **Date:** 2026-12-29
- **Decider:** Steve Greco
- **Issue:** W8-29 (one simple app)
- **Replaces:** D4 and D5, and L1, L5 and L6, of [ADR 0015](0015-one-page-release-story.md); the guided view in [ADR 0008](0008-ui-stack.md)

## Context

The web app had three front ends for the same data: the Records pages, the Guided view and the release story. Each was added to make the one before easier to follow. Together they were harder: about 50 templates, ten items in one menu, a switch between views, and a source label on every block. Steve asked for a basic, standard app that mixes the best of them.

## Decisions

| # | Decision | Choice | Not chosen |
|---|---|---|---|
| 1 | Labels | Only AI text gets a badge, plus one line where fixed rules decided. Anything unmarked is a record | A label on every block (ADR 0015, L1) |
| 2 | What opens first | The list of releases | The release story; the latest release |
| 3 | Menu | Releases, Requirements, Changes, Review and Ask. The other pages are under "More" | Removing some of those pages |
| 4 | Review | Follows the chosen project, Reference or Demo | Reference only |
| 5 | Where actions go | On the page of the thing they change: a risk on the release, a test's result or retirement on the requirement | A page for each action |
| 6 | Old addresses | Guided and story links redirect to the matching page | They stop working |
| 7 | Merging | One PR per issue: W8-27, W8-28, then W8-29, once this one is ready. **Changed by Steve, 2026-12-29:** the work stays on the `revised` branch and is not merged into `main` | One PR for all three |

Choices made while building:

| # | Choice | Why |
|---|---|---|
| B1 | Drafting follows the chosen project too, not only review | A demo draft has to come from somewhere, and its "Draft more" link has to work |
| B2 | Four Guided pages have no page of their own now: the plan, the trail, past decisions and trust. Their addresses lead to the release, the criterion, the release's decisions and AI quality | The next step is now in each row of the release page |
| B3 | An out-of-date test says "Last passed on 2026-12-01, before CR-901". The rule's full wording stays in Claude and on the command line | The rule's own words name codes that only its author knows |
| B4 | The views inside Claude keep their labels and wording | They were outside this issue |

## Consequences

- There is one place to look for each thing, and about 2,300 fewer lines of code, templates and tests.
- **An unmarked block is now a claim.** It says "this is a record". A page that shows AI text without the badge is wrong, not only incomplete. The tests check named pages, so a new page needs its own check.
- What stays from ADR 0015: results by hand, retiring a test, the criterion rule, AI text keeping its badge after approval, and the review queue without "Other drafts".
- The readiness rules did not change, so no release's decision did.
