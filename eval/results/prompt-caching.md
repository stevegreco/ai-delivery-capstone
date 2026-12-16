# Prompt caching: before and after (W7-01)

The same eval run twice: 15 labeled ACs, 3 runs each, 45 calls of `ac-classifier@v6` on `claude-opus-5-5` at medium effort. The prompt is unchanged (same `prompt_hash`). "Before" is the W3-03 run from Dec 8. "After" ran on Dec 15 with the instructions marked for caching in `llm/claude.py`.

| | Before | After | Change |
|---|---|---|---|
| Calls that read from the cache | 0 of 45 | 44 of 45 | the first call writes it |
| Input tokens at full price | 56,235 | 5,385 | |
| Input tokens written to the cache | 0 | 1,130 | |
| Input tokens read from the cache | 0 | 49,720 | |
| Input cost | $0.2249 | $0.0371 | -83% |
| Output tokens | 18,032 | 18,584 | +3% |
| Output cost | $0.3606 | $0.3717 | +3% |
| **Total cost** | **$0.5856** | **$0.4088** | **-30%** |
| Latency per call, mean / median | 4.9 s / 4.9 s | 5.0 s / 5.5 s | no speedup |
| Agreement with the hand labels | 42/45 | 43/45 | within run-to-run noise |

Source: `llm_call` ids 723–811 (before; the odd ids between belong to the Decisions calls) and 4232–4537 (after). The answers are in `prompt-caching-outputs.csv`.

## What it shows

- **The output schema is cached with the instructions.** The cached prefix is 1,130 tokens. The instructions alone are 678. This matters for the shorter prompts: the judges' instructions are under the 512-token minimum by themselves, but over it with their schema.
- **Output sets the floor.** Output was 62% of the cost before and is 91% now. More caching can't help this prompt much; less output could.
- **Quality didn't move.** Caching changes what we pay for the input, not what the model reads. One label more or less in 45 is the same flipping seen in W3-03.

## What it does not show

- Only the classifier was measured. The other prompts are above the 512-token minimum when counted with their schema (644 to 2,393 tokens), so they should cache, but no run has confirmed it. The runs and cost page will show it the next time they are used.
- The saving needs calls close together. The cache lasts 5 minutes from its last use, so a single call from the app pays the 25% write surcharge instead (about $0.001).

## Reproduce

`uv run eval-ac-classifier --repeat 3` (about $0.41). It overwrites the W3-03 report `ac-classifier.md` and `ac-classifier-outputs.csv`; restore them with git afterwards.
