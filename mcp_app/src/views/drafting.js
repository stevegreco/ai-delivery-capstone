// Drafts written by the user's own assistant, from our evidence and prompt, checked by our rules.
import { count, each, html, raw } from "../html.js";

const STANDS = { ready: ["warning", "Passed the rules, not fact-checked"], fix: ["danger", "Needs a fix first"],
  reject: ["danger", "Can't be approved"] };

const draft = (d) => {
  const [variant, label] = STANDS[d.stands] ?? ["default", d.check];
  return html`<li class="card">
    <h3><span class="id">${d.ref}</span> ${d.headline}</h3>
    <p><ds-badge variant="${variant}">${label}</ds-badge></p>
    ${d.in_the_way.length ? raw(html`<p>${d.in_the_way.join(". ")}.</p>`) : ""}
    ${d.problems.length ? raw(html`<ul class="drafted-problems muted">${each(d.problems, (p) => html`<li>${p}</li>`)}</ul>`) : ""}
    <div class="actions"><ds-button size="small" variant="secondary" data-do="open" data-tool="show_draft"
      data-ref="${d.ref}" aria-label="Open draft ${d.ref}">Open this draft</ds-button></div>
  </li>`;
};

const drafted = {
  render: (d) => html`
    <header><h2>${count(d.drafts.length, "draft")} saved from <span class="id">${d.ac}</span></h2>
      <p class="muted"><span class="id">${d.requirement}</span> ${d.title}</p></header>
    <ds-alert variant="warning" label="No second model checked these">
      Your assistant wrote them and fixed rules checked them. Nothing compared them with their sources${
        d.kind === "ac" ? " or rated how clear they are" : ""}, so read each one against its sources. Approving one needs a note.
    </ds-alert>
    <ul class="rows">${each(d.drafts, draft)}</ul>
    ${d.open_questions.length ? raw(html`<section class="card"><h3>Questions for the requirement owner</h3>
      <ul class="drafted-questions">${each(d.open_questions, (q) => html`<li>${q}</li>`)}</ul></section>`) : ""}
    <div class="actions"><ds-button size="small" variant="secondary" data-do="open" data-tool="show_review_queue"
      data-kind="${d.kind}" data-ac="${d.ac}">Show them in the review queue</ds-button></div>`,
  actions: {},
};

export const drafting = { drafted };
