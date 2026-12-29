// What a changed requirement affects, and what the documents say.
import { count, each, html, raw } from "../html.js";
import { plainName } from "../parts.js";

const FEW = 5;     // rows shown before "show all"
const STATUS = { APPROVED: "success", IMPLEMENTING: "info", PROPOSED: "warning" };

const status = (code) => raw(html`<ds-badge variant="${STATUS[code] ?? "default"}">${plainName(code)}</ds-badge>`);

const trace = (id, project) => raw(html`<ds-button size="small" variant="secondary" data-do="open" data-tool="trace_item"
  data-item="${id}" data-project="${project}">${id}</ds-button>`);

/** The first few rows, and the rest behind a disclosure. */
const some = (rows, draw) => raw(html`<ul class="rows">${each(rows.slice(0, FEW), draw)}</ul>
  ${rows.length > FEW ? raw(html`<details><summary>Show ${rows.length - FEW} more</summary>
    <ul class="rows">${each(rows.slice(FEW), draw)}</ul></details>`) : ""}`);

const staleList = (rows, project) => some(rows, (s) => html`<li>
  <span class="actions change-ids">${trace(s.test, project)}<span class="muted">for</span>${trace(s.requirement, project)}</span>
  <span>${s.why}</span></li>`);

const about = (c) => c.requirements.map((r) => r.title || r.id).join(", ") || "No requirement in the records";

const changeRow = (project) => (c) => html`<li>
  <span class="actions change-ids"><ds-button size="small" variant="secondary" data-do="open" data-tool="get_change_impact"
    data-change="${c.id}" data-project="${project}">${c.id}</ds-button>${status(c.status)}</span>
  <strong>${c.type}: ${about(c)}</strong>
  <span class="muted">${[c.release && `For ${c.release}`, c.requested ? `requested ${c.requested}` : "no request date"].filter(Boolean).join(" · ")}</span>
  <span>${c.affects.map((s) => `${s.name}: ${s.count}`).join(" · ") || "Nothing is linked to it"}</span>
</li>`;

const conflicts = (rows) => rows.length ? raw(html`<section class="card">
  <h3>The policy document disagrees with the change list</h3>
  <p>The change list wins here. Someone should correct the document.</p>
  <ul class="rows">${each(rows, (c) => html`<li><strong class="id">${c.change_id}</strong>
    <span>DOC-07 says: ${c.doc07_says} <span class="muted id">DOC-07-T1</span></span>
    <span>The change list says: ${c.csv_type ? `${plainName(c.csv_type)} in ${c.csv_domain}. ${c.csv_says}` : "nothing, it isn't listed"}
      <span class="muted id">${c.csv_requirement}</span></span></li>`)}</ul></section>`) : "";

const list = (d) => html`
  <header><h2>${d.changes.length ? count(d.changes.length, "requirement change") : "No changes on record"}</h2>
    <p class="muted">${d.project} · ${d.stale_count ? `${count(d.stale_count, "test is", "tests are")} out of date` : "No test is out of date"}</p></header>
  ${d.changes.length ? raw(html`<section class="card"><h3>Changes</h3><p class="muted">Agreed changes first, newest first.</p>
    ${some(d.changes, changeRow(d.project))}</section>`)
    : raw(html`<p>This project's files hold no list of requirement changes, so the app can't say what a change affects.</p>`)}
  ${d.stale.length ? raw(html`<section class="card"><h3>Tests that are out of date</h3>
    <p class="muted">A test appears twice if there are two reasons.</p>${staleList(d.stale, d.project)}</section>`) : ""}
  ${conflicts(d.conflicts.filter((c) => !c.agrees))}`;

const step = (project) => (s) => html`<section class="card">
  <h3>${s.name}</h3><p class="muted">${s.count}</p><p>${s.why}</p>
  ${some(s.items, (i) => html`<li>
    <span class="actions change-ids">${i.opens ? trace(i.id, project) : raw(html`<span class="id">${i.id}</span>`)}
      <span class="muted">${[plainName(i.type === "AC" ? "CRITERION" : i.type), i.type === "ENDPOINT" ? i.status : i.status && plainName(i.status)].filter(Boolean).join(" · ")}</span></span>
    ${i.title ? raw(html`<span>${i.title}</span>`) : ""}</li>`)}
</section>`;

