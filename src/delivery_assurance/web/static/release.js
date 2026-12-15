// The Release picker: each option's value is the address it opens.
(() => {
  const picker = document.getElementById("release");
  if (!picker) return;
  picker.addEventListener("change", () => location.assign(picker.value));
  // Back to this page: show its own release again, not the one picked when leaving it.
  addEventListener("pageshow", () => { picker.value = picker.getAttribute("value"); });
})();
