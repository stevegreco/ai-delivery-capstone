// The connection to the host (Claude), and moving between views.
import { App } from "@modelcontextprotocol/ext-apps";
import { html, raw } from "./html.js";

// Both are in the result's _meta, which the model doesn't read.
const TICKET = "delivery-assurance/ticket";
const DRAWN = "delivery-assurance/view";
export const app = new App({ name: "delivery-assurance", version: "1.0.0" }, {});

let views = {};
let shown = null;      // the result on screen
const before = [];     // what to go back to: calls, made again so a list is never out of date
let current = null;    // the call behind what is on screen; null when it isn't safe to repeat
let busy = false;

export async function start(all) {
  views = all;
  const root = document.querySelector("#view");
  let given = {};
  app.ontoolinput = (input) => { given = input.arguments ?? {}; };
  app.ontoolresult = async (result) => {
    const name = app.getHostContext()?.toolInfo?.tool?.name;
    before.length = 0;
    // Only a show tool may be called again: it changes nothing. submit_drafts and propose_test_run save
    // something each time, so Back draws their stored result instead.
    current = /^show/.test(name ?? "") ? { name, arguments: given } : null;
    // A host that left out _meta: ask again from here.
    if (!result.isError && !result._meta?.[DRAWN] && current) result = await app.callServerTool(current);
    show(result);
  };
  app.onhostcontextchanged = theme;
  // One listener for every button: <ds-button data-do="name" data-…>. Only a real click counts,
  // so text in a record can never press a button.
  root.addEventListener("click", async (event) => {
    const button = event.target.closest?.("[data-do]");
    if (!button || !event.isTrusted || busy || button.disabled) return;
    event.preventDefault();
    const { do: name, ...given } = button.dataset;
    busy = true;
    try {
      await (common[name] ?? views[shown?.view]?.actions?.[name])?.(given, context());
    } catch (error) {
      say(`That didn't work: ${error.message}`);
    } finally {
      busy = false;
    }
  });
  root.innerHTML = html`<p class="muted">Loading…</p>`;
  await app.connect();
  theme(app.getHostContext());
}

function theme(host) {
  if (host?.theme) document.documentElement.dataset.theme = host.theme;
}

function show(result, message = "") {
  const { view, link, data } = result._meta?.[DRAWN] ?? {};
  if (result.isError || !views[view]) return say(words(result) || "There is nothing to show.");
  shown = { view, link, data, result, ticket: result._meta?.[TICKET] };
  document.querySelector("#view").innerHTML = html`
    ${before.length ? raw(html`<ds-button size="small" variant="tertiary" data-do="back">Back</ds-button>`) : ""}
    <div id="said" role="status">${message ? raw(html`<ds-alert variant="success">${message}</ds-alert>`) : ""}</div>
    ${raw(views[view].render(data, context()))}
    ${link ? raw(html`<p class="foot"><ds-button size="small" variant="tertiary" data-do="web">Open in the web app</ds-button></p>`) : ""}`;
}

const words = (result) => (result.content ?? []).filter((c) => c.type === "text").map((c) => c.text).join("\n");

/** Say something above the view and leave the rest as it is, so nothing typed is lost. */
function say(message, variant = "danger") {
  const said = document.querySelector("#said");
  const alert = html`<ds-alert variant="${variant}">${message}</ds-alert>`;
  if (said) said.innerHTML = alert; else document.querySelector("#view").innerHTML = alert;
  document.querySelector("#said, #view").scrollIntoView({ block: "nearest" });
}

const common = {
  // <ds-button data-do="open" data-tool="show_draft" data-ref="T72">: the other data- values are its arguments.
  open: ({ tool, ...args }, c) => c.open(tool, args),
  web: () => app.openLink({ url: shown.link }),
  back: async () => {
    const call = before.pop();
    const result = call.result ?? await app.callServerTool(call);
    current = call.result ? null : call;
    show(result);
  },
};

function context() {
  return {
    data: shown?.data,
    /** Whether this view may record a decision. False when the host shows a stored result again. */
    canDecide: Boolean(shown?.ticket),
    /** Open another view: calls a tool and draws its result here. */
    async open(name, args = {}) {
      const call = { name, arguments: args };
      const result = await app.callServerTool(call);
      if (result.isError) return say(words(result));
      before.push(current ?? { result: shown.result });
      current = call;
      show(result);
    },
    /** Record a person's decision. The ticket goes with it; a refusal keeps what was typed.
     *  Then Claude is told, so the conversation knows what happened. Returns true when recorded. */
    async decide(name, args) {
      const result = await app.callServerTool({ name, arguments: { ...args, ticket: shown.ticket ?? "" } });
      if (result.isError) { say(words(result)); return false; }
      const told = words(result);
      show(result, told.split("\n")[0]);
      await app.updateModelContext({ content: [{ type: "text", text: `In the view, the person did this: ${told}` }] })
        .catch(() => {});    // a host without model context still has the record
      return true;
    },
    /** Put a request in the chat as the person, for work that Claude does. */
    ask: (text) => app.sendMessage({ role: "user", content: [{ type: "text", text }] }),
    say,
    /** The value of a field in this view, by its name attribute. */
    field: (name) => document.querySelector(`#view [name="${CSS.escape(name)}"]`)?.value ?? "",
  };
}
