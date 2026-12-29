// The browser half of the test host (see host.js). Everything from the server goes in as text, never as
// HTML; the view's own HTML goes only into the sandboxed frame.
import { Client, StreamableHTTPClientTransport } from "@modelcontextprotocol/client";
import { AppBridge, PostMessageTransport, RESOURCE_MIME_TYPE, getToolUiResourceUri } from "@modelcontextprotocol/ext-apps/app-bridge";

const INFO = { name: "mcp-test-host", version: "1.0.0" };
const $ = (selector) => document.querySelector(selector);
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};

const client = new Client(INFO, {
  capabilities: { extensions: { "io.modelcontextprotocol/ui": { mimeTypes: [RESOURCE_MIME_TYPE] } } },
});
let tools = [];
let bridge = null;      // to the view on screen
let toolInfo;           // the call that opened it

const visibleTo = (tool, who) => (tool._meta?.ui?.visibility ?? ["model", "app"]).includes(who);
const words = (content) => (content ?? []).map((c) => c.type === "text" ? c.text : JSON.stringify(c)).join("\n");
const status = (text) => { $("#status").textContent = text; };
const log = (list, kind, text) => {
  const item = el("li", {}, el("strong", { textContent: kind }), el("pre", { textContent: text }));
  $(list).append(item);
  return item;
};

// --- The tools, and a form for each ---------------------------------------------------------

const kindOf = (schema) => (schema.anyOf?.find((s) => s.type !== "null") ?? schema).type;

function field(name, schema, required) {
  const type = kindOf(schema);
  const input = schema.enum ? el("select", {}, ...(required ? [] : [el("option", { value: "" })]), ...schema.enum.map((v) => el("option", { value: v, textContent: v })))
    : type === "object" || type === "array" ? el("textarea", { rows: 4, placeholder: "JSON" })
    : el("input", { type: type === "boolean" ? "checkbox" : type === "integer" || type === "number" ? "number" : "text" });
  if (type === "number") input.step = "any";
  Object.assign(input, { name, required: required && type !== "boolean" });
  fill(input, schema.default);
  return el("label", { title: schema.description ?? "" }, `${name}${required ? " *" : ""} `, input);
}

function fill(input, value) {
  if (value == null) return;
  if (input.type === "checkbox") input.checked = value;
  else input.value = typeof value === "object" ? JSON.stringify(value) : value;
}

function read(input, schema) {
  const type = kindOf(schema);
  if (type === "boolean") return input.checked;
  if (input.value === "" && !input.required) return undefined;      // left out, so the server's default applies
  return type === "string" || !type ? input.value : JSON.parse(input.value);
}

