import { count, each, html, raw } from "../html.js";
import { decisionBadge, impactBadge, plainName } from "../parts.js";

const FEW = 5;     // rows shown before "show all"

const row = (r) => html`<li>
  <strong><span class="id">${r.requirement}</span> ${r.title}</strong>
  <span class="muted">${[r.priority, r.what, r.more, r.owner].filter(Boolean).join(" · ")}</span>
  ${r.evidence.length ? raw(html`<span class="muted id">${r.evidence.join(", ")}</span>`) : ""}
</li>`;

const group = (g) => html`<section class="card">
  <h3>${plainName(g.rule)} ${raw(impactBadge(g.impact))}</h3>
  <ul class="rows">${each(g.rows.slice(0, FEW), row)}</ul>
  ${g.rows.length > FEW ? raw(html`<details><summary>Show ${count(g.rows.length - FEW, "more", "more")}</summary>
    <ul class="rows">${each(g.rows.slice(FEW), row)}</ul></details>`) : ""}
</section>`;

export const readiness = {
  render: (d) => html`
    <header><h2>${d.release} ${raw(decisionBadge(d.decision))}</h2>
      <p class="muted">${d.project} · ${count(d.groups.reduce((n, g) => n + g.rows.length, 0), "reason")} from fixed rules</p></header>
    ${each(d.groups, group)}
    ${each(d.notes, (n) => html`<p class="muted">${n}</p>`)}`,
  actions: {},
};
