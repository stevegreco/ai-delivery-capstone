// The Guided pages work without this file. It sends each form once and helps to write the note.
(() => {
  // A second click must not send a form again. The server refuses it too.
  for (const form of document.querySelectorAll("form.once")) {
    const buttons = form.querySelectorAll("ds-button[type=submit]");
    let sent = false;
    form.addEventListener("submit", (event) => {
      if (sent) return event.preventDefault();
      sent = true;
      // After the form is read: a disabled button's name and value aren't sent.
      setTimeout(() => buttons.forEach((b) => { b.disabled = true; }));
      // The agent answers in the same request, so say that it works. ds-button can't be event.submitter.
      const working = form.querySelector(".working");
      if (!working || new FormData(form).get("action") === "reject") return;
      const spinner = document.createElement("ds-spinner");
      spinner.setAttribute("label", "The agent is working");
      working.replaceChildren(spinner, form.dataset.working);
    });
    addEventListener("pageshow", (event) => {
      if (!event.persisted) return;
      sent = false;
      buttons.forEach((b) => { b.disabled = false; });
      form.querySelector(".working")?.replaceChildren();
    });
  }

  // An answer to one of AI's questions becomes a sentence in the note, which the person can still
  // change. The note is what goes on record, so nothing is recorded that they can't see.
  const note = document.querySelector("#decide ds-text-area[name=note]");
  const effect = document.getElementById("effect");
  if (!note || !effect) return;
  const usual = effect.textContent;
  for (const item of document.querySelectorAll(".q")) {
    const answers = item.querySelector(".answers");
    if (!answers) continue;
    const question = item.querySelector("p").textContent.trim();
    let line = "";
    answers.hidden = false;
    answers.addEventListener("click", (event) => {
      const button = event.target.closest("button");
      if (!button) return;
      const next = button.getAttribute("aria-pressed") === "true" ? "" : `${question} ${button.dataset.says}.`;
      const kept = line && note.value.includes(line) ? note.value.replace(line, next) : [note.value, next].join("\n");
      line = next;
      note.value = kept.split("\n").filter((l) => l.trim()).join("\n");
      for (const b of answers.children) b.setAttribute("aria-pressed", String(b === button && next !== ""));
      const owner = document.querySelector('.q [data-says^="The owner"][aria-pressed="true"]');
      effect.textContent = owner ? effect.dataset.owner : usual;
    });
  }
})();
