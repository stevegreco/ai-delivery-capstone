"""What a generated test may rest on (W5-03, D2): one numbered pack, four kinds of source.

    [1]   the approved AC and its requirement          AC-0091
    [2..] document sections, from the W4 search        DOC-02§2
    [..]  API endpoints in the requirement's domain    API-003
    [..]  sample payloads for those endpoints          SAMPLE-payment_authorization_request

All four look the same to W5-01's code (an ID, a citation line, a body), so its
numbering, citation check and judge work unchanged. The AC is in the pack because a
test is *about* it: the judge has to see it, and "cites AC-0091" is the trace link.

The spec is thin: paths, codes and one header, with no request schema, no field limits
and no meaning per code. The endpoint body says so, so the model is told what is missing.
"""

import json
import re
from dataclasses import dataclass, replace
from pathlib import Path

from sqlalchemy import Connection, text

from delivery_assurance.ac_generation import Target, build_target_pack, load_target
from delivery_assurance.golden import ROOT
from delivery_assurance.grounding import EvidencePack, build_pack

DATASET = ROOT / "Capstone4_AI_Delivery_Assurance_Test_Engineering_Dataset"
OPENAPI = DATASET / "api" / "openapi_sample.json"
SAMPLES = {"API-003": ("payment_authorization_request", "payment_authorization_response")}

# An AC says what must hold, not what to try against it. The standards do ("negative
# tests should cover expired token, ..."), but no AC wording finds that section. So
# every pack adds one search for it, the same for every domain.
TEST_GUIDANCE = "{domain} negative, boundary and failure tests"


@dataclass(frozen=True)
class Source:
    """A pack item that isn't a document chunk. Same three attributes as retrieval.Hit."""
    chunk_id: str
    citation: str
    body: str
    kind: str                              # ac, endpoint or sample
    status_codes: frozenset[int] = frozenset()
    path: str = ""


def ac_source(target: Target) -> Source:
    return Source(target.ac, f"{target.ac} ({target.ac_status}) on {target.requirement}",
                  f"Acceptance criterion: {target.ac_text}\n"
                  f"Requirement {target.requirement_block}", "ac")


def endpoint_sources(conn: Connection, project: str, *, domain: str | None = None,
                     ids: list[str] | None = None) -> list[Source]:
    """Endpoints by domain or by ID. The spec file gives codes and headers; the
    api_endpoint row gives the ID and the authentication scheme."""
    spec = json.loads(OPENAPI.read_text())
    rows = conn.execute(text("""
        SELECT e.external_id, e.method, e.path, e.purpose, e.authentication
        FROM api_endpoint e JOIN project p ON p.id = e.project_id AND p.key = :project
        WHERE e.domain = :domain OR e.external_id = ANY(:ids)
        ORDER BY e.external_id"""),
        {"project": project, "domain": domain, "ids": ids or []}).all()
    sources = []
    for r in rows:
        op = spec["paths"][r.path][r.method.lower()]
        codes = sorted(int(c) for c in op["responses"])
        headers = [p["name"] for p in op.get("parameters", []) if p["in"] == "header" and p["required"]]
        body = (f"{r.method} {r.path}: {r.purpose}\n"
                f"Response codes: {', '.join(map(str, codes))} "
                "(the spec does not say when each is returned)\n"
                f"Required headers: {', '.join(headers) or 'none listed'}\n"
                f"Authentication: {r.authentication or 'not stated'}\n"
                "Request and response fields: not described in the spec")
        sources.append(Source(r.external_id, f"{r.external_id} {r.method} {r.path} "
                              f"[{OPENAPI.name} v{spec['info']['version']}]",
                              body, "endpoint", frozenset(codes), r.path))
    return sources


def sample_source(name: str) -> Source:
    path: Path = DATASET / "samples" / f"{name}.json"
    return Source(f"SAMPLE-{name}", f"Example payload [samples/{path.name}]",
                  path.read_text().strip(), "sample")


def load_test_target(conn: Connection, ac: str, project: str = "REFERENCE") -> tuple[Target, str]:
    """The AC and its requirement's domain. Only an APPROVED AC can be a test oracle (D1)."""
    target = load_target(conn, ac, project)
    if target.ac_status != "APPROVED":
        raise ValueError(f"{ac} is {target.ac_status}: tests are generated from APPROVED ACs only")
    domain = conn.execute(text("""
        SELECT r.domain FROM requirement r JOIN project p ON p.id = r.project_id
        WHERE p.key = :project AND r.external_id = :req"""),
        {"project": project, "req": target.requirement}).scalar_one()
    return target, domain


def build_test_pack(conn: Connection, target: Target, domain: str, *, focus: str | None = None,
                    k: int = 6) -> EvidencePack:
    """focus: what the person asked for ("tests for duplicate payment protection").
    It adds its own search, ahead of the AC's, and is recorded with the question."""
    by_ac = build_target_pack(conn, target, k=k)
    guidance = TEST_GUIDANCE.format(domain=domain)
    hits = ((build_pack(conn, focus, k=k).hits if focus else ()) + by_ac.hits
            + build_pack(conn, guidance, k=3).hits)
    chunks = {h.chunk_id: h for h in hits}     # a repeated chunk keeps its first place
    endpoints = endpoint_sources(conn, target.project, domain=domain)
    samples = [sample_source(n) for e in endpoints for n in SAMPLES.get(e.chunk_id, ())]
    hits = (ac_source(target), *chunks.values(), *endpoints, *samples)
    question = " | ".join(q for q in (focus, by_ac.question, guidance) if q)
    return replace(by_ac, question=question, hits=hits, k=len(hits),
                   method=by_ac.method + "+api")


def resolve(conn: Connection, project: str, ids: list[str]) -> dict[str, str]:
    """Cited ID -> its text as it is now, for re-checking a reviewer's edit. An ID
    that no longer exists is left out, so the caller can say so."""
    bodies = dict(conn.execute(text("SELECT chunk_id, body FROM doc_chunk WHERE chunk_id = ANY(:i)"),
                               {"i": ids}).all())
    bodies |= {s.chunk_id: s.body for s in endpoint_sources(conn, project, ids=ids)}
    known = {f"SAMPLE-{n}": n for names in SAMPLES.values() for n in names}
    for i in ids:
        if i in known:
            bodies[i] = sample_source(known[i]).body
        elif re.match(r"AC-", i):
            try:
                bodies[i] = ac_source(load_target(conn, i, project)).body
            except KeyError:
                pass
    return bodies
