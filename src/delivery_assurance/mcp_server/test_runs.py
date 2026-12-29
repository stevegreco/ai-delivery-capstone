"""Test runs proposed by the user's own assistant and approved by a person.

The assistant that calls these tools plays the test agent (ADR 0013), on its own usage. Nothing here
calls a model: a scripted turn stands for each choice the assistant made, so agent.py's loop and
agent_runs.py's gate apply to it exactly as they do to the paid agent.
"""

from decimal import Decimal

from mcp.server.apps import Apps
from mcp.server.mcpserver import Context

from delivery_assurance import agent, agent_runs
from delivery_assurance.agent import Decision
from delivery_assurance.agent_runs import APPROVED, WAITING, AlreadyHandled, SavedRun, StartRefused
from delivery_assurance.llm import LLMResult, ToolCall, ToolTurn
from delivery_assurance.mcp_server import core
from delivery_assurance.mcp_server.core import REFERENCE, WRITE, Refused, app_url, reply, text_tool, view_tool
from delivery_assurance.mock_runner import MockRunner, RunnerError
from delivery_assurance.web.agent_pages import ENVIRONMENTS, STATES, State, last_run, when

REPORTED = " (reported)"    # ends the model name of every run started here; the paid agent's never does
DECIDE = "test_run"         # the kind of ticket
LISTED = 20                 # tests or runs in one reply
BUILDS = 5                  # builds per test
NOT_EVIDENCE = ("This is a mock run: it replays a recorded run and tests nothing new. It never counts as release "
                "evidence.")
# The paid agent's own rules for its summary, so both are held to the same ones.
RULES = "The summary " + agent.INSTRUCTIONS.partition("The summary ")[2].partition("\n\nText returned")[0]


def scripted(*steps: tuple[str, dict] | str):
    """A turn_fn that plays the assistant's choices: a (tool, arguments) call, or its final text.
    After a refused call it says no more, which ends the loop."""
    left = list(steps)

    def turn(prompt_version, instructions, history, specs) -> ToolTurn:
        refused = isinstance(history[-1], list) and any(o.is_error for o in history[-1])
        step = "Stopped: the call was refused." if refused or not left else left.pop(0)
        text, calls = (step, ()) if isinstance(step, str) else ("", (ToolCall(f"call-{len(history)}", *step),))
        return ToolTurn(LLMResult(
            text=text, model="none", stop_reason="tool_use" if calls else "end_turn", input_tokens=0, output_tokens=0,
            cache_read_tokens=0, cache_write_tokens=0, latency_ms=0, cost_usd=Decimal(0),
            prompt_version=prompt_version, prompt_hash="", call_id=0), calls, [])
    return turn


def options_for(ctx: Context) -> dict:
    """Saved with the run. agent_runs.resume_run refuses to go on with a paid model when started_by is set,
    so approving this run in the web app costs nothing and leaves it for the assistant to explain."""
    params = ctx.session.client_params
    name = " ".join(params.client_info.name.split())[:60] if params else ""
    return {"model": (name or "unknown assistant") + REPORTED, "started_by": "mcp"}


def started_here(run: SavedRun) -> bool:
    return (run.model or "").endswith(REPORTED)


def environment_of(name: str) -> str:
    if (found := name.strip().upper()) not in ENVIRONMENTS:
        raise Refused(f"There is no environment {name}. Choose {', '.join(ENVIRONMENTS)}.")
    return found


def run_of(run_id: int) -> SavedRun:
    with core.reading() as conn:
        run = agent_runs.get_run(conn, run_id) if 0 < run_id < 2**31 else None
    if run is None:
        raise Refused(f"There is no test run {run_id}. show_test_run without a number lists them.")
    return run


