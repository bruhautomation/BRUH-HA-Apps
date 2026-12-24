/* brAIn — the shade the page is drawn in, set before anything is painted.
   Loaded in <head>, so the first frame of a reload is already in it; the
   rest of the page's script (ui/01-base.js, ui/16-views.js) uses what is
   here.

   Two answers, both this browser's own and neither the house's:
   - light, dark or auto is Home Assistant's setting. Its frontend keeps it in
     localStorage `selectedTheme` ({theme, dark}, dark unset for auto), and
     through ingress this page shares Home Assistant's origin.
   - which dark, Dark or Medium, is brAIn's, beside it in `brain.shade`,
     written by a press of the header's switch (`keepShade` here, `setMode`
     in shell.js). With none chosen the shell falls back to the shade the
     house once saved (Morph's `dark_shade`).

   On <html>: `data-theme` is Morph's palette (dark, medium or light), always
   inside the shell and for Medium outside it; `data-scheme` holds the page's
   own light or dark over the device's, outside the shell. */
"use strict";

// Inside brAIn's shell (`?shell=1`, framed by the integration's custom
// panel): see "brAIn's shell" in ui/16-views.js.
const SHELL = new URLSearchParams(location.search).get("shell") === "1"
  && window.parent !== window;
// The switch's options, in the order they are drawn.
const THEME_MODES = ["auto", "light", "medium", "dark"];
const SHELL_THEMES = ["dark", "medium", "light"];
const SHADE_KEY = "brain.shade";
const darkDevice = window.matchMedia ? matchMedia("(prefers-color-scheme: dark)") : null;

function storedWord(key) {
  try { return localStorage.getItem(key) || ""; } catch (e) { return ""; }
}

// "dark" or "medium" once one of them was chosen in this browser, else "".
function storedShade() {
  const own = storedWord(SHADE_KEY);
  return own === "dark" || own === "medium" ? own : "";
}

function keepShade(mode) {
  if (mode !== "dark" && mode !== "medium") return;
  try { localStorage.setItem(SHADE_KEY, mode); } catch (e) { /* storage refused: this page still changed */ }
}

// What the switch shows until the shell says: the choice, with Dark told
// from Medium by this browser's own shade, else (in the shell) by the theme
// it last drew.
function storedThemeMode() {
  try {
    const sel = JSON.parse(storedWord("selectedTheme") || "null");
    if (sel && sel.dark === true) {
      return storedShade() || (SHELL && storedWord("morph.theme") === "medium" ? "medium" : "dark");
    }
    if (sel && sel.dark === false) return "light";
  } catch (e) { /* unreadable: auto */ }
  return "auto";
}

// Inside the shell: the theme the shell names. Until its first message, the
// one this browser last drew (`morph.theme`, shell.js).
function applyShellTheme(theme) {
  if (SHELL && SHELL_THEMES.includes(theme)) document.documentElement.dataset.theme = theme;
}

// Outside it: Medium is Morph's palette over a held dark; Auto follows the
// device, and is Medium when the device is dark in a browser that chose it.
function applyScheme(mode) {
  if (SHELL) return;
  const root = document.documentElement;
  const auto = !["light", "medium", "dark"].includes(mode);
  if (auto) delete root.dataset.scheme;
  else root.dataset.scheme = mode === "light" ? "light" : "dark";
  if (mode === "medium" || (auto && storedShade() === "medium" && darkDevice && darkDevice.matches)) root.dataset.theme = "medium";
  else delete root.dataset.theme;
}

if (SHELL) {
  const last = storedWord("morph.theme");
  applyShellTheme(SHELL_THEMES.includes(last) ? last : "dark");
} else {
  applyScheme(storedThemeMode());
}
