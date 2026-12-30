"""The AI review: one prompt, one answer, and nothing is run. The assistant has to beat this."""

from dataclasses import dataclass

from delivery_assurance.change_check.brief import Brief
from delivery_assurance.change_check.model import Model, NoAnswer
from delivery_assurance.change_check.prompts import REVIEW, review_schema
from delivery_assurance.change_check.rules import Decision, Verdict


@dataclass(frozen=True)
class Reviewed:
    decision: Decision
    broken_promises: tuple[str, ...] = ()


def review(brief: Brief, model: Model) -> Reviewed:
    try:
        answer = model.ask(REVIEW, brief.text, review_schema(brief.promise_ids, Verdict))
        return Reviewed(Decision(Verdict(answer["verdict"]), (answer["reason"],)),
                        tuple(answer["broken_promises"]))
    except (NoAnswer, ValueError, TypeError) as error:
        return Reviewed(Decision(Verdict.CANT_TELL, (f"a step didn't finish: {error}",)))
