// The paid buttons on the test agent pages: send once, and say that the agent is working.
// The server refuses a second run or decision too (agent_runs.py).
(() => {
  for (const form of document.querySelectorAll("form.paid")) {
    const buttons = form.querySelectorAll("ds-button[type=submit]");
    const progress = form.querySelector(".progress");
    let sent = false;

    form.addEventListener("submit", (event) => {
      if (sent) return event.preventDefault();
      sent = true;
      // After the form is read: a disabled button's name and value aren't sent.
      setTimeout(() => buttons.forEach((b) => { b.disabled = true; }));
      // ds-button can't be event.submitter, but its value is in the form's data during this event.
      if (new FormData(form).get("action") === "reject") return;
      const spinner = document.createElement("ds-spinner");
      spinner.setAttribute("label", "The agent is working");
      progress.replaceChildren(spinner, form.dataset.message);
    });

    addEventListener("pageshow", (event) => {
      if (!event.persisted) return;
      sent = false;
      buttons.forEach((b) => { b.disabled = false; });
      progress.replaceChildren();
    });
  }
})();
