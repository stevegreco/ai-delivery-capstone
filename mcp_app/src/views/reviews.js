// The review queue, one AI draft with its sources, and the decision on it.
import { count, each, html, raw } from "../html.js";

const FEW = 6;         // drafts shown per job before "show all"
let reviewer = "";     // the name the person typed, kept while this view is open. Never from a result.

const VERDICTS = { ready: ["success", "Ready to decide"], fix: ["warning", "Needs a fix"], reject: ["danger", "Can only be rejected"] };
const LABELS = { given: "Given", when: "When", then: "Then", title: "Title", preconditions: "Setup", steps: "Steps",
  expected_result: "Expected result" };
const ROWS = { title: 0, steps: 8 };

const when = (piece, draw) => piece ? raw(draw(piece)) : "";
const badge = (variant, text) => html`<ds-badge variant="${variant}">${text}</ds-badge>`;
const verdict = (v) => raw(badge(...VERDICTS[v]));
const blocks = (releases) => each(releases, (r) => badge("danger", `Blocks ${r}`));
const sentence = (parts) => { const s = parts.join(". "); return s.charAt(0).toUpperCase() + s.slice(1); };
/** Marks each <blank> the AI left open. Every piece is escaped. */
const gaps = (text) => raw(String(text).split(/(<[A-Za-z][^<>]*>)/)
  .map((part, i) => i % 2 ? html`<mark class="rv-gap">${part}</mark>` : html`${part}`));

// --- The queue ---

const waiting = (d) => html`<li class="rv-row">
  <p><strong>${gaps(d.headline)}</strong></p>
  <p class="muted"><span class="id">${d.requirement}</span> ${[d.title, d.priority].filter(Boolean).join(" · ")} · from <span class="id">${d.ac}</span></p>
  <p>${verdict(d.verdict)} ${blocks(d.blocks)} <span class="muted">${d.why}</span></p>
  <div><ds-button size="small" variant="secondary" data-do="open" data-tool="show_draft" data-ref="${d.ref}">Check ${d.ref}</ds-button></div>
</li>`;

const job = (j) => html`<section class="card">
  <h3>${j.title} (${j.drafts.length})</h3>
  <p class="muted">${j.drafts.length ? j.what : "Nothing waits here."}</p>
  ${when(j.drafts.length, () => html`<ul class="rows">${each(j.drafts.slice(0, FEW), waiting)}</ul>`)}
  ${when(j.drafts.length > FEW, () => html`<details><summary>Show ${j.drafts.length - FEW} more</summary>
    <ul class="rows rv-more">${each(j.drafts.slice(FEW), waiting)}</ul></details>`)}
</section>`;

const nothing = (d) => html`<section class="card">
  <h3>${d.total ? "No drafts match" : "You're all caught up"}</h3>
  ${d.total
    ? raw(html`<p>Nothing ${d.ac ? `from ${d.ac} ` : ""}waits for a decision. ${count(d.total, "other draft")} ${d.total === 1 ? "does" : "do"}.</p>
      <div class="actions"><ds-button data-do="open" data-tool="show_review_queue">Show all drafts</ds-button></div>`)
    : raw(html`<p>No AI draft waits for a decision. Next, see which requirements still need a test and draft one.</p>
      <div class="actions"><ds-button data-do="next_work">Ask Claude what needs a test</ds-button></div>`)}
</section>`;

const queue = {
  render: (d) => html`
    <header><h2>${d.shown ? `${count(d.shown, "AI draft")} to check` : "No AI drafts to check"}</h2>
      <p class="muted">${d.project}${d.ac ? ` · from ${d.ac}` : ""}${d.shown ? " · None counts until a person approves it" : ""}</p></header>
    ${d.shown ? each(d.jobs, job) : raw(nothing(d))}`,
  actions: {
    next_work: (_, c) => c.ask("No AI drafts wait for review. Which requirements that block a release still need a test?"),
  },
};

// --- One draft ---

const part = (name, body) => html`<div><dt>${name}</dt><dd>${body}</dd></div>`;

const testBody = (t) => html`<h3>${gaps(t.title)}</h3>
  <dl class="rv-parts">${raw(part("Setup", gaps(t.preconditions)))}
    ${raw(part("Steps", raw(html`<ol>${each(t.steps, (s) => html`<li>${gaps(s)}</li>`)}</ol>`)))}
    ${raw(part("Expected result", raw(html`${gaps(t.expected_result)}
      ${when(t.expected_status, (code) => html`<span class="muted">HTTP ${code} from ${t.endpoint}</span>`)}`)))}</dl>`;

const acBody = (t) => html`<dl class="rv-parts">${each(["given", "when", "then"], (f) => part(LABELS[f], gaps(t[f])))}</dl>`;

const value = (v) => html`<li><span>${v.name} = ${gaps(v.value)}</span>
  <span class="muted">${v.source === "DERIVED" ? `One step from ${v.limit} in ${v.cite}` : v.cite ? `From ${v.cite}` : "No source"}</span></li>`;

