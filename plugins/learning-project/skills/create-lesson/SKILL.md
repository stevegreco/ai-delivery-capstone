---
name: create-lesson
description: Teach one technical concept behind a learning project (embeddings, keyword search, RRF, transactions, evaluation metrics, a framework feature...) as a hands-on lesson grounded in the project's own code and data, delivered as a published artifact page. Each lesson explains the idea in plain language, runs small experiments on the real data with a reusable playground script, shows where the concept lives in the code, separates what the tools give out of the box from what the project wrote, and defends the tool choice. Use when the learner says they are out of their depth, asks to learn, understand or be taught a concept, asks for "a lesson on X", "explain X properly", "teach me X", or asks to turn an explanation into a lesson page.
---

# Create a lesson

A lesson teaches **one concept** well enough that the learner can explain and defend it to a reviewer. It is grounded in the project: every example comes from the project's own data, and every number on the page comes from a run you actually did.

## Teaching rules

- **Explain in one go.** Do not stop mid-lesson to quiz the learner. Questions go at the end only.
- **Plain language first.** The idea and an everyday analogy come before any jargon or code. Introduce each term once, at the point it is needed.
- **One core idea, worked by hand.** Show the main mechanism on one or two real examples, step by step, before any variation. Extra metrics, alternative scores and side topics go in an optional "Going further" section at the end, not in the main experiments.
- **Real numbers only.** Never invent scores, counts or outputs. Run the experiment, then write down what came out.
- **Show limits, not just strengths.** At least one experiment must show where the concept fails, because that is what a reviewer will ask about.
- **Tie it to the project.** Name the issue, file, golden scenario or decision where the concept matters.

## Workflow

1. **Pick the concept and its place.** Confirm which concept the learner wants. Read the code that uses it so you know exactly what was built. If the project keeps a concept list or lesson index, use its number and name.

2. **Build or reuse a playground script.** A small script the learner can run from the project root, e.g. `uv run python learn/play/<name>.py "question" "sentence A" ...`. It must call the project's own functions (or the same SQL), not a reimplementation, so what the learner sees is what the system does. Store it in the project's `learn/play/` folder (create it if missing; keep it out of any folder a docs site publishes). Run it yourself before using it.

3. **Run experiments and choose 3–5.** Try more than you need. Keep the ones that each reveal **one** property: the core strength, one or two limits, and one surprise. When an earlier lesson covered a related concept, reuse its examples so the two can be compared side by side.

4. **Write the lesson page** following [references/lesson-structure.md](references/lesson-structure.md), section by section. Start from [assets/lesson-template.html](assets/lesson-template.html), which carries the series' look. Include one diagram that shows the mechanism (see the structure reference for what to draw). Save the source as `learn/lessons/NN-slug.html`.

5. **Check the facts.** Every number, file name, function name and command on the page must match the code and your runs. Re-run anything you are unsure of.

6. **Publish as an artifact** with a short noun-phrase title (e.g. "Embeddings Lesson") and a one-sentence description. Keep the same file path when republishing so the URL stays the same.

7. **Report back briefly:** the link, what the lesson covers in one line, and the next concept you'd suggest.

## Defaults

- Length: what the concept needs, usually 900–1,600 words of page text plus tables.
- One lesson per concept. If a concept splits naturally (e.g. extraction vs chunking), make two.
- Concept lessons teach one idea. **Checkpoint lessons** summarize built issues (decisions, results, gotchas, architect questions) and follow [references/checkpoint-structure.md](references/checkpoint-structure.md). Both live under `learn/` (`learn/lessons/`, `learn/checkpoints/`) and share one index page, `learn/lessons/index.html`. When adding either kind, update the index and republish it.
