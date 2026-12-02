# Lesson 02: LLM calls and evaluation

**Covers:** W3-01 LLM client and TokenOps logging (W3-04 evaluation is added here when it lands)
**Code:** `src/delivery_assurance/llm/` · **Decisions:** [ADR 0003](../adr/0003-llm-provider.md)

Every AI feature in this project goes through one function. Before any feature asks Claude anything, that function has to answer three questions for every call: what was asked, which model answered, and what it cost. If the log can't answer them, an evaluation result can't be trusted or reproduced, and a cost estimate is a guess.

## Part 1: The LLM client (W3-01)

### What was built

```python
from delivery_assurance.llm import complete
result = complete("ac-classifier@v1", instructions, ac_text)
```

One call does four things, all in `llm/claude.py`:

1. **Builds the request.** `instructions` becomes the system prompt and `user_input` the user turn. Attachments (added in W4-01) go before the text as image or PDF blocks.
2. **Times it.** Wall-clock latency in milliseconds around `messages.create`.
3. **Prices it.** `estimate_cost` multiplies four token counts (input, output, cache read, cache write) by a price table per model. A model missing from the table still works, and its cost is logged as `NULL` rather than as a wrong number.
4. **Logs it.** One row in `llm_call`, then returns an `LLMResult`, the project's own type. Nothing shaped like Claude leaves the file.

| Layer | File | Knows about Claude? |
|---|---|---|
| Public seam: `complete`, `LLMResult`, `Attachment`, `LLMRefusal` | `llm/__init__.py` | No |
| Adapter: request, timing, pricing, response → `LLMResult` | `llm/claude.py` | Yes, the only module that imports `anthropic` |
| Usage log: `llm_call` table, `prompt_hash`, `record` | `llm/usage.py` | No |

**What's in an `llm_call` row:** provider, model, effort, prompt version, prompt hash, the four token counts, latency, cost, stop reason and the provider's request ID (for support tickets).

**Three details that matter:**

- **Prompt version plus prompt hash.** The caller names the prompt (`ac-classifier@v1`). The adapter hashes the *instructions*, not the input. The input changes every call, so hashing it says nothing. Hashing the instructions catches a prompt edited without its version being bumped: same version, two hashes.
- **The log survives a data reload.** `rebuild-db` drops and recreates every table in `models.Base`. `llm_call` has its own `MetaData`, so reloading the source data never erases cost history. A test checks this.
- **Refusals are logged, then raised.** A refusal still cost tokens, so the row is written first and then `LLMRefusal` is raised with the row's ID.

**No temperature.** Current Claude models always think adaptively and don't accept `temperature`. The control is `effort` (`low`, `medium`, `high`), which trades quality for tokens and latency. Thinking tokens are billed as output, which is why `max_tokens` defaults to 16,000.

**Configuration** lives in `.env` (gitignored), with `.env.example` committed: `ANTHROPIC_API_KEY`, `LLM_MODEL` (default `claude-opus-5-5`) and `LLM_EFFORT` (default `medium`). Callers can override model and effort per call.

### How it's tested

All tests but one use a **fake client**, an object shaped like `anthropic.Anthropic` that returns a canned message. No network, no key, no cost. They check:

| Test | What it proves |
|---|---|
| `test_a_call_writes_one_log_row` | The W3-01 "done when": every field lands in the row; thinking blocks are skipped; no `temperature` is sent |
| `test_refusal_is_logged_then_raised` | A refused call still leaves a row |
| `test_unpriced_model_logs_null_cost` | Unknown price → `NULL`, never a made-up cost |
| `test_cost_arithmetic` | 1M of each token type on Opus 5.5 = $29.20 |
| `test_only_the_adapter_imports_anthropic` | ADR 0003's isolation rule. It parses every module's imports with `ast` instead of searching text |
| `test_usage_log_is_not_dropped_by_rebuild` | `llm_call` isn't in `models.Base` |
| `test_live_call_writes_a_row` | One real call, well under $0.01. Runs only with `RUN_LIVE_LLM=1` and a key |

The client and database engine are **injectable** parameters of `complete`. That's what makes the fake-client tests possible without patching.

### Decisions and the options considered

| Decision | Chosen | Alternative not taken | Why |
|---|---|---|---|
| Provider | Claude via the Anthropic SDK, behind an adapter (ADR 0003) | Calling the SDK everywhere; LangChain / LiteLLM | One platform used in depth, without vendor types leaking into core logic. A framework adds a layer to learn and defend for a swap that may never happen |
| Isolation enforcement | A test that fails if any other module imports `anthropic` | A code-review convention | A rule nobody checks erodes; a failing test can't be missed |
| Where the log lives | Postgres table `llm_call` | A JSON lines file | Cost and evaluation reports become SQL queries, joined to other project data |
| Log lifetime | Separate `MetaData`, created if missing, never dropped | Part of the main schema | Usage history must outlive data reloads |
| Prompt identity | Caller's version name plus a hash of the instructions | Version name only | The hash catches silent prompt edits |
| Unknown price | `NULL` cost | Raise an error; guess from a similar model | The call still works, and the gap is visible in reports instead of hidden |
| Testing | Injected fake client, plus one opt-in live test | Mocking with `patch`; live calls in every run | Fast, free and deterministic by default, with one real check of the real API |

### Where to look in the code

- The seam and its types: `llm/__init__.py`
- Request, pricing, response handling: `llm/claude.py` (`complete`, `estimate_cost`, `PRICES_PER_MTOK`)
- The log table and prompt hash: `llm/usage.py` (`LlmCall`, `prompt_hash`, `record`)
- Tests: `tests/test_llm.py`

### Architect questions

1. Why log a prompt *version* and a prompt *hash*? Describe a bug that only the hash would catch.
2. A reviewer says "you've locked yourself to Anthropic." What would swapping to another provider actually take, and what would stay unchanged? Which Claude features would be hardest to replace?
3. The cost column is an estimate from a hard-coded price table. When would it be wrong, and how would you notice?
4. Why does `llm_call` live outside `models.Base`? What would go wrong if it didn't?
5. There's no `temperature` to set to zero. How would you make an evaluation run repeatable enough to compare two prompt versions?
