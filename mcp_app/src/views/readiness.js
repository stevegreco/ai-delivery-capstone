// One small card: the decision, why in one sentence, and the next thing to do. The rest is folded or in the web app.
import { count, each, html, raw } from "../html.js";
import { decisionBadge, fold } from "../parts.js";

const STEPS = {
  CHECK_TEST: (s) => ["Check the drafted test", html`data-do="open" data-tool="show_draft" data-ref="${s.drafts[0]}"`],
  CHECK_AC: (s) => ["Check the drafted criterion", html`data-do="open" data-tool="show_draft" data-ref="${s.drafts[0]}"`],
  DRAFT_TEST: (s) => ["Have Claude draft a test", html`data-do="draft" data-kind="test" data-ac="${s.ac}"`],
  REWRITE: (s) => ["Have Claude rewrite the criterion", html`data-do="draft" data-kind="ac" data-ac="${s.ac}"`],
};

const next = (s) => {
  const [label, does] = STEPS[s.kind](s);
  return html`<div class="next"><p><strong>Next:</strong> <span class="id">${s.requirement}</span> ${s.title}</p>
    <ds-button variant="primary" ${raw(does)}>${label}</ds-button></div>`;
};

const reason = (d) => (r) => {
  // The reason is about the release itself, such as an empty scope: there is no record to open.
  if (r.item === d.release) return html`<li class="line"><span>${r.what}</span></li>`;
  const does = r.can_accept ? html`data-tool="show_risk" data-release="${d.release}" data-rule="${r.rule}"` : html`data-tool="trace_item"`;
  return html`<li class="line"><span><span class="id">${r.item}</span> ${r.item === r.requirement ? r.title : r.what}</span>
    <ds-button size="small" variant="tertiary" data-do="open" ${raw(does)} data-item="${r.item}" data-project="${d.project}"
      aria-label="Open ${r.item}">Open</ds-button></li>`;
};

const TITLES = { BLOCKED: "What blocks it", REVIEW_REQUIRED: "What needs a look", ACCEPTED_RISK: "Accepted risks" };
const REST = { REVIEW_REQUIRED: ["more needs a look", "more need a look"], ACCEPTED_RISK: ["accepted risk"],
  INFO: ["note", "notes"] };

export const readiness = {
  render: (d) => html`
    <header><h2>${d.release} ${raw(decisionBadge(d.decision))}</h2><p>${d.headline}.</p></header>
    ${d.steps.length ? raw(next(d.steps[0])) : ""}
    ${d.reasons.length ? raw(fold(`${TITLES[d.main]} (${d.reasons.length})`,
      raw(html`<ul class="rows">${each(d.reasons, reason(d))}</ul>`))) : ""}
    <p class="muted">${[d.project, ...d.rest.map((g) => count(g.count, ...REST[g.impact]))].join(" · ")}</p>`,
  actions: {
    draft: ({ kind, ac }, c) => c.ask(kind === "test" ? `Draft tests for ${ac} from the project's evidence, and submit them for review.`
      : `Rewrite ${ac} into clear, testable criteria from the project's evidence, and submit them for review.`),
  },
};
