"""Deterministic checks on a generated test (W5-03, D4 and D5). Any problem BLOCKS it.

The model labels where each value came from; this module doesn't take its word for it:

    STATED       every number (or the exact text) is in the cited source
    SAMPLE       the exact text is in a cited sample payload
    DERIVED      the limit is in the cited source and the value is one step from it
    PLACEHOLDER  written as <what is missing>

Then every number in the test's own text must be in a cited source or be one of those
verified values, and the endpoint and status code must exist in the API spec.

What this can't see: whether a real code is used for the right reason. 409 exists for
payment authorization, but the spec never says when. That is the judge's question.
"""

import re
from decimal import Decimal, InvalidOperation

from delivery_assurance.ac_generation import NUMBER, PLACEHOLDER, numbers_in
from delivery_assurance.grounding import CitationProblem, EvidencePack

# Digits that name something rather than measure it: "/api/v2/...", "REQ-030". Left in,
# the 2 of "v2" would make "within 2 seconds" look sourced.
NOT_A_VALUE = re.compile(r"/api/[^\s,;)\"']*|\b(?:REQ|AC|TC|API|DOC)-[\w§.-]+")
API_PATH = re.compile(r"/api/[^\s,;)\"'?]*[^\s,;)\"'?.:]")


def measured(s: str, **options) -> set[str]:
    return numbers_in(NOT_A_VALUE.sub(" ", s), **options)


def test_text(t: dict) -> str:
    return "\n".join([t["title"], t["preconditions"], *t["steps"], t["expected_result"]])


test_text.__test__ = False  # not a pytest test, despite the name


def has_placeholder(s: str) -> bool:
    return bool(PLACEHOLDER.search(s))


def one_step(value: str, limit: str) -> bool:
    """501 is one step from 500; 0.81 from 0.80; 600 from 500 is not."""
    v, l = NUMBER.findall(value), NUMBER.findall(limit)  # noqa: E741
    if len(v) != 1 or len(l) != 1:
        return False
    try:
        limit_number = Decimal(l[0])
        return abs(Decimal(v[0]) - limit_number) == Decimal(1).scaleb(limit_number.as_tuple().exponent)
    except InvalidOperation:
        return False


def stated_in(value: str, body: str) -> bool:
    numbers = measured(value)
    return numbers <= measured(body) if numbers else value.strip().lower() in body.lower()


def check_value(v: dict, pack: EvidencePack, cites: list[int]) -> str | None:
    """Why this value's label is wrong, or None."""
    if v["source"] == "PLACEHOLDER":
        return None if PLACEHOLDER.fullmatch(v["value"].strip()) else "is not written as <...>"
    n = v["cite"]
    if n is None or not pack.has(n) or n not in cites:
        return "names no source that the test cites"
    item = pack.hit(n)
    if v["source"] == "SAMPLE":
        if getattr(item, "kind", "") != "sample":
            return f"is labelled SAMPLE but {item.chunk_id} is not a sample"
        return None if v["value"].strip().strip('"') in item.body else f"is not in {item.chunk_id}"
    if v["source"] == "DERIVED":
        if not v["limit"] or not measured(v["limit"]) or not stated_in(v["limit"], item.body):
            return f"is derived from a limit ({v['limit']}) that {item.chunk_id} does not state"
        return None if one_step(v["value"], v["limit"]) else f"is not one step from {v['limit']}"
    return None if stated_in(v["value"], item.body) else f"is not in {item.chunk_id}"


def check_test(i: int, t: dict, pack: EvidencePack) -> list[CitationProblem]:
    """t is a GeneratedTest as a dict; i its 1-based position in the draft."""
    found: list[tuple[str, str]] = []
    cites = t["cites"]
    if not cites:
        found.append(("NO_CITATION", "test cites nothing"))
    found += [("NOT_IN_PACK", f"[{n}] is not in the pack (1..{len(pack.hits)})")
              for n in cites if not pack.has(n)]
    if not t["steps"] or not all(s.strip() for s in t["steps"]) or not t["expected_result"].strip():
        found.append(("INCOMPLETE", "a test needs steps and an expected result"))

    items = [pack.hit(n) for n in cites if pack.has(n)]
    sourced = set().union(*(measured(h.body) for h in items))
    for v in t["values"]:
        if why := check_value(v, pack, cites):
            found.append(("BAD_VALUE", f"{v['name']} = {v['value']} ({v['source']}) {why}"))
        elif v["source"] == "DERIVED":
            sourced |= measured(v["value"])
    found += [("UNSOURCED_NUMBER", f"{n} is not in the cited text or a checked value")
              for n in sorted(measured(test_text(t), strip_placeholders=True) - sourced)]
    found += check_api(t, items)
    return [CitationProblem(i, problem, detail) for problem, detail in found]


def check_api(t: dict, items: list) -> list[tuple[str, str]]:
    endpoints = {h.chunk_id: h for h in items if getattr(h, "kind", "") == "endpoint"}
    found = []
    target = endpoints.get(t["endpoint"]) if t["endpoint"] else None
    if t["endpoint"] and target is None:
        found.append(("UNKNOWN_ENDPOINT", f"{t['endpoint']} is not an endpoint the test cites"))
    if t["expected_status"] is not None:
        if t["endpoint"] is None:
            found.append(("UNKNOWN_STATUS", f"{t['expected_status']} is given without an endpoint"))
        elif target and t["expected_status"] not in target.status_codes:
            found.append(("UNKNOWN_STATUS", f"{t['expected_status']} is not a response of "
                                            f"{t['endpoint']} in the spec"))
    paths = {re.sub(r"\{[^}]*\}|<[^>]*>", "{}", e.path) for e in endpoints.values()}
    for path in sorted(set(API_PATH.findall(test_text(t)))):
        if re.sub(r"\{[^}]*\}|<[^>]*>", "{}", path) not in paths:
            found.append(("UNKNOWN_ENDPOINT", f"{path} is not the path of an endpoint the test cites"))
    return found
