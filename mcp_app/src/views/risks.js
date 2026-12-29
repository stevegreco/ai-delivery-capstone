// Accepting a risk that blocks a release, or withdrawing an acceptance.
import { count, each, html, raw } from "../html.js";
import { decisionBadge, impactBadge, plainName } from "../parts.js";

const FEW = 5;       // rows shown before "show all"
let person = "";     // the name typed here, kept while this view is open and never taken from the server

const when = (at) => new Date(at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
const facts = (...parts) => parts.filter(Boolean).join(" · ");
const blocks = (n, still = "", what = "reason") =>
  n ? `${count(n, what)} ${still}${n === 1 ? "blocks" : "block"} it` : "Nothing blocks it";

const open = (d, r, label) => raw(html`<div><ds-button size="small" variant="secondary" data-do="open"
  data-tool="show_risk" data-project="${d.project}" data-release="${d.release}" data-rule="${r.rule}"
  data-item="${r.item}">${label}</ds-button></div>`);

const rows = (items, draw) => raw(html`<ul class="rows">${each(items.slice(0, FEW), draw)}</ul>
  ${items.length > FEW ? raw(html`<details><summary>Show ${count(items.length - FEW, "more", "more")}</summary>
    <ul class="rows">${each(items.slice(FEW), draw)}</ul></details>`) : ""}`);

const past = (h) => html`<li>
  <strong><span class="id">${h.id}</span> ${h.action === "ACCEPT" ? "Accepted" : "Withdrawn"}
    · <span class="id">${h.item}</span></strong>
  <span>${h.reason}</span><span class="muted">${h.accepted_by}, ${when(h.recorded_at)}</span></li>`;

const history = (items) => items.length ? raw(html`<section class="card"><h3>History</h3>
  <p class="muted">Newest first. Nothing here is ever removed.</p>${rows(items, past)}</section>`) : "";

const header = (d, title) => raw(html`<header><h2>${title}</h2>
  <p class="muted">${d.project} · ${d.release} ${raw(decisionBadge(d.decision))} ${blocks(d.blocked)}</p></header>`);

// --- Every risk in the release ---

const acceptable = (d) => (r) => html`<li>
  <strong><span class="id">${r.item}</span> ${r.what}</strong>
  <span class="muted">${facts(r.requirement, r.title, r.priority, r.owner)}</span>
  ${open(d, r, `Look at ${r.item}`)}</li>`;

const accepted = (d) => (a) => html`<li>
  <strong><span class="id">${a.id}</span> <span class="id">${a.item}</span> ${plainName(a.rule)}</strong>
  <span>${a.reason}</span>
  <span class="muted">${a.accepted_by}, ${when(a.recorded_at)}</span>
  ${a.applies ? "" : raw(html`<span class="muted">The rules no longer give this reason.</span>`)}
  ${open(d, a, `Look at ${a.item}`)}</li>`;

const list = (d) => {
  const fixed = d.blocked - d.acceptable.length;
  return html`${header(d, `Risks in ${d.release}`)}
  <section class="card"><h3>A person may accept (${d.acceptable.length})</h3>
    ${d.acceptable.length ? rows(d.acceptable, acceptable(d)) : raw(html`<p>There is nothing to accept.</p>`)}
    ${fixed ? raw(html`<p class="muted">${count(fixed, "other reason")} can’t be accepted.</p>`) : ""}
  </section>
  <section class="card"><h3>Accepted now (${d.accepted.length})</h3>
    ${d.accepted.length ? rows(d.accepted, accepted(d)) : raw(html`<p>No risk is accepted for this release.</p>`)}
  </section>
  ${history(d.history)}`;
};

// --- One risk, and the decision ---

const title = (d) => d.recorded ? (d.acceptance ? "Risk accepted" : "Acceptance withdrawn")
  : d.acceptance ? "This risk is accepted. Is that still right?"
  : d.can_accept ? `Ship ${d.release} with this problem in it?` : "Nobody can accept this one";

const means = (d) => raw(d.acceptance
  ? html`<p><strong>If you withdraw it:</strong> ${d.reason ? `it blocks ${d.release} again`
    : `nothing changes in ${d.release} now, because the rules no longer give this reason`}. The withdrawal is added
    to the record. The acceptance stays in the history.</p>`
  : html`<p><strong>If you accept it:</strong> the release rules stop counting this reason. The risk is still there.
    ${d.others.length ? `${blocks(d.others.length, "still ", "other reason")}. ` : ""}The record is
    permanent: you can withdraw it later, but that adds a new record and removes nothing.</p>`);

const form = (d) => raw(html`<ds-text-area name="note" rows="3" required
    label="${d.acceptance ? "Why isn’t it acceptable any more?" : "Why is it acceptable?"}"
    hint="${d.acceptance ? "Goes on record." : "What protects users until it’s fixed? Goes on record."}"></ds-text-area>
  <ds-text-field name="reviewer" label="Your name" required autocomplete="name" value="${person}"
    hint="Goes on record as the person who decided."></ds-text-field>
  <div class="actions">${raw(d.acceptance
    ? html`<ds-button variant="secondary" data-do="withdraw">Withdraw it</ds-button>`
    : html`<ds-button variant="primary" data-do="accept">Accept this risk</ds-button>`)}</div>`);

const decision = (d, context) => {
  const again = open(d, d, "Open it again");
  if (d.recorded) return raw(html`<section class="card"><h3>${d.release} now</h3>
    <p>${raw(decisionBadge(d.decision))} ${blocks(d.blocked, "still ")}.</p>
    <p class="muted">To change this decision, open the risk again.</p>${again}</section>`);
  if (!d.acceptance && !d.can_accept) {
    return raw(html`<section class="card"><h3>Why not</h3><p>${d.why_not}</p></section>`);
  }
  return raw(html`<section class="card"><h3>${d.acceptance ? "Withdraw the acceptance" : "Accept the risk"}</h3>
    ${means(d)}
    ${context.canDecide ? form(d) : raw(html`<p>To decide, open this risk again here, or use the web app.</p>${again}`)}
    <p class="muted">Only a person can decide this. AI never does.</p></section>`);
};

const RECORD = ["summary", "description", "severity", "priority", "status", "owner", "owner_team", "detected_in_build"];
const TRACED = ["REQ", "AC", "TC", "DEF"];

const record = ({ fields, source_file: file }) => raw(html`<dl class="risk-facts">
    ${each(RECORD.filter((f) => fields[f]), (f) =>
      html`<div><dt>${plainName(f.toUpperCase())}</dt><dd>${fields[f]}</dd></div>`)}</dl>
  ${file ? raw(html`<p class="muted">
    Source: ${file.split("/").slice(1).join("/")}, row ${fields.source_row}</p>`) : ""}`);

const evidence = (d) => (e) => html`<li><span><span class="id">${e.id}</span> ${e.title}</span>
  ${TRACED.includes(e.kind) ? raw(html`<div><ds-button size="small" variant="tertiary" data-do="open"
    data-tool="trace_item" data-item="${e.id}" data-project="${d.project}">Trace ${e.id}</ds-button></div>`) : ""}
</li>`;

const other = (r) => html`<li><strong><span class="id">${r.item}</span> ${r.what}</strong>
  <span class="muted">${facts(r.requirement !== r.item && r.requirement, r.title,
    r.can_accept ? "a person may accept it" : "can’t be accepted")}
  </span></li>`;

const detail = (d, context) => html`${header(d, title(d))}
  <section class="card">
    <h3><span class="id">${d.item}</span> ${d.reason?.what ?? plainName(d.rule)}
      ${d.reason ? raw(impactBadge(d.reason.impact)) : ""}</h3>
    <p class="muted">${d.reason ? facts(plainName(d.rule), d.reason.requirement, d.reason.title, d.reason.priority)
      : "The rules no longer give this reason."}</p>
    ${d.record ? record(d.record) : ""}</section>
  ${d.acceptance ? raw(html`<section class="card"><h3>Accepted <span class="id">${d.acceptance.id}</span></h3>
    <blockquote class="risk-said">${d.acceptance.reason}</blockquote>
    <p class="muted">${d.acceptance.accepted_by}, ${when(d.acceptance.recorded_at)}</p></section>`) : ""}
  <section class="card"><h3>Evidence</h3><ul class="rows">${each(d.evidence, evidence(d))}</ul></section>
  ${decision(d, context)}
  <section class="card"><h3>What else blocks ${d.release} (${d.others.length})</h3>
    ${d.others.length ? rows(d.others, other) : raw(html`<p>Nothing else.</p>`)}</section>
  ${history(d.history)}`;

/** Both fields are needed. Marks the empty ones and stops; the server checks again. */
async function decide(action, context) {
  const fields = ["note", "reviewer"].map((name) => document.querySelector(`#view [name="${name}"]`));
  const empty = fields.filter((f) => {
    const blank = !context.field(f.getAttribute("name")).trim();
    if (blank) f.setAttribute("error", f.getAttribute("name") === "note" ? "Give a reason." : "Enter your name.");
    else f.removeAttribute("error");
    return blank;
  });
  person = context.field("reviewer").trim() || person;
  if (empty.length) return empty[0].focus();
  await context.decide("decide_risk", { action, reviewer: person, reason: context.field("note") });
}

export const risks = {
  risk: {
    render: (d, context) => "acceptable" in d ? list(d) : detail(d, context),
    actions: {
      accept: (_, context) => decide("accept", context),
      withdraw: (_, context) => decide("withdraw", context),
    },
  },
};
