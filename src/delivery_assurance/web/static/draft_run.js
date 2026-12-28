// The page of a drafting run that is still going: ask the server how far it is, and show what changed.
// Loaded only while the run goes, so a finished run's page never sends anyone away.
(() => {
  const EVERY = 1000;
  const AFTER_ERROR = 5000;
  const box = document.getElementById("run");
  const said = document.getElementById("run-said");
  const parts = (root) => new Map([...root.querySelectorAll("[id]")].map((el) => [el.id, el]));
  const shown = new Map([...parts(box)].map(([id, el]) => [id, el.outerHTML]));
  let timer;
  let asking = false;

  // Only a screen reader needs the steps in words. Trouble with the app is for everyone.
  const say = (text, trouble = false) => {
    said.classList.toggle("sr", !trouble);
    if (said.textContent !== text) said.textContent = text;
  };

  // Only what differs, so the spinner keeps turning and the reader keeps their place.
  function show(html) {
    const next = document.createElement("template");
    next.innerHTML = html;
    for (const [id, el] of parts(next.content)) {
      const html = el.outerHTML;
      if (shown.get(id) === html) continue;
      shown.set(id, html);
      document.getElementById(id)?.replaceWith(el);
    }
    return next.content.querySelector("[data-state]").dataset;
  }

  async function ask() {
    clearTimeout(timer);
    if (document.hidden || asking) return;   // a hidden tab asks again when it is looked at
    asking = true;
    let wait = EVERY;
    try {
      const answer = await fetch(box.dataset.live);
      if (!answer.ok) throw new Error(answer.status);
      const run = show(await answer.text());
      say(run.said);
      if (run.state === "DONE") return location.replace(run.next);
      if (run.state !== "RUNNING") return document.removeEventListener("visibilitychange", ask);
    } catch {
      say("The app doesn't answer. Trying again.", true);
      wait = AFTER_ERROR;
    } finally {
      asking = false;
    }
    timer = setTimeout(ask, wait);
  }

  document.addEventListener("visibilitychange", ask);
  ask();
})();
