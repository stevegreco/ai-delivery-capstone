// Draws whatever the last tool result says to draw. Each view is a function of its data: views/<name>.js
// exports { render(data, context), actions }, and the server names the view in structuredContent.
import "@taproot-ds/web-components";
import { start } from "./host.js";
import { readiness } from "./views/readiness.js";

await start({ readiness });
