// Stands at the top of a page that Cepuk made, when it is shown out of the talk. Such a page is shut off from Cepuk: it
// has no store of its own there. With its own secret it may do two things: have its data kept beside it, and start a
// program that lies beside it. GIVEN is put in by made_pages_runtime.py.
(() => {
  "use strict";
  const given = /*GIVEN*/null;
  const kept = new Map(Object.entries(given.kept).filter(([, one]) => one[0] !== null).map(([key, one]) => [key, one[0]]));
  const seen = Object.fromEntries(Object.entries(given.kept).map(([key, one]) => [key, one[1]]));
  const waiting = new Map();
  let sending = false, again = 0;

  const ask = async (what, body) => {
    // As plain text a browser sends it without asking first.
    const answer = await fetch(given.address + what, { method: "POST", body: JSON.stringify({ path: given.path, secret: given.secret, ...body }) });
    if (!answer.ok) throw new Error(String(answer.status));
    return answer.json();
  };

  let bar = null;
  function tell(kind, words, more = []) {
    if (!bar) {
      const place = document.createElement("div");
      place.style.cssText = "all:initial;position:fixed;left:0;right:0;bottom:0;z-index:2147483647";
      const inside = place.attachShadow({ mode: "open" });
      inside.innerHTML = `<style>
        div{box-sizing:border-box;display:flex;flex-wrap:wrap;gap:10px;align-items:center;font:16px/1.35 system-ui,sans-serif;
          background:#1d2126;color:#fff;padding:12px 14px calc(12px + env(safe-area-inset-bottom,0px));box-shadow:0 -4px 18px #0006}
        span{flex:1 1 180px;min-width:0;overflow-wrap:anywhere;white-space:pre-wrap;max-height:30vh;overflow:auto}
        a,button{font:inherit;font-weight:600;border:0;border-radius:10px;padding:11px 16px;background:#ffb347;color:#1d2126;text-decoration:none;cursor:pointer}
        .x{background:none;color:#fff;padding:11px 12px}</style><div role="status"></div>`;
      bar = { place, line: inside.querySelector("div"), kind: "" };
    }
    bar.kind = kind;
    const text = document.createElement("span");
    text.textContent = words;
    const close = document.createElement("button");
    close.className = "x";
    close.textContent = "✕";
    close.setAttribute("aria-label", given.words.close);
    close.onclick = () => untell(kind);
    bar.line.replaceChildren(text, ...more, close);
    (document.body || document.documentElement).append(bar.place);
    // The last lines of the page can be scrolled out from under it.
    document.documentElement.style.paddingBottom = bar.line.offsetHeight + "px";
  }
  function untell(kind) {
    if (!bar || bar.kind !== kind) return;
    bar.place.remove();
    document.documentElement.style.paddingBottom = "";
  }

  function changedElsewhere() {
    const anew = document.createElement("button");
    anew.textContent = given.words.anew;
    anew.onclick = () => { waiting.clear(); location.reload(); };
    tell("changed", given.words.changed, [anew]);
  }

  async function send() {
    if (sending || !waiting.size) return;
    sending = true;
    clearTimeout(again);
    const [key, value] = waiting.entries().next().value;
    try {
      const done = await ask("keep", { key, value, seen: seen[key] || 0 });
      if (done.ok) {
        seen[key] = done.seen;
        if (waiting.get(key) === value) waiting.delete(key);
        if (!waiting.size) untell("unsaved");
      } else {
        waiting.delete(key);
        if (done.why === "changed") changedElsewhere();
        else tell("full", given.words.full);
      }
      sending = false;
      send();
    } catch (error) {
      sending = false;
      tell("unsaved", given.words.unsaved);
      again = setTimeout(send, 5000);
    }
  }
  function keep(key, value) {
    if (value === null ? !kept.has(key) : kept.get(key) === value) return;
    value === null ? kept.delete(key) : kept.set(key, value);
    waiting.delete(key);
    waiting.set(key, value);
    send();
  }
  addEventListener("online", send);
  addEventListener("beforeunload", event => { if (waiting.size) event.preventDefault(); });
  document.addEventListener("visibilitychange", async () => {
    if (document.visibilityState !== "visible") return;
    if (waiting.size) return send();
    try {
      if (!(await ask("same", { seen })).same && !waiting.size) changedElsewhere();
    } catch (error) { /* it is told when something has to be kept */ }
  });

  function store(all, put) {
    const own = {
      getItem: key => all.has(String(key)) ? all.get(String(key)) : null,
      setItem: (key, value) => put(String(key), String(value)),
      removeItem: key => put(String(key), null),
      clear: () => [...all.keys()].forEach(key => put(key, null)),
      key: at => [...all.keys()][at] ?? null,
    };
    return new Proxy(own, {
      get: (_, name) => name === "length" ? all.size : name in own ? own[name] : all.get(String(name)),
      set: (_, name, value) => { put(String(name), String(value)); return true; },
      deleteProperty: (_, name) => { put(String(name), null); return true; },
      has: (_, name) => name in own || all.has(String(name)),
      ownKeys: () => [...all.keys()],
      getOwnPropertyDescriptor: (_, name) => all.has(String(name)) ? { value: all.get(String(name)), writable: true, enumerable: true, configurable: true } : undefined,
    });
  }
  const passing = new Map();
  const put = (name, value) => Object.defineProperty(window, name, { value, configurable: true });
  put("localStorage", store(kept, keep));
  put("sessionStorage", store(passing, (key, value) => value === null ? passing.delete(key) : passing.set(key, value)));

  // A page often puts up a link of its own to the file that came out, now and then under a name that it only guesses. It leads
  // to that file, and never away from what is typed in here.
  const made = new Map();
  let last = [];
  function lead(link) {
    const said = link.getAttribute("href") || "";
    if (/^([a-z][a-z0-9+.-]*:|\/|#|$)/i.test(said)) return true;
    let name = said;
    try { name = decodeURIComponent(said); } catch (error) { /* an address that is none */ }
    const file = link.hasAttribute("download") || /\.(?!html?$)[a-z0-9]{2,5}$/i.test(name);
    const address = made.get(name.replace(/^\.\//, "")) || made.get(link.download) || (file && last.length === 1 ? last[0].address : "");
    if (address) link.href = address;
    return Boolean(address) || !file;
  }
  addEventListener("click", event => {
    const link = event.target instanceof Element && event.target.closest("a[href]");
    if (link && !lead(link)) event.preventDefault();
  }, true);
  const press = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function () { if (this.isConnected || lead(this)) press.call(this); };

  // What a page has written out as JSON already is not written out twice.
  function written(data) {
    if (typeof data === "string") try { if (typeof JSON.parse(data) === "object") return data; } catch (error) { /* plain words */ }
    return JSON.stringify(data ?? null);
  }

  put("cepuk", Object.freeze({
    async run(program, data) {
      tell("run", given.words.wait);
      let done;
      try {
        done = await ask("run", { language: given.language, program: String(program), data: written(data) });
      } catch (error) {
        done = { ok: false, said: "", error: given.words.away, files: [] };
      }
      last = done.files;
      const links = done.files.map(file => {
        made.set(file.name, file.address);
        const link = document.createElement("a");
        link.href = file.address;
        link.download = file.name;
        link.textContent = given.words.download + " " + file.name;
        return link;
      });
      if (!done.ok) tell("run", given.words.failed + (done.error ? " " + done.error : ""));
      else if (links.length) tell("run", given.words.ready, links);
      else untell("run");
      return { ok: done.ok, said: done.said, error: done.error, message: done.error || done.said, file: done.files[0]?.name ?? "", files: done.files.map(file => file.name) };
    },
  }));
})();
