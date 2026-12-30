"""Asks the model one question and keeps count of what it cost."""

import json
from collections.abc import Callable
from decimal import Decimal

from delivery_assurance.change_check.prompts import EFFORT, MODEL, Prompt
from delivery_assurance.llm import LLMRefusal, LLMResult, MalformedOutput, complete


class NoAnswer(RuntimeError):
    """The model gave nothing usable. The step didn't finish, so the verdict is CAN'T TELL."""


class Model:
    """One for each check of a change, so that its calls can be added up."""

    def __init__(self, complete: Callable[..., LLMResult] = complete):
        self._complete = complete
        self.calls: list[LLMResult] = []

    def ask(self, prompt: Prompt, text: str, schema: dict) -> dict:
        try:
            result = self._complete(prompt.version, prompt.instructions, text, model=MODEL,
                                    effort=EFFORT, output_schema=schema)
        except (LLMRefusal, MalformedOutput) as error:
            self.calls.append(error.result)  # it still cost something
            raise NoAnswer(f"{prompt.version} gave no answer") from error
        self.calls.append(result)
        if result.stop_reason != "end_turn":
            raise NoAnswer(f"{prompt.version} stopped early ({result.stop_reason})")
        try:
            answer = json.loads(result.text)
        except json.JSONDecodeError as error:
            raise NoAnswer(f"{prompt.version} gave an answer that isn't JSON") from error
        if not isinstance(answer, dict) or set(answer) != set(schema["required"]):
            raise NoAnswer(f"{prompt.version} gave an answer in the wrong shape")
        return answer

    @property
    def cost_usd(self) -> Decimal | None:
        """None if the price of any call isn't known."""
        costs = [call.cost_usd for call in self.calls]
        return None if None in costs else sum(costs, Decimal(0))
