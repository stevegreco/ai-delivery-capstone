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

**In the app:** start `uv run serve` and open `/p/DEMO/changes` for steps 1 to 5 and 7, then `/p/DEMO/releases/D27.01` for steps 8 to 10. Step 6 still runs from the command line, because drafting in the app works on the reference project only.

**Limits**
- The boundary drafts came out right on the one run made so far (5 tests, $0.05). It is a model, so another run may word or split them differently.
- Tests are found by their links to the requirement. Nothing reads "day 20" in `TC-901` and works out that it contradicts the new rule.
- The report marks the new criteria for regeneration as well as the old one. Criteria carry no date, so the rules can't tell which came after the change.
