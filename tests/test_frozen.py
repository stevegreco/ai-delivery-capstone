"""The prompts and the model were frozen after tuning round 1 (ADR 0022).

If this fails, what the model is asked has changed, and the practice results no longer describe it. Undo
the change, or have Steve decide to tune again. Once the 20 changes have been scored, tuning needs new ones.
"""

import hashlib

import pytest

import prove
from delivery_assurance.change_check.prompts import EFFORT, MODEL

FOLDER = prove.EXPERIMENT.parent / "src" / "delivery_assurance" / "change_check"
FROZEN = {
    "prompts.py": "b179300ceec27c83a396a0daaca298a61152b32a73d0d7905ff6ab6b9036fd81",
    "brief.py": "9328a44fa1f71bcc2a51d3bb0e892fe82ad10d92a266a15002a10399c662302a",
    "assistant.py": "7cbe1455cf4e2ad2e6529f99a9d92f5c9a0284affa1f02302062030069a7ceb6",
    "review.py": "adb87d4b20e33010bde65fb8927ef0c36be17beb4eb586d3cdd1f7973c142c3e",
    "model.py": "3e4141531087b3394029a1cd90d0ab5f148da43e434f6a9e1783aa0cfb53d97b",
}


def test_the_model_is_frozen():
    assert (MODEL, EFFORT) == ("claude-haiku-5-5", "medium")


@pytest.mark.parametrize("file", FROZEN)
def test_every_file_that_shapes_a_prompt_is_frozen(file):
    assert hashlib.sha256((FOLDER / file).read_bytes()).hexdigest() == FROZEN[file]