const check = (good, title, more) => html`<li><p>${raw(badge(good ? "success" : "warning", good ? "OK" : "Look"))} <strong>${title}</strong></p>
  ${when(more, (m) => html`<p class="muted">${m}</p>`)}</li>`;

const checks = (d) => html`<section class="card"><h3>What was checked</h3><ul class="rows">
  ${raw(check(!d.problems.length, d.problems.length ? "The fixed checks found a problem" : "The fixed checks passed",
    d.problems.map((p) => `${p.what}: ${p.detail}`).join(". ")))}
  ${raw(check(d.fact_check?.good, `AI fact-check: ${d.fact_check ? d.fact_check.verdict : "no answer"}`, d.fact_check?.reason))}
  ${when(d.clarity, (c) => check(c.good, `AI rating: ${c.label}`, c.good ? "" : c.reasons.join(" ")))}
  </ul><p class="muted">${d.edited ? "The AI read the draft before a person edited it. " : ""}What the AI says is advice, not proof.</p></section>`;

const questions = (d) => html`<section class="card"><h3>${count(d.questions.length, "open question")}</h3>
  <ul class="rv-list">${each(d.questions, (q) => html`<li>${q}</li>`)}</ul>
  <p class="muted">For the requirement owner. The AI asked them for the whole run, so some may be about another draft.
    If one would change your answer, ask the owner first.</p></section>`;

const sources = (d) => html`<section class="card"><h3>Sources it cites</h3>
  ${d.sources.length ? each(d.sources, (s, i) => html`<details class="rv-source"${i ? "" : raw(" open")}><summary class="id">${s.id}</summary>
    <blockquote>${s.text ?? "This source no longer exists."}</blockquote></details>`) : raw(html`<p>This draft cites no source.</p>`)}</section>`;

const past = (h) => html`<li><p><strong>${h.action}</strong> by ${h.reviewer}, ${h.at.slice(0, 10)}${h.made ? `, as ${h.made}` : ""}</p>
  ${when(h.note, (n) => html`<p class="muted">${n}</p>`)}
  ${when(h.diff, (t) => html`<details><summary>What changed</summary><pre class="rv-diff id">${t}</pre></details>`)}</li>`;

const editField = (d) => (name) => {
  const now = name === "steps" ? d.current.steps.join("\n") : d.current[name];
  return ROWS[name] === 0
    ? html`<ds-text-field label="${LABELS[name]}" name="${name}" value="${now}" required></ds-text-field>`
    : html`<ds-text-area label="${LABELS[name]}" name="${name}" rows="${ROWS[name] ?? 3}" value="${now}" required
        ${when(name === "steps", () => html`hint="One step per line."`)}></ds-text-area>`;
};

const noteHint = (d) => d.verdict !== "ready" ? "Needed. A rejected draft is closed for good."
  : d.look_at.length ? `Needed, because ${d.look_at.join(", and ")}.` : "Needed only to reject.";

const decision = (d) => {
  const ready = d.verdict === "ready";
  return html`<section class="card" aria-labelledby="rv-ask">
    <h3 id="rv-ask">${!ready ? VERDICTS[d.verdict][1]
      : d.kind === "test" ? "Would passing this test prove the criterion?" : "Is this what the system should do?"}</h3>
    ${when(!ready, () => html`<ds-alert variant="${d.verdict === "fix" ? "warning" : "danger"}" label="It can't be approved${d.verdict === "fix" ? " yet" : ""}">
      ${sentence(d.in_the_way)}${d.verdict === "reject" ? ", and editing can't change that" : ""}.</ds-alert>`)}
    <div class="rv-mode" data-mode="edit" hidden>
      ${each(d.editable, editField(d))}
      <ds-text-area label="Why you changed it" name="edit_note" rows="2" hint="Optional."></ds-text-area>
    </div>
    <div class="rv-mode" data-mode="decide">
      <ds-text-area label="${ready ? "What did you check?" : "Why reject it?"}" name="note" rows="3" hint="${noteHint(d)}"
        ${ready && !d.look_at.length ? "" : "required"}></ds-text-area>
    </div>
    <ds-text-field label="Your name" name="reviewer" value="${reviewer}" autocomplete="name" required
      hint="Recorded with the decision. There is no sign-in, so it isn't checked."></ds-text-field>
    <div id="rv-said" role="status"></div>
    <div class="rv-mode" data-mode="decide">
      <div class="actions">
        <ds-button variant="primary" data-do="approve"${ready ? "" : " disabled"}>Approve ${d.ref}</ds-button>
        <ds-button variant="secondary" data-do="reject">Reject ${d.ref}</ds-button>
        ${when(d.editable.length, () => html`<ds-button variant="${d.verdict === "fix" ? "primary" : "tertiary"}" data-do="edit">Edit the text</ds-button>`)}
      </div>
      <p class="muted">${!ready ? "" : d.kind === "test" ? "An approved test becomes active, and someone still has to run it. "
        : "An approved criterion joins the project, and AI can then draft tests from it. "}A decision is final.</p>
    </div>
    <div class="rv-mode" data-mode="edit" hidden>
      <div class="actions"><ds-button variant="primary" data-do="save">Save and check again</ds-button>
        <ds-button variant="tertiary" data-do="cancel">Cancel</ds-button></div>
      <p class="muted">Saving runs the fixed checks again. It doesn't approve the draft.</p>
    </div>
  </section>`;
};

