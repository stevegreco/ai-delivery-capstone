// The paid button on the summary page: send once, and say that it's working.
// The server refuses a second run too (readiness_summary.update_summary).
(() => {
  const form = document.getElementById("summary");
  const button = form.querySelector("ds-button");
  const progress = document.getElementById("progress");
  let sent = false;

  form.addEventListener("submit", (event) => {
    if (sent) return event.preventDefault();
    sent = true;
    button.disabled = true;
    const spinner = document.createElement("ds-spinner");
    spinner.setAttribute("label", "Writing the summary");
    progress.replaceChildren(spinner, progress.dataset.message);
  });

  // Back to this page from the release: ready to use again.
  addEventListener("pageshow", (event) => {
    if (!event.persisted) return;
    sent = false;
    button.disabled = false;
    progress.replaceChildren();
  });
})();
