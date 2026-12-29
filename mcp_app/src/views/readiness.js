import { count, each, html, raw } from "../html.js";
import { decisionBadge, impactBadge, plainName } from "../parts.js";

const FEW = 3;     // rows and steps shown before "show more"

const more = (items, draw, list = "ul") => html`<${list} class="rows">${each(items.slice(0, FEW), draw)}</${list}>
  ${items.length > FEW ? raw(html`<details><summary>Show ${count(items.length - FEW, "more", "more")}</summary>
    <${list} class="rows">${each(items.slice(FEW), draw)}</${list}></details>`) : ""}`;

const STEPS = {
  CHECK_TEST: (s) => ["Check the drafted test", html`data-do="open" data-tool="show_draft" data-ref="${s.drafts[0]}"`],
  CHECK_AC: (s) => ["Check the drafted criterion", html`data-do="open" data-tool="show_draft" data-ref="${s.drafts[0]}"`],
  DRAFT_TEST: (s) => ["Have Claude draft a test", html`data-do="draft" data-kind="test" data-ac="${s.ac}"`],
  REWRITE: (s) => ["Have Claude rewrite the criterion", html`data-do="draft" data-kind="ac" data-ac="${s.ac}"`],
};

const step = (s) => {
  const [label, does] = STEPS[s.kind](s);
  return html`<li><strong><span class="id">${s.requirement}</span> ${s.title}</strong>
    <span class="muted">${s.priority} · ${s.impact === "BLOCKED" ? "blocks the release" : "needs a look"} · no active test</span>
    <span class="actions"><ds-button size="small" variant="secondary" ${raw(does)}>${label}</ds-button></span></li>`;
};

const row = (d) => (r) => html`<li>
  <strong><span class="id">${r.requirement}</span> ${r.title}</strong>
  <span class="muted">${[r.priority, r.what, r.more, r.owner].filter(Boolean).join(" · ")}</span>
  ${r.evidence.length ? raw(html`<span class="muted id">${r.evidence.join(", ")}</span>`) : ""}
  <span class="actions"><ds-button size="small" variant="tertiary" data-do="open" data-tool="trace_item"
    data-item="${r.item}" data-project="${d.project}">Trace ${r.item}</ds-button>
    ${r.can_accept || r.acceptance ? raw(html`<ds-button size="small" variant="tertiary" data-do="open" data-tool="show_risk"
      data-release="${d.release}" data-rule="${r.rule}" data-item="${r.item}" data-project="${d.project}">${
        r.acceptance ? "See the accepted risk" : "Consider the risk"}</ds-button>`) : ""}</span>
</li>`;

const group = (d) => (g) => {
  const title = html`${plainName(g.rule)} (${g.rows.length}) ${raw(impactBadge(g.impact))}`;
  const rows = more(g.rows.map((r) => ({ ...r, rule: g.rule })), row(d));
  // What doesn't block starts closed: a chat is a small place.
  return g.impact === "BLOCKED" ? html`<section class="card"><h3>${raw(title)}</h3>${raw(rows)}</section>`
    : html`<details class="card"><summary>${raw(title)}</summary>${raw(rows)}</details>`;
};

export const readiness = {
  render: (d) => html`
    <header><h2>${d.release} ${raw(decisionBadge(d.decision))}</h2>
      <p class="muted">${d.project} · ${count(d.groups.reduce((n, g) => n + g.rows.length, 0), "reason")} from fixed rules</p></header>
    ${d.steps.length ? raw(html`<section class="card"><h3>What you can do next</h3>${raw(more(d.steps, step, "ol"))}</section>`) : ""}
    ${each(d.groups, group(d))}
    ${each(d.notes, (n) => html`<p class="muted">${n}</p>`)}`,
  actions: {
    draft: ({ kind, ac }, c) => c.ask(kind === "test" ? `Draft tests for ${ac} from the project's evidence, and submit them for review.`
      : `Rewrite ${ac} into clear, testable criteria from the project's evidence, and submit them for review.`),
  },
};
