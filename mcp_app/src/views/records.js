// Projects and releases, coverage, and the trail behind one record.
import { count, each, html, raw } from "../html.js";
import { decisionBadge, impactBadge, plainName } from "../parts.js";

const FEW = 5;     // rows shown before "show all"
const GOOD = ["ACTIVE", "APPROVED", "PASS", "FIXED", "RESOLVED"];
const BAD = ["FAIL", "BLOCKED", "OPEN", "REJECTED"];
const WAITING = ["DRAFT", "NEEDS_REVIEW", "IN_PROGRESS", "NOT_RUN"];

const status = (s) => s ? raw(html`<ds-badge variant="${GOOD.includes(s) ? "success" : BAD.includes(s) ? "danger"
  : WAITING.includes(s) ? "warning" : "default"}">${plainName(s)}</ds-badge>`) : "";
const dots = (...parts) => parts.filter(Boolean).join(" · ");
const day = (moment) => moment ? moment.slice(0, 10) : "no date given";

/** An ID that opens its own trail. */
const trail = (project, id) => raw(html`<ds-button size="small" variant="secondary" aria-label="Trace ${id}"
  data-do="open" data-tool="trace_item" data-item="${id}" data-project="${project}">${id}</ds-button>`);

/** The first few rows, and the rest behind a disclosure. */
const list = (rows, draw) => raw(html`<ul class="rows">${each(rows.slice(0, FEW), draw)}</ul>
  ${rows.length > FEW ? raw(html`<details><summary>Show ${rows.length - FEW} more</summary>
    <ul class="rows">${each(rows.slice(FEW), draw)}</ul></details>`) : ""}`);

const card = (title, body, note) => raw(html`<section class="card"><h3>${title}</h3>
  ${note ? raw(html`<p class="muted">${note}</p>`) : ""}${body}</section>`);

const meter = (label, x) => raw(html`<ds-meter label="${label}" value-text="${x.covered} of ${x.in_scope}"
  value="${x.covered}" max="${x.in_scope}"></ds-meter>`);

// --- Projects and releases ---

const REASONS = { BLOCKED: ["blocks it", "block it"], REVIEW_REQUIRED: ["needs a look", "need a look"],
  ACCEPTED_RISK: ["accepted risk", "accepted risks"], INFO: ["for information", "for information"] };

const release = (project, r) => {
  const reasons = Object.entries(r.counts).map(([i, n]) => count(n, ...(REASONS[i] ?? [i, i])));
  const go = (tool, label) => html`<ds-button size="small" variant="secondary" aria-label="${label} for ${r.release}"
    data-do="open" data-tool="${tool}" data-release="${r.release}" data-project="${project}">${label}</ds-button>`;
  return html`<li class="records-release">
    <strong>${r.release} ${raw(decisionBadge(r.decision))}</strong>
    <span class="muted">Reasons: ${reasons.join(", ") || "none"}</span>
    ${r.in_scope ? meter("Requirements with an active test", r) : raw(html`<span class="muted">Nothing in scope yet</span>`)}
    <div class="actions">${raw(go("get_readiness", "Readiness"))}${raw(go("get_coverage", "Coverage"))}</div>
  </li>`;
};

const releases = (d) => html`
  <header><h2>Projects and releases</h2>
    <p class="muted">${count(d.projects.length, "project")}. Fixed rules decide whether each release is ready.</p></header>
  ${each(d.projects, (p) => html`<section class="card"><h3>${p.name}</h3><p class="muted id">${p.key}</p>
    <ul class="rows">${each(p.releases, (r) => release(p.key, r))}</ul>
    ${p.releases.length ? "" : raw(html`<p class="muted">No releases</p>`)}</section>`)}`;

// --- Coverage ---

const missing = (p) => !p.uncovered ? "All have an active test" : `${p.uncovered} missing, `
  + (!p.blocking ? "none blocks the release" : `${p.blocking} ${p.blocking === 1 ? "blocks" : "block"} the release`);

