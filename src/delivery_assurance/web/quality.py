"""AI quality (W8-14): how good the AI is, why it failed, which model does each job, what it cost.

Free and read-only. Every number comes from ai_quality.quality(); this module only words it.
"""

import re
from datetime import datetime

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import Connection

from delivery_assurance.ai_quality import quality
from delivery_assurance.web.core import LABEL, db, page

router = APIRouter()

RESULTS = {"RESPOND": "Answer the question", "NO_IMPACT": "No impact", "ANSWER_INCOMPLETE": "Incomplete answer"}


def result_name(code: str | None) -> str:
    """An expected or actual result of a test question, in words."""
    if not code:
        return "no result"
    return RESULTS.get(code) or LABEL.get(code) or code.replace("_", " ").capitalize()


def model_name(model: str) -> str:
    """claude-haiku-5-5 -> Haiku 5.5. Another provider's name stays as it is."""
    m = re.fullmatch(r"claude-([a-z]+)-(\d+)-(\d+)", model)
    return f"{m[1].capitalize()} {m[2]}.{m[3]}" if m else model


def day(when: str | datetime | None) -> str:
    if when is None:
        return "not recorded"
    if isinstance(when, str):
        when = datetime.fromisoformat(when)
    return f"{when:%B} {when.day}, {when.year}"


def by_who(q: dict) -> dict | None:
    """The score split into questions that called a model and questions that rules or search
    answered alone. A question's cost shows which. None if a call had no price: then it doesn't."""
    if not q["score"] or any(c["unpriced"] for c in q["score"]["calls"] or [{"unpriced": 1}]):
        return None
    model = [s["passed"] for s in q["scenarios"] if s["cost_usd"]]
    rules = [s["passed"] for s in q["scenarios"] if not s["cost_usd"]]
    return {"model_passed": sum(model), "model": len(model), "rules_passed": sum(rules), "rules": len(rules)}


def compared(rows: list[dict], jobs: list[dict]) -> dict:
    """The model comparison as a table: a row per job, a cell per model at medium effort."""
    medium = [r for r in rows if r["effort"] == "medium"]
    names = {j["task"]: j for j in jobs}
    tasks = list(dict.fromkeys(r["task"] for r in medium))
    price = {}                       # cheapest first, by what the whole comparison cost
    for r in medium:
        price[r["model"]] = price.get(r["model"], 0) + (r["cost_usd"] or 0)
    return {"models": sorted(price, key=price.get),
            "rows": [{"job": names[t], "cells": {r["model"]: r for r in medium if r["task"] == t}} for t in tasks],
            "other_efforts": [r for r in rows if r["effort"] != "medium"],
            "prompts": sorted({p for r in medium for p in r["prompt_versions"]}),
            "days": sorted({day(r["run"].rpartition("@")[2]) for r in medium}),
            "repeats": sorted({r["repeats"] for r in medium})}


@router.get("/quality", response_class=HTMLResponse)
def quality_page(request: Request, conn: Connection = Depends(db)):
    q = quality(conn)
    return page(request, "quality.html", conn, q=q, split=by_who(q), compared=compared(q["comparison"], q["jobs"]),
                result_name=result_name, model_name=model_name, day=day)
