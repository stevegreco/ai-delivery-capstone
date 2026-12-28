// The release picker: each option's value is the address it opens.
(() => {
  const picker = document.getElementById("release");
  if (!picker) return;
  picker.addEventListener("change", () => location.assign(picker.value));
  // Back to this page: show its own release again, not the one picked when leaving it.
  addEventListener("pageshow", () => { picker.value = picker.getAttribute("value"); });
})();

// On a phone the navigation is one row that scrolls sideways: show where you are.
(() => {
  for (const row of document.querySelectorAll(".navs, .tabs")) {
    const here = row.querySelector("[aria-current]");
    if (here) row.scrollLeft = here.offsetLeft - (row.clientWidth - here.offsetWidth) / 2;
  }
  // The same for the list of drafts beside a draft, which scrolls down.
  const queue = document.querySelector(".queue");
  const draft = queue?.querySelector("[aria-current]");
  if (draft) queue.scrollTop = draft.offsetTop - queue.clientHeight / 3;
})();