const coverage = (d) => {
  const gap = (g) => html`<li><strong>${g.title}</strong>
    <span class="muted">${dots(g.priority, g.what, g.more, g.owner)}</span>
    <div class="actions">${trail(d.project, g.requirement)}</div></li>`;
  const criteria = (g) => html`<li><strong>${g.title}</strong><span class="muted">${g.priority}</span>
    <div class="actions">${trail(d.project, g.requirement)}${raw(g.criteria.map((c) => trail(d.project, c.ac).text))}</div></li>`;
  const test = (t) => html`<li><strong>${t.title}</strong>
    <span>${status(t.test_status)} <span class="muted">${t.requirements ? `for ${t.requirements}` : "No requirement"}</span></span>
    <div class="actions">${trail(d.project, t.test)}</div></li>`;
  const total = (groups) => groups.reduce((n, g) => n + g.criteria.length, 0);
  const none = d.blocking.length + d.others.length;
  return html`
    <header><h2>${d.covered} of ${d.in_scope} requirements have an active test</h2>
      <p class="muted">${d.release} · ${d.project} ${raw(decisionBadge(d.decision))}</p></header>
    ${d.in_scope ? card("Coverage by priority", raw(html`<div class="records-meters">${each(d.by_priority, (p) =>
      html`<div>${meter(p.priority, p)}<p class="muted">${missing(p)}</p></div>`)}</div>`),
      "Only active tests count. Tests still waiting for review don't.")
      : raw(html`<p>Nothing is in scope for this release.</p>`)}
    ${d.blocking.length ? card(`No active test, blocks the release (${d.blocking.length})`, list(d.blocking, gap)) : ""}
    ${d.others.length ? card(`No active test, doesn't block it (${d.others.length})`, list(d.others, gap)) : ""}
    ${d.in_scope && !none ? raw(html`<p>Every requirement in scope has an active test.</p>`) : ""}
    ${d.approved.length ? card(`Approved criteria with no active test (${total(d.approved)})`, list(d.approved, criteria),
      "Some of these requirements have an active test, but not one linked to the criterion.") : ""}
    ${d.drafts.length ? card(`Draft criteria (${total(d.drafts)})`, list(d.drafts, criteria),
      "Not agreed yet, so not counted as gaps.") : ""}
    ${d.inactive.length ? card(`Tests that aren't active (${d.inactive.length})`, list(d.inactive, test),
      "In all releases. They don't count until they are.") : ""}
    ${d.orphans.length ? card(`Tests with no requirement (${d.orphans.length})`, list(d.orphans, test),
      "In all releases. They prove nothing until they're linked.") : ""}`;
};

// --- One record ---

const FACTS = ["priority", "severity", "version", "owner", "owner_team", "domain", "environment", "build_id", "source_section"];

const trace = (d) => {
  const f = d.fields;
  const id = (value) => value === d.id ? raw(html`<span class="id">${value}</span>`) : trail(d.project, value);
  const ran = (outcome, ...where) => raw(html`<span>${status(outcome)} <span class="muted">${dots(...where)}</span></span>`);
  const test = (t) => html`<li><strong>${t.title || t.test}</strong>
    <span>${status(t.status)} <span class="muted">${t.counts ? "Counts as coverage" : "Doesn't count as coverage"}
      · link ${t.link} is ${plainName(t.link_status).toLowerCase()}</span></span>
    ${t.run ? raw(html`<span class="muted">Latest of ${count(t.run_count, "run")}:</span>
      ${ran(t.outcome, t.release, day(t.ran), t.environment, t.build)}`) : raw(html`<span class="muted">Never run</span>`)}
    ${t.defects.length ? raw(html`<span class="muted">Defects: ${t.defects.join(", ")}</span>`) : ""}
    <div class="actions">${id(t.test)}${t.run ? id(t.run) : ""}${each(t.defects, (x) => id(x.split(" ")[0]).text)}</div></li>`;
  const under = (ac) => {
    const tests = d.tests.filter((t) => t.ac === ac);
    return tests.length ? list(tests, test) : raw(html`<p class="muted">No test linked</p>`);
  };
  const criterion = (c) => html`<section class="card"><h3>${c.ac === d.id ? "Its tests" : `Criterion ${c.ac}`} ${status(c.status)}</h3>
    ${c.ac === d.id ? "" : raw(html`<p>${c.text}</p>`)}<div class="records-under">${under(c.ac)}</div>
    ${c.ac === d.id ? "" : raw(html`<div class="actions">${id(c.ac)}</div>`)}</section>`;
  const up = (u) => html`<li><strong>${u.title || u.requirement}</strong>
    <span class="muted">${dots(u.priority, u.releases ? `in scope for ${u.releases}` : "not in scope for any release")}</span>
    ${u.link ? raw(html`<span class="muted">Link ${u.link} is ${plainName(u.link_status).toLowerCase()}${
      u.ac ? `, through criterion ${u.ac} (${plainName(u.ac_status).toLowerCase()})` : ""}</span>`) : ""}
    <div class="actions">${id(u.requirement)}${u.ac ? id(u.ac) : ""}</div></li>`;
  const reached = (d.up ?? []).filter((u) => u.requirement);
  return html`
    <header><h2>${d.kind_name} ${d.id} ${status(f.status ?? f.outcome)}</h2>
      ${d.title ? raw(html`<p>${d.title}</p>`) : ""}
      <p class="muted">${dots(d.project, ...FACTS.filter((k) => f[k]).map((k) => `${plainName(k)} ${f[k]}`))}</p></header>
    ${d.verdict ? raw(html`<ds-alert variant="${d.verdict_covered ? "success" : "warning"}"
      label="${d.verdict_covered ? "Covered" : "Not covered"}">${d.verdict}</ds-alert>`) : ""}
    ${f.description ? card("What it says", raw(html`<p>${f.description}</p>`)) : ""}
    ${d.related.length ? card("Belongs to", list(d.related, (r) => html`<li><span class="muted">${r.label}</span>
      ${r.title ? raw(html`<strong>${r.title}</strong>`) : ""}
      ${/release/i.test(r.label) ? raw(html`<span>${r.item}</span>`) : raw(html`<div class="actions">${id(r.item)}</div>`)}</li>`)) : ""}
    ${d.criteria ? raw(html`${d.scope.length ? raw(html`<p class="muted">In scope for ${d.scope.map((s) =>
      s.release + (s.release_blocking ? " (release-blocking)" : "")).join(", ")}</p>`)
      : raw(html`<p class="muted">Not in scope for any release</p>`)}${each(d.criteria, criterion)}
      ${d.tests.some((t) => t.ac === null) ? card("Tests linked to the requirement itself", under(null)) : ""}`) : ""}
    ${d.up ? card("Leads up to", reached.length ? list(reached, up)
      : raw(html`<p class="muted">No requirement. It proves nothing until a link reaches one.</p>`)) : ""}
    ${d.runs ? card(`Runs of ${d.test} (${d.runs.length})`, d.runs.length ? list(d.runs, (r) => html`<li>${
      ran(r.outcome, r.release, day(r.executed_at), r.environment, r.build_id)}<div class="actions">${id(r.run)}</div></li>`)
      : raw(html`<p class="muted">Never run</p>`)) : ""}
    ${d.defects ? card(d.kind === "REQ" ? `Open defects (${d.defects.length})` : `Defects against ${d.test} (${d.defects.length})`,
      d.defects.length ? list(d.defects, (x) => html`<li><span>${status(x.status)} <span class="muted">${x.severity}</span></span>
        ${x.summary ? raw(html`<span>${x.summary}</span>`) : ""}<div class="actions">${id(x.defect)}</div></li>`)
        : raw(html`<p class="muted">None</p>`)) : ""}
    ${card("What it does to a release", d.reasons.length ? list(d.reasons, (r) => html`<li>
      <span><strong>${r.release}</strong> ${raw(impactBadge(r.impact))}</span>
      <span>${plainName(r.rule)}</span><span class="muted">${r.detail}</span>
      ${r.rule === "UNCLEAR_CRITERIA" ? raw(html`<span class="muted">An AI model rated this. It never affects the decision.</span>`) : ""}
      <div class="actions"><ds-button size="small" variant="tertiary" data-do="open" data-tool="get_readiness"
        data-release="${r.release}" data-project="${d.project}">Readiness of ${r.release}</ds-button></div></li>`)
      : raw(html`<p class="muted">No readiness rule names it.</p>`))}
    ${d.source ? raw(html`<p class="muted">Source: ${d.source}</p>`) : ""}`;
};

export const records = {
  releases: { render: releases, actions: {} },
  coverage: { render: coverage, actions: {} },
  trace: { render: trace, actions: {} },
};
