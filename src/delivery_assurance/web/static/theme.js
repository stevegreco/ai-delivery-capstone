// The light/dark button. Light is the default, and the choice is kept in this browser.
// Loaded in <head> before the stylesheets, so a page never flashes the other theme first.
// Taproot reads data-theme on <html>.
(() => {
  const KEY = "theme";

  // Anything but "dark" is light. That covers "system", which an earlier version could save.
  const saved = () => {
    try {
      return localStorage.getItem(KEY) === "dark" ? "dark" : "light";
    } catch {
      return "light"; // storage is blocked: the choice lasts for this page only
    }
  };

  const apply = (theme) => {
    document.documentElement.dataset.theme = theme;
    const label = document.getElementById("theme-label");
    if (label) label.textContent = theme === "dark" ? "Light theme" : "Dark theme"; // what a click does
  };

  apply(saved());

  document.addEventListener("DOMContentLoaded", () => {
    apply(saved());
    document.getElementById("theme")?.addEventListener("click", () => {
      const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      try {
        localStorage.setItem(KEY, theme);
      } catch {}
      apply(theme);
    });
  });

  // Chosen in another tab, or before coming back to this page with the back button.
  addEventListener("storage", (event) => event.key === KEY && apply(saved()));
  addEventListener("pageshow", (event) => event.persisted && apply(saved()));
})();
