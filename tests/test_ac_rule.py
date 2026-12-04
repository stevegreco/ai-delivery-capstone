"""W3-03 baseline: the vague-word rule."""

from delivery_assurance.ac_rule import classify_by_rule


def test_vague_term_without_number_is_ambiguous():
    v = classify_by_rule("The response should be fast and user friendly.")
    assert v.label == "AMBIGUOUS" and v.matched == ["fast", "user friendly"]


def test_a_number_makes_it_testable():
    assert classify_by_rule("The response is fast: under 300 ms at p95.").label == "TESTABLE"


def test_no_vague_term_is_testable():
    assert classify_by_rule("A duplicate order is not created.").label == "TESTABLE"


def test_matches_whole_words_only():
    # "breakfast" contains "fast" but is not the vague term
    assert classify_by_rule("The breakfast order is saved.").label == "TESTABLE"
