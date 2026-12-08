"""The decision-based labeler asks exactly what the Claude classifier asks."""

from delivery_assurance import ac_classifier, ac_decision


def flat(text: str) -> str:
    return " ".join(text.split())


def test_question_is_the_claude_prompt_word_for_word():
    assert flat(ac_decision.QUESTION) in flat(ac_classifier.INSTRUCTIONS)


def test_label_definitions_are_the_claude_prompts():
    claude = flat(ac_classifier.INSTRUCTIONS)
    for label, definition in ac_decision.LABELS.items():
        assert f"- {label}: {flat(definition)}" in claude


def test_same_labels_as_the_classifier_schema():
    schema_labels = ac_classifier.ACQuality.model_json_schema()["properties"]["label"]["enum"]
    assert list(ac_decision.LABELS) == schema_labels
