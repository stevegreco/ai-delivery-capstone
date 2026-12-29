// The colors: a palette, and light or dark. Tidal and light are the defaults, and each choice is
// kept in this browser. Loaded in <head> before the stylesheets, so a page never flashes other
// colors first. Taproot reads data-palette and data-theme on <html>.
(() => {
  const root = document.documentElement;
  const KEYS = { theme: "theme", palette: "app-palette" };   // "palette" held older choices
  const allowed = { theme: ["light", "dark"], palette: root.dataset.palettes.split(" ") };
  const first = { theme: "light", palette: root.dataset.palette };

  // Anything we don't offer is the default. That covers "system", which an earlier version could save.
  const saved = (what) => {
    try {
      const value = localStorage.getItem(KEYS[what]);
      return allowed[what].includes(value) ? value : first[what];
    } catch {
      return first[what]; // storage is blocked: the choice lasts for this page only
    }
  };

  const apply = (what, value) => {
    root.dataset[what] = value;
    if (what === "theme") {
      const label = document.getElementById("theme-label");
      if (label) label.textContent = value === "dark" ? "Light theme" : "Dark theme"; // what a click does
    } else {
      for (const radio of document.querySelectorAll("input[name=palette]")) radio.checked = radio.value === value;
    }
  };

  const choose = (what, value) => {
    try {
      localStorage.setItem(KEYS[what], value);
    } catch {}
    apply(what, value);
  };

  const restore = () => ["theme", "palette"].forEach((what) => apply(what, saved(what)));

  restore();

  document.addEventListener("DOMContentLoaded", () => {
    restore();
    document.getElementById("theme")?.addEventListener("click", () =>
      choose("theme", root.dataset.theme === "dark" ? "light" : "dark"));
    document.getElementById("looks")?.addEventListener("change", (event) => choose("palette", event.target.value));
  });

  // Chosen in another tab, or before coming back to this page with the back button.
  addEventListener("storage", (event) => Object.values(KEYS).includes(event.key) && restore());
  addEventListener("pageshow", (event) => event.persisted && restore());
})();
