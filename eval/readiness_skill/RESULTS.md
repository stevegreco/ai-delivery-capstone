# Does the release-readiness skill improve answers?

Run on 2026-12-29 with Claude Code 2.1.353 and `claude-sonnet-5-5`, on a copy of the database. Nine questions, each asked twice. The questions and expected answers ([questions.json](questions.json)) were committed before the skill was written. All answers: [answers.json](answers.json).

| | Right | Says the release still needs review after its blockers are fixed | Median length |
|---|---|---|---|
| No skill | 16 of 18 | 0 | 215 words |
| Skill | 18 of 18 | 11 | 196 words |
| No skill, after one line was added to the tool | 18 of 18 | 11 | 208 words |

Both wrong answers were to "Suppose we fix all nine blockers. Is it ready then?" The model said it couldn't know.

**What we did about it.** The rules can work that fact out, so `get_readiness` now states it. That helps in every app, including those that don't load skills. After that, this test shows no gain in correctness from the skill. It explains the rules and shortens some answers, and nothing here shows more than that.

The runs also found two faults in the tools, both fixed:

- A release name among a defect's IDs made the model treat the defect as another release's. In a trial run it left two blockers out of its steps.
- In an app that can't show views, the model said "I've opened that view". The tools now say that nothing was opened.

## Limits

- Small: 18 answers a side, one model.
- Claude wrote the questions, the skill and the grades. The first two rows were graded without knowing which side an answer came from. The third was not. A person hasn't checked the grades.
- `claude -p` doesn't load skills from an MCP server, so the skill was given as a local file. That Claude Code finds it on our server was checked separately, in an interactive session. No answer has been tested that way.
- The skill asks for about 120 words. Answers were longer with it too.
