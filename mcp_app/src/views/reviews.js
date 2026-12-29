// The review queue, one AI draft with its sources, and the decision on it.
import { count, each, html, raw } from "../html.js";
import { fold } from "../parts.js";

const FEW = 3;         // drafts shown per job before "show all"
let reviewer = "";     // the name the person typed, kept while this view is open. Never from a result.

const VERDICTS = { ready: ["success", "Ready to decide"], fix: ["warning", "Needs a fix"], reject: ["danger", "Can only be rejected"] };
const LABELS = { given: "Given", when: "When", then: "Then", title: "Title", preconditions: "Setup", steps: "Steps",
  expected_result: "Expected result" };
const ROWS = { title: 0, steps: 8 };

const when = (piece, draw) => piece ? raw(draw(piece)) : "";
const badge = (variant, text) => html`<ds-badge variant="${variant}">${text}</ds-badge>`;
const sentence = (parts) => { const s = parts.join(". "); return s.charAt(0).toUpperCase() + s.slice(1); };
/** Marks each <blank> the AI left open. Every piece is escaped. */
const gaps = (text) => raw(String(text).split(/(<[A-Za-z][^<>]*>)/)
  .map((part, i) => i % 2 ? html`<mark class="rv-gap">${part}</mark>` : html`${part}`));

// --- The queue ---

const waiting = (d) => html`<li class="rv-row">
  <div class="line"><span><strong>${gaps(d.headline)}</strong></span>
    <ds-button size="small" variant="secondary" data-do="open" data-tool="show_draft" data-ref="${d.ref}">Check ${d.ref}</ds-button></div>
  <p class="muted">${[d.requirement, d.blocks.length && `blocks ${d.blocks.join(", ")}`, d.verdict !== "ready" && VERDICTS[d.verdict][1].toLowerCase()].filter(Boolean).join(" · ")}</p>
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

const passed = (d) => !d.problems.length && d.fact_check?.good && (d.clarity?.good ?? true);

// Opens by itself when a check found something, so a problem is never behind a closed line.
const checks = (d) => fold("Checks", raw(html`<ul class="rows">
  ${raw(check(!d.problems.length, d.problems.length ? "The fixed checks found a problem" : "The fixed checks passed",
    d.problems.map((p) => `${p.what}: ${p.detail}`).join(". ")))}
  ${raw(check(d.fact_check?.good, `AI fact-check: ${d.fact_check ? d.fact_check.verdict : d.by_assistant ? "none ran" : "no answer"}`,
    d.by_assistant ? "Your own assistant wrote this draft, so compare it with its sources." : d.fact_check?.reason))}
  ${when(d.clarity, (c) => check(c.good, `AI rating: ${c.label}`, c.good ? "" : c.reasons.join(" ")))}
  </ul><p class="muted">${d.edited && !d.by_assistant ? "The AI read the draft before a person edited it. " : ""}What the AI says is advice, not proof.</p>`),
  { note: passed(d) ? "all passed" : "look at these", open: !passed(d) });

const questions = (d) => fold(count(d.questions.length, "open question"), raw(html`
  <ul class="rv-list">${each(d.questions, (q) => html`<li>${q}</li>`)}</ul>
  <p class="muted">For the requirement owner. The AI asked them for the whole run, so some may be about another draft.
    If one would change your answer, ask the owner first.</p>`));

const sources = (d) => d.sources.length ? fold(count(d.sources.length, "source"),
  each(d.sources, (s) => html`<div class="rv-source"><p class="id">${s.id}</p>
    <blockquote>${s.text ?? "This source no longer exists."}</blockquote></div>`)) : html`<p>This draft cites no source.</p>`;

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

const question = (d) => !d.open ? `${d.noun === "test" ? "Test" : "Criterion"} draft ${d.ref}`
  : d.verdict !== "ready" ? `${d.ref}: ${VERDICTS[d.verdict][1].toLowerCase()}`
  : d.kind === "test" ? `Would passing this test prove ${d.ac}?` : "Is this what the system should do?";

const decision = (d) => {
  const ready = d.verdict === "ready";
  return html`<section class="card" aria-label="Your decision">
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
    <header><h2>${question(d)} ${d.open ? "" : raw(badge("info", d.status))}</h2>
      <p class="muted">${d.ref} · <span class="id">${d.requirement}</span> ${d.title}${d.blocks.length ? ` · blocks ${d.blocks.join(", ")}` : ""}</p></header>
    <div class="rv-quote"><p class="muted"><span class="id">${d.ac}</span>${d.criterion_status ? ` · ${d.criterion_status}` : ""}${d.kind === "ac" ? " · the text it rewrites" : ""}</p>
      <p>${d.criterion ?? "This criterion is no longer in the project."}</p></div>
    ${when(d.replaced, () => html`<ds-alert variant="warning" label="There is a newer draft">AI wrote new drafts from ${d.ac} after this one, so it left the queue.</ds-alert>`)}
    <section class="card">
      <p class="muted">${[d.edited ? "Written by AI, edited by a person" : "Written by AI", d.test_type && `${d.test_type} test`].filter(Boolean).join(" · ")}</p>
      ${raw(d.kind === "test" ? testBody(d.current) : acBody(d.current))}
      ${when(d.values.length, () => html`<details><summary>Where its values come from</summary><ul class="rows rv-more">${each(d.values, value)}</ul></details>`)}
    </section>
    ${raw(checks(d))}
    ${raw(sources(d))}
    ${when(d.questions.length, () => questions(d))}
    ${when(d.history.length, () => fold(count(d.history.length, "earlier decision"), raw(html`<ul class="rows">${each(d.history, past)}</ul>`)))}
    ${raw(d.open && c.canDecide ? decision(d) : closed(d))}
    <div class="actions">
      ${when(d.next, (ref) => html`<ds-button variant="${d.open ? "tertiary" : "primary"}" data-do="open" data-tool="show_draft" data-ref="${ref}">Next draft</ds-button>`)}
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