def text_tools(server) -> None:
    @text_tool(server, "Find tests to run")
    def find_tests_to_run(requirement: str, environment: str = "QA"):
        """Which existing tests could be run for one requirement: each linked test, whether it may run and why
        not, and the builds it was recorded on, newest run first. Environments: QA, SIT, UAT. Reference
        project only. Outcomes are left out, so nobody picks a build because it passed.
        Then propose one test with propose_test_run, on the build with the latest run date. Go by the date:
        a higher build number can be an older run."""
        requirement, environment = requirement.strip().upper(), environment_of(environment)
        with core.reading() as conn:
            check = agent_runs.can_start(conn, requirement, environment=environment)
            try:
                trace = MockRunner(conn, requirement, environment).get_requirement_trace(requirement)
            except RunnerError as e:
                raise Refused(sentence(e)) from e
        tests = sorted(trace["tests"], key=lambda t: not t["eligible"])
        lines = [f"{requirement} ({REFERENCE}) {trace['title']}, {trace['priority']}, in {environment}"]
        for t in tests[:LISTED]:
            builds = [f"{b['build_id']} last run {b['last_run'] or 'no date'}" for b in t["builds"]]
            left = f", and {len(builds) - BUILDS} older" if len(builds) > BUILDS else ""
            lines.append(f"- {t['test_case_id']} {t['title']} ({t['test_type']}): "
                         + ("may run. " if t["eligible"] else f"can't run, {t['not_eligible_because']}. ")
                         + (f"Builds: {', '.join(builds[:BUILDS])}{left}" if builds
                            else f"No recorded run in {environment}"))
        if (more := len(tests) - LISTED) > 0:
            lines.append(f"- and {more} more")
        lines += ["", "Propose one test with propose_test_run, on the build with the latest run date, not the highest "
                      "number. A person then approves or rejects it." if check.ok else in_the_way(check)]
        return reply("\n".join([*lines, NOT_EVIDENCE]))

    @text_tool(server, "Explain a test run", annotations=WRITE)
    def explain_test_run(run: int, summary: str, ctx: Context):
        """Finish an approved test run with your explanation of its result. It works once per run, and only after
        a person approved it. Reference project only. Read the run first with show_test_run.
        The summary is 2 to 4 plain sentences for a delivery lead. It must:
        - give the test ID, environment, build, the outcome exactly as returned (for example FAIL), and the EX- ID
          it replays;
        - say that this is a mock run that replays the recorded EX- run, so nothing was executed again;
        - say what the test checks. A result covers only what this one test checks.
        Use only facts the tools returned. Don't guess why a test failed. Don't mention releases or readiness at
        all: separate rules decide that. A summary that breaks a checked rule is refused, and you can correct it."""
        saved, summary = run_of(run), summary.strip()
        if saved.state == WAITING:
            raise Refused(f"Run {run} waits for a person. Nothing ran, so there is nothing to explain. "
                          "They approve or reject it in the view.")
        if saved.state != APPROVED:
            raise Refused(f"Run {run} can't be explained now. Its state: {looks(saved).name.lower()}.")
        if not started_here(saved):     # its record names the paid agent's model as the author
            raise Refused(f"Run {run} was started by the web app's own agent. A person finishes it there.")
        if not nothing_to_explain(saved):
            problems = agent.summary_problems(summary, saved.result) if summary else ["is empty"]
            if problems:
                raise Refused(f"The summary wasn't saved: it {'; it '.join(problems)}. Run {run} is unchanged, so "
                              f"correct it and call explain_test_run again.\n\n{RULES}")
        try:
            done = agent_runs.resume_run(run, turn_fn=scripted(read_result(saved), summary), engine=core.web.engine())
        except AlreadyHandled as e:
            raise Refused(f"Run {run} was already finished, so this explanation wasn't saved.") from e
        return shown(done, ctx, f"Run {run} " + ("is finished." if done.summary else "ended without an explanation."))


