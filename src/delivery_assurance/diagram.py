"""W4-01: read the Doc 05 workflow diagram into ordered steps, with a citation.

    uv run read-diagram          # prints the cost estimate and stops
    uv run read-diagram --yes    # makes ONE paid call (< $0.05) and writes the result

The diagram is a picture (a 1300x220 PNG inside the PDF). Text extraction
only sees its caption, so the step names exist nowhere else in the corpus.
This sends the cropped image, plus the caption, to the LLM through the
project's adapter and checks the JSON that comes back before saving it.

The result is committed (data/extracted/figures/), so the call runs once.
"""

import argparse
import json
import re
import sys
from pathlib import Path

import pdfplumber

from delivery_assurance.llm import Attachment, complete
from delivery_assurance.pdf_extract import DOCUMENTS, OUT

FIGURE_ID = "DOC-05-F1"
FIGURES = OUT / "figures"
PROMPT_VERSION = "workflow-diagram@v1"
INSTRUCTIONS = """\
You transcribe one figure from a software delivery governance document.
Report only what is drawn in the image. Do not add steps from general knowledge.

Return a single JSON object and nothing else:
{
  "kind": "linear_flow" | "branching_flow" | "other",
  "steps": [{"order": 1, "label": "<box text exactly as written>"}],
  "edges": [{"from": 1, "to": 2}],
  "unreadable": ["<anything you could not read with confidence>"]
}

Rules:
- One step per box, numbered in the direction the arrows point.
- A label that wraps onto two lines is one label: join the lines with a space.
- One edge per drawn arrow, using step numbers.
- If nothing is unclear, "unreadable" is an empty list."""


def find_figure(figure_id: str) -> tuple[dict, dict, str]:
    """The figure record, its section, and its document id, from the extracted JSON."""
    document_id = figure_id.rsplit("-F", 1)[0]
    doc = json.loads((OUT / f"{document_id}.json").read_text())
    for section in doc["sections"]:
        for figure in section["figures"]:
            if figure["figure_id"] == figure_id:
                return figure, section, doc
    raise KeyError(figure_id)


def figure_png(file_name: str, figure: dict) -> bytes:
    """Render the figure's area of the page at the image's own resolution, as PNG."""
    x0, top, x1, bottom = figure["bbox"]
    dpi = round(figure["pixels"][0] / (x1 - x0) * 72)  # ~188: one pixel per source pixel
    path = FIGURES / f"{figure['figure_id']}.png"
    with pdfplumber.open(DOCUMENTS / file_name) as pdf:
        page = pdf.pages[figure["page"] - 1]
        page.crop((x0, top, x1, bottom)).to_image(resolution=dpi).save(path)
    return path.read_bytes()


def same_figure_elsewhere(figure: dict) -> list[dict]:
    """Other documents that embed the identical image (matched by sha256)."""
    found = []
    for path in sorted(OUT.glob("DOC-*.json")):
        doc = json.loads(path.read_text())
        for section in doc["sections"]:
            for other in section["figures"]:
                if (other["image_sha256"] == figure["image_sha256"]
                        and other["figure_id"] != figure["figure_id"]):
                    found.append({"document_id": doc["document_id"], "figure_id": other["figure_id"],
                                  "section": section["number"], "page": other["page"]})
    return found


def parse_reply(text: str) -> dict:
    """Pull the JSON object out of the reply and check it is a well-formed flow."""
    match = re.search(r"\{.*\}", text, re.DOTALL)  # tolerate a ```json fence
    if not match:
        raise ValueError(f"no JSON object in reply: {text[:200]!r}")
    data = json.loads(match[0])
    orders = [s["order"] for s in data["steps"]]
    if orders != list(range(1, len(orders) + 1)):
        raise ValueError(f"steps are not numbered 1..n: {orders}")
    if not all(isinstance(s["label"], str) and s["label"].strip() for s in data["steps"]):
        raise ValueError("a step has an empty label")
    if not all({e["from"], e["to"]} <= set(orders) for e in data["edges"]):
        raise ValueError("an edge points at a step that does not exist")
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--yes", action="store_true", help="make the paid LLM call")
    parser.add_argument("--force", action="store_true", help="overwrite an existing result")
    args = parser.parse_args()

    out_path = FIGURES / f"{FIGURE_ID}.json"
    if out_path.exists() and not args.force:
        sys.exit(f"{out_path} exists; the diagram was already read. Use --force to pay again.")
    if not args.yes:
        sys.exit("One call to the default model (LLM_MODEL, effort low): ~700 input tokens "
                 "(image + prompt), up to ~1,500 output. Expected cost under $0.05. "
                 "Re-run with --yes.")

    figure, section, doc = find_figure(FIGURE_ID)
    FIGURES.mkdir(parents=True, exist_ok=True)
    png = figure_png(doc["file_name"], figure)
    result = complete(PROMPT_VERSION, INSTRUCTIONS, f"Caption: {figure['caption']}",
                      attachments=[Attachment("image/png", png)], effort="low")
    flow = parse_reply(result.text)

    record = {
        "figure_id": FIGURE_ID,
        "citation": {"document_id": doc["document_id"], "file_name": doc["file_name"],
                     "section": section["number"], "section_title": section["title"],
                     "page": figure["page"], "bbox": figure["bbox"],
                     "image_sha256": figure["image_sha256"],
                     "source_sha256": doc["source_sha256"]},
        "also_appears_in": same_figure_elsewhere(figure),
        "caption": figure["caption"],
        **flow,
        "read_by": {"method": "llm-image", "model": result.model,
                    "prompt_version": PROMPT_VERSION, "prompt_hash": result.prompt_hash,
                    "llm_call_id": result.call_id, "cost_usd": str(result.cost_usd)},
    }
    out_path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    print(" -> ".join(s["label"] for s in flow["steps"]))
    print(f"wrote {out_path.relative_to(Path.cwd()) if out_path.is_relative_to(Path.cwd()) else out_path}"
          f"  (llm_call {result.call_id}, ${result.cost_usd})")


if __name__ == "__main__":
    main()
