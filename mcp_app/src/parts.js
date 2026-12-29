// Pieces that more than one view draws.
import { html } from "./html.js";

const DECISIONS = { READY: ["success", "Ready"], READY_WITH_RISK: ["warning", "Ready, with accepted risk"],
  REVIEW_REQUIRED: ["warning", "Needs review"], BLOCKED: ["danger", "Blocked"] };
const IMPACTS = { BLOCKED: ["danger", "Blocks the release"], REVIEW_REQUIRED: ["warning", "Needs a look"],
  ACCEPTED_RISK: ["info", "Risk accepted"], INFO: ["default", "For information"] };

const badge = ([variant, label]) => html`<ds-badge variant="${variant}">${label}</ds-badge>`;

export const decisionBadge = (decision) => badge(DECISIONS[decision] ?? ["default", decision]);
export const impactBadge = (impact) => badge(IMPACTS[impact] ?? ["default", impact]);

/** A rule's or state's name in plain words: UNCOVERED_P0 -> Uncovered P0. */
export const plainName = (code) => String(code).split("_")
  .map((w, i) => /\d/.test(w) ? w : i ? w.toLowerCase() : w[0] + w.slice(1).toLowerCase()).join(" ");
