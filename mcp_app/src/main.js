// Draws whatever the last tool result says to draw. Each view is a function of its data: views/<name>.js
// exports { render(data, context), actions }, and the server names the view in structuredContent.
import "@taproot-ds/web-components";
import { start } from "./host.js";
import { readiness } from "./views/readiness.js";
import { records } from "./views/records.js";
import { changes } from "./views/changes.js";
import { reviews } from "./views/reviews.js";
import { risks } from "./views/risks.js";
import { drafting } from "./views/drafting.js";
import { test_runs } from "./views/test_runs.js";

await start({ readiness, ...records, ...changes, ...reviews, ...risks, ...drafting, ...test_runs });
