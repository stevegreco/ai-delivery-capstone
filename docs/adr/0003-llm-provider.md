# ADR 0003: LLM provider and provider isolation

- **Status:** Accepted (2026-12-01)
- **Date:** 2026-11-24
- **Decider:** Steve Greco
- **Issue:** W3-01 (decided ahead of the issue because Weeks 3–8 depend on it)
- **Builds on:** [ADR 0001](0001-stack.md), which deferred the provider choice to W3-01

## Context

Every AI feature from Week 3 onward calls an LLM: the AC classifier (W3-03), evaluation runs (W3-04, W6-03), PDF extraction (W4-01), grounded generation (W5), the readiness explanation (W6-02), caching (W7-01) and agentic test execution (W8-04).

Two goals pull in different directions:

- **Use one platform in depth.** Learning a single platform's features well (structured outputs, batches, caching, document input, citations, agents) teaches more than spreading across several, and these features remove work from several issues.
- **Don't lock the architecture to it.** Coverage, readiness, traceability and evaluation logic must not depend on any vendor's SDK or response shapes.

## Options considered

| Option | For | Against |
|---|---|---|
| **One provider, used in depth, behind an adapter** | Full access to the platform's features; core logic stays provider-neutral; small seam | Swapping providers still means writing a new adapter |
| One provider, called directly everywhere | Least code | Vendor types leak into core logic; swapping means a rewrite |
| Multi-provider framework (e.g. LangChain, LiteLLM) | Swapping is a config change | Lowest-common-denominator features; an extra layer to learn and defend; a dependency for a need that may never arise |

## Decision

**Claude is the LLM provider for every LLM feature**, called through the Anthropic Python SDK and used in depth:

| Issue | Claude feature |
|---|---|
| W3-01 client and logging | Token usage reported on each response; token counting for cost estimates |
| W3-03 classifier | Structured outputs |
| W3-04, W6-03 evaluation | Batches API for full runs |
| W4-01 PDF extraction | Native PDF and image input (including the Doc 05 diagram) |
| W5-01 grounding | Citations, checked by the project's own unsupported-claim check |
| W5-02, W5-03 generation | Adaptive thinking and `effort` |
| W6-03 model comparison | Opus, Sonnet and Haiku, plus effort levels |
| W7-01 caching | Prompt caching, measured with cache-read token counts |
| W8-04 agentic execution | v1: hand-written tool loop on the Messages API. v2: the same agent on Claude Managed Agents |

**Provider isolation.** All Claude-specific code lives in one adapter package. Everything else sees only the project's own types:

| Seam | What the rest of the code sees |
|---|---|
| LLM call | `complete(prompt, schema=None) → LLMResult` (text or parsed output, usage, model, prompt version) |
| Usage log | The project's own table: input, output and cached tokens, cost, latency |
| Batch runs | `run_many(requests) → results` |
| Citations | The project's own `Citation` (document ID, section, chunk ID, span) |
| Agent tools | The six runner tools as plain Python functions with JSON schemas, plus the approval gate |
| Embeddings | `embed(texts) → vectors` (provider chosen in W4-03) |

Rules:

- Only the adapter imports `anthropic`. A test fails if any other module does.
- Inside the adapter, Claude features are used fully. No lowest-common-denominator design.
- No multi-provider framework.
- **W8-04 v2 is Claude-only by design.** It lives in its own module, and nothing else depends on it. Its purpose is to compare a hand-built agent loop with the platform's.

## Consequences

**Positive**
- Platform features remove work from W3-03, W4-01, W6-03 and W7-01.
- "At least two models" (Statement of Work) is met within one SDK, and effort levels add a second quality/cost dimension to compare.
- Core logic stays testable without network calls: tests can use a fake adapter.
- Swapping providers means writing one new adapter and changing config, with no changes to core logic. This is the same test W7-02 applies to data sources.

**Negative / risks**
- Some features are in beta (Managed Agents, parts of tool use) and may change. Mitigation: they stay inside the adapter or the v2 module.
- Citations can't be combined with structured outputs in the same call. W5-01 has to choose per task.
- Another provider may lack a feature the adapter uses (e.g. batches or citations). Its adapter would then need a simpler implementation, such as running requests one at a time.
- Cost: every evaluation or batch run is estimated and stated before it runs (AGENTS.md).

**Open questions** (decided later, not here)
- Embedding provider (W4-03). Anthropic may not offer an embedding model, so this could be the one non-Claude piece.
- Whether document `classification` limits which documents can be sent to the provider (considered on Dec 17 and dropped: the data is synthetic and there is one provider).
- Default model and effort per task: decided by the W6-03 comparison.
