"""Vague-word rule (W3-03 baseline): the cheapest possible AC classifier.

An AC that uses a vague term and states no number is AMBIGUOUS; anything else is
TESTABLE. No model, no cost, same answer every time.

The word list is a generic one in the spirit of the "ambiguous terms to avoid"
lists in requirements standards (ISO/IEC/IEEE 29148): subjective adjectives,
unbounded adverbs, loopholes. It was NOT tuned to the 15 labeled ACs. Tuning it
would make the baseline look better than it is and measure nothing.

What it can't do, by design:
  - say INCOMPLETE: a missing actor or input isn't a word you can match;
  - see placeholders ("valid preconditions", "the scenario") that use no vague word;
  - weigh a vague phrase against a concrete outcome in the same sentence.
The evaluation shows where each of these costs it.
"""

import re
from dataclasses import dataclass

VAGUE_TERMS = (
    # subjective quality
    "fast", "quick", "quickly", "slow", "user friendly", "user-friendly", "easy",
    "simple", "intuitive", "seamless", "efficient", "robust", "stable", "flexible",
    "actionable", "clear", "appropriate", "adequate", "sufficient", "reasonable",
    # unbounded quantities
    "minimal", "significant", "large", "small", "many", "few",
    # loopholes and open ends
    "as needed", "if possible", "where possible", "as appropriate", "etc",
    "and so on", "handles", "handle", "support",
)

_PATTERN = re.compile(r"\b(" + "|".join(re.escape(t) for t in VAGUE_TERMS) + r")\b",
                      re.IGNORECASE)
_NUMBER = re.compile(r"\d")


@dataclass(frozen=True)
class RuleVerdict:
    label: str           # TESTABLE or AMBIGUOUS, never INCOMPLETE
    matched: list[str]   # the vague terms found, for the reason column


def classify_by_rule(ac_text: str) -> RuleVerdict:
    matched = sorted({m.group(1).lower() for m in _PATTERN.finditer(ac_text)})
    if matched and not _NUMBER.search(ac_text):
        return RuleVerdict("AMBIGUOUS", matched)
    return RuleVerdict("TESTABLE", matched)
