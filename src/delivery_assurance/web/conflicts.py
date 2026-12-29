"""Conflicts between documents (W8-23): what `find-conflicts` flagged, for a person to check.

Free and read-only. It shows the saved results and records no decision.
"""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import Connection

from delivery_assurance import doc_conflicts as dc
from delivery_assurance.web.core import db, page
from delivery_assurance.web.quality import day, model_name

router = APIRouter()

# How a planted case went -> (badge, words).
OUTCOMES = {"CAUGHT": ("success", "Caught"), "MISSED": ("danger", "Missed"),
            "CLEARED": ("success", "Correctly not flagged"), "FALSE_ALARM": ("danger", "False alarm"),
            "NO_ANSWER": ("warning", "No answer")}


@router.get("/conflicts", response_class=HTMLResponse)
def conflicts_page(request: Request, conn: Connection = Depends(db)):
    results = dc.load_results()
    real, planted = results["real"], results["planted"]
    outdated = bool(real) and real["fingerprint"] != dc.fingerprint(dc.load_passages(conn))
    return page(request, "conflicts.html", conn, real=real, planted=planted, outdated=outdated,
                found=dc.conflicts(real), real_sum=dc.summary(real) if real else None,
                planted_sum=dc.summary(planted) if planted else None,
                outcome=lambda item: OUTCOMES[dc.outcome(item)], money=dc.money, day=day, model_name=model_name)
