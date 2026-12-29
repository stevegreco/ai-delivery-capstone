"""Extracted requirements (W8-24): what an AI model found in the current documents.

Free and read-only: it shows the saved results file. Nothing here is approved or enters the project.
"""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import Connection

from delivery_assurance import requirement_extraction as extraction
from delivery_assurance.web.core import db, page
from delivery_assurance.web.quality import day, model_name

router = APIRouter()

KINDS = {"functional": "Functional", "rule": "Rule", "non_functional": "Non-functional"}


@router.get("/extraction", response_class=HTMLResponse)
def extraction_page(request: Request, conn: Connection = Depends(db)):
    documents = extraction.load_results()
    return page(request, "extraction.html", conn, documents=documents, totals=extraction.totals(documents),
                score=extraction.score_text(extraction.score(documents)), kinds=KINDS,
                models=sorted({model_name(d["model"]) for d in documents}),
                prompts=sorted({d["prompt_version"] for d in documents}),
                days=list(dict.fromkeys(day(d["extracted_at"]) for d in documents)))
