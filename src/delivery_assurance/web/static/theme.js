// Theme (light by default, dark, or follow the system) and Taproot color palette, kept in this browser (localStorage).
// Loaded in <head> before the stylesheets, so a page never flashes the default theme or palette first.
// Taproot reads data-theme and data-palette on <html>.
(() => {
  const THEME_KEY = "theme";
  const PALETTE_KEY = "palette";

  const readTheme = () => {
    try {
      const saved = localStorage.getItem(THEME_KEY);
      return saved === "dark" || saved === "system" ? saved : "light";
    } catch {
      return "light"; // storage is blocked: the choice lasts for this page only
    }
  };

  const readPalette = () => {
    try {
      const saved = localStorage.getItem(PALETTE_KEY);
      return saved && /^[a-z0-9-]+$/.test(saved) && saved !== "default" ? saved : "default";
    } catch {
      return "default";
    }
  };

  const applyTheme = (theme) => {
    if (theme === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = theme;
    const picker = document.getElementById("theme");
    if (picker) picker.value = theme;
  };

  const applyPalette = (palette) => {
    if (palette === "default") delete document.documentElement.dataset.palette;
    else document.documentElement.dataset.palette = palette;
    const picker = document.getElementById("palette");
    if (picker) picker.value = palette;
  };

  applyTheme(readTheme());
  applyPalette(readPalette());

  document.addEventListener("DOMContentLoaded", () => {
    applyTheme(readTheme());
    applyPalette(readPalette());

    const themePicker = document.getElementById("theme");
    if (themePicker) {
      themePicker.addEventListener("change", (event) => {
        const theme = event.currentTarget.value;
        try {
          localStorage.setItem(THEME_KEY, theme);
        } catch {}
        applyTheme(theme);
      });
    }

    const palettePicker = document.getElementById("palette");
    if (palettePicker) {
      palettePicker.addEventListener("change", (event) => {
        const palette = event.currentTarget.value;
        try {
          localStorage.setItem(PALETTE_KEY, palette);
        } catch {}
        applyPalette(palette);
      });
    }
  });

  // Chosen in another tab, or before coming back to this page with the back button.
  addEventListener("storage", (event) => {
    if (event.key === THEME_KEY) applyTheme(readTheme());
    if (event.key === PALETTE_KEY) applyPalette(readPalette());
  });
  addEventListener("pageshow", (event) => {
    if (!event.persisted) return;
    applyTheme(readTheme());
    applyPalette(readPalette());
  });
})();