def view_tools(apps: Apps) -> None:
    @view_tool(apps, "Propose a test run", annotations=WRITE)
    def propose_test_run(requirement: str, test: str, build: str, reason: str, ctx: Context,
                         environment: str = "QA"):
        """Propose running one existing test on one build. Nothing runs until a person approves it in the view.
        Reference project only. Call find_tests_to_run first, and take a test that may run, on the build with
        the latest run date. reason: one sentence that tells the person why this test and this build.
        The run is a mock: it replays a recorded run and never counts as release evidence."""
        requirement, environment = requirement.strip().upper(), environment_of(environment)
        test, build, reason = test.strip().upper(), build.strip(), reason.strip()
        if not reason:
            raise Refused("Give a reason: one sentence that tells the person why this test and this build.")
        try:
            run = agent_runs.start_run(
                requirement, environment=environment, llm_options=options_for(ctx), engine=core.web.engine(),
                turn_fn=scripted(("get_requirement_trace", {"requirement_id": requirement}),
                                 ("get_test_case", {"test_case_id": test}),
                                 ("run_test_case", {"test_case_id": test, "environment": environment,
                                                    "build_id": build, "reason": reason})))
        except StartRefused as e:
            raise Refused(in_the_way(e.check)) from e
        if run.state != WAITING:
            why = next((s["result"]["refused"] for s in run.steps if "refused" in (s["result"] or {})), run.detail)
            raise Refused(f"{sentence(why)} Nothing ran and nothing is waiting. The attempt is on record as run "
                          f"{run.id}. find_tests_to_run shows which tests may run.")
        return shown(run, ctx, f"Run {run.id} is proposed and waits for a person. Nothing has run.")

    @view_tool(apps, "Test run")
    def show_test_run(ctx: Context, run: int = 0):
        """One proposed test run by its number: the test, build, reason, warnings, who decided, the mock result
        and its explanation. A person approves or rejects a waiting run in this view. Without a number: the
        runs waiting for a person, then recent ones. Reference project only."""
        if run:
            return shown(run_of(run), ctx)
        with core.reading() as conn:
            runs = agent_runs.list_runs(conn, limit=LISTED)
            waiting = agent_runs.count_waiting(conn)
        lines = [f"Test runs ({REFERENCE}): {waiting} waiting for a person. The latest {len(runs)}, waiting first:"
                 if runs else f"There are no test runs yet ({REFERENCE})."]
        lines += [f"- Run {r.id}: {looks(r).name}. {r.requirement} in {r.environment}"
                  + (f", {r.proposal.arguments['test_case_id']} on {r.proposal.arguments['build_id']}"
                     if r.proposal else "")
                  + (f", {r.result['outcome'] or 'no result'}" if r.result else "") for r in runs]
        return reply("\n".join([*lines, NOT_EVIDENCE]), "test_run",
                     {"runs": [facts(r) for r in runs], "waiting": waiting}, link=app_url("/agent"))

    @core.decision_tool(apps, "Decide a test run")
    def decide_test_run(ticket: str, reviewer: str, action: str, ctx: Context, note: str = ""):
        """Record a person's approval or rejection of the test run on screen."""
        with core.redeem(ctx, DECIDE, ticket) as subject:
            if action not in ("approve", "reject"):
                raise Refused("Choose approve or reject.")
            who, run_id = core.person(reviewer), subject["run"]
            try:
                run = agent_runs.decide_run(run_id, Decision(action == "approve", who, note),
                                            version=subject["version"], engine=core.web.engine())
            except AlreadyHandled as e:
                raise Refused("Someone already decided this run, so nothing new was recorded. Open it again.") from e
            except RunnerError as e:
                raise Refused(sentence(e)) from e
        # The decision is saved now, so nothing below may say that it wasn't.
        if run.state == APPROVED and started_here(run) and nothing_to_explain(run):
            try:        # No model is needed to say there is no result, so the run ends here.
                run = agent_runs.resume_run(run_id, turn_fn=scripted(read_result(run)), engine=core.web.engine())
            except RunnerError:         # someone else finished it first
                run = run_of(run_id)
        if run.state == WAITING:
            new = [w for w in run.proposal.warnings if w not in subject["warnings"]]
            return shown(run, ctx, f"Nothing ran: run {run.id} changed after it was opened. "
                                   + (f"New: {'; '.join(new)}. " if new else "") + "Read it and decide again.", new)
        if run.decision is None:        # expired, or the test may no longer run
            return shown(run, ctx, f"Nothing ran and no decision was recorded for run {run.id}.")
        if not run.decision.approved:
            return shown(run, ctx, f"{who} rejected run {run.id}. Nothing ran.")
        return shown(run, ctx, f"{who} approved run {run.id}, and the mock run is done: "
                               f"{run.result['outcome'] or 'no recorded result'}.")


def read_result(run: SavedRun) -> tuple[str, dict]:
    return "get_execution_result", {"execution_id": run.result["execution_id"]}


def nothing_to_explain(run: SavedRun) -> bool:
    """The loop ends such a run as NO_EVIDENCE, whatever a summary says."""
    return run.result["outcome"] in (None, "NOT_RUN")


def in_the_way(check: agent_runs.StartCheck) -> str:
    return sentence(check.reason) + (f" Open it with show_test_run, run {check.active_run_id}."
                                     if check.active_run_id else "")