function toolForm(tool) {
  const { properties = {}, required = [] } = tool.inputSchema;
  const form = el("form", {}, el("p", { className: "quiet", textContent: tool.description ?? "" }),
    ...Object.entries(properties).map(([name, schema]) => field(name, schema, required.includes(name))),
    el("button", { textContent: "Call" }));
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = form.querySelector("button");
    button.disabled = true;
    try {
      const args = Object.fromEntries(Object.entries(properties)
        .map(([name, schema]) => [name, read(form.elements.namedItem(name), schema)]).filter(([, v]) => v !== undefined));
      await call(tool, args);
    } catch (error) {
      status(`${tool.name} failed: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  });
  const box = el("details", {}, el("summary", { textContent: tool.name }), form);
  box.dataset.tool = tool.name;
  return box;
}

// --- A call, as the model would make it ------------------------------------------------------

async function call(tool, args) {
  status(`Calling ${tool.name}…`);
  const result = await client.callTool({ name: tool.name, arguments: args });
  await closeView();
  $("#call").textContent = `${tool.name} ${JSON.stringify(args)}`;
  $("#text").hidden = false;
  $("#text pre").textContent = words(result.content);     // structuredContent and _meta are for the view only
  $("#told").replaceChildren();
  $("#did").replaceChildren();
  log("#told", `Result of ${tool.name}${result.isError ? " (error)" : ""}`, "The text above.");
  const uri = getToolUiResourceUri(tool);
  if (uri) await openView(tool, uri, args, result);
  status(uri ? `${tool.name} answered.` : `${tool.name} answered. It has no view.`);
}

// --- The view ----------------------------------------------------------------------------------

/** The spec's default policy, opened only for the domains the resource declares. */
function policy({ connectDomains, resourceDomains, frameDomains, baseUriDomains } = {}) {
  const list = (domains) => (domains ?? []).filter((d) => /^[\w.:*/-]+$/.test(d)).join(" ");
  const from = list(resourceDomains);
  return [
    "default-src 'none'", `script-src 'self' 'unsafe-inline' ${from}`, `style-src 'self' 'unsafe-inline' ${from}`,
    `img-src 'self' data: ${from}`, `media-src 'self' data: ${from}`, ...(from ? [`font-src ${from}`] : []),
    `connect-src ${list(connectDomains) || "'none'"}`, `frame-src ${list(frameDomains) || "'none'"}`,
    `base-uri ${list(baseUriDomains) || "'self'"}`, "object-src 'none'",
  ].map((rule) => rule.trim()).join("; ");
}

const width = () => Number($("[name=width]:checked").value);
const context = () => ({
  toolInfo, theme: $("#dark").checked ? "dark" : "light", displayMode: "inline", availableDisplayModes: ["inline"],
  containerDimensions: { width: width() }, locale: navigator.language, platform: "web",
  timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
});

async function closeView() {
  if (!bridge) return;
  const old = bridge;
  bridge = null;
  await old.teardownResource({}, { timeout: 1000 }).catch(() => {});     // a view that never started can't answer
  await old.close();
  $("#frame").replaceChildren();
}

async function openView(tool, uri, args, result) {
  const page = (await client.readResource({ uri })).contents.find((c) => c.mimeType === RESOURCE_MIME_TYPE);
  if (!page) throw new Error(`${uri} is not ${RESOURCE_MIME_TYPE}`);
  const source = page.text ?? new TextDecoder().decode(Uint8Array.from(atob(page.blob), (c) => c.charCodeAt(0)));
  const meta = page._meta?.ui ?? {};
  toolInfo = { tool };
  const frame = el("iframe", { title: `View of ${tool.name}`, className: meta.prefersBorder ? "border" : "" });
  frame.setAttribute("sandbox", "allow-scripts");
  frame.style.width = `${width()}px`;
  $("#frame").replaceChildren(frame);

  const current = new AppBridge(null, INFO, { openLinks: {}, serverTools: {}, logging: {}, message: { text: {} },
    updateModelContext: { text: {}, structuredContent: {} }, sandbox: { csp: meta.csp ?? {} } }, { hostContext: context() });
  bridge = current;
  let lastContext = null;
  current.oninitialized = async () => {
    await current.sendToolInput({ arguments: args });
    await current.sendToolResult(result);
  };
  current.onsizechange = ({ height }) => { if (height != null) frame.style.height = `${height}px`; };    // the width is ours
  current.oncalltool = async (params, { mcpReq }) => {
    const wanted = tools.find((t) => t.name === params.name);
    // The arguments stay out of the page: a decision carries its ticket in them.
    if (!wanted || !visibleTo(wanted, "app")) {
      log("#did", `Refused: ${params.name}`, "The view may not call this tool.");
      throw new Error(`The view may not call ${params.name}`);
    }
    const answer = await client.callTool(params, { signal: mcpReq.signal });
    log("#did", `Called ${params.name}${answer.isError ? " (error)" : ""}`, words(answer.content));
    return answer;
  };
  current.onopenlink = async ({ url }) => {
    const ok = /^https?:$/.test(URL.canParse(url) ? new URL(url).protocol : "");
    log("#did", ok ? "Opened a link" : "Refused a link", url);
    if (ok) window.open(url, "_blank", "noopener");
    return { isError: !ok };
  };
  current.onmessage = async ({ content }) => { lastContext = null; log("#told", "Message from the person", words(content)); return {}; };
  // Until the next message, a newer context replaces the last one.
  current.onupdatemodelcontext = async ({ content, structuredContent }) => {
    lastContext?.classList.add("replaced");
    lastContext = log("#told", "Context for the next turn", [words(content), structuredContent && JSON.stringify(structuredContent, null, 2)].filter(Boolean).join("\n"));
    return {};
  };
  current.onrequestdisplaymode = async () => ({ mode: "inline" });
  current.onloggingmessage = ({ level, data }) => log("#did", `Log: ${level}`, typeof data === "string" ? data : JSON.stringify(data));
  await current.connect(new PostMessageTransport(frame.contentWindow, frame.contentWindow));

  // First in the document, before anything the view could load. The parser still takes the attributes of the <html> after it.
  const csp = el("meta", { httpEquiv: "Content-Security-Policy", content: policy(meta.csp) }).outerHTML;
  frame.srcdoc = `<!doctype html>${csp}${source.replace(/^\s*<!doctype[^>]*>/i, "")}`;
}

function contextChanged() {
  document.documentElement.dataset.theme = $("#dark").checked ? "dark" : "light";
  const frame = $("#frame iframe");
  if (frame) frame.style.width = `${width()}px`;
  bridge?.setHostContext(context());
}

// --- Start -------------------------------------------------------------------------------------

for (const input of document.querySelectorAll("fieldset input")) input.addEventListener("change", contextChanged);
const query = new URLSearchParams(location.search);
try {
  await client.connect(new StreamableHTTPClientTransport(new URL("/mcp", location.href)));
  tools = (await client.listTools()).tools;
  $("#tools").append(...tools.filter((t) => visibleTo(t, "model")).map(toolForm));
  $("#app-tools").append(...tools.filter((t) => !visibleTo(t, "model")).map((t) => el("li", { textContent: t.name, title: t.description ?? "" })));
  status(`Connected to ${client.getServerVersion()?.name}.`);
  // ?tool=show_draft&args={"ref":"T72"} fills in that form and calls it.
  if (query.has("tool")) {
    const box = [...$("#tools").children].find((b) => b.dataset.tool === query.get("tool"));
    if (!box) throw new Error(`Claude sees no tool ${query.get("tool")}`);
    box.open = true;
    const form = box.querySelector("form");
    for (const [name, value] of Object.entries(JSON.parse(query.get("args") ?? "{}"))) {
      const input = form.elements.namedItem(name);
      if (!input) throw new Error(`${query.get("tool")} takes no ${name}`);
      fill(input, value);
    }
    form.requestSubmit();
  }
} catch (error) {
  status(`That didn't work: ${error.message}`);
}
