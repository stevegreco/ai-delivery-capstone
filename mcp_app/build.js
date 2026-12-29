// Builds src/ into one HTML file the server sends to the client. Everything is inline: a view's
// sandbox loads nothing from elsewhere. The hash lets a test notice a build that is out of date.
import { build } from "esbuild";
import { createHash } from "node:crypto";
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const here = fileURLToPath(new URL(".", import.meta.url));
const out = join(here, "../src/delivery_assurance/mcp_server/app.html");

const files = readdirSync(join(here, "src"), { recursive: true, withFileTypes: true })
  .filter((f) => f.isFile()).map((f) => join(f.parentPath, f.name));
const hash = createHash("sha256");
for (const name of [...files.map((f) => relative(here, f)), "build.js", "pnpm-lock.yaml"].sort()) {
  hash.update(name + "\n").update(readFileSync(join(here, name)));
}

const bundle = async (entry) => (await build({
  entryPoints: [join(here, entry)], bundle: true, minify: true, write: false, format: "esm", target: "es2022",
  legalComments: "none",
})).outputFiles[0].text;

const js = (await bundle("src/main.js")).replaceAll("</script", "<\\/script");
const css = await bundle("src/app.css");
writeFileSync(out, `<!doctype html>
<!-- Built from mcp_app/ by \`pnpm --dir mcp_app build\`. Don't edit. source:${hash.digest("hex")} -->
<html lang="en" data-palette="tidal">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Assurance Copilot</title>
<style>${css}</style></head>
<body><main id="view" aria-live="polite"></main><script type="module">${js}</script></body>
</html>
`);
console.log(`${relative(process.cwd(), out)}: ${Math.round((js.length + css.length) / 1024)} KB`);
