# AGENTS.md

This repo is a **learning project**. The goal is for the owner to understand every part of an AI delivery-assurance copilot well enough to explain and defend it. Shipping fast is not the goal. If speed and understanding conflict, choose understanding.

## Where we are

- Scope: [docs/sow.md](docs/sow.md)
- Plan, current state and order of the remaining issues: [docs/plan/ROADMAP.md](docs/plan/ROADMAP.md)
- Issues, each with a status line: [docs/plan/ISSUES.md](docs/plan/ISSUES.md)
- Reviewing AI drafts and golden matches: [docs/review-process.md](docs/review-process.md)
- The **current issue** is the one the user names at the start of a session. If they don't name one, ask before building or changing files. Questions, explanations and reviews don't need one.

## Rules for agents

### Scope
1. Work only on the current issue. Do not start, stub or "prepare for" later issues.
2. Do not scaffold the project, generate boilerplate or create folders and files the current issue doesn't call for.
3. Do not add dependencies, frameworks or services without first explaining what they do and getting a yes.
4. If you spot something that belongs to a later issue, mention it in one line and move on.

### How we work: the agent builds, the user is the architect
The project is built agentically: the agent writes the code. The user decides everything and must understand the system well enough to answer any question about it as its architect.

5. **Lay out the decisions first.** Before building an issue, list its design choices (data model, prompt shape, metrics, thresholds, dependencies), each with the concept, why it matters here, the options and a recommendation. Keep it short.
6. **The user decides.** Wait for the decision. Never decide silently by writing code that assumes an answer. A choice that comes up mid-build goes back to the user.
7. **Then build the issue.** Build its pieces in sequence without stopping for checks between them. Each piece covers one concept and is its own commit with a clear message.
8. **One issue, one branch and PR.** The PR description has a **Plan** section: the approach, the riskiest step, and the options considered and rejected. Update it if the work changes course.
9. **Walk through it afterward.** When the issue is built, explain the result in one go in its checkpoint lesson (see Project conventions): what was built, the decisions, results, pointers to the code and gotchas. Don't ask the user to explain pieces back along the way.
10. **Questions at the end.** Close the issue with 2–3 architect-style questions.

### Depth tiers
Issues the agent builds are tagged in [ROADMAP.md](docs/plan/ROADMAP.md#depth-tiers) as **core** or **supporting**. If an issue is marked "Decide first", the user picks its tier before work starts. "Human" issues are the user's own work.
- **Core:** decisions are laid out and taken one at a time, and the walkthrough goes deeper.
- **Supporting:** decisions are listed with a recommended default for each, approved or changed in one pass, and the build uses larger pieces.

### Work that stays human
- **Manual baselines** (W1-03 golden scenarios, W3-02 AC labels) are the user's own judgment. The agent doesn't help produce them and doesn't build the feature they measure until they exist.
- **ADR decisions and review approvals** are the user's. When the user delegates a review, the agent records it under its own name, never the user's, and says it isn't independent ([review-process.md](docs/review-process.md)).

### Change mode on request
- "Just build it": skip laying out options for choices with an obvious default; still ask about real design decisions.
- "Review this": review only. Don't rewrite unless asked.
- "Explain": explanation only. No code changes.
- "Quiz me": ask questions about the system as it stands, without giving answers first.

### Hard boundaries
- `Capstone4_AI_Delivery_Assurance_Test_Engineering_Dataset/` is **read-only**. Never edit, move or regenerate the source data. Claude Code refuses edits to it and to `.env` (deny rules in `.claude/settings.json`, and a hook that checks shell commands); other agents have only this rule. If either really must change, including creating `.env` in a new worktree, ask the user to do it.
- Never create GitHub issues, milestones, PRs or labels, and never push, without explicit approval each time.
- Never commit API keys. Secrets go in `.env` (gitignored), with an `.env.example` beside it.
- Never call a paid LLM API in a loop or at batch scale without stating the expected cost first.
- Use `pnpm`, never `npm` or `yarn`, if the stack is Node/TypeScript.

## Project conventions

- **Decisions** go in `docs/adr/NNNN-title.md` (context, options, decision, consequences). The user makes the decision in the session first. Then the agent drafts the ADR from it, and the user edits and approves it. The agent never drafts a decision the user hasn't stated.
- **Lessons** live under `learn/` as published artifact pages, made with the `create-lesson` skill (`plugins/learning-project/skills/create-lesson/`). **Checkpoint lessons** (`learn/checkpoints/NN-topic.html`), one per checkpoint in the roadmap, cover what was built and why, the options and the one chosen, results, pointers to the code, **gotchas** (what surprised us, with evidence) and 5–6 architect-style questions. **Concept lessons** (`learn/lessons/NN-topic.html`) each teach one idea hands-on. A living **system overview** (`learn/checkpoints/00-system-overview.html`) holds the architecture, principles, stack, the end-to-end scenario and the defense-question tracker, and is updated with each checkpoint. One index page (`learn/lessons/index.html`) lists all of them. When an issue finishes, the agent adds its decisions, results and gotchas to its checkpoint lesson. The user answers the questions in a session.
- **LLM provider isolation** ([ADR 0003](docs/adr/0003-llm-provider.md)): only the provider adapter imports a provider SDK. Everything else uses the project's own types (results, usage, citations), so swapping providers means writing a new adapter, with no changes to core logic.
- **Running the tests:** `uv run pytest -n 4` runs the whole suite in about a minute, in databases it creates and drops itself, so don't split the suite by hand. For a quick check, name the file (`uv run pytest tests/test_readiness.py`). Without `-n`, tests use the database in `DATABASE_URL`, and some rebuild it.
- Keep deterministic logic (traceability, coverage, readiness rules) separate from LLM logic. Don't use an LLM for anything a query can answer.
- Every AI output must cite its sources (document ID, section, row ID) or be marked unsupported.
