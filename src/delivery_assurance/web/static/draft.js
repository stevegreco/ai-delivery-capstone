// The paid button on the draft page: send once, and say that it's starting.
// The server refuses a second run too (drafting_runs.py); this is so nobody has to find out.
(() => {
  const form = document.getElementById("draft");
  if (!form) return;
  const button = form.querySelector("ds-button");
  const progress = document.getElementById("progress");
  const focus = document.querySelector("ds-text-field[name=focus]");
  let sent = false;

  form.addEventListener("submit", (event) => {
    if (sent) return event.preventDefault();
    // A focus typed but not yet searched for would be left out of the run without a word.
    if (focus && focus.value.trim() !== (focus.getAttribute("value") ?? "")) {
      event.preventDefault();
      progress.replaceChildren("You changed the focus. Choose Update evidence first, so the run uses it.");
      return;
    }
    sent = true;
    button.disabled = true;
    progress.replaceChildren("Starting the run.");
  });

  // Back to this page from the run: ready to use again.
  addEventListener("pageshow", (event) => {
    if (!event.persisted) return;
    sent = false;
    button.disabled = false;
    progress.replaceChildren();
  });
})();