const closed = (d) => html`<section class="card"><h3>${d.open ? "To decide, open it again" : d.status}</h3>
  <p>${d.open ? "This view can't record a decision. Open the draft again here, or use the web app." : d.closed}</p>
  ${when(d.open, () => html`<div class="actions"><ds-button data-do="open" data-tool="show_draft" data-ref="${d.ref}">Open ${d.ref} again</ds-button></div>`)}
</section>`;

/** Reading the text and changing it are separate, so nobody approves with an unsaved edit on screen. */
const mode = (name) => {
  for (const el of document.querySelectorAll("#view .rv-mode")) el.hidden = el.dataset.mode !== name;
  const first = document.querySelector(`#view .rv-mode[data-mode="${name}"] :is(ds-text-field, ds-text-area)`);
  first?.focus();
};

/** The host says a refusal above the view. This form is far below it, so bring the reason to the buttons. */
const beside = () => {
  const here = document.querySelector("#rv-said");
  here?.replaceChildren(...document.querySelector("#said").childNodes);
  here?.scrollIntoView({ block: "nearest" });
};

async function send(c, tool, args) {
  reviewer = c.field("reviewer");
  if (!await c.decide(tool, { reviewer, ...args })) beside();
}

const decide = (action) => (_, c) => send(c, "decide_draft", { action, note: c.field("note") });

const draft = {
  render: (d, c) => html`
    <header><h2>Check ${d.noun} draft ${d.ref}</h2>
      <p class="muted">${d.position ? `${d.position} of ${d.waiting} waiting · ` : ""}<span class="id">${d.requirement}</span>
        ${[d.title, d.priority].filter(Boolean).join(" · ")}</p>
      <p>${d.open ? verdict(d.verdict) : raw(badge("info", d.status))} ${blocks(d.blocks)}</p></header>
    ${when(d.replaced, () => html`<ds-alert variant="warning" label="There is a newer draft">AI wrote new drafts from ${d.ac} after this one, so it left the queue.</ds-alert>`)}
    <section class="card">
      <p>${raw(badge("default", d.edited ? "Written by AI, edited by a person" : "Written by AI"))} ${when(d.test_type, (t) => badge("default", `${t} test`))}</p>
      ${raw(d.kind === "test" ? testBody(d.current) : acBody(d.current))}
      ${when(d.values.length, () => html`<details><summary>Where its values come from</summary><ul class="rows rv-more">${each(d.values, value)}</ul></details>`)}
      <div class="rv-quote"><p class="muted">${d.kind === "test" ? "It should prove" : "It rewrites"} <span class="id">${d.ac}</span>${d.criterion_status ? ` · ${d.criterion_status}` : ""}</p>
        <p>${d.criterion ?? "This criterion is no longer in the project."}</p></div>
    </section>
    ${raw(sources(d))}
    ${raw(checks(d))}
    ${when(d.questions.length, () => questions(d))}
    ${when(d.history.length, () => html`<section class="card"><h3>Decisions so far</h3><ul class="rows">${each(d.history, past)}</ul></section>`)}
    ${raw(d.open && c.canDecide ? decision(d) : closed(d))}
    <div class="actions">
      ${when(d.next, (ref) => html`<ds-button variant="${d.open ? "tertiary" : "primary"}" data-do="open" data-tool="show_draft" data-ref="${ref}">Next draft</ds-button>`)}
      ${when(d.open && c.canDecide, () => html`<ds-button variant="tertiary" data-do="open" data-tool="show_draft" data-ref="${d.ref}">Reload this draft</ds-button>`)}
      <ds-button variant="tertiary" data-do="open" data-tool="show_review_queue">Back to the queue</ds-button>
      <ds-button variant="tertiary" data-do="discuss">Discuss with Claude</ds-button>
    </div>`,
  actions: {
    approve: decide("approve"),
    reject: decide("reject"),
    edit: () => mode("edit"),
    cancel: () => mode("decide"),
    save(_, c) {
      const text = Object.fromEntries(c.data.editable.map((name) => [name, c.field(name)]));
      const empty = Object.keys(text).find((name) => !text[name].trim());
      // The server reads an empty field as "unchanged", which isn't what clearing it means.
      if (empty) {
        c.say(`${LABELS[empty]} can't be empty.`);
        return beside();
      }
      return send(c, "edit_draft", { note: c.field("edit_note"), ...text });
    },
    discuss: (_, c) => c.ask(`Help me think through AI draft ${c.data.ref}. What should I look at before I decide?`),
  },
};

export const reviews = { queue, draft };
