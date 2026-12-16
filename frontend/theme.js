/* Light and dark themes. Loaded in <head> so the page never flashes the wrong one.
   The colours themselves are in dashboard.css; charts read them from there. */
const savedTheme = (() => { try { return localStorage.getItem("theme"); } catch { return null; } })();
document.documentElement.dataset.theme = savedTheme === "light" ? "light" : "dark";

const themeColor = name => getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();

function setTheme(name) {
  document.documentElement.dataset.theme = name;
  try { localStorage.setItem("theme", name); } catch { /* private browsing: lasts for this visit */ }
  markTheme();
  document.dispatchEvent(new Event("themechange"));  // charts repaint themselves
}

function markTheme() {
  document.querySelectorAll("[data-set-theme]").forEach(b =>
    b.setAttribute("aria-pressed", b.dataset.setTheme === document.documentElement.dataset.theme));
}

document.addEventListener("DOMContentLoaded", () => {
  markTheme();
  document.querySelectorAll("[data-set-theme]").forEach(b => b.addEventListener("click", () => setTheme(b.dataset.setTheme)));
});