def sentence(why: object) -> str:
    text = str(why)
    return text[:1].upper() + text[1:].rstrip(".") + "."


def looks(run: SavedRun) -> State:
    """The web app's words for a state, where they fit a run that no paid model worked on."""
    look = STATES.get(run.state, State(run.state, "default"))
    return State("Approved, not explained yet", "warning") if run.state == APPROVED else look


def facts(run: SavedRun) -> dict:
    """What the view draws."""
    look, p, d = looks(run), run.proposal, run.decision
    asked = p.arguments if p else {}
    read = next((s["result"] for s in run.steps if s["tool"] == "get_test_case" and s["ok"]
                 and s["result"]["test_case_id"] == asked.get("test_case_id")), {})
    return {"id": run.id, "requirement": run.requirement, "title": run.title, "environment": run.environment,
            "state": run.state, "name": look.name, "badge": look.badge, "ended": look.ended,
            "detail": sentence(run.detail) if run.detail else "", "ours": started_here(run), "model": run.model,
            "test": asked.get("test_case_id"), "test_title": p.test_title if p else "", "build": asked.get("build_id"),
            "last_run": last_run(run), "does": read.get("steps"), "expects": read.get("expected_result"),
            "reason": p.reason if p else "", "warnings": p.warnings if p else (),
            "started": when(run.started_at), "expires": when(run.expires_at) if run.expires_at else None,
            "decision": {"approved": d.approved, "by": d.decided_by, "note": d.note, "at": when(d.recorded_at)}
            if d else None, "result": run.result, "summary": run.summary, "problems": run.problems}


def shown(run: SavedRun, ctx: Context, said: str = "", changed: list[str] | None = None):
    """One run, for the model and the view. Only a waiting run comes with a ticket, for the version shown."""
    f = facts(run)
    ticket = core.issue(ctx, DECIDE, {"run": run.id, "version": run.version, "warnings": f["warnings"]}
                        ) if run.state == WAITING else None
    return reply(as_text(f, said), "test_run", {"run": {**f, "changed": changed}},
                 link=app_url(f"/agent/{run.id}"), ticket=ticket)


def as_text(f: dict, said: str) -> str:
    lines = [said] if said else []
    lines += [f"Run {f['id']}: {f['name']} ({f['state']})",
              f"For {f['requirement']} ({REFERENCE}) {f['title'] or ''}, in {f['environment']}"]
    if f["test"]:
        lines += [f"Test: {f['test']} {f['test_title']}",
                  f"Build: {f['build']}, " + (f"last run {f['last_run']}" if f["last_run"] else "no known run date"),
                  *([f"What it does: {f['does']}"] if f["does"] else []),
                  *([f"What it expects: {f['expects']}"] if f["expects"] else []),
                  f"Reason, written by AI: {f['reason'] or 'none given'}"]
    lines += [f"Warning: {w}" for w in f["warnings"]]
    if d := f["decision"]:
        lines.append(f"{'Approved' if d['approved'] else 'Rejected'} by {d['by']}, {d['at']}"
                     + (f". Note: {d['note']}" if d["note"] else ""))
    if r := f["result"]:
        lines.append(f"Mock result {r['execution_id']}: {r['outcome'] or 'nothing recorded'}"
                     + (f", replays {r['replay_of']}, {r['evidence_uri']}" if r["replay_of"] else ""))
    if f["summary"]:
        lines.append(f"Explanation, written by AI: {f['summary']}")
    lines += [f"The explanation was withheld: it {p}" for p in f["problems"]]
    if f["state"] == WAITING:
        lines += [f"Decide by {f['expires']}.",
                  "Only a person can approve or reject this, in the view or the web app. Wait for them."]
    elif f["state"] == APPROVED:
        lines += ["", f"Next: call explain_test_run with run {f['id']} and your summary. show_test_run gives the "
                      f"test's facts again. {RULES}" if f["ours"] else
                  "The web app's own agent started this run, so a person finishes it there. That is a paid AI call."]
    elif f["state"] != agent.COMPLETE and not (f["decision"] and not f["decision"]["approved"]):
        lines += [x for x in (f["ended"], f["detail"]) if x]
    return "\n".join([*lines, NOT_EVIDENCE])