const detail = (d) => {
  const c = d.change;
  return html`
  <header><h2>${c.id}: ${c.type} ${status(c.status)}</h2>
    <p class="muted">${[d.project, c.release && `for ${c.release}`, c.requested ? `requested ${c.requested}` : "no request date"].filter(Boolean).join(" · ")}</p></header>
  <section class="card"><h3>The change</h3><p>${c.description || "Not described."}</p>
    <ul class="rows">${each(c.requirements, (r) => html`<li><span class="actions change-ids">${trace(r.id, d.project)}<span>${r.title}</span></span></li>`)}</ul>
    ${c.requirements.length ? "" : raw(html`<p>No requirement in the records.</p>`)}
    <p class="muted">The records don't hold the wording before and after.</p>
    ${c.forecast ? raw(html`<p><strong>A forecast.</strong> This change is only proposed. It shows what would be affected, and makes no test out of date.</p>`) : ""}
  </section>
  <div><h2>What to do</h2><p class="muted">Fixed rules choose the action, not AI.</p></div>
  ${each(d.steps, step(d.project))}
  ${d.steps.length ? "" : raw(html`<p>Nothing in the records is linked to this change.</p>`)}
  <section class="card"><h3>Tests that are out of date</h3>
    ${d.stale.length ? staleList(d.stale, d.project) : raw(html`<p>${c.forecast ? "None. A proposed change makes nothing out of date."
      : "None of this requirement's tests passed before the change."}</p>`)}</section>
  <section class="card"><h3>What the change policy says</h3>
    ${each(d.cites, (x) => html`<blockquote class="passage">${x.body}</blockquote><p class="muted id">${x.citation}</p>`)}
    ${d.cites.length ? "" : raw(html`<p>No passage was found.</p>`)}
    ${d.cites.length && !d.cites[0].type_specific ? raw(html`<p class="muted">General guidance: DOC-07 has no section for this type of change.</p>`) : ""}
    ${d.project !== "REFERENCE" ? raw(html`<p class="muted">DOC-07 comes from the Reference project's documents.</p>`) : ""}</section>
  ${conflicts(d.conflicts)}`;
};

const passage = (p) => html`<section class="card">
  <h3>${p.document} §${p.section} ${p.title}</h3>
  <p class="actions change-ids"><ds-badge variant="${p.current ? "success" : "warning"}">${p.current ? "Current" : `${plainName(p.status)}: no longer approved`}</ds-badge>
    <span class="muted">Version ${p.version} · page ${p.page}${p.superseded_by ? ` · superseded by ${p.superseded_by}` : ""}</span></p>
  <blockquote class="passage">${p.body}</blockquote>
</section>`;

const named = (project) => (r) => html`<li><span class="actions change-ids">
  <ds-button size="small" variant="secondary" data-do="open" data-tool="${r.tool}" data-${r.arg}="${r.id}" data-project="${project}">${r.id}</ds-button>
  <span>${r.title}</span></span></li>`;

const evidence = (d) => html`
  <header><h2>${d.question}</h2>
    <p class="muted">${count(d.passages.length, "passage")} from the Reference project's documents${d.archived ? ", archived ones included" : ""}</p></header>
  ${d.named.length ? raw(html`<section class="card"><h3>Records you named</h3><ul class="rows">${each(d.named, named(d.project))}</ul></section>`) : ""}
  ${each(d.passages, passage)}
  ${raw(d.passages.length ? html`<p class="muted">These are the closest passages, and they may not answer the question. An answer in the chat isn't checked against them. Ask in the web app checks each citation.</p>`
    : html`<p>No passage matches this question. Try other words.</p>`)}`;

export const changes = {
  changes: { render: (d) => d.change ? detail(d) : list(d), actions: {} },
  evidence: { render: evidence, actions: {} },
};
