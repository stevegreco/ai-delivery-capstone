// Test runs proposed by the user's own assistant and approved by a person.
import { count, each, html, raw } from "../html.js";
import { fold } from "../parts.js";

const NOT_EVIDENCE = "A mock run: it replays a recorded run and proves nothing new about the release.";
let reviewer = "";     // typed once, then offered again while this view is open

const badge = (r) => html`<ds-badge variant="${r.badge}">${r.name}</ds-badge>`;
const fact = (name, value) => value ? raw(html`<dt>${name}</dt><dd>${value}</dd>`) : "";
const id = (text) => raw(html`<span class="id">${text}</span>`);
const OUTCOMES = { PASS: ["success", "Pass"], FAIL: ["danger", "Fail"], BLOCKED: ["warning", "Blocked"], NOT_RUN: ["default", "Not run"] };
const outcome = (o) => {
  const [variant, label] = OUTCOMES[o] ?? ["default", o ?? "No recorded result"];
  return raw(html`<ds-badge variant="${variant}">${label}</ds-badge>`);
};

const warnings = (r) => {
  if (!r.warnings.length) return "";
  const label = r.state === "WAITING_FOR_APPROVAL" ? "Check before you decide" : "What the person was warned about";
  return html`<ds-alert variant="warning" label="${label}"><ul class="test-run-list">${each(r.warnings, (w) => html`<li>${w}</li>`)}</ul></ds-alert>`;
};

const proposal = (r) => html`<section class="card">
  <h3>${id(r.test)} ${r.test_title}</h3>
  <p>On ${id(r.build)} in ${r.environment}${r.last_run ? `, last run ${r.last_run}` : ""}</p>
  <p><span class="muted">Why, written by AI:</span> ${r.reason || "None given."}</p>
  ${raw(fold("What the test does", raw(html`<dl class="test-run-facts">
    ${fact("Steps", r.does)}
    ${fact("Expects", r.expects)}
    ${r.state === "WAITING_FOR_APPROVAL" ? fact("Decide by", r.expires) : ""}
    ${fact("Proposed by", r.model)}
  </dl>`)))}
</section>`;

const form = (r, c) => c.canDecide ? html`<section class="card">
  <ds-text-field label="Your name" name="reviewer" autocomplete="name" hint="Kept on record with your decision." value="${reviewer}" required></ds-text-field>
  <ds-text-area label="Note" name="note" rows="2" hint="Optional. Why you approve or reject it."></ds-text-area>
  <div class="actions">
    <ds-button variant="primary" data-do="decide" data-choice="approve">Approve run</ds-button>
    <ds-button variant="secondary" data-do="decide" data-choice="reject">Reject</ds-button>
  </div>
  <p class="muted">An approval covers this one run and is used once.</p>
</section>` : html`<section class="card">
  <p>To decide, open this run again or use the web app.</p>
  <div class="actions"><ds-button variant="secondary" data-do="open" data-tool="show_test_run" data-run="${r.id}">Open run ${r.id} again</ds-button></div>
</section>`;

const decided = (d) => html`<p>${d.approved ? "Approved" : "Rejected"} by <strong>${d.by}</strong>, ${d.at}.${d.note ? ` Note: ${d.note}` : ""}</p>`;

const result = (r) => html`<section class="card">
  <h3>Mock result ${outcome(r.result.outcome)}</h3>
  <dl class="test-run-facts">
    ${fact("Mock run", id(r.result.execution_id))}
    ${r.result.replay_of ? fact("Replays", raw(html`${id(r.result.replay_of)}${r.result.recorded_at ? `, recorded ${r.result.recorded_at.slice(0, 10)}` : ""}`)) : ""}
    ${r.result.evidence_uri ? fact("Evidence", id(r.result.evidence_uri)) : ""}
  </dl>
  ${r.summary ? raw(html`<div><p class="muted">Explanation, written by AI</p><p>${r.summary}</p></div>`) : ""}
  ${r.problems.length ? raw(html`<p>The explanation was withheld because it:</p><ul class="test-run-list">${each(r.problems, (p) => html`<li>${p}</li>`)}</ul>`) : ""}
  ${r.state === "APPROVED" ? raw(r.ours ? html`<div class="actions"><ds-button variant="primary" data-do="explain">Ask for the explanation</ds-button></div>`
    : html`<p>The web app's own agent started this run. Finish it there. That is a paid AI call.</p>`) : ""}
</section>`;

const ended = (r) => ["WAITING_FOR_APPROVAL", "APPROVED", "EXECUTION_COMPLETE", "REJECTED"].includes(r.state) ? ""
  : html`${r.ended ? raw(html`<p>${r.ended}</p>`) : ""}${r.detail ? raw(html`<p class="muted">${r.detail}</p>`) : ""}`;

const one = (r, c) => html`
  <header><h2>${r.state === "WAITING_FOR_APPROVAL" ? "Run this test?" : raw(html`Test run ${r.id} ${raw(badge(r))}`)}</h2>
    <p class="muted">Run ${r.id} · <span class="id">${r.requirement}</span> ${r.title}</p></header>
  ${r.changed ? raw(html`<ds-alert variant="warning" label="Nothing ran yet: look again">${r.changed.length
    ? raw(html`New since you opened it:<ul class="test-run-list">${each(r.changed, (w) => html`<li>${w}</li>`)}</ul>`)
    : "This run changed after you opened it. Read it and decide again."}</ds-alert>`) : ""}
  ${raw(warnings(r))}
  ${r.test ? raw(proposal(r)) : ""}
  ${r.decision ? raw(decided(r.decision)) : ""}
  ${raw(ended(r))}
  ${r.result ? raw(result(r)) : ""}
  ${r.state === "WAITING_FOR_APPROVAL" ? raw(form(r, c)) : ""}
  <p class="muted">${NOT_EVIDENCE}</p>`;

const row = (r) => html`<li>
  <div class="line"><span><strong>${r.title}</strong> ${r.result ? outcome(r.result.outcome) : raw(badge(r))}</span>
    <ds-button size="small" variant="secondary" data-do="open" data-tool="show_test_run" data-run="${r.id}">Open run ${r.id}</ds-button></div>
  <span class="muted">${[r.requirement, r.test && `${r.test} on ${r.build}`, r.started].filter(Boolean).join(" · ")}</span>
</li>`;

const list = (d) => html`
  <header><h2>Test runs</h2><p class="muted">${count(d.waiting, "run")} waiting for a person</p></header>
  ${d.runs.length ? raw(html`<ul class="rows">${each(d.runs.slice(0, 5), row)}</ul>
    ${d.runs.length > 5 ? raw(fold(`${d.runs.length - 5} more`, raw(html`<ul class="rows">${each(d.runs.slice(5), row)}</ul>`))) : ""}`) : raw(html`<p>There are no test runs yet.</p>`)}
  <p class="muted">These are mock runs. They never count as release evidence.</p>`;

export const test_runs = {
  test_run: {
    render: (d, c) => d.run ? one(d.run, c) : list(d),
    actions: {
      async decide({ choice }, c) {
        reviewer = c.field("reviewer");
        await c.decide("decide_test_run", { reviewer, action: choice, note: c.field("note") });
      },
      explain: (_, c) => c.ask(`Explain the result of test run ${c.data.run.id}.`),
    },
  },
};
