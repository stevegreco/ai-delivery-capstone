// HTML from data. Every value is escaped, because records and AI drafts are untrusted text.
const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

class Raw { constructor(text) { this.text = text; } }

/** Mark a string that html`` already made as safe to insert. Never use it on data. */
export const raw = (text) => new Raw(Array.isArray(text) ? text.join("") : text);

const one = (value) => value instanceof Raw ? value.text
  : value == null || value === false ? "" : String(value).replace(/[&<>"']/g, (c) => ESCAPES[c]);

export const html = (parts, ...values) =>
  parts.reduce((out, part, i) => out + part + (i < values.length ? one(values[i]) : ""), "");

/** One piece of html`` per item. */
export const each = (items, draw) => raw((items ?? []).map(draw));

export const count = (n, noun, many = `${noun}s`) => `${n} ${n === 1 ? noun : many}`;
