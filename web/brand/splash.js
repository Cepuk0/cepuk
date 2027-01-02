// splash.js — the ONE shared splash module of Cepuk (chat page and home page).
// A full-screen black overlay plays the brand film (web/brand/cepuk_intro.html in splash
// mode: ?splash=1 shows only the full-screen stage; the film plays its own sound and posts
// "cepuk-intro-done" at its end) while everything else gets ready under it. The film ends inside
// the interface: at "cepuk-intro-open" the black turns transparent, the sign of the film travels
// to the page's own sign and the drop of the film to the page's lamp, and at the end the page's
// own two take over in the same place and the same movement. A page without the sign in its
// header, or a browser that cannot draw the film, simply appears from the dark.
// Touch/click/key during the film skips straight to the interface.
// The «Заставка» setting lives in localStorage key `splash_mode`:
// "always" | "on_start" (once per tab, marked in sessionStorage `splash_shown`) | "off";
// with no stored choice the film plays once per browser tab.
(() => {
  if (window.__cepukSplash) return;
  window.__cepukSplash = true;
  // the page names the state of the brand files in this script's address; the film gets the same one
  const version = document.currentScript.src.split("?v=")[1];

  const STYLE = `
.splash-overlay { position: fixed; inset: 0; z-index: 9999; background: #000;
  opacity: 1; transition: opacity .9s ease; }
.splash-overlay.open { background: transparent; }
.splash-overlay.fade { opacity: 0; pointer-events: none; }
.splash-overlay iframe { display: block; width: 100%; height: 100%; border: 0; color-scheme: dark; }
body.splash-film .lamp-wrap, body.splash-film .brand-wordmark { visibility: hidden; }
body.revealing .lamp-wrap { animation: cepuk-lamp-reveal 1.7s ease both; }
@keyframes cepuk-lamp-reveal { 0% { opacity: .1; } 60% { opacity: .5; } 100% { opacity: 1; } }
@media (prefers-reduced-motion: reduce) {
  .splash-overlay { transition: opacity .2s ease; }
  body.revealing .lamp-wrap { animation: none; }
}
`;

  function stored(key, fallback) {
    try { return localStorage.getItem(key) || fallback; } catch (e) { return fallback; }
  }
  function tabShown() {
    try { return sessionStorage.getItem("splash_shown") === "1"; } catch (e) { return false; }
  }

  const styleTag = document.createElement("style");
  styleTag.textContent = STYLE;
  document.head.appendChild(styleTag);

  const mode = stored("splash_mode", "");
  if (mode === "off") return;
  // automation switch: a page opened with ?splash=0 never shows the film and is not marked as shown
  if (/[?&]splash=0/.test(location.search)) return;
  // An old tablet hangs for good while it draws the film (Galaxy Note Pro, 2 GB, 4 million points): it goes straight in.
  const points = screen.width * screen.height * devicePixelRatio * devicePixelRatio, cores = navigator.hardwareConcurrency || 8;
  if (/arm/i.test(navigator.platform) && (navigator.deviceMemory <= 2 || cores <= 4 && points > 3e6)) return;
  if (mode !== "always" && tabShown()) return;
  try { sessionStorage.setItem("splash_shown", "1"); } catch (e) { /* private mode: play anyway */ }

  function skipListener() {
    end(true);
  }

  // A trusted gesture that lands inside the film iframe dies inside it: its pointer capture
  // keeps the later mousedown/click on the detached iframe and the interface under the splash
  // never sees it. The gesture that skipped the film must therefore be replayed as a plain
  // click on whatever elementFromPoint finds under it.
  function frameSkipListener(ev) {
    end(true);
    if (ev && ev.type === "pointerdown" && ev.isPrimary) {
      const x = ev.clientX;
      const y = ev.clientY;
      setTimeout(() => {
        const target = document.elementFromPoint(x, y);
        if (target && target.dispatchEvent) {
          target.dispatchEvent(new MouseEvent("click", {
            bubbles: true, cancelable: true, view: window, clientX: x, clientY: y, button: 0,
          }));
        }
      }, 0);
    }
  }

  // The lava of the film's lamp goes on in the page's lamp from the very same moment.
  function carryLava() {
    try {
      const moves = (doc, root) => doc.getAnimations().filter((a) => a.effect && a.effect.target.closest(root))
        .map((a) => [a.effect.target.className + " " + a.animationName, a]);
      const film = new Map(moves(frame.contentDocument, "#film-lamp"));
      for (const [name, move] of moves(document, ".brand-lamp")) {
        if (film.has(name)) move.currentTime = film.get(name).currentTime;
      }
    } catch (e) { /* the lamp of the page simply keeps its own movement */ }
  }

  let finishTimer = null;
  let overlay = null;
  let open = false;

  function end(skip) {
    if (!overlay) return;
    const el = overlay;
    overlay = null;
    if (finishTimer) clearTimeout(finishTimer);
    for (const ev of ["pointerdown", "touchstart", "click", "keydown"]) {
      window.removeEventListener(ev, skipListener, true);
    }
    if (open && !skip) carryLava();
    document.body.classList.remove("splash-film");
    if (skip || open) {
      el.remove();
    } else {
      el.classList.add("fade");
      setTimeout(() => el.remove(), 1000);
    }
    if (open && !skip) return;
    document.body.classList.add("revealing");
    setTimeout(() => document.body.classList.remove("revealing"), 1800);
  }
  window.__cepukSplashEnd = end;

  overlay = document.createElement("div");
  overlay.className = "splash-overlay";
  const frame = document.createElement("iframe");
  frame.src = "/brand/cepuk_intro.html?splash=1" + (version ? "&v=" + version : "");
  frame.title = "Cepuk";
  frame.setAttribute("allow", "autoplay");
  frame.setAttribute("aria-hidden", "true");
  overlay.appendChild(frame);
  (document.body || document.documentElement).appendChild(overlay);
  document.body.classList.add("splash-film");

  // the film covers the screen as an iframe: its touches must skip it too, same-origin window
  frame.addEventListener("load", () => {
    try {
      for (const ev of ["pointerdown", "touchstart", "click", "keydown"]) {
        frame.contentWindow.addEventListener(ev, frameSkipListener, true);
      }
    } catch (e) { /* foreign frame: only the page's own touches skip */ }
  });

  // The film in the frame plays its own sound and signals its end; a second audio player
  // here would play the hit twice. A timer only covers a film page that never signals.
  addEventListener("message", (e) => {
    if (e.data === "cepuk-intro-open" && overlay) { open = true; overlay.classList.add("open"); }
    if (e.data === "cepuk-intro-done") end(false);
  });
  finishTimer = setTimeout(() => end(false), 11000);
  for (const ev of ["pointerdown", "touchstart", "click", "keydown"]) {
    window.addEventListener(ev, skipListener, true);
  }
})();
