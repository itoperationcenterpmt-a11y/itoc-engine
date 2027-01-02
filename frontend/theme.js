/* Themes. The choice is stored with the account (PUT /api/me/skin) or comes from the default in Admin; the copy in localStorage only avoids a flash while loading.
   Control Room is always dark; leaving it restores the light / dark choice of the person. */
const SKINS = [["default", "Default"], ["command", "Command"], ["lanes", "Lanes"], ["control", "Control Room"]];
const skin = () => document.documentElement.dataset.skin || "";
function setSkin(k) {
  const d = document.documentElement, was = skin(), now = k !== "default" && SKINS.some(s => s[0] === k) ? k : "";
  if (now) d.dataset.skin = now; else delete d.dataset.skin;
  let own = ""; try { own = localStorage.getItem("itoc.theme") || ""; localStorage.setItem("itoc.skin", now); } catch (_) {}
  if (now === "control") d.dataset.theme = "dark"; else if (was === "control") d.dataset.theme = own || d.dataset.baseTheme || "light";
  applyZoom();
  return was !== now;
}
/* Light is the default; the choice made with the theme button is remembered. */
try { document.documentElement.dataset.theme = localStorage.getItem("itoc.theme") || "light"; } catch (_) { document.documentElement.dataset.theme = "light"; }
/* Display size.
   "Fit" (default) draws the desktop layout as designed for a 1890 px wide window and scales it down to narrower screens (down to 75%),
   which is what a browser set to 75% zoom shows on a laptop. It follows the window width, so a browser that is already zoomed out is not scaled twice.
   The phone layout and the TV / Wall view are never scaled. */
const SIZE_STEP = {fit: 1, medium: 1.12, large: 1.25};
function applyZoom() {
  const d = document.documentElement, w = window.innerWidth, wall = !!(document.body && document.body.classList.contains("wall"));
  let z = 1;
  const base = skin() ? 1600 : 1890;                     // the themes are drawn for a 1600 px window
  if (!wall && w > 900) z = (w >= base ? 1 : Math.max(w < 1100 || skin() ? 0.8 : 0.75, w / base)) * (SIZE_STEP[d.dataset.size] || 1);
  z = Math.round(z * 1000) / 1000;
  d.style.zoom = z === 1 ? "" : String(z);
  d.style.setProperty("--zoom", String(z));              // viewport units are scaled by zoom too; the style sheet divides them by this
}
function setDisplaySize(v) {
  document.documentElement.dataset.size = SIZE_STEP[v] ? v : "fit";
  document.querySelectorAll("[data-size-pick]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.sizePick === document.documentElement.dataset.size)));
  applyZoom();
}
try { setDisplaySize(localStorage.getItem("itoc.size")); } catch (_) { setDisplaySize(""); }
try { setSkin(localStorage.getItem("itoc.skin")); } catch (_) {}
document.addEventListener("DOMContentLoaded", () => setDisplaySize(document.documentElement.dataset.size));
window.addEventListener("resize", applyZoom);
document.addEventListener("click", e => {
  const b = e.target.closest("[data-size-pick]"); if (!b) return;
  setDisplaySize(b.dataset.sizePick);
  try { localStorage.setItem("itoc.size", b.dataset.sizePick); } catch (_) {}
  window.dispatchEvent(new Event("resize"));
});
