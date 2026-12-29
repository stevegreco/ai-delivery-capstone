# Reviewing AI output: the process

The system drafts acceptance criteria and tests. A person decides what counts. That review is a repeated part of using the system, so it needs a process anyone on the team can follow.

There are two review tasks:

| | A. Review a draft | B. Check a golden match |
|---|---|---|
| Question | Should this AC or test become part of the project? | Does this test really cover the item the golden expects? |
| When | After drafts are written | After `golden-eval`, when a prompt, model or test set changed |
| Who | Someone who knows the requirement | Someone who didn't write or tune the prompt |
| If skipped | The draft never enters the graph | The score may be wrong, and nobody knows |
| Recorded in | `review_decision` (append-only) | `golden_verdict` (append-only) |
| In the app | **Review queue** | **Golden matches** |
| In the terminal | `uv run review` | None |

To use the app, run `uv run serve` and open http://localhost:8000.

## Get drafts to review

1. Open an acceptance criterion's page and choose **Draft better criteria** or **Draft tests**. Tests need an APPROVED criterion. (Terminal: `uv run gen-ac --ac AC-0069`, `uv run gen-tests --ac AC-0069`.)
2. **Check the evidence before paying.** This step is free. If the passages miss the point, the drafts will too. For tests, type a focus and choose **Update evidence**.
3. **Look for the "Replaces" warning.** The queue shows only a criterion's latest run, so undecided drafts from the run before leave it. It opens with the drafts people asked for in the app or from Claude. Drafts from the command line are behind **Other drafts**.
4. Choose **Write drafts (paid)**. It takes up to a minute, then opens the new drafts in the queue.

## Find approvals that went stale

**Stale approvals**, beside the queue, lists approved items whose requirement has a different version now. (Terminal: `uv run review stale`.) Read the item against the new requirement. If it no longer fits, draft again from the criterion. Only version numbers are compared, so a recorded change that left the version alone isn't listed.

## A. Review a draft

There are two kinds of decision, and the queue keeps them apart. **Agree what it should do** is for criteria: approve one if it says what the system should do. **Check the tests** is for tests: approve one if passing it would prove its criterion. Drafts for a requirement that blocks a release come first, then by priority.

1. **Pick one:** open **Review queue** and choose the button on either step to start with its first draft, or open the list below it to pick. Each draft is ready for your decision, needs a fix, or can only be rejected. (Terminal: `uv run review list`.)
2. **Read it:** open the draft. (Terminal: `uv run review show T72`.) Read the AC it verifies first, then the test, then the open questions.
3. **Ask, in this order:**
   1. Does it test what the AC says, and not a neighbouring topic?
   2. Could two testers disagree on pass or fail? If so, edit or reject.
   3. Do the cited sources say what the expected result claims? FLAGGED means "look here", not "wrong". OK doesn't mean right.
   4. Could it pass for the wrong reason? (See T87 below.)
   5. Does an open question change the answer? If so, ask the requirement owner before approving.
4. **Decide:**

   | Decision | When | In the terminal |
   |---|---|---|
   | Approve | Yes to 1 and 3, no to the rest | `uv run review approve T72 --note "..."` |
   | Edit, then approve | The idea is right and the wording isn't | `uv run review edit T72 --expected "..."` |
   | Reject | Wrong topic, duplicate, or the documents can't support it | `uv run review reject T72 --note "..."` |

   In the app, the decision is below the draft and its evidence; **Go to decision** jumps to it. Enter your name the first time. **Edit the text** is under the draft. If a decision is refused, the page says why and keeps what you typed. Once it is recorded, the next draft of the same kind opens. **Next** leaves one undecided; it comes up again at the end.

5. **Write the note for the next reader:** what you checked, and what would make you look again.

The code already enforces part of this: BLOCKED drafts and tests with a placeholder in the expected result can't be approved, edits are re-checked, and nothing becomes active without a decision on record.

**Delegated review.** For a large queue, an agent can triage the drafts into proposed approvals, edits and rejections for a person to approve before any decisions are written. The reviewing agent reads the cited passages, records every decision under the agent's name rather than the person's name alone, and notes any deviations. A person then spot-checks the results. See [eval/results/ac-review.md](../eval/results/ac-review.md) for the 2026-12-17 delegated AC review.

## B. Check a golden match

An LLM matches each item in the golden's expected answer to a generated test, and code turns the matches into PASS or FAIL. A wrong match gives a wrong score.

Open **Golden matches** and pick a run. `golden-eval` adds one for each golden it scores.

For each item, read the matched test in full and ask:

1. **Does it create the situation?** The setup and steps must cause it, not just mention it.
2. **Could it pass for another reason?** If so, it doesn't show that the item is covered.
3. **Does it cover the whole item?** "Expired/revoked" is two cases.
4. **Is it clear what is checked?** A placeholder is allowed here ([ADR 0006](adr/0006-golden-scoring.md)), but say so.
5. **If you dispute it, does another test cover the item?** Reassign it, or mark it missing.
6. **If the matcher said missing, is it?** Search the whole set yourself.

Record one verdict per item: **agree**, **reassign** to another test, or **dispute**, with a one-line reason and your name. The app works out PASS or FAIL again and shows it beside the original, which never changes. If you change your mind, record a new verdict: the newest counts and the earlier ones stay visible.

### Worked example (2026-12-15)

T87 was matched to "insufficient privilege". Its user lacks the privilege, but also never completes step-up. A system that checks only step-up would reject the action too, and T87 would look fine. T83 has the same user complete step-up first, so the missing privilege is the only reason left. The item moved to T83. All the verdicts are in [test-generation.md](../eval/results/test-generation.md).

**Who did this one:** Claude, at Steve's request. Claude also wrote the prompts and Claude models generated and matched the tests, so this isn't an independent check. In real use a person should do it.

## What the record proves

- **The reviewer's name is typed, not verified.** The app has no sign-in and runs on one machine. The name says who claimed the decision.
- **An approval says a person accepted this exact text, on this version of the requirement.** It doesn't say the text is right, and nothing checks what the note says.
- **The page can't approve what the command line would refuse.** Both call the same functions (`review.py`, `review_tests.py`), and the rules live there.
- **You decide on what you read.** If someone else records a decision while your page is open, yours is refused until you read the draft again.
