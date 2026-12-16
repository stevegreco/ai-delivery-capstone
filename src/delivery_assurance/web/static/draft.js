// The paid button on the draft page: send once, and say that it's working.
// The server refuses a second run too (web/drafting.py); this is so nobody has to find out.
(() => {
  const form = document.getElementById("draft");
  if (!form) return;
  const button = form.querySelector("ds-button");
  const progress = document.getElementById("progress");
  let sent = false;

  form.addEventListener("submit", (event) => {
    if (sent) return event.preventDefault();
    sent = true;
    button.disabled = true;
    const spinner = document.createElement("ds-spinner");
    spinner.setAttribute("label", "Writing drafts");
    progress.replaceChildren(spinner, progress.dataset.message);
  });

  // Back to this page from the results: ready to use again.
  addEventListener("pageshow", (event) => {
    if (!event.persisted) return;
    sent = false;
    button.disabled = false;
    progress.replaceChildren();
  });
})();
