"""W6-03: the model comparison's arithmetic. No database, no LLM."""

from decimal import Decimal

from delivery_assurance.model_eval import estimate, label_quality, per


def test_label_quality_counts_repeats_and_flips():
    rows = [("AC-1", "TESTABLE", "TESTABLE"), ("AC-1", "TESTABLE", "AMBIGUOUS"),
            ("AC-2", "INCOMPLETE", "INCOMPLETE"), ("AC-2", "INCOMPLETE", "INCOMPLETE")]
    q = label_quality([dict(ac=a, human=h, got=g) for a, h, g in rows])
    assert (q["right"], q["total"], q["flipped"], q["acs"]) == (3, 4, 1, 2)
    assert q["per_class"] == {"INCOMPLETE": "2/2", "TESTABLE": "1/2"}


def test_no_useful_result_has_no_unit_cost():
    assert per(0.01, 0) == "n/a" and per(0.01, 2) == "$0.00500"


def test_estimate_uses_the_dearest_model_and_refuses_to_guess():
    assert estimate({"claude-haiku-5-5"}, 1) == Decimal("0.0325")
    assert estimate({"claude-haiku-5-5", "claude-opus-5-6"}, 2) == Decimal("2.60")
    assert estimate({"claude-unknown"}, 1) is None


def test_only_errors_that_cross_the_testable_line_are_counted():
    from delivery_assurance.model_eval import clear_or_not
    pairs = [("AMBIGUOUS", "TESTABLE"), ("AMBIGUOUS", "INCOMPLETE"), ("TESTABLE", "AMBIGUOUS"), ("TESTABLE", "TESTABLE")]
    assert clear_or_not([{"human": h, "got": g} for h, g in pairs]) == (1, 1)


def test_coverage_is_out_of_what_the_goldens_ask_for():
    from delivery_assurance.model_eval import items_asked
    assert items_asked(3) == 27     # G-005 asks for 4 and G-009 for 5, whatever was matched
