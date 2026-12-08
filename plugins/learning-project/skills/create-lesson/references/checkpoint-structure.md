# Checkpoint lesson structure

A checkpoint lesson summarizes **built issues** (one per roadmap checkpoint), so the learner can defend them to a reviewer. Concept lessons teach one idea; checkpoint lessons record what was decided, what happened, and what surprised us. Both use the same look ([assets/lesson-template.html](../assets/lesson-template.html)) and live under `learn/`:

- Concept lessons: `learn/lessons/NN-slug.html`
- Checkpoint lessons: `learn/checkpoints/NN-slug.html`
- One index for both: `learn/lessons/index.html` (Checkpoints section first, then Concepts)

There is also one **system overview**, `learn/checkpoints/00-system-overview.html`. It holds the architecture diagram, the principles, the stack, built vs planned, the end-to-end scenario and the defense-question tracker. It's the source for the final presentation. Whenever a checkpoint page changes, update the overview too: turn the issue's dashed box solid, and update its status row, its scenario and defense-tracker rows, any headline number, and the date in the kicker.

Write or update a checkpoint lesson when an issue in its range is finished. Pull the facts from the issue's walkthrough, its eval results and its ADRs. Don't summarize from memory. Every number has to come from a recorded run.

## Sections, in order

1. **Header.** Kicker: `Checkpoint NN · <issues>`. Title: the main point of the checkpoint as a plain statement. Lede: what the learner can defend after reading it. Section links.
2. **What was built.** The commands, modules and tables, each with what it does. One short table per part when the checkpoint covers several issues.
3. **Decisions.** A table: decision, what was chosen, the alternative not taken, why. Link the ADRs. Name any decision that is still open.
4. **Results.** The real numbers from recorded runs (eval files, scorecards). Say what each number does *not* show.
5. **Where it lives.** File, function, test, results file. Link the walkthrough pages for the full story.
6. **Gotchas.** 4–8 cards. Each card says what surprised us, gives the evidence (a number, an ID, a run) and says what we do because of it. Include data quirks, tool behaviour, our own bugs, and places where the plan was wrong. These are the things a reviewer catches you on.
7. **Architect questions.** 5–6 questions with no answers on the page, plus one journal prompt.
8. **Related.** Links to the concept lessons behind this checkpoint, and to the previous and next checkpoint.

## Rules

- **Add, don't rewrite.** When a later issue revisits an earlier checkpoint, add a gotcha or a result to that page and date it. Keep what's there unless it was wrong, and if it was, say so.
- **Open items stay visible.** A decision that's still pending (an ADR note, a label set nobody has made yet) goes in Decisions or Gotchas, never only in chat.
- **Use the project's words.** Use the project's own state names, IDs and file names exactly as they appear in the code.
