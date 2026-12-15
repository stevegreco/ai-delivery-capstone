# Reviewing AI output: the process

The system drafts acceptance criteria and tests. A person decides what counts. That review is a repeated part of using the system, so it needs a process anyone on the team can follow.

There are two review tasks:

| | A. Review a draft | B. Check a golden match |
|---|---|---|
| Question | Should this AC or test become part of the project? | Does this test really cover the item the golden expects? |
| When | After `gen-ac` or `gen-tests` | After `golden-eval`, when a prompt, model or test set changed |
| Who | Someone who knows the requirement | Someone who didn't write or tune the prompt |
| If skipped | The draft never enters the graph | The score may be wrong, and nobody knows |
| Recorded in | `review_decision` (append-only) | `eval/results/test-generation.md`, by hand |
| Tool today | `uv run review` | None |

## A. Review a draft

1. **Pick one:** `uv run review list`. The `approve?` column says `note` (needs a note) or `no` (edit or reject).
2. **Read it:** `uv run review show T72`. Read the AC it verifies first, then the test, then the open questions.
3. **Ask, in this order:**
   1. Does it test what the AC says, and not a neighbouring topic?
   2. Could two testers disagree on pass or fail? If so, edit or reject.
   3. Do the cited sources say what the expected result claims? FLAGGED means "look here", not "wrong". OK doesn't mean right.
   4. Could it pass for the wrong reason? (See T87 below.)
   5. Does an open question change the answer? If so, ask the requirement owner before approving.
4. **Decide:**

   | Decision | When | Command |
   |---|---|---|
   | Approve | Yes to 1 and 3, no to the rest | `uv run review approve T72 --note "..."` |
   | Edit, then approve | The idea is right and the wording isn't | `uv run review edit T72 --expected "..."` |
   | Reject | Wrong topic, duplicate, or the documents can't support it | `uv run review reject T72 --note "..."` |

5. **Write the note for the next reader:** what you checked, and what would make you look again.

The code already enforces part of this: BLOCKED drafts and tests with a placeholder in the expected result can't be approved, edits are re-checked, and nothing becomes active without a decision on record.

## B. Check a golden match

An LLM matches each item in the golden's expected answer to a generated test, and code turns the matches into PASS or FAIL. A wrong match gives a wrong score.

For each item, read the matched test in full and ask:

1. **Does it create the situation?** The setup and steps must cause it, not just mention it.
2. **Could it pass for another reason?** If so, it doesn't show that the item is covered.
3. **Does it cover the whole item?** "Expired/revoked" is two cases.
4. **Is it clear what is checked?** A placeholder is allowed here ([ADR 0006](adr/0006-golden-scoring.md)), but say so.
5. **If you dispute it, does another test cover the item?** Reassign it, or mark it missing.
6. **If the matcher said missing, is it?** Search the whole set yourself.

Record one verdict per item: **agree**, **reassign to T..** or **dispute**, with a one-line reason, who decided and when. Then work out PASS or FAIL again from the corrected matches. Keep the original score next to it.

### Worked example (2026-12-15)

T87 was matched to "insufficient privilege". Its user lacks the privilege, but also never completes step-up. A system that checks only step-up would reject the action too, and T87 would look fine. T83 has the same user complete step-up first, so the missing privilege is the only reason left. The item moved to T83. All the verdicts are in [test-generation.md](../eval/results/test-generation.md).

**Who did this one:** Claude, at Steve's request. Claude also wrote the prompts and Claude models generated and matched the tests, so this isn't an independent check. In real use a person should do it.

## What a review screen needs

Planned as [W8-05](plan/ISSUES.md#w8-05--review-workspace), not built yet. Nobody should need a terminal to do either task.

- **Queue:** drafts waiting, filtered by AC, type and check result, with what each one needs before approval.
- **Draft page:** the AC, the draft, its cited passages and the open questions side by side. The five questions from part A sit next to Approve, Edit and Reject. A refusal shows its reason.
- **Golden page:** each expected item beside its matched test in full, with agree, reassign or dispute, and the score recalculated.
- **History:** who decided what, when, and the note.

Part A can reuse the functions behind the CLI (`review.py`, `review_tests.py`), so the rules stay in one place. Part B needs somewhere to store verdicts, which doesn't exist yet. Both need a decision on how the screen knows who the reviewer is; the CLI uses the git user name.
