// A small chat-like host for trying the MCP server's views in a normal browser. For development only:
// it has no model and no sign-in, and whoever opens the page can do what a person in Claude can.
//
//   node mcp_app/dev/host.js [port] [mcp port]      defaults 8790 and 8765
//
// This file serves the page and passes /mcp on to the server. page.js, in the browser, is the MCP
// client and the host side of MCP Apps (spec 2026-01-26).
import { build } from "esbuild";
import { realpathSync } from "node:fs";
import { createServer, request } from "node:http";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const [port, mcpPort] = [process.argv[2] ?? 8790, process.argv[3] ?? 8765].map(Number);
const here = fileURLToPath(new URL(".", import.meta.url));

// The MCP client library is a dependency of ext-apps, not of ours, so look for it where ext-apps does.
const extApps = realpathSync(join(here, "../node_modules/@modelcontextprotocol/ext-apps"));
const script = (await build({
  entryPoints: [join(here, "page.js")], bundle: true, write: false, format: "esm", target: "es2022",
  nodePaths: [join(extApps, "../..")],
})).outputFiles[0].text;

const PAGE = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>MCP test host</title><link rel="icon" href="data:,">
<style>
  :root { color-scheme: light; --line: #d5d5d5; --page: #fff; --quiet: #666; }
  :root[data-theme=dark] { color-scheme: dark; --line: #444; --page: #1e1e1e; --quiet: #aaa; }
  * { box-sizing: border-box; }
  body { margin: 0; font: 14px/1.45 system-ui, sans-serif; background: var(--page); display: grid;
    grid-template-columns: 300px minmax(0, 1fr); min-height: 100vh; }
  nav, main { padding: 16px; } nav { border-right: 1px solid var(--line); }
  h1 { font-size: 16px; margin: 0 0 8px; } h2 { font-size: 14px; margin: 16px 0 4px; }
  p { margin: 4px 0; } .quiet { color: var(--quiet); }
  nav details { border-top: 1px solid var(--line); padding: 6px 0; } summary { cursor: pointer; }
  label { display: block; margin: 6px 0; } nav label input:not([type=checkbox]), label textarea, label select { display: block; width: 100%; font: inherit; }
  fieldset { border: 0; padding: 0; margin: 0 0 12px; display: flex; gap: 16px; } fieldset label { margin: 0; }
  pre { white-space: pre-wrap; overflow-wrap: anywhere; margin: 4px 0; max-height: 320px; overflow: auto; }
  #frame { overflow-x: auto; margin: 12px 0; } iframe { display: block; border: 0; } iframe.border { border: 1px solid var(--line); }
  ol { padding-left: 24px; margin: 4px 0; } li.replaced { text-decoration: line-through; }
</style></head>
<body>
<nav><h1>MCP test host</h1><p id="status" role="status">Connecting…</p>
  <h2>Tools Claude sees</h2><div id="tools"></div>
  <h2>Only the view can call these</h2><ul id="app-tools"></ul></nav>
<main>
  <fieldset><label><input type="checkbox" id="dark"> Dark</label>
    <label><input type="radio" name="width" value="400"> 400 px</label>
    <label><input type="radio" name="width" value="720" checked> 720 px</label></fieldset>
  <p id="call" class="quiet">Call a tool to see its result.</p>
  <details id="text" hidden><summary>The text Claude reads</summary><pre></pre></details>
  <div id="frame"></div>
  <h2>What Claude is told</h2><ol id="told"></ol>
  <h2>What the view did</h2><ol id="did"></ol>
</main>
<script type="module" src="/page.js"></script></body></html>`;

createServer((req, res) => {
  const send = (status, type, body) =>
    res.writeHead(status, { "content-type": `${type}; charset=utf-8`, "cache-control": "no-store", "x-frame-options": "DENY" }).end(body);
  const { host = "", origin } = req.headers;
  // Other sites must not reach the server through here, by a rebound name, a request or a ?tool= link.
  if (!/^(localhost|127\.0\.0\.1)(:\d+)?$/i.test(host) || req.headers["sec-fetch-site"] === "cross-site"
      || (origin && origin !== `http://${host}`)) return send(403, "text/plain", "Only this computer's own page may use this.");
  const path = req.url.split("?")[0];
  if (path === "/") return send(200, "text/html", PAGE);
  if (path === "/page.js") return send(200, "text/javascript", script);
  if (path !== "/mcp") return send(404, "text/plain", "Not found");
  // The server accepts only its own address as Host. The Origin was checked above.
  const headers = { ...req.headers, host: `127.0.0.1:${mcpPort}` };
  delete headers.origin;
  const onward = request({ host: "127.0.0.1", port: mcpPort, path: "/mcp", method: req.method, headers }, (answer) => {
    res.writeHead(answer.statusCode, answer.headers);
    answer.pipe(res);
  });
  onward.on("error", (error) => res.headersSent ? res.destroy()
    : send(502, "text/plain", `No MCP server on port ${mcpPort}: ${error.message}`));
  res.on("close", () => onward.destroy());
  req.pipe(onward);
}).listen(port, "127.0.0.1", () => console.log(`http://127.0.0.1:${port} → MCP server on ${mcpPort}`));
