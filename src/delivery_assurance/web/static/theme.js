// Light, dark or the system's choice, kept in this browser (localStorage).
// Loaded in <head> before the stylesheets, so a page never flashes the other theme first.
// Taproot reads data-theme on <html>; with none, it follows the system (guideline.page-setup).
(() => {
  const KEY = "theme";
  const read = () => {
    try {
      const saved = localStorage.getItem(KEY);
      return saved === "light" || saved === "dark" ? saved : "system";
    } catch {
      return "system"; // storage is blocked: the choice lasts for this page only
    }
  };

  const apply = (theme) => {
    if (theme === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = theme;
    const picker = document.getElementById("theme");
    if (picker) picker.value = theme;
  };

  apply(read());

  document.addEventListener("DOMContentLoaded", () => {
    apply(read());
    document.getElementById("theme").addEventListener("change", (event) => {
      const theme = event.currentTarget.value;
      try {
        localStorage.setItem(KEY, theme);
      } catch {}
      apply(theme);
    });
  });

  // Chosen in another tab, or before coming back to this page with the back button.
  addEventListener("storage", (event) => event.key === KEY && apply(read()));
  addEventListener("pageshow", (event) => event.persisted && apply(read()));
})();
