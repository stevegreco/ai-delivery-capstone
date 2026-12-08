"""AC quality as a decision (W3-03 follow-up): same question, same labels, asked
through decide() instead of complete().

What it returns: a label and a probability for each label. What it doesn't:
reasons or a rewrite (a decision call generates no text). So this is for
comparing labels, not a replacement for classify_ac(), which W5-02 still uses.

The question and label definitions are the Claude prompt's (ac-classifier@v6),
word for word with line breaks flattened; tests/test_ac_decision.py checks that,
so a like-for-like comparison stays like-for-like.
"""

from delivery_assurance.llm import LLMDecision, decide
from delivery_assurance.ac_classifier import user_input

PROMPT_VERSION = "ac-label-decisions@v6"

QUESTION = (
    "You review acceptance criteria (ACs) for a software delivery team. Decide whether "
    "one AC can be tested as written. Judge it together with its parent requirement. "
    "Core test: can a tester observe a pass or fail outcome without guessing what the "
    "AC means? Functional ACs rarely have metrics; they have observable outcomes (a "
    "field is present, a duplicate is not created, a code is returned). Performance "
    "ACs need a threshold to have an observable outcome. A phrase that only "
    "qualifies items the AC already lists, or states why they exist, does not make it "
    "AMBIGUOUS. If an outcome the AC names cannot be observed, the AC is AMBIGUOUS, "
    "even when another outcome can be: one observable check is not enough. "
    "AMBIGUOUS or INCOMPLETE: decide by what the tester cannot do. If they cannot tell "
    "what to do or which input to use, the test cannot be set up: INCOMPLETE. If they "
    "can run the test but two testers could disagree on the verdict: AMBIGUOUS. If "
    "both apply, INCOMPLETE wins."
)

LABELS = {
    "TESTABLE": "every outcome that matters can be observed as pass or fail: a "
                "concrete state, value or threshold.",
    "AMBIGUOUS": "the AC names an outcome, but a key term is a placeholder or has no "
                 "threshold, so two testers could reach different verdicts.",
    "INCOMPLETE": "the AC names no outcome to observe at all, or leaves out something "
                  "a test cannot run without (which input, which actor, which error).",
}


def label_ac(ac_text: str, requirement_text: str, **options) -> LLMDecision:
    """One decision call for one AC. options pass through to decide(): model, client."""
    return decide(PROMPT_VERSION, QUESTION, user_input(ac_text, requirement_text), LABELS,
                  **options)
