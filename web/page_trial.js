// A page that the workshop has written is tried out here before a person gets it: opened, filled in, its buttons pressed.
// There is no browser. This is a small stand-in for one, as far as such pages need it, and it runs in a closed room
// (page_trial_runtime.py). It must never blame a page for what is missing here: what it does not know makes `unsure`.
import * as std from "qjs:std";

const given = JSON.parse(std.loadFile("/work/given.json"));
const told = { errors: [], runs: [], alerts: [], pressed: [], starts: [], idle: [], deaf: [], opened: 0, last: 0, typed: 0, unsure: "", kept: {}, shown: [], read: "" };
const G = globalThis;
const NOW = Date.now();
let ahead = 0;  // milliseconds that the waiting of the page has made up
let doing = "";  // what is being done right now: "" while the page opens, else the button
const unsure = what => { told.unsure ||= String(what).slice(0, 200); };

// ---------------------------------------------------------------- what went wrong

// What of it is the page's fault is judged by page_trial_runtime.py.
function wrong(error) {
  if (error?.ours) return unsure(error.message);
  const what = error instanceof Error || error?.name ? `${error.name}: ${error.message}` : `thrown: ${error}`, line = +(/<evalScript>:(\d+)/.exec(error?.stack ?? "")?.[1] ?? 0);
  if (told.errors.length < 40 && !told.errors.some(one => one.what === what && one.at === doing)) told.errors.push({ at: doing, what, line, unread: /^\s*at <evalScript>:[\d:]+\s+at evalScript /.test(error?.stack ?? "") });
}
function guarded(work, self, ...more) {
  try {
    const back = work.apply(self, more);
    if (back && typeof back.then === "function") back.then(undefined, wrong);
    return back;
  } catch (error) { wrong(error); }
}
// Code of the page keeps its line of the file: so an error can be shown there.
const evaluated = (code, line) => std.evalScript("\n".repeat(Math.max(0, line - 1)) + code);

// ---------------------------------------------------------------- events

class Event {
  constructor(type, more = {}) { this.type = String(type); this.defaultPrevented = false; this.target = this.currentTarget = null; Object.assign(this, { bubbles: false, cancelable: false }, more); this.timeStamp = ahead; }
  preventDefault() { this.defaultPrevented = true; }
  stopPropagation() { this.stopped = true; }
  stopImmediatePropagation() { this.stopped = this.halted = true; }
  composedPath() { const way = []; for (let one = this.target; one; one = one.parentNode) way.push(one); return way; }
  get returnValue() { return !this.defaultPrevented; }
  set returnValue(value) { if (value === false) this.defaultPrevented = true; }
}
class CustomEvent extends Event { constructor(type, more = {}) { super(type, more); this.detail = more.detail ?? null; } }

class EventTarget {
  addEventListener(type, work, how) {
    if (!work) return;
    const all = (this._heard ??= {})[type] ??= [], capture = Boolean(how === true || how?.capture);
    if (!all.some(one => one.work === work && one.capture === capture)) all.push({ work, capture, once: Boolean(how?.once) });
  }
  removeEventListener(type, work, how) {
    const all = this._heard?.[type], capture = Boolean(how === true || how?.capture);
    if (all) this._heard[type] = all.filter(one => one.work !== work || one.capture !== capture);
  }
  _hear(event, capture) {
    event.currentTarget = this;
    for (const one of [...this._heard?.[event.type] ?? []]) {
      if (one.capture !== capture || event.halted) continue;
      if (one.once) this.removeEventListener(event.type, one.work, one.capture);
      typeof one.work === "function" ? guarded(one.work, this, event) : guarded(one.work.handleEvent, one.work, event);
    }
    if (!capture && !event.halted) {
      const own = this._on(event.type);
      if (own && guarded(own, this, event) === false) event.preventDefault();
    }
  }
  _on(type) { const own = this["on" + type]; return typeof own === "function" ? own : null; }
  dispatchEvent(event) {
    event.target = this;
    const way = [];
    for (let one = this.parentNode; one; one = one.parentNode) way.push(one);
    if (way.at(-1) === document && event.type !== "load") way.push(window);
    for (const one of [...way].reverse()) if (!event.stopped) one._hear(event, true);
    if (!event.stopped) this._hear(event, true);
    this._hear(event, false);
    if (event.bubbles) for (const one of way) if (!event.stopped) one._hear(event, false);
    return !event.defaultPrevented;
  }
}

// ---------------------------------------------------------------- the tree

// An element can be called by its id alone, as long as no script has a value of that name.
const byId = Object.create(Object.getPrototypeOf(G));
Object.setPrototypeOf(G, byId);

const EMPTY = new Set("area base br col embed hr img input link meta source track wbr".split(" "));
const RAW = new Set(["script", "style", "textarea", "title"]);
const NAMES = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: "\u00a0", euro: "€", copy: "©", times: "×", mdash: "—", ndash: "–", hellip: "…", laquo: "«", raquo: "»", middot: "·",
  bull: "•", rarr: "→", larr: "←", uarr: "↑", darr: "↓", deg: "°", plusmn: "±", sup2: "²", sup3: "³", frac12: "½", check: "✓", auml: "ä", ouml: "ö", uuml: "ü", Auml: "Ä", Ouml: "Ö", Uuml: "Ü", szlig: "ß" };
