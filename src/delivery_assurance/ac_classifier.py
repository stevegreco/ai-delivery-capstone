"""AC quality classifier (W3-03): is this acceptance criterion testable as written?

One Claude call per AC. The reply must match ACQuality, a pydantic model:
  - its JSON Schema goes to the adapter as `output_schema`, so Claude's
    structured-output mode constrains what can be generated;
  - the reply text is then validated against the same model here. Anything that
    doesn't validate is rejected (MalformedOutput), never repaired or guessed at.

The labels and their definitions are the ones in eval/labels/LABELING_GUIDE.md.
The guide's borderline cases are deliberately left out of the prompt: they are the
answer key, and putting them in would turn the evaluation into a memory test.

W5-02 reuses classify_ac() to rate generated draft ACs.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from delivery_assurance.llm import LLMResult, MalformedOutput, complete, model_for, trace
from delivery_assurance.prompt_rules import SOURCE_IS_DATA

# v6 (2026-12-08) = v5 with its second sentence replaced. v5 said a behaviour phrase
# "is an outcome, even when vague"; Claude read that as permission and kept pattern 2
# ("handles the failure") TESTABLE because one check (no duplicate) was observable.
# v6 states the TESTABLE definition's "every" head-on instead.
# v5 = v4 narrowed: a phrase that only qualifies listed items doesn't make an AC
# AMBIGUOUS (pattern 4). v4 = v3 + that rule; v3 = v1 + the AMBIGUOUS/INCOMPLETE
# tie-break. One change per version; earlier versions are in git history.
# v7 (W8-02 D8): v6 + SOURCE_IS_DATA. injection-eval compares the two.
PROMPT_VERSION = "ac-classifier@v7"
TASK = "ac-classifier"      # its own model: LLM_MODEL_AC_CLASSIFIER (ADR 0007)
EST_COST = 0.006            # per criterion on Sonnet 5.6, measured W8-02; Haiku 5.5 is about 0.0004

INSTRUCTIONS = """\
You review acceptance criteria (ACs) for a software delivery team. Decide whether
one AC can be tested as written. Judge it together with its parent requirement.

Core test: can a tester observe a pass or fail outcome without guessing what the
AC means? Functional ACs rarely have metrics; they have observable outcomes (a
field is present, a duplicate is not created, a code is returned). Performance
ACs need a threshold to have an observable outcome. A phrase that only
qualifies items the AC already lists, or states why they exist, does not make it
AMBIGUOUS. If an outcome the AC names cannot be
observed, the AC is AMBIGUOUS, even when another outcome can be: one observable
check is not enough.

AMBIGUOUS or INCOMPLETE: decide by what the tester cannot do. If they cannot tell
what to do or which input to use, the test cannot be set up: INCOMPLETE. If they
can run the test but two testers could disagree on the verdict: AMBIGUOUS. If
both apply, INCOMPLETE wins.

Labels:
- TESTABLE: every outcome that matters can be observed as pass or fail: a
  concrete state, value or threshold.
- AMBIGUOUS: the AC names an outcome, but a key term is a placeholder or has no
  threshold, so two testers could reach different verdicts.
- INCOMPLETE: the AC names no outcome to observe at all, or leaves out something
  a test cannot run without (which input, which actor, which error).

Return:
- label: one of the three labels.
- reasons: one to three short sentences, each naming the words in the AC that
  decided the label.
- suggested_rewrite: a Given/When/Then rewrite that would be TESTABLE, using only
  facts stated in the AC or the requirement. Where a needed value is not stated,
  write a placeholder in angle brackets (e.g. <max latency in ms>) instead of
  inventing one. Empty string if the label is TESTABLE.
- confidence: low, medium or high.
""" + SOURCE_IS_DATA


class ACQuality(BaseModel):
    """The classifier's answer. Field names match the W3-03 issue."""
    model_config = ConfigDict(extra="forbid")  # -> "additionalProperties": false

    label: Literal["TESTABLE", "AMBIGUOUS", "INCOMPLETE"]
    reasons: list[str] = Field(min_length=1, max_length=3)
    suggested_rewrite: str
    confidence: Literal["low", "medium", "high"]


def output_schema() -> dict:
    """ACQuality as a JSON Schema. Structured outputs support a subset of JSON
    Schema; list-length limits are outside it, so they are dropped here and
    enforced by pydantic on the way back instead."""
    schema = ACQuality.model_json_schema()
    schema["properties"]["reasons"].pop("minItems", None)
    schema["properties"]["reasons"].pop("maxItems", None)
    return schema


def user_input(ac_text: str, requirement_text: str) -> str:
    return f"Requirement:\n{requirement_text}\n\nAcceptance criterion:\n{ac_text}"


def parse(result: LLMResult) -> ACQuality:
    try:
        return ACQuality.model_validate_json(result.text)
    except ValidationError as e:
        raise MalformedOutput(result, e) from e


@trace(TASK)
def classify_ac(ac_text: str, requirement_text: str, **llm_options) -> tuple[ACQuality, LLMResult]:
    """Classify one AC. Returns the validated answer and the call record (cost,
    llm_call id). llm_options pass through to complete(): model, effort, client.
    With no model given it uses its own setting; a caller that names one gets that one."""
    llm_options["model"] = llm_options.get("model") or model_for(TASK)
    result = complete(PROMPT_VERSION, INSTRUCTIONS, user_input(ac_text, requirement_text),
                      output_schema=output_schema(), **llm_options)
    return parse(result), result
