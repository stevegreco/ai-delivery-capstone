# The §26 scenario, end to end

Refunds go from "30 days for every customer" to "14 days for standard customers, 30 days for premium customers". The supplied dataset has no such change, so this is a small **synthetic** project, written for the walkthrough and loaded through an adapter like any other ([demo.toml](../src/delivery_assurance/adapters/demo.toml)). It is separate from the reference project: none of its rows count there.

It shows the project just after the change was approved. `CR-901` and the new criteria (`AC-902`, `AC-903`) are in. The old criterion (`AC-901`), its two tests and their passing runs are from before.

| §26 step | Run | What to look for |
|---|---|---|
| 1. Detect the changed rule | `uv run change-impact --project DEMO` | `CR-901`, a rule change on `REQ-901`, citing Doc 07 §3 |
| 2, 3. Find the story and criteria | the same report | `US-901` to revalidate; the criteria to regenerate |
| 4, 7. Find the tests, including the API one | the same report | `TC-901` and `TC-902` to regenerate. `TC-903`, on another refund rule, isn't listed |
| 5. Mark them possibly stale | the same report, "Stale tests" | Both passed on Dec 1, before the change |
| 6. Recommend boundary cases | `uv run gen-tests --project DEMO --ac AC-902 --ac AC-903` (paid, at most $0.10) | Days 14 and 15 for standard customers, 30 and 31 for premium. Drafts, until a person approves them |
| 8. Check release scope | `uv run readiness D27.01 --project DEMO` | `REQ-901` is in scope for `D27.01` |
| 9. Reassess coverage | the same report | `REVIEW_REQUIRED`: every test passes, but two passes predate the rule |
| 10. Explain with evidence | both reports | Every row names its test, run, requirement and change |

Run `uv run rebuild-db` first if the project isn't loaded.

**In the app:** start `uv run serve`, then follow the guided view:
1. `/guided/p/DEMO/D27.01`: nothing blocks the release, but two passing tests need a look (steps 8 and 9).
2. **Changed rules**, then `CR-901`: the old rule next to the new one, the stale tests, and the two criteria with no test (steps 1 to 5 and 7).
3. **Have AI draft a test** on `AC-902`, then one paid click, about $0.04 and 20 to 30 seconds (step 6).
4. Check the first draft and approve or reject it. The rest wait on the release page.

The records view has the same facts at `/p/DEMO/changes` and `/p/DEMO/releases/D27.01` (step 10). Its own drafting and review pages work on the reference project only.

An approved draft stays approved, even after `uv run rebuild-db`, so rehearse on `AC-903` and keep `AC-902` for the demo.

**Limits**
- The boundary drafts came out right on the one run made so far (5 tests, $0.05). It is a model, so another run may word or split them differently.
- Tests are found by their links to the requirement. Nothing reads "day 20" in `TC-901` and works out that it contradicts the new rule.
- The report marks the new criteria for regeneration as well as the old one. Criteria carry no date, so the rules can't tell which came after the change.

**For a talk:** [presentation.md](presentation.md) has a ten-minute demo script, with the questions to ask Claude in order.