const plain = text => text.replace(/&(?:#x([\da-f]+)|#(\d+)|(\w+));/gi, (all, hex, number, name) => hex ? String.fromCodePoint(parseInt(hex, 16)) : number ? String.fromCodePoint(+number) : NAMES[name] ?? all);
const safe = text => String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const dashed = name => name.replace(/[A-Z]/g, one => "-" + one.toLowerCase());
const joined = name => name.replace(/-([a-z])/g, (_, one) => one.toUpperCase());

class Node extends EventTarget {
  constructor(kind) { super(); this.nodeType = kind; this.childNodes = []; this.parentNode = null; }
  get parentElement() { return this.parentNode?.nodeType === 1 ? this.parentNode : null; }
  get ownerDocument() { return document; }
  get firstChild() { return this.childNodes[0] ?? null; }
  get lastChild() { return this.childNodes.at(-1) ?? null; }
  _beside(step, elements) {
    const all = this.parentNode ? elements ? this.parentNode.children : this.parentNode.childNodes : [];
    return all[all.indexOf(this) + step] ?? null;
  }
  get nextSibling() { return this._beside(1); }
  get previousSibling() { return this._beside(-1); }
  get nextElementSibling() { return this._beside(1, true); }
  get previousElementSibling() { return this._beside(-1, true); }
  get isConnected() { let one = this; while (one.parentNode) one = one.parentNode; return one === document; }
  get children() { return this.childNodes.filter(one => one.nodeType === 1); }
  get firstElementChild() { return this.children[0] ?? null; }
  get lastElementChild() { return this.children.at(-1) ?? null; }
  get childElementCount() { return this.children.length; }
  hasChildNodes() { return this.childNodes.length > 0; }
  contains(other) { for (let one = other; one; one = one.parentNode) if (one === this) return true; return false; }
  insertBefore(node, before) {
    if (!(node instanceof Node)) throw new TypeError(`Failed to execute 'insertBefore' on 'Node': parameter 1 is not of type 'Node'.`);
    if (node.contains(this)) throw new TypeError("The new child element contains the parent.");
    for (const one of node.nodeType === 11 ? [...node.childNodes] : [node]) {
      one.remove();
      const at = before ? this.childNodes.indexOf(before) : -1;
      this.childNodes.splice(at < 0 ? this.childNodes.length : at, 0, one);
      one.parentNode = this;
      if (one.tagName === "SCRIPT" && !one._run && this.isConnected && !reading) runs(one, 1);
    }
    return node;
  }
  appendChild(node) {
    if (!(node instanceof Node)) throw new TypeError("Failed to execute 'appendChild' on 'Node': parameter 1 is not of type 'Node'.");
    return this.insertBefore(node, null);
  }
  removeChild(node) {
    if (node?.parentNode !== this) throw new TypeError("Failed to execute 'removeChild' on 'Node': the node to be removed is not a child of this node.");
    node.remove();
    return node;
  }
  replaceChild(node, old) { this.insertBefore(node, old); old.remove(); return old; }
  remove() { const all = this.parentNode?.childNodes; if (all) all.splice(all.indexOf(this), 1); this.parentNode = null; }
  append(...all) { for (const one of all) this.appendChild(one instanceof Node ? one : new Text(String(one))); }
  prepend(...all) { const first = this.firstChild; for (const one of all) this.insertBefore(one instanceof Node ? one : new Text(String(one)), first); }
  before(...all) { for (const one of all) this.parentNode?.insertBefore(one instanceof Node ? one : new Text(String(one)), this); }
  after(...all) { const next = this.nextSibling; for (const one of all) this.parentNode?.insertBefore(one instanceof Node ? one : new Text(String(one)), next); }
  replaceWith(...all) { this.before(...all); this.remove(); }
  replaceChildren(...all) { for (const one of [...this.childNodes]) one.remove(); this.append(...all); }
  get textContent() { return this.childNodes.filter(one => one.nodeType !== 8).map(one => one.textContent).join(""); }
  set textContent(words) { this.replaceChildren(...(words === null || words === "" ? [] : [new Text(String(words))])); }
  cloneNode(deep) { const copy = this._copy(); if (deep) for (const one of this.childNodes) copy.appendChild(one.cloneNode(true)); return copy; }
  _copy() { return new Node(this.nodeType); }
  *_all() { for (const one of this.children) { yield one; yield* one._all(); } }
  querySelectorAll(rule) { const fits = selected(rule); return listed([...this._all()].filter(one => fits(one, this))); }
  querySelector(rule) { const fits = selected(rule); for (const one of this._all()) if (fits(one, this)) return one; return null; }
  getElementsByTagName(name) { return listed([...this._all()].filter(one => name === "*" || one.localName === name.toLowerCase())); }
  getElementsByClassName(names) { return listed([...this._all()].filter(one => names.trim().split(/\s+/).every(name => one.classList.contains(name)))); }
  normalize() {}
}
class Text extends Node {
  constructor(words = "") { super(3); this.data = String(words); }
  get textContent() { return this.data; }
  set textContent(words) { this.data = String(words); }
  get nodeValue() { return this.data; }
  set nodeValue(words) { this.data = String(words); }
  get nodeName() { return "#text"; }
  _copy() { return new Text(this.data); }
}
class Comment extends Text { constructor(words) { super(words); this.nodeType = 8; } _copy() { return new Comment(this.data); } }
class DocumentFragment extends Node { constructor() { super(11); } _copy() { return new DocumentFragment(); } }

function listed(all) {
  all.item = at => all[at] ?? null;
  all.namedItem = name => all.find(one => one.id === name || one.getAttribute("name") === name) ?? null;
  return all;
}
const styled = element => {
  const own = Object.fromEntries((element.getAttribute("style") ?? "").split(";").filter(one => one.includes(":")).map(one => [joined(one.slice(0, one.indexOf(":")).trim()), one.slice(one.indexOf(":") + 1).trim()]));
  const write = () => element._attributes.set("style", Object.entries(own).map(([name, value]) => `${dashed(name)}: ${value};`).join(" "));
  return new Proxy(own, {
    get: (_, name) => name === "setProperty" ? (key, value) => { own[joined(key)] = String(value); write(); } : name === "removeProperty" ? key => { delete own[joined(key)]; write(); }
      : name === "getPropertyValue" ? key => own[joined(key)] ?? "" : name === "cssText" ? element.getAttribute("style") ?? "" : typeof name === "symbol" ? undefined : own[joined(name)] ?? "",
    set: (_, name, value) => {
      if (name === "cssText") { for (const key of Object.keys(own)) delete own[key]; element._attributes.set("style", String(value)); Object.assign(own, Object.fromEntries(String(value).split(";").filter(one => one.includes(":")).map(one => [joined(one.slice(0, one.indexOf(":")).trim()), one.slice(one.indexOf(":") + 1).trim()]))); return true; }
      if (value === "" || value === null) delete own[joined(name)]; else own[joined(name)] = String(value);
      write();
      return true;
    },
  });
};

class Element extends Node {
  constructor(name) { super(1); this.localName = name; this._attributes = new Map(); }
  get tagName() { return this.localName.toUpperCase(); }
  get nodeName() { return this.tagName; }
  _copy() { const copy = made(this.localName); for (const [name, value] of this._attributes) copy.setAttribute(name, value); return copy; }
  getAttribute(name) { return this._attributes.get(String(name).toLowerCase()) ?? null; }
  setAttribute(name, value) {
    name = String(name).toLowerCase();
    this._attributes.set(name, String(value));
    if (name === "style") delete this._style;
    if (name === "id" && value && !(value in G)) Object.defineProperty(byId, value, { get: () => document.getElementById(value) ?? undefined, configurable: true });
    if (name.startsWith("on")) this._handler(name.slice(2), String(value));
  }
  removeAttribute(name) { this._attributes.delete(String(name).toLowerCase()); if (name === "style") delete this._style; if (/^on/i.test(name)) this[name] = null; }
  hasAttribute(name) { return this._attributes.has(String(name).toLowerCase()); }
  toggleAttribute(name, force) { const on = force ?? !this.hasAttribute(name); on ? this.setAttribute(name, "") : this.removeAttribute(name); return on; }
  getAttributeNames() { return [...this._attributes.keys()]; }
  get attributes() { return listed([...this._attributes].map(([name, value]) => ({ name, value }))); }
  _handler(type, code) {
    let work = null;
    const line = this._line ?? 1;
    this["on" + type] = function (event) {
      try { work ??= evaluated(`(function (event) {${code}\n})`, line); } catch (error) { wrong(error); work = () => {}; }
      return work.call(this, event);
    };
  }
  get style() { return this._style ??= styled(this); }
  set style(text) { this.setAttribute("style", text); }
  get classList() {
    const own = () => (this.getAttribute("class") ?? "").split(/\s+/).filter(Boolean), write = all => this.setAttribute("class", [...new Set(all)].join(" "));
    return this._classes ??= {
      add: (...names) => write([...own(), ...names]), remove: (...names) => write(own().filter(one => !names.includes(one))), contains: name => own().includes(name),
      toggle: (name, force) => { const on = force ?? !own().includes(name); write(on ? [...own(), name] : own().filter(one => one !== name)); return on; },
      replace: (old, name) => write(own().map(one => one === old ? name : one)), item: at => own()[at] ?? null, forEach: work => own().forEach(work), [Symbol.iterator]: () => own()[Symbol.iterator](),
      get length() { return own().length; }, get value() { return own().join(" "); }, toString: () => own().join(" "),
    };
  }
  get dataset() {
    return this._data ??= new Proxy({}, {
      get: (_, name) => typeof name === "symbol" ? undefined : this.getAttribute("data-" + dashed(name)) ?? undefined,
      set: (_, name, value) => { this.setAttribute("data-" + dashed(name), value); return true; },
      has: (_, name) => this.hasAttribute("data-" + dashed(String(name))),
      deleteProperty: (_, name) => { this.removeAttribute("data-" + dashed(name)); return true; },
      ownKeys: () => [...this._attributes.keys()].filter(one => one.startsWith("data-")).map(one => joined(one.slice(5))),
      getOwnPropertyDescriptor: (_, name) => ({ value: this.getAttribute("data-" + dashed(name)), enumerable: true, configurable: true }),
    });
  }
  get innerHTML() { return this.childNodes.map(written).join(""); }
  set innerHTML(text) { this.replaceChildren(); reads(String(text), this); }
  get outerHTML() { return written(this); }
  set outerHTML(text) { const aside = made(this.parentNode?.localName ?? "div"); reads(String(text), aside); this.replaceWith(...aside.childNodes); }
  insertAdjacentHTML(where, text) {
    const aside = made(/begin|end/.test(where) && /before|after/.test(where) && where.toLowerCase() !== "beforebegin" && where.toLowerCase() !== "afterend" ? this.localName : this.parentNode?.localName ?? "div");
    reads(String(text), aside);
    this.insertAdjacent(where, ...aside.childNodes);
  }
  insertAdjacent(where, ...all) { ({ beforebegin: () => this.before(...all), afterbegin: () => this.prepend(...all), beforeend: () => this.append(...all), afterend: () => this.after(...all) })[where.toLowerCase()](); }
  insertAdjacentElement(where, element) { this.insertAdjacent(where, element); return element; }
  insertAdjacentText(where, words) { this.insertAdjacent(where, new Text(words)); }
  get innerText() { return this.textContent; }
  set innerText(words) { this.textContent = words; }
  matches(rule) { return selected(rule)(this, document); }
  closest(rule) { const fits = selected(rule); for (let one = this; one?.nodeType === 1; one = one.parentNode) if (fits(one, document)) return one; return null; }
  focus() { document.activeElement = this; }
  blur() {}
  click() { press(this); }
  scrollIntoView() {} scrollTo() {} scrollBy() {} animate() { return { finished: Promise.resolve(), cancel() {}, play() {}, pause() {} }; } setPointerCapture() {} releasePointerCapture() {}
  requestFullscreen() { return Promise.resolve(); }
  getBoundingClientRect() { return { x: 0, y: 0, top: 0, left: 0, right: 300, bottom: 40, width: 300, height: 40 }; }
  getClientRects() { return [this.getBoundingClientRect()]; }
}
for (const [name, size] of Object.entries({ offsetWidth: 300, offsetHeight: 40, clientWidth: 300, clientHeight: 40, scrollWidth: 300, scrollHeight: 40, offsetTop: 0, offsetLeft: 0 })) Object.defineProperty(Element.prototype, name, { get: () => size });
Object.defineProperty(Element.prototype, "offsetParent", { get() { return this.parentElement; } });
for (const [name, attribute] of Object.entries({ id: "id", className: "class", title: "title", name: "name", placeholder: "placeholder", href: "href", src: "src", alt: "alt", htmlFor: "for", lang: "lang", dir: "dir",
  min: "min", max: "max", step: "step", pattern: "pattern", inputMode: "inputmode", download: "download", target: "target", rel: "rel", action: "action", method: "method", label: "label", autocomplete: "autocomplete" })) {
  Object.defineProperty(Element.prototype, name, { get() { return this.getAttribute(attribute) ?? ""; }, set(value) { this.setAttribute(attribute, value); } });
}
for (const name of ["disabled", "hidden", "required", "readOnly", "multiple", "autofocus", "open", "noValidate"]) {
  Object.defineProperty(Element.prototype, name, { get() { return this.hasAttribute(name); }, set(value) { this.toggleAttribute(name, Boolean(value)); } });
}
for (const [name, start] of Object.entries({ tabIndex: 0, colSpan: 1, rowSpan: 1, maxLength: -1 })) {
  Object.defineProperty(Element.prototype, name, { get() { return +(this.getAttribute(name) ?? start); }, set(value) { this.setAttribute(name, value); } });
}
Object.defineProperty(Element.prototype, "contentEditable", { get() { return this.getAttribute("contenteditable") ?? "inherit"; }, set(value) { this.setAttribute("contenteditable", value); } });

const dayOf = (year, month) => new RealDate(RealDate.UTC(year, month - 1, 1)).getUTCDay();
const FORMS = {  // what a field of this kind takes; anything else leaves it empty, as in a browser
  number: text => /^-?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(text), range: text => /^-?\d+(\.\d+)?$/.test(text), date: text => /^\d{4}-\d\d-\d\d$/.test(text) && !isNaN(Date.parse(text)),
  time: text => /^\d\d:\d\d(:\d\d(\.\d+)?)?$/.test(text), month: text => /^\d{4}-\d\d$/.test(text), week: text => /^\d{4}-W\d\d$/.test(text), "datetime-local": text => /^\d{4}-\d\d-\d\d[T ]\d\d:\d\d/.test(text),
};
class Field extends Element {
  get type() { return this.localName === "input" ? (this.getAttribute("type") ?? "text").toLowerCase() : this.localName === "button" ? (this.getAttribute("type") ?? "submit").toLowerCase() : this.localName === "select" ? this.multiple ? "select-multiple" : "select-one" : this.localName; }
  set type(value) { this.setAttribute("type", value); }
  get form() { const id = this.getAttribute("form"); return id ? document.getElementById(id) : this.closest("form"); }
  get labels() { return listed([...document._all()].filter(one => one.localName === "label" && (this.id && one.htmlFor === this.id || one.contains(this)))); }
  get defaultValue() { return this.localName === "textarea" ? this.textContent : this.getAttribute("value") ?? ""; }
  set defaultValue(value) { this.setAttribute("value", value); }
  get value() {
    if (["checkbox", "radio"].includes(this.type)) return this.getAttribute("value") ?? "on";
    const own = this._value ?? this.defaultValue;
    return this.type === "range" && !own ? String(((+this.min || 0) + (+this.max || 100)) / 2) : FORMS[this.type] && !FORMS[this.type](own) ? "" : own;
  }
  set value(value) {
    value = value === null ? "" : String(value);
    if (["checkbox", "radio", "button", "submit", "reset"].includes(this.type)) this.setAttribute("value", value);
    else this._value = FORMS[this.type] && !FORMS[this.type](value) ? "" : this.localName === "input" ? value.replace(/[\r\n]/g, "") : value;
  }
  get checked() { return this._checked ?? this.hasAttribute("checked"); }
  set checked(value) {
    this._checked = Boolean(value);
    if (value && this.type === "radio" && this.name) for (const one of document.querySelectorAll("input")) if (one !== this && one.type === "radio" && one.name === this.name && one.form === this.form) one._checked = false;
  }
  get defaultChecked() { return this.hasAttribute("checked"); }
  get valueAsNumber() { return ["date", "month"].includes(this.type) ? Date.parse(this.value) : this.value === "" ? NaN : Number(this.value); }
  set valueAsNumber(value) { this.value = this.type === "date" ? new RealDate(value).toISOString().slice(0, 10) : value; }
  get valueAsDate() { return this.value ? new G.Date(this.value) : null; }
  set valueAsDate(value) { this.value = value ? value.toISOString().slice(0, 10) : ""; }
  get files() { return this.type === "file" ? listed([]) : null; }
  get list() { return document.getElementById(this.getAttribute("list") ?? ""); }
  get validity() {
    const value = this.value, number = ["number", "range"].includes(this.type), low = this.getAttribute("min"), high = this.getAttribute("max"), step = this.getAttribute("step");
    const off = number && value !== "" && step !== "any" ? (Number(value) - (Number(low) || 0)) / (Number(step) || 1) : 0;
    const flaws = {
      valueMissing: this.required && (this.type === "checkbox" ? !this.checked : this.type === "radio" ? ![...document.querySelectorAll("input")].some(one => one.type === "radio" && one.name === this.name && one.checked) : value === ""),
      rangeUnderflow: value !== "" && Boolean(low) && (number ? Number(value) < Number(low) : FORMS[this.type] ? value < low : false),
      rangeOverflow: value !== "" && Boolean(high) && (number ? Number(value) > Number(high) : FORMS[this.type] ? value > high : false),
      stepMismatch: Math.abs(off - Math.round(off)) > 1e-6, typeMismatch: this.type === "email" && value !== "" && !/^\S+@\S+$/.test(value), customError: Boolean(this._custom),
      patternMismatch: value !== "" && Boolean(this.pattern) && !new RegExp(`^(?:${this.pattern})$`, "u").test(value),
    };
    return { ...flaws, valid: !Object.values(flaws).some(Boolean) };
  }
  get willValidate() { return !this.disabled; }
  get validationMessage() { return this.validity.valid ? "" : this._custom || "Please fill in this field."; }
  checkValidity() { const fine = this.disabled || this.validity.valid; if (!fine) this.dispatchEvent(new Event("invalid")); return fine; }
  reportValidity() { return this.checkValidity(); }
  setCustomValidity(words) { this._custom = String(words); }
  select() {} setSelectionRange() {} setRangeText() {} showPicker() {}
  stepUp(by = 1) { this.value = String((Number(this.value) || 0) + by * (Number(this.step) || 1)); }
  stepDown(by = 1) { this.stepUp(-by); }
}
class Select extends Field {
  get options() { const all = listed([...this._all()].filter(one => one.localName === "option")); all.add = one => this.appendChild(one); all.remove = at => all[at]?.remove(); return all; }
  get length() { return this.options.length; }
  add(option, before) { this.insertBefore(option, typeof before === "number" ? this.options[before] : before ?? null); }
  remove(at) { at === undefined ? super.remove() : this.options[at]?.remove(); }
  get selectedIndex() { const all = this.options, own = all.findLastIndex(one => one._chosen ?? one.hasAttribute("selected")); return own >= 0 ? own : this._none || this.multiple ? -1 : all.findIndex(one => !one.disabled); }
  set selectedIndex(at) { this.options.forEach((one, own) => { one._chosen = own === at; }); this._none = at < 0; }
  get selectedOptions() { return this.multiple ? listed(this.options.filter(one => one.selected)) : listed(this.options.filter((_, at) => at === this.selectedIndex)); }
  get value() { return this.options[this.selectedIndex]?.value ?? ""; }
  set value(value) { this.selectedIndex = this.options.findIndex(one => one.value === String(value)); }
}
class Option extends Element {
  get value() { return this.getAttribute("value") ?? this.text; }
  set value(value) { this.setAttribute("value", value); }
  get text() { return this.textContent.trim().replace(/\s+/g, " "); }
  set text(words) { this.textContent = words; }
  get selected() { const own = this.closest("select"); return own && !own.multiple ? own.options[own.selectedIndex] === this : this._chosen ?? this.hasAttribute("selected"); }
  set selected(value) { const own = this.closest("select"); if (value && own && !own.multiple) own.selectedIndex = own.options.indexOf(this); else this._chosen = Boolean(value); }
  get index() { return this.closest("select")?.options.indexOf(this) ?? 0; }
}
class Form extends Element {
  get elements() {
    const all = listed([...document._all()].filter(one => (one instanceof Field || one.localName === "fieldset") && one.form !== null && (one.form === this || one.closest("form") === this)));
    for (const one of all) for (const name of [one.id, one.getAttribute("name")]) if (name && !(name in all)) all[name] = one;
    return all;
  }
  get length() { return this.elements.length; }
  checkValidity() { return this.elements.filter(one => one instanceof Field).every(one => one.checkValidity()); }
  reportValidity() { return this.checkValidity(); }
  submit() {}
  requestSubmit() { if (this.noValidate || this.checkValidity()) this.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); }
  reset() {
    if (!this.dispatchEvent(new Event("reset", { bubbles: true, cancelable: true }))) return;
    for (const one of this.elements) { delete one._value; delete one._checked; delete one._none; if (one instanceof Select) for (const option of one.options) delete option._chosen; }
  }
}
class Table extends Element {
  get tBodies() { return listed(this.children.filter(one => one.localName === "tbody")); }
  get tHead() { return this.children.find(one => one.localName === "thead") ?? null; }
  get tFoot() { return this.children.find(one => one.localName === "tfoot") ?? null; }
  get rows() { return listed([...this._all()].filter(one => one.localName === "tr" && (one.parentNode === this || one.parentNode.parentNode === this))); }
  get cells() { return listed(this.children.filter(one => ["td", "th"].includes(one.localName))); }
  get rowIndex() { return this.closest("table")?.rows.indexOf(this) ?? -1; }
  get sectionRowIndex() { return this.parentNode.children.indexOf(this); }
  get cellIndex() { return this.parentNode?.children.indexOf(this) ?? -1; }
  createTBody() { return this.appendChild(made("tbody")); }
  createTHead() { return this.tHead ?? this.insertBefore(made("thead"), this.firstChild); }
  insertRow(at = -1) {
    const row = made("tr"), all = this.rows, home = this.localName !== "table" ? this : (at >= 0 && all[at] ? all[at] : all.at(-1))?.parentNode ?? this.tBodies.at(-1) ?? this.createTBody();
    return home.insertBefore(row, at >= 0 ? all[at] ?? null : null);
  }
  insertCell(at = -1) { return this.insertBefore(made("td"), at >= 0 ? this.cells[at] ?? null : null); }
  deleteRow(at) { this.rows.at(at)?.remove(); }
  deleteCell(at) { this.cells.at(at)?.remove(); }
}
class Script extends Element { get text() { return this.textContent; } set text(words) { this.textContent = words; } }
class Template extends Element { get content() { return this._content ??= new DocumentFragment(); } get innerHTML() { return this.content.childNodes.map(written).join(""); } set innerHTML(text) { this.content.replaceChildren(); reads(String(text), this); } }
class Dialog extends Element { show() { this.open = true; } showModal() { this.open = true; } close(value = "") { this.returnValue = value; this.open = false; this.dispatchEvent(new Event("close")); } }
class Canvas extends Element { getContext() { return anything; } toDataURL() { return "data:image/png;base64,"; } toBlob(work) { setTimeout(() => work(new Blob([]))); } }
class Player extends Element { play() { return Promise.resolve(); } pause() {} load() {} canPlayType() { return "probably"; } }

const KINDS = { input: Field, textarea: Field, button: Field, output: Field, select: Select, option: Option, form: Form, table: Table, tbody: Table, thead: Table, tfoot: Table, tr: Table, td: Table, th: Table,
  script: Script, template: Template, dialog: Dialog, canvas: Canvas, audio: Player, video: Player };
const made = name => new (Object.hasOwn(KINDS, name) ? KINDS[name] : Element)(name);

function written(node) {
  if (node.nodeType === 3) return node.parentNode && ["script", "style"].includes(node.parentNode.localName) ? node.data : safe(node.data);
  if (node.nodeType !== 1) return node.nodeType === 8 ? `<!--${node.data}-->` : node.childNodes.map(written).join("");
  const own = [...node._attributes].map(([name, value]) => ` ${name}="${safe(value).replace(/"/g, "&quot;")}"`).join("");
  return `<${node.localName}${own}>` + (EMPTY.has(node.localName) ? "" : `${node.innerHTML}</${node.localName}>`);
}

// ---------------------------------------------------------------- reading HTML

let reading = false;  // the page itself: its scripts run as soon as they stand there
const later = [];
const CLOSES = { li: ["li"], option: ["option"], optgroup: ["option", "optgroup"], tr: ["tr", "td", "th"], td: ["td", "th"], th: ["td", "th"], tbody: ["tr", "td", "th", "thead", "tbody"], tfoot: ["tr", "td", "th", "tbody", "thead"], thead: ["tr"], dt: ["dt", "dd"], dd: ["dt", "dd"] };
const ENDS_P = new Set("address article aside blockquote details div dl fieldset footer form h1 h2 h3 h4 h5 h6 header hr main nav ol p pre section table ul".split(" "));
const HOLDS = new Set(["table", "ul", "ol", "select", "dl", "td", "th", "template"]);

function reads(text, into) {
  const page = into === document, tag = /<!--([\s\S]*?)(?:-->|$)|<![^>]*>|<\/([a-z][^\s>/]*)[^>]*>|<([a-z][^\s>/]*)((?:\s+|\/(?!>)|[^\s"'>/=]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'>]*))?)*)\s*\/?>/gi;
  let at = 0, line = 1, counted = 0;
  const root = page ? document.head : into instanceof Template ? into.content : into, open = [root];
  const lineAt = where => { for (; counted < where; counted++) if (text[counted] === "\n") line++; return line; };
  const top = () => open.at(-1);
  const body = () => { if (page && open[0] === document.head) { open.length = 0; open.push(document.body); } };
  const words = piece => {
    if (!piece) return;
    if (piece.trim()) body();
    else if (["table", "tbody", "thead", "tr", "select"].includes(top().localName) || top() === document.head) return;
    top().appendChild(new Text(plain(piece)));
  };
  for (let found; (found = tag.exec(text)); at = tag.lastIndex) {
    words(text.slice(at, found.index));
    const [all, remark, end, begin, more] = found;
    if (remark !== undefined) { top().appendChild(new Comment(remark)); continue; }
    if (end) {
      const name = end.toLowerCase();
      for (let own = open.length - 1; own > 0; own--) if (open[own].localName === name) { open.length = own; break; } else if (["td", "th", "table"].includes(open[own].localName) && !["table", "tr", "tbody", "thead"].includes(name)) break;
      continue;
    }
    if (!begin) continue;
    const name = begin.toLowerCase(), known = page && { html: document.documentElement, head: document.head, body: document.body }[name];
    if (name === "body") body();
    if (page && !known && !["meta", "title", "style", "script", "link", "base", "noscript", "template"].includes(name)) body();
    const element = known || made(name);
    element._line = page ? lineAt(found.index) : 1;
    for (const [, key, , double, single, bare] of (more ?? "").matchAll(/([^\s"'>/=]+)(\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]*)))?/g)) {
      if (!element.hasAttribute(key)) element.setAttribute(key, plain(double ?? single ?? bare ?? ""));
    }
    if (known) continue;
    for (const closes = ENDS_P.has(name) ? ["p"] : CLOSES[name] ?? []; closes.length;) {  // some tags end those before them
      let own = open.length - 1;
      while (own > 0 && !closes.includes(open[own].localName) && !(HOLDS.has(open[own].localName) && !["td", "th"].includes(open[own].localName))) own--;
      if (own <= 0 || !closes.includes(open[own].localName)) break;
      open.length = own;
    }
    if (name === "tr" && top().localName === "table") open.push(top().appendChild(made("tbody")));
    (top() instanceof Template && top() !== root ? top().content : top()).appendChild(element);
    if (RAW.has(name)) {
      const stop = new RegExp(`</${name}\\s*>`, "gi");
      stop.lastIndex = tag.lastIndex;
      const over = stop.exec(text), inside = text.slice(tag.lastIndex, over?.index ?? text.length);
      if (inside) element.appendChild(new Text(["script", "style"].includes(name) ? inside : plain(inside.replace(/^\r?\n/, ""))));
      const from = page ? lineAt(tag.lastIndex) : 1;
      tag.lastIndex = over ? stop.lastIndex : text.length;
      if (name === "script" && page) element.type === "module" || element.getAttribute("type") === "module" ? later.push([element, from]) : runs(element, from);
      else if (name === "script") element._run = true;  // one that came in with innerHTML never runs
    } else if (!EMPTY.has(name)) open.push(element);
  }
  words(text.slice(at));
}
function runs(script, line) {
  script._run = true;
  const kind = (script.getAttribute("type") ?? "").toLowerCase(), code = script.textContent;
  if (kind && !/^(module|(text|application)\/(x-)?(java|ecma)script)$/.test(kind)) return;
  if (script.hasAttribute("src")) return unsure(`loads ${script.src}`);
  if (kind === "module" && /^\s*(import|export)\b/m.test(code)) return unsure("import");
  document.currentScript = script;
  if (kind === "module") guarded(() => evaluated(`(async () => { "use strict"; ${code}\n})()`, line));
  else guarded(() => { evaluated(code, line); });
  document.currentScript = null;
}

// ---------------------------------------------------------------- selectors

const SELECTORS = new Map();
const ours = words => Object.assign(new Error(words), { ours: true });

function split(text, by) {
  const parts = [""];
  let depth = 0, quote = "";
  for (const one of text) {
    if (quote) { if (one === quote) quote = ""; } else if (one === '"' || one === "'") quote = one; else if ("([".includes(one)) depth++; else if (")]".includes(one)) depth--;
    if (one === by && !depth && !quote) parts.push(""); else parts[parts.length - 1] += one;
  }
  return parts;
}
const nth = (rule, at) => {
  const [, a, b] = /^([-+]?\d*n)?\s*([-+]?\s*\d+)?$/.exec({ odd: "2n+1", even: "2n" }[rule.trim()] ?? rule.trim()) ?? [];
  const step = a === undefined ? 0 : /^[-+]?n$/.test(a) ? parseInt(a.replace("n", "1")) : parseInt(a), from = parseInt((b ?? "0").replace(/\s/g, ""));
  return step ? (at - from) / step >= 0 && Number.isInteger((at - from) / step) : at === from;
};
const STATES = {
  checked: one => Boolean(one.checked ?? one.selected), disabled: one => one.disabled, enabled: one => one instanceof Field && !one.disabled, required: one => one.required, empty: one => !one.childNodes.length,
  "first-child": one => !one.previousElementSibling, "last-child": one => !one.nextElementSibling, "only-child": one => one.parentNode?.children.length === 1, root: one => one === document.documentElement,
  "first-of-type": one => one.parentNode?.children.find(other => other.localName === one.localName) === one, "last-of-type": one => one.parentNode?.children.findLast(other => other.localName === one.localName) === one,
  focus: one => document.activeElement === one, hover: () => false, active: () => false, visited: () => false, "focus-visible": () => false, "focus-within": () => false, invalid: one => one instanceof Field && !one.validity.valid,
  valid: one => one instanceof Field && one.validity.valid, link: one => one.localName === "a", "placeholder-shown": one => one instanceof Field && one.value === "", target: () => false,
  not: (one, rule, home) => !selected(rule)(one, home), is: (one, rule, home) => selected(rule)(one, home), where: (one, rule, home) => selected(rule)(one, home), has: (one, rule) => Boolean(one.querySelector(rule.replace(/^\s*>\s*/, ""))),
  "nth-child": (one, rule) => nth(rule, one.parentNode.children.indexOf(one) + 1), "nth-last-child": (one, rule) => nth(rule, one.parentNode.children.length - one.parentNode.children.indexOf(one)),
  "nth-of-type": (one, rule) => nth(rule, one.parentNode.children.filter(other => other.localName === one.localName).indexOf(one) + 1),
};
function simple(text) {
  const tests = [], part = /^(?:(\*|[\w-]+)|#((?:[\w-]|[^\x00-\x7f]|\\.)+)|\.((?:[\w-]|[^\x00-\x7f]|\\.)+)|\[\s*([\w-]+)\s*(?:([~|^$*]?=)\s*("[^"]*"|'[^']*'|[^\]\s]+)\s*(i)?\s*)?\]|(::?)([\w-]+)(?:\(((?:[^()]|\([^()]*\))*)\))?)/;
  for (let found; text; text = text.slice(found[0].length)) {
    found = part.exec(text);
    if (!found) throw ours(`selector ${text}`);
    const [, tag, id, name, key, how, quoted, , colons, state, rule] = found, value = quoted?.replace(/^(["'])(.*)\1$/, "$2");
    if (tag) tests.push(one => tag === "*" || one.localName === tag.toLowerCase());
    else if (id) tests.push(one => one.id === id.replace(/\\/g, ""));
    else if (name) tests.push(one => one.classList.contains(name.replace(/\\/g, "")));
    else if (key) tests.push(one => { const own = one.getAttribute(key); return own !== null && (!how || ({ "=": own === value, "~=": own.split(/\s+/).includes(value), "|=": own === value || own.startsWith(value + "-"), "^=": own.startsWith(value), "$=": own.endsWith(value), "*=": own.includes(value) })[how]); });
    else if (state === "scope") tests.push((one, home) => one === home);
    else if (colons === "::" || !Object.hasOwn(STATES, state)) throw ours(`selector :${state}`);
    else tests.push((one, home) => STATES[state](one, rule, home));
  }
  return (one, home) => tests.every(test => test(one, home));
}
function selected(rule) {
  rule = String(rule).trim();
  if (!rule) throw new SyntaxError("Failed to execute 'querySelector': The provided selector is empty.");
  let ready = SELECTORS.get(rule);
  if (ready) return ready;
  const ways = split(rule, ",").map(way => {
    const steps = [];
    let how = "";
    for (const piece of split(way.trim().replace(/\s*([>+~])\s*(?![=\]])/g, " $1 "), " ").filter(Boolean)) if (/^[>+~]$/.test(piece)) how = piece; else { steps.push([how || " ", simple(piece)]); how = ""; }
    return steps;
  });
  const fits = (one, steps, at, home) => {
    if (!steps[at][1](one, home)) return false;
    const how = steps[at][0];
    if (!at) return how === " " || (how === ">" && one.parentNode === home);
    if (how === ">") return one.parentNode?.nodeType === 1 && fits(one.parentNode, steps, at - 1, home);
    if (how === "+") return Boolean(one.previousElementSibling) && fits(one.previousElementSibling, steps, at - 1, home);
    for (let other = how === "~" ? one.previousElementSibling : one.parentNode; other?.nodeType === 1; other = how === "~" ? other.previousElementSibling : other.parentNode) if (fits(other, steps, at - 1, home)) return true;
    return false;
  };
  ready = (one, home) => ways.some(steps => fits(one, steps, steps.length - 1, home));
  SELECTORS.set(rule, ready);
  return ready;
}

// ---------------------------------------------------------------- time

const RealDate = Date;
G.Date = class Date extends RealDate {
  constructor(...all) { all.length ? super(...all) : super(NOW + ahead); }
  static now() { return NOW + ahead; }
};
let clocks = [], number = 0;
G.setTimeout = (work, wait = 0, ...more) => { clocks.push({ id: ++number, at: ahead + Math.max(1, +wait || 0), work, more }); return number; };
G.setInterval = (work, wait = 0, ...more) => { clocks.push({ id: ++number, at: ahead + Math.max(4, +wait || 0), work, more, every: Math.max(4, +wait || 0) }); return number; };
G.clearTimeout = G.clearInterval = G.cancelAnimationFrame = G.cancelIdleCallback = id => { clocks = clocks.filter(one => one.id !== id); };
G.requestAnimationFrame = work => G.setTimeout(() => work(ahead), 16);
G.requestIdleCallback = work => G.setTimeout(() => work({ didTimeout: false, timeRemaining: () => 10 }), 1);
const breathe = async () => { for (let i = 0; i < 40; i++) await null; };
async function wait(long) {
  const end = ahead + long;
  await breathe();
  for (let count = 0; count < 300; count++) {
    const next = clocks.filter(one => one.at <= end).sort((a, b) => a.at - b.at || a.id - b.id)[0];
    if (!next) break;
    ahead = Math.max(ahead, next.at);
    if (next.every) next.at += next.every; else clocks = clocks.filter(one => one !== next);
    if (typeof next.work === "function") guarded(next.work, window, ...next.more); else guarded(() => evaluated(String(next.work), 1));
    await breathe();
  }
  ahead = Math.max(ahead, end);
}

// ---------------------------------------------------------------- how numbers and dates are written

const HOME = { ru: "ru-RU", de: "de-DE", en: "en-US" }[given.language] ?? "en-US";
const placeOf = where => { const own = String((Array.isArray(where) ? where[0] : where) ?? HOME); return { tongue: own.slice(0, 2).toLowerCase(), own }; };
const MONEY = { EUR: "€", USD: "$", RUB: "₽", GBP: "£", UAH: "₴", CHF: "CHF" };
function numeral(value, where, how = {}) {
  const { tongue } = placeOf(where), money = how.style === "currency", percent = how.style === "percent";
  const least = how.minimumFractionDigits ?? (money ? 2 : 0), most = Math.max(least, how.maximumFractionDigits ?? (money ? 2 : percent ? 0 : 3));
  value = Number(value) * (percent ? 100 : 1);
  if (!Number.isFinite(value)) return Number.isNaN(value) ? tongue === "ru" ? "не число" : "NaN" : value < 0 ? "-∞" : "∞";
  let [whole, rest = ""] = Math.abs(value).toFixed(Math.min(most, 20)).split(".");
  while (rest.length > least && rest.endsWith("0")) rest = rest.slice(0, -1);
  whole = whole.padStart(how.minimumIntegerDigits ?? 1, "0");
  if (how.useGrouping !== false) whole = whole.replace(/\B(?=(\d{3})+$)/g, tongue === "en" ? "," : tongue === "de" ? "." : "\u00a0");
  const text = whole + (rest ? (tongue === "en" ? "." : ",") + rest : ""), sign = value < 0 && /[1-9]/.test(text) ? "-" : "", unit = MONEY[how.currency] ?? how.currency;
  return money ? tongue === "en" ? `${sign}${unit}${text}` : `${sign}${text}\u00a0${unit}` : sign + text + (percent ? tongue === "en" ? "%" : "\u00a0%" : "");
}
const MONTHS = { en: "January February March April May June July August September October November December", de: "Januar Februar März April Mai Juni Juli August September Oktober November Dezember", ru: "января февраля марта апреля мая июня июля августа сентября октября ноября декабря" };
const DAYS = { en: "Sunday Monday Tuesday Wednesday Thursday Friday Saturday", de: "Sonntag Montag Dienstag Mittwoch Donnerstag Freitag Samstag", ru: "воскресенье понедельник вторник среда четверг пятница суббота" };
function moment(date, where, how = {}, parts = "date") {
  if (isNaN(date)) return "Invalid Date";
  const { tongue, own } = placeOf(where), two = value => String(value).padStart(2, "0"), words = DAYS[tongue] ? tongue : "en";
  const day = how.day || how.month || how.year || how.weekday || how.dateStyle, hour = how.hour || how.minute || how.second || how.timeStyle, said = [];
  if (day || (!hour && parts !== "time")) {
    const any = how.day || how.month || how.year, all = !any && !how.weekday || how.dateStyle, wide = how.day === "2-digit" || tongue === "ru" || own === "en-GB" || (how.dateStyle && how.dateStyle !== "long");
    const d = all || how.day ? wide ? two(date.getDate()) : String(date.getDate()) : "", y = all || how.year ? how.year === "2-digit" || how.dateStyle === "short" ? two(date.getFullYear() % 100) : String(date.getFullYear()) : "";
    const long = ["long", "short", "narrow"].includes(how.month) || ["long", "full", "medium"].includes(how.dateStyle);
    const m = all || how.month ? long ? MONTHS[words].split(" ")[date.getMonth()].slice(0, how.month === "short" || how.dateStyle === "medium" ? 3 : 20) : how.month === "2-digit" || tongue === "ru" || own === "en-GB" ? two(date.getMonth() + 1) : String(date.getMonth() + 1) : "";
    const w = how.weekday || how.dateStyle === "full" ? DAYS[words].split(" ")[date.getDay()].slice(0, how.weekday === "short" ? tongue === "en" ? 3 : 2 : 20) : "";
    const date_ = long ? tongue === "en" && own !== "en-GB" ? [m, d].filter(Boolean).join(" ") + (y ? `, ${y}` : "") : [d && tongue === "de" ? d + "." : d, m, y].filter(Boolean).join(" ")
      : tongue === "en" ? (own === "en-GB" ? [d, m, y] : [m, d, y]).filter(Boolean).join("/") : [d, m, y].filter(Boolean).join(".");
    said.push([w, date_].filter(Boolean).join(", "));
  }
  if (hour || (!day && parts !== "date")) {
    const twelve = how.hour12 ?? (tongue === "en" && own !== "en-GB"), h = twelve ? date.getHours() % 12 || 12 : date.getHours(), short = how.timeStyle === "short" || (hour && !how.timeStyle && !how.second);
    said.push([twelve && how.hour !== "2-digit" ? h : two(h), two(date.getMinutes()), ...(short ? [] : [two(date.getSeconds())])].join(":") + (twelve ? date.getHours() < 12 ? " AM" : " PM" : ""));
  }
  return said.join(", ");
}
Number.prototype.toLocaleString = function (where, how) { return numeral(this, where, how); };
RealDate.prototype.toLocaleDateString = function (where, how) { return moment(this, where, how, "date"); };
RealDate.prototype.toLocaleTimeString = function (where, how) { return moment(this, where, how, "time"); };
RealDate.prototype.toLocaleString = function (where, how) { return moment(this, where, how, "both"); };
class Told { constructor(where, how = {}) { this.where = where; this.how = how; this.format = this.format.bind(this); } resolvedOptions() { return { locale: placeOf(this.where).own, timeZone: "UTC", ...this.how }; } }
const callable = kind => new Proxy(kind, { apply: (_, __, all) => new kind(...all) });
G.Intl = {
  NumberFormat: callable(class NumberFormat extends Told { format(value) { return numeral(value, this.where, this.how); } }),
  DateTimeFormat: callable(class DateTimeFormat extends Told { format(date = new G.Date()) { return moment(new RealDate(date), this.where, this.how, "date"); } }),
  Collator: callable(class Collator extends Told { compare(a, b) { return String(a).localeCompare(String(b)); } format() {} }),
};

// ---------------------------------------------------------------- the page around it

const nothing = () => {};
const anything = new Proxy(function () {}, {  // sound, drawing and the like: takes whatever comes
  get: (_, name) => name === Symbol.toPrimitive ? () => 0 : name === "then" ? undefined : name === Symbol.iterator ? undefined : name === "state" ? "running" : ["width", "currentTime", "length"].includes(name) ? 0 : anything,
  set: () => true, apply: () => anything, construct: () => anything,
});
const store = kept => new Proxy({
  getItem: key => kept.has(String(key)) ? kept.get(String(key)) : null, setItem: (key, value) => { kept.set(String(key), String(value)); }, removeItem: key => { kept.delete(String(key)); }, clear: () => kept.clear(), key: at => [...kept.keys()][at] ?? null,
}, {
  get: (own, name) => name === "length" ? kept.size : name in own ? own[name] : kept.get(String(name)), set: (_, name, value) => { kept.set(String(name), String(value)); return true; },
  deleteProperty: (_, name) => { kept.delete(String(name)); return true; }, has: (own, name) => name in own || kept.has(String(name)), ownKeys: () => [...kept.keys()],
  getOwnPropertyDescriptor: (_, name) => kept.has(String(name)) ? { value: kept.get(String(name)), writable: true, enumerable: true, configurable: true } : undefined,
});
const keeps = new Map(Object.entries(given.kept ?? {}));

class Document extends Node {
  constructor() { super(9); this.readyState = "loading"; this.title = ""; this.cookie = ""; this.hidden = false; this.visibilityState = "visible"; this.activeElement = this.currentScript = null; this.referrer = ""; this.characterSet = "UTF-8"; this.fonts = { ready: Promise.resolve(), load: () => Promise.resolve([]) }; }
  get nodeName() { return "#document"; }
  createElement(name) { return made(String(name).toLowerCase()); }
  createElementNS(_, name) { return made(String(name)); }
  createTextNode(words) { return new Text(words); }
  createComment(words) { return new Comment(words); }
  createDocumentFragment() { return new DocumentFragment(); }
  createEvent() { const event = new Event(""); event.initEvent = (type, bubbles) => Object.assign(event, { type, bubbles }); return event; }
  getElementById(id) { for (const one of this._all()) if (one.getAttribute("id") === String(id)) return one; return null; }
  getElementsByName(name) { return listed([...this._all()].filter(one => one.getAttribute("name") === name)); }
  get forms() { return this.getElementsByTagName("form"); }
  get images() { return this.getElementsByTagName("img"); }
  get scripts() { return this.getElementsByTagName("script"); }
  get defaultView() { return window; }
  get location() { return G.location; }
  hasFocus() { return true; }
  execCommand() { return true; }
  write(...all) { reads(all.join(""), this.body); }
  writeln(...all) { this.write(...all); }
  open() {} close() {} importNode(node, deep) { return node.cloneNode(deep); } getSelection() { return G.getSelection(); } exitFullscreen() { return Promise.resolve(); }
}
class Blob { constructor(parts = [], how = {}) { this.parts = parts; this.type = how.type ?? ""; this.size = parts.join("").length; } text() { return Promise.resolve(this.parts.join("")); } }
class FormData {
  constructor(form) { this.all = []; for (const one of form?.elements ?? []) if (one.name && !one.disabled && !["button", "submit", "reset", "file"].includes(one.type) && (!["checkbox", "radio"].includes(one.type) || one.checked)) this.all.push([one.name, one.value]); }
  get(name) { return this.all.find(one => one[0] === name)?.[1] ?? null; }
  getAll(name) { return this.all.filter(one => one[0] === name).map(one => one[1]); }
  has(name) { return this.all.some(one => one[0] === name); }
  append(name, value) { this.all.push([name, String(value)]); }
  set(name, value) { this.delete(name); this.append(name, value); }
  delete(name) { this.all = this.all.filter(one => one[0] !== name); }
  entries() { return this.all.map(one => [...one])[Symbol.iterator](); }
  keys() { return this.all.map(one => one[0])[Symbol.iterator](); }
  values() { return this.all.map(one => one[1])[Symbol.iterator](); }
  forEach(work) { this.all.forEach(([name, value]) => work(value, name, this)); }
  [Symbol.iterator]() { return this.entries(); }
}
class Watcher { observe() {} unobserve() {} disconnect() {} takeRecords() { return []; } }

const document = G.document = new Document();
const window = G.window = G.self = G.top = G.parent = G.frames = G;
document.documentElement = document.appendChild(made("html"));
document.head = document.documentElement.appendChild(made("head"));
document.body = document.documentElement.appendChild(made("body"));
for (const name of ["addEventListener", "removeEventListener", "_hear", "_on", "dispatchEvent"]) Object.defineProperty(G, name, { value: EventTarget.prototype[name].bind(G), configurable: true, writable: true });
let outside = 0;  // what a person would notice although the page stays as it is: a saved file, a print, a sound
const noticed = () => { outside++; };
const address = { href: "http://localhost/page.html", origin: "null", protocol: "http:", host: "localhost", hostname: "localhost", port: "", pathname: "/page.html", search: "", hash: "", reload: noticed, assign: noticed, replace: noticed, toString() { return this.href; } };
Object.defineProperty(G, "location", { get: () => new Proxy(address, { set: (own, name, value) => { noticed(); if (name === "hash") own.hash = String(value); return true; } }), set: noticed, configurable: true });
const say = words => { told.alerts.push({ at: doing, words: String(words).slice(0, 300) }); };
for (const [name, value] of Object.entries({  // some are there already and cannot be written to
  Event, CustomEvent, EventTarget, Node, Element, HTMLElement: Element, Text, Comment, DocumentFragment, Document, HTMLInputElement: Field, HTMLSelectElement: Select, HTMLFormElement: Form, HTMLButtonElement: Field, HTMLTextAreaElement: Field,
  HTMLTableElement: Table, HTMLCanvasElement: Canvas, HTMLAnchorElement: Element, HTMLOptionElement: Option, Blob, File: class File extends Blob { constructor(parts, name, how) { super(parts, how); this.name = name; } }, FormData,
  MutationObserver: Watcher, ResizeObserver: Watcher, IntersectionObserver: Watcher, AudioContext: anything, webkitAudioContext: anything, Path2D: anything, SpeechSynthesisUtterance: anything, speechSynthesis: anything, Notification: anything,
  Option: function (text = "", value = undefined, _, chosen) { const one = made("option"); one.text = text; if (value !== undefined) one.value = value; one.selected = Boolean(chosen); return one; },
  Image: function () { return made("img"); }, Audio: function () { return made("audio"); },
  localStorage: store(keeps), sessionStorage: store(new Map()), alert: say, confirm: words => { say(words); return true; }, prompt: (words, start) => { say(words); return start || "Test"; }, print: noticed, open: () => { noticed(); return null; }, close: nothing, focus: nothing, blur: nothing,
  stop: nothing, scroll: nothing, scrollTo: nothing, scrollBy: nothing, postMessage: nothing, name: "", event: undefined, origin: "null", closed: false, length: 0, isSecureContext: false, innerWidth: 390, innerHeight: 800, outerWidth: 390, outerHeight: 800, scrollX: 0, scrollY: 0,
  pageXOffset: 0, pageYOffset: 0, devicePixelRatio: 3, screen: { width: 390, height: 800, availWidth: 390, availHeight: 800, orientation: { type: "portrait-primary", addEventListener: nothing } }, visualViewport: { width: 390, height: 800, scale: 1, addEventListener: nothing },
  history: { length: 1, state: null, pushState: nothing, replaceState: nothing, back: nothing, forward: nothing, go: nothing }, navigator: { language: HOME, languages: [HOME], userAgent: "Mozilla/5.0 (Linux; Android 14)", platform: "Linux", onLine: true, maxTouchPoints: 5, vibrate: () => true,
    clipboard: { writeText: () => { noticed(); return Promise.resolve(); }, readText: () => Promise.resolve("") } },
  matchMedia: rule => ({ matches: false, media: rule, addEventListener: nothing, removeEventListener: nothing, addListener: nothing, removeListener: nothing }), getComputedStyle: one => new Proxy({ getPropertyValue: name => one.style[name] }, { get: (own, name) => own[name] ?? (name === "display" ? shows(one) ? one.style.display || "block" : "none" : one.style[name]) }),
  getSelection: () => ({ toString: () => "", removeAllRanges: nothing, addRange: nothing, rangeCount: 0 }), fetch: () => Promise.reject(Object.assign(new Error("Failed to fetch"), { ours: false })), crypto: { randomUUID: () => "xxxxxxxx-xxxx-4xxx-8xxx-xxxxxxxxxxxx".replace(/x/g, () => (Math.random() * 16 | 0).toString(16)), getRandomValues: all => all.map(() => Math.random() * 256) },
  console: new Proxy({}, { get: () => nothing }), reportError: wrong, btoa: G.btoa ?? (text => text), atob: G.atob ?? (text => text), structuredClone: G.structuredClone ?? (value => JSON.parse(JSON.stringify(value))),
  URL: Object.assign(G.URL ?? class URL { constructor(text) { this.href = String(text); } toString() { return this.href; } }, { createObjectURL: () => "blob:null/1", revokeObjectURL: nothing }),
  XMLHttpRequest: anything, WebSocket: anything, Worker: anything,
})) Object.defineProperty(G, name, { value, writable: true, configurable: true, enumerable: true });
G.CSS = { escape: text => String(text).replace(/[^\w-]/g, "\\$&"), supports: () => true };
G.DOMParser = class { parseFromString(text) { const home = made("div"); reads(String(text), home); home.body = home; return home; } };
Object.defineProperty(G, "cepuk", { configurable: true, value: Object.freeze({
  async run(program, data) {
    let sent = "null";
    try { sent = typeof data === "string" && typeof JSON.parse(data) === "object" ? data : JSON.stringify(data ?? null); } catch { sent = JSON.stringify(data ?? null); }
    told.runs.push({ at: doing, program: String(program), data: sent });
    return { ok: true, said: "", error: "", message: "", file: "table.xlsx", files: ["table.xlsx"] };
  },
}) });

// ---------------------------------------------------------------- a person in front of it

let hides = [];  // the rules of the page that show or hide something
function looks() {
  const sheet = [...document._all()].filter(one => one.localName === "style").map(one => one.textContent).join("\n").replace(/\/\*[\s\S]*?\*\//g, "").replace(/@(?:media|supports|keyframes|-webkit-keyframes|container|layer)[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
  hides = [...sheet.matchAll(/([^{}]+)\{([^{}]*)\}/g)].flatMap(([, rule, body], at) => {
    const display = /(?:^|[;\s])display\s*:\s*([\w-]+)/.exec(body)?.[1];
    return display ? split(rule, ",").map(one => ({ one: one.trim(), display, at, weight: (one.match(/#/g) ?? []).length * 10000 + (one.match(/[.[]|:(?!:)/g) ?? []).length * 100 + (one.match(/(?:^|[\s>+~])[a-z]/gi) ?? []).length })) : [];
  }).sort((a, b) => a.weight - b.weight || a.at - b.at);
}
function shows(element) {
  for (let one = element; one?.nodeType === 1; one = one.parentNode) {
    let display = one.hidden || (one.localName === "dialog" && !one.open) || (one.parentNode?.localName === "details" && !one.parentNode.open && one.localName !== "summary") ? "none" : "";
    for (const rule of hides) try { if (one.matches(rule.one)) display = rule.display; } catch { /* a rule for something else */ }
    if ((one.style.display || display) === "none" || one.style.visibility === "hidden") return false;
  }
  return element.isConnected;
}
const buttons = () => [...document.body._all()].filter(one => (["button", "summary"].includes(one.localName) || (one.localName === "input" && ["button", "submit", "reset", "image"].includes(one.type)) || one.getAttribute("role") === "button"
  || ((one._on("click") || one._heard?.click) && !one.querySelector("button,input,select,textarea") && one.localName !== "label")) && one.localName !== "summary" && !one.disabled && !one.closest("fieldset")?.disabled && shows(one));
const named = one => (one.textContent.trim().replace(/\s+/g, " ") || one.getAttribute("value") || one.getAttribute("aria-label") || one.title || one.id || one.localName).slice(0, 60);
const fire = (element, type, more = {}) => element.dispatchEvent(new Event(type, { bubbles: true, cancelable: true, ...more }));

function press(element) {
  if (element.disabled) return;
  const box = element instanceof Field && ["checkbox", "radio"].includes(element.type), was = box && element.checked;
  if (box) element.checked = element.type === "radio" || !was;
  const goes = fire(element, "click", { button: 0, detail: 1, clientX: 10, clientY: 10, pageX: 10, pageY: 10 });
  if (!goes) { if (box) element.checked = was; return; }
  if (box && element.checked !== was) { fire(element, "input"); fire(element, "change"); }
  if (element.localName === "a" && element.href && !element.href.startsWith("#")) noticed();
  if (element.localName === "label") { const own = element.htmlFor ? document.getElementById(element.htmlFor) : element.querySelector("input"); if (own) press(own); }
  const button = element instanceof Field && element.form;
  if (button && element.isConnected && ["submit", "image"].includes(element.type)) element.form.requestSubmit();
  if (button && element.type === "reset") element.form.reset();
}

const day = back => new RealDate(NOW - back * 864e5).toISOString();
const pictured = one => /\d[\d.,:/ -]*\d|\d/.exec(one.placeholder)?.[0];
// A date in a plain line is written as the page shows it there: «2026-08-03», «TT.MM.JJJJ»; or as it is usual in the language of the page.
const DAY_FIRST = /(\d{1,2}|[DTДЧ]{2})([-./])(\d{1,2}|[MМ]{2})\2(\d{4}|[YJГAR]{4})/iu, YEAR_FIRST = /(\d{4}|[YJГAR]{4})([-./])(\d{1,2}|[MМ]{2})\2(\d{1,2}|[DTДЧ]{2})/iu;
const MONTH_FIRST = /(?:MM|\d{1,2})([-./])(?:DD|1[3-9]|2\d|3[01])\1(?:\d{4}|YYYY)/i, OF_A_DAY = /(?<!\p{L})(?:datum|date|дата)(?!\p{L})/iu;
function dated(one, entry) {
  const label = one.closest("label") ?? [...document.querySelectorAll("label")].find(own => one.id && own.htmlFor === one.id);
  const shown = [one.getAttribute("value"), one.placeholder, label?.textContent, one.getAttribute("aria-label"), one.title].filter(Boolean).join(" \n ");
  const [year, month, own] = day(entry).slice(0, 10).split("-");
  let form = YEAR_FIRST.exec(shown);
  if (form) return [year, month, own].join(form[2]);
  if ((form = MONTH_FIRST.exec(shown))) return [month, own, year].join(form[1]);
  if ((form = DAY_FIRST.exec(shown))) return [own, month, year].join(form[2]);
  if (!OF_A_DAY.test(`${shown} ${one.id} ${one.name}`)) return null;
  return /^(de|ru)/.test(document.documentElement?.lang || "") ? [own, month, year].join(".") : [year, month, own].join("-");
}
function typed(one, entry, numbers) {
  const low = one.getAttribute("min"), high = one.getAttribute("max"), step = one.getAttribute("step");
  const fraction = step === "any" || (step && !Number.isInteger(+step)), base = fraction ? [12.5, 17.5, 13.5][entry] : [12, 17, 13][entry];
  switch (one.type) {
    case "number": case "range": {
      let value = low && +low > base ? +low + entry * (+step || 1) : base;
      if (high && value > +high) value = low ? +low : +high;
      if (step && step !== "any" && +step > 1) value = (+low || 0) + Math.max(1, Math.round((value - (+low || 0)) / +step)) * +step;
      return String(+value.toFixed(6));
    }
    case "date": { const own = day(entry).slice(0, 10); return low && FORMS.date(low) && own < low ? low : high && FORMS.date(high) && own > high ? high : own; }
    case "datetime-local": return day(entry).slice(0, 16);
    case "month": return day(entry * 31).slice(0, 7);
    case "week": return "2026-W1" + entry;
    case "time": return ["08:30", "12:15", "17:45"][entry];
    case "email": return `test${entry + 1}@example.org`;
    case "tel": return "0123456" + entry;
    case "url": return "https://example.org/" + entry;
    case "color": return ["#336699", "#993366", "#669933"][entry];
    default: return (one.localName === "input" ? dated(one, entry) : null) ?? (numbers || /decimal|numeric/.test(one.inputMode) ? pictured(one) ?? ["12.5", "17.5", "13.5"][entry] : ["Alpha", "Gamma", "Delta"][entry] + (one.localName === "textarea" ? "\n" : " ") + (entry + 1));
  }
}
function fill(entry, numbers, all) {
  const radios = new Set();
  for (const one of [...document.body._all()].filter(one => ["input", "select", "textarea"].includes(one.localName))) {
    if (["hidden", "button", "submit", "reset", "image", "file"].includes(one.type) || one.disabled || one.readOnly || !one.isConnected || !shows(one)) continue;
    if (one.type === "radio") { if (all && !radios.has(one.name)) { radios.add(one.name); press([...document.querySelectorAll("input")].filter(other => other.type === "radio" && other.name === one.name)[0]); } continue; }
    if (one.type === "checkbox") { if (all && !one.checked) press(one); continue; }
    let value;
    if (one.localName === "select") {
      const choice = one.options.filter(option => option.value !== "" && !option.disabled);
      if (!choice.length || (!all && one.value)) continue;
      value = choice[Math.min(entry, choice.length - 1)].value;
    } else {
      if (!all && one.value) continue;
      value = typed(one, entry, numbers);
      if (one.maxLength > 0) value = value.slice(0, one.maxLength);
    }
    if (one.value === value) continue;
    one.focus();
    one.value = value;
    fire(one, "input", { inputType: "insertText", data: value });
    fire(one, "change");
    fire(one, "blur", { bubbles: false });
  }
}
const inputs = () => [...document.body._all()].filter(one => one instanceof Field && one.localName !== "button").map(one => `${one.value}${one.checked}${one.disabled}`).join("|");
const state = () => JSON.stringify([document.body.innerHTML, inputs(), [...keeps], told.alerts.length, told.runs.length, outside, clocks.map(one => one.id), told.errors.length]);
const weight = () => JSON.stringify([...keeps]).length * 4 + document.body.textContent.length;

// Nothing at all listens to it, neither itself nor what it lies in.
const PRESSED = ["click", "mousedown", "mouseup", "pointerdown", "pointerup", "touchstart", "touchend"];
function deaf(button) {
  for (let one = button; one; one = one === document ? window : one.parentNode) if (PRESSED.some(type => one._on(type) || one._heard?.[type]?.length)) return false;
  const form = button instanceof Field && button.form;
  return !form || !["submit", "image", "reset"].includes(button.type) || (button.type !== "reset" && ![form, document, window].some(one => one._on("submit") || one._heard?.submit?.length));
}

async function push(button) {
  doing = named(button);
  if (!told.pressed.includes(doing)) told.pressed.push(doing);
  const before = state(), heavy = weight(), started = told.runs.length;
  press(button);
  await wait(1500);
  const did = { moved: state() !== before, less: weight() < heavy, more: weight() > heavy, started: told.runs.length > started };
  doing = "";
  return did;
}

async function open_() {
  reading = true;
  reads(given.page, document);
  reading = false;
  for (const [script, line] of later) runs(script, line);
  document.readyState = "interactive";
  fire(document, "DOMContentLoaded");
  document.readyState = "complete";
  window._hear(Object.assign(new Event("load"), { target: document }), false);
  looks();
  await wait(1500);
}
// What a person reads on the page: neither its scripts nor what stands in a field.
const words = one => one.nodeType === 3 ? one.data : ["script", "style", "template"].includes(one.localName) ? "" : one.childNodes.map(words).join(" ");
async function tries() {
  await open_();
  const opened = told.runs.length, first = buttons(), started = new Map(), less = new Set(), more = new Set(), moved = new Set();
  told.read = words(document.body);
  if (given.again) {  // opened once more with what was kept: does the file still get all of it?
    for (const button of first) if (given.again.includes(named(button)) && button.isConnected) await push(button);
    return;
  }
  for (let entry = 0; entry < (less.size ? 3 : 2); entry++) {  // the first of three is lost with a button that empties the list
    fill(entry, given.numbers, true);
    await wait(50);
    for (const button of first) {
      if (!button.isConnected || button.disabled || !shows(button) || (entry && (less.has(button) || (started.has(button) && !more.has(button))))) continue;
      fill(entry, given.numbers, false);
      const name = named(button), did = await push(button);
      if (did.started && !started.has(button)) started.set(button, name); else if (did.less && !more.has(button)) less.add(button);  // a second entry may only have shorter words
      if (did.more) more.add(button);
      if (did.moved) moved.add(button);
    }
  }
  told.kept = Object.fromEntries(keeps);
  const all = words(document.body);
  told.shown = ["Alpha 1", "Gamma 2"].filter(one => all.includes(one) && !told.read.includes(one));
  told.last = told.runs.length;
  for (const button of started.keys()) if (button.isConnected && !button.disabled) await push(button);
  told.starts = [...started.values()];
  told.opened = opened;
  // What the entries have brought along: to change or to delete one.
  const known = new Set(told.pressed);
  for (const button of buttons()) if (!first.includes(button) && !known.has(named(button)) && known.size < 30 && button.isConnected) { known.add(named(button)); if ((await push(button)).moved) moved.add(button); }
  told.idle = first.filter(one => !moved.has(one) && !started.has(one)).map(named);
  told.deaf = first.filter(one => !moved.has(one) && !started.has(one) && deaf(one)).map(named);
  told.typed = less.size || !more.size ? 0 : 2;  // so many entries have been typed in and nothing taken away again
}
try { await tries(); } catch (error) { unsure(`${error?.name}: ${error?.message} ${error?.stack ?? ""}`); }
std.out.puts("\n" + JSON.stringify(told) + "\n");
std.out.flush();
// What went wrong in a promise that nobody listens to is written by the engine itself, at the very end.
