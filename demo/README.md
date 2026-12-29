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
| 9. Reassess coverage | the same report | `REVIEW_REQUIRED`: two passes predate the rule, and two criteria have no test |
| 10. Explain with evidence | both reports | Every row names its test, run, requirement and change |

Run `uv run rebuild-db` first if the project isn't loaded.

**In the app:** start `uv run serve` and open `http://localhost:8000`. It opens on this story, one page from top to bottom:

1. **Is D27.01 safe to ship? Not yet.** Two approved criteria have no test, and two tests passed before the rule changed (steps 1 to 5, 8 and 9).
2. **Out-of-date tests.** Retire `TC-901`: it accepts day 20, which the new rule refuses. Retire `TC-902` too, or keep it for a new run.
3. **What has to be proven.** Have AI draft tests for `AC-902` and `AC-903`, about $0.04 and 20 to 30 seconds each (step 6). Nothing counts yet.
4. **Check a draft.** The criterion from the records is on the left, AI's text on the right. Approve one for each criterion, and check that both sides of the limit are tested.
5. **How the tests went.** Record a result for each approved test: the outcome, the build, the day and what shows it. The app runs nothing, and the record says a person entered it.
6. **Yes.** Every rule passed.

Every block says where it comes from: **From your records**, **Written by AI** or **Worked out by fixed rules**. "All records" leads to the detailed pages (step 10).

**Rehearse on another database.** What a person records survives `uv run rebuild-db`, so a rehearsal uses the story up. Make a spare one, and name it whenever you load or start the app:

```bash
docker compose exec db createdb -U capstone -T template0 rehearsal
```

```bash
DATABASE_URL=postgresql+psycopg://capstone:capstone@localhost:5432/rehearsal uv run rebuild-db
```

```bash
DATABASE_URL=postgresql+psycopg://capstone:capstone@localhost:5432/rehearsal uv run index-docs
```

```bash
DATABASE_URL=postgresql+psycopg://capstone:capstone@localhost:5432/rehearsal uv run serve
```

Use your own port if `.env` has another one.

**Limits**
- The rules ask for a test per criterion, not per edge. A test of day 14 alone would satisfy them, so the person approving has to look for day 15.
- The boundary drafts came out right on the one run made so far (5 tests, $0.05). It is a model, so another run may word or split them differently.
- Tests are found by their links to the requirement. Nothing reads "day 20" in `TC-901` and works out that it contradicts the new rule.
- The report marks the new criteria for regeneration as well as the old one. Criteria carry no date, so the rules can't tell which came after the change.

**For a talk:** [presentation.md](presentation.md) has a ten-minute demo script, with the questions to ask Claude in order.
