# Lesson structure

Use these sections in this order. Headings may be reworded to suit the concept; the order and the content of each section may not be skipped.

## 1. Header
- Small kicker: `Concept N · <name>` and the issues it relates to.
- Title: a plain statement of the idea (e.g. "A map of meaning"), not a slogan.
- Lede, one or two sentences: what the learner will be able to explain after reading.

## 2. The problem it solves
Start from a concrete moment in this project where the concept was needed or something broke without it (a missed search result, a failed test). One short paragraph.

## 3. The idea
The concept in plain language, with one everyday analogy (a book index, a supermarket, a library catalogue). Then the one diagram:
- Draw the **mechanism**: what goes in, what each step does, what comes out, using the project's real example values where possible.
- Where data can be drawn for real (e.g. a 2D projection of actual vectors), prefer that to a sketch, and say what the projection loses.
- Inline SVG, labels on the drawing, caption that states what the picture shows.

## 4. How it works
The steps of the mechanism, numbered only if they really are a sequence. Introduce each term (e.g. "stem", "cosine similarity") here, once. Keep it to what the learner needs to follow the experiments.

## 5. Try it yourself
- The exact command to run the playground script, in a code block.
- Then 3–5 experiments. Each one: the question, a results table (real numbers), and one or two sentences on **what it shows**. Give each experiment a short heading that names the property it reveals ("It barely notices 'not'").

## 6. Compared with the alternative (when there is one)
A side-by-side table against the closest alternative concept (keyword vs embeddings, filter vs down-rank). Rows are properties, cells are ✓/✗ with a few words.

## 7. Where it lives in the code
File and function names with one line each on what they do. No long code listings; at most a few lines when a single line carries the idea.

## 8. Out of the box vs written by us
Two tables:
- **Out of the box:** each piece the database, library, model or service provides, with what it does for the project. Note where an add-on was chosen (extension, library) vs built in.
- **Written by us:** each piece the project wrote, where it lives, and why it isn't off the shelf.
End with one sentence on the pattern (usually: tools provide mechanics, the project encodes judgment).

## 9. Why this tool
Defend the tool choice the concept depends on, the way an architect would in a review:
- The options that were realistic, with the main trade-off of each (table).
- Why the chosen one fits **this** project now (scale, what's already running, what it makes easy, e.g. a filter becoming a JOIN).
- Its honest weaknesses.
- When you would switch, as concrete triggers (corpus size, a feature need, a team constraint).
Link the ADR if one exists.

## 10. In one line
One sentence the learner could say to a reviewer.

## 11. Questions and journal prompt
- 2–3 architect-style questions to think about (no answers on the page).
- One journal prompt.
- A line naming the next concept.
