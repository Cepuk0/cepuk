/* Cepuk update banner.
 *
 * The server says which build it is running at GET /version; the page carries the build it was
 * served with in <meta name="cepuk-version">. When those two stop being the same, a new version
 * has been deployed and the visitor gets a small, unobtrusive bar offering to reload. The page
 * checks on load, on a timer and when the tab comes back to the front. It never reloads by
 * itself — the reload happens only when the owner presses the button, and that reload bypasses
 * the HTTP cache so the new build is actually fetched.
 */
(function () {
  "use strict";

  var VERSION_META = 'meta[name="cepuk-version"]';
  var ENDPOINT = "/version";
  var POLL_MS = 60000;
  // The new version already runs on the server, so the button only loads its page.
  var WORDS = {
    ru: ["Доступна новая версия", "Обновить"],
    de: ["Neue Version ist da", "Neu laden"],
    en: ["A new version is here", "Reload"]
  };
  var bannerShown = false;

  function words() {
    return WORDS[(document.documentElement.lang || "").slice(0, 2)] || WORDS.en;
  }

  function pageVersion() {
    var meta = document.querySelector(VERSION_META);
    return meta ? (meta.getAttribute("content") || "").trim() : "";
  }

  function reloadBypassingCache() {
    // Reachable only from the click. Drop any cached copies, then re-fetch the page under a URL
    // the browser has never seen so the HTTP cache cannot answer with the old document.
    var base = location.pathname + location.search;
    var url = location.origin + base + (base.indexOf("?") === -1 ? "?" : "&") + "_=" + Date.now();
    var done = function () { location.replace(url); };
    if (window.caches && window.caches.keys) {
      window.caches.keys().then(function (names) {
        return Promise.all(names.map(function (name) { return window.caches.delete(name); }));
      }).then(done, done);
    } else {
      done();
    }
  }

  function showBanner() {
    if (bannerShown) {
      return;
    }
    if (!document.body) {
      if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", showBanner);
      }
      return;
    }
    bannerShown = true;
    var bar = document.createElement("div");
    bar.id = "cepuk-update-banner";
    bar.setAttribute("role", "status");
    bar.style.cssText =
      "position:fixed;left:50%;bottom:16px;transform:translateX(-50%);" +
      "z-index:2147483000;display:flex;align-items:center;gap:12px;" +
      "padding:10px 14px;border-radius:12px;background:#0b1220;color:#e8eefc;" +
      "box-shadow:0 6px 24px rgba(0,0,0,.35);font:15px/1.2 system-ui,sans-serif;";
    var text = document.createElement("span");
    text.className = "cepuk-update-text";
    text.textContent = words()[0];
    var button = document.createElement("button");
    button.type = "button";
    button.className = "cepuk-update-button";
    button.textContent = words()[1];
    button.style.cssText =
      "cursor:pointer;border:0;border-radius:9px;padding:8px 14px;" +
      "background:#2f6fed;color:#ffffff;font:inherit;";
    button.addEventListener("click", reloadBypassingCache);
    bar.appendChild(text);
    bar.appendChild(button);
    document.body.appendChild(bar);
  }

  function evaluate(serverVersion) {
    if (!serverVersion) {
      return;
    }
    var mine = pageVersion();
    // A git hash has no ordering, so "different" is the honest test for "the server moved on".
    if (mine && serverVersion !== mine) {
      showBanner();
    }
  }

  function check() {
    if (!window.fetch) {
      return;
    }
    window.fetch(ENDPOINT, { cache: "no-store", headers: { accept: "application/json" } })
      .then(function (response) { return response.ok ? response.json() : null; })
      .then(function (data) { evaluate(data && data.version); })
      .then(null, function () { /* offline or an old server: say nothing, wait for the next poll */ });
  }

  function start() {
    check();
    window.setInterval(check, POLL_MS);
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) {
        check();
      }
    });
    window.addEventListener("focus", check);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
