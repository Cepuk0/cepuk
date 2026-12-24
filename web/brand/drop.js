/*
  The shared brand drop: the lamp, the flight, the pop and the interface sounds.
  One module serves every page of the house (chat.html loads it, /home loads it),
  so the flight and the pop exist in one copy only. It defines window.cepukDrop
  with: lampHTML() for the header, flyTo(el, delayMs) to send a drop from the lamp
  into a box, pop(el) to burst a box into a free .drop-ghost, flightSound(pitch)
  for the whistle of one flight, play(name, volume) for a brand sound, and
  loading(on) to start or stop the waiting drips. It fetches nothing before the
  person's first gesture and obeys the shared «ui_sound-toggle» switch.
  Styles it needs are injected once (the /home card placement stays scoped under
  body.drops), so the lamp, the bubble, the flight and the pop look the same everywhere.
*/
(function () {
  "use strict";

  var SOUND_KEY = "ui_sound-toggle";
  var gesture = false;
  var flightCtx = null;
  var loadingOn = false;
  var dripTimer = null;
  var lastFlight = 0;
  var queued = [];

  // The person's first gesture. A click may land inside the same-origin splash film iframe and
  // never reach this document, so the browser's own activation flag is trusted as well.
  function active() {
    if (gesture) return true;
    try {
      if (navigator.userActivation && navigator.userActivation.hasBeenActive) gesture = true;
    } catch (e) {
      // older browsers keep the listener-only answer
    }
    return gesture;
  }

  function soundOn() {
    try {
      return localStorage.getItem(SOUND_KEY) !== "0";
    } catch (e) {
      return true;
    }
  }

  // A brand sound: queued until the first gesture, then a small Audio element per play.
  function play(name, volume) {
    if (!soundOn()) return;
    if (!active()) {
      if (queued.length < 24) queued.push([name, volume]);
      return;
    }
    while (queued.length) {
      var item = queued.shift();
      playNow(item[0], item[1]);
    }
    playNow(name, volume);
  }

  function playNow(name, volume) {
    try {
      var audio = new Audio("/brand/sounds/" + name + ".ogg");
      audio.volume = volume == null ? 1 : volume;
      var started = audio.play();
      if (started && started.catch) started.catch(function () {});
    } catch (e) {
      // a sound is a decoration: the page works with or without it
    }
  }

  function onGesture() {
    if (gesture) return;
    gesture = true;
    while (queued.length) {
      var item = queued.shift();
      play(item[0], item[1]);
    }
  }

  ["pointerdown", "touchstart", "keydown"].forEach(function (name) {
    document.addEventListener(name, onGesture, true);
  });

  // The whistle of one flight: noise through a band-pass ~500→1500→260 Hz in ~0.78 s,
  // every flight with its own pitch. Silent without a gesture or with the switch off.
  function flightSound(pitch) {
    if (!active() || !soundOn()) return;
    lastFlight = Date.now();
    try {
      var Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      if (!flightCtx) flightCtx = new Ctx();
      var ctx = flightCtx;
      if (ctx.state === "suspended" && ctx.resume && ctx.resume().catch) ctx.resume().catch(function () {});
      var dur = 0.78;
      var rate = ctx.sampleRate || 44100;
      var noise = ctx.createBuffer(1, Math.floor(rate * dur), rate);
      var data = noise.getChannelData(0);
      for (var i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1;
      var src = ctx.createBufferSource();
      src.buffer = noise;
      var band = ctx.createBiquadFilter();
      band.type = "bandpass";
      band.Q.value = 1.6;
      var jitter = (pitch == null ? 1 : pitch) * (0.92 + Math.random() * 0.16);
      var now = ctx.currentTime;
      band.frequency.setValueCurveAtTime(new Float32Array([500 * jitter, 1500 * jitter, 260 * jitter]), now, dur);
      var gain = ctx.createGain();
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.linearRampToValueAtTime(0.22, now + 0.12);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + dur);
      src.connect(band);
      band.connect(gain);
      gain.connect(ctx.destination);
      src.start(now);
      src.stop(now + dur);
    } catch (e) {
      // the whistle is a decoration: the flight lands with or without it
    }
  }

  // The waiting drips: while cards wait, a tick every 1.1-1.4 s, never on top of a whistle.
  function drip() {
    dripTimer = null;
    if (!loadingOn) return;
    var now = Date.now();
    if (!active() || !soundOn()) {
      dripTimer = setTimeout(drip, 900);
      return;
    }
    if (now - lastFlight <= 250) {
      dripTimer = setTimeout(drip, 300);
      return;
    }
    play("tick_" + (1 + Math.floor(Math.random() * 3)), 0.3);
    dripTimer = setTimeout(drip, 1100 + Math.random() * 300);
  }

  function loading(on) {
    loadingOn = !!on;
    if (loadingOn) {
      if (!dripTimer) dripTimer = setTimeout(drip, 900);
    } else if (dripTimer) {
      clearTimeout(dripTimer);
      dripTimer = null;
    }
  }

  // One geometry for every page: the approved sample sizes the blobs 15/9/7 px inside a
  // 36/44 px lava field, melts them with the shared #goo filter and runs the speeds the
  // sample was approved with. The lamp only slows these speeds down (6/6.8/7.9 s) and
  // starts its morph one beat in, so a snapshot of the header never catches a moment of
  // full stretch and still measures the approved 15 px.
  var CSS = [
    ":root { --drop-core: #e9fbff; --drop-mid: #6fd8f0; --drop-edge: #1d7f9e; --glow: rgba(90, 210, 240, .6); }",
    ".brand-lamp { position: relative; width: 44px; height: 44px; flex: none; }",
    ".brand-lamp .lava { inset: 4px; }",
    ".brand-lamp .b1 { animation-duration: 6s, 2.6s; animation-delay: -1s; }",
    ".brand-lamp .b2 { animation-duration: 6.8s; }",
    ".brand-lamp .b3 { animation-duration: 7.9s; }",
    ".brand-lamp.recoil .lava { animation: recoil .45s ease-out; }",
    "@keyframes recoil { 0% { scale: 1; } 30% { scale: .88 1.08; } 65% { scale: 1.06 .95; } 100% { scale: 1; } }",
    ".b4 { width: 8px; height: 8px; left: 14px; top: 14px; opacity: 0; }",
    ".brand-lamp.detach .b4 { animation: detach .32s ease-in forwards; }",
    "@keyframes detach { 0% { opacity: 1; transform: translate(0, 0); } 100% { opacity: 1; transform: translate(9px, 13px); } }",
    ".flyer, .blob { border-radius: 50%; background: radial-gradient(circle at 35% 30%, var(--drop-core) 0 16%, var(--drop-mid) 45%, var(--drop-edge) 100%); }",
    ".flyer { position: fixed; left: 0; top: 0; width: 10px; height: 10px; z-index: 60;",
    "  pointer-events: none; will-change: transform; box-shadow: 0 0 10px var(--glow); }",
    ".drop-box { position: relative; width: 36px; height: 36px; flex: none; }",
    ".drop-box.hidden .lava { opacity: 0; }",
    ".lava { position: absolute; inset: 0; filter: url(#goo) drop-shadow(0 0 5px var(--glow)); }",
    ".blob { position: absolute; }",
    ".b1 { width: 15px; height: 15px; left: 10px; top: 10px; animation: wander 3.6s ease-in-out infinite, morph 1.7s ease-in-out infinite; }",
    ".b2 { width: 9px; height: 9px; left: 13px; top: 13px; animation: lava2 4.4s ease-in-out infinite; }",
    ".b3 { width: 7px; height: 7px; left: 14px; top: 14px; animation: lava3 5.3s ease-in-out infinite; }",
    "@keyframes wander { 0% { transform: translate(-7px, 7px); } 25% { transform: translate(-7px, -7px); }",
    "  50% { transform: translate(7px, 7px); } 75% { transform: translate(7px, -7px); } 100% { transform: translate(-7px, 7px); } }",
    "@keyframes morph { 0% { border-radius: 50%; scale: 1 1; }",
    "  20% { border-radius: 60% 40% 55% 45% / 45% 55% 45% 55%; scale: 1.25 .78; }",
    "  40% { border-radius: 40% 60% 45% 55% / 60% 40% 60% 40%; scale: .8 1.25; }",
    "  60% { border-radius: 55% 45% 60% 40% / 40% 60% 40% 60%; scale: 1.15 .88; }",
    "  80% { border-radius: 45% 55% 40% 60% / 55% 45% 55% 45%; scale: .9 1.1; }",
    "  100% { border-radius: 50%; scale: 1 1; } }",
    "@keyframes lava2 { 0%, 100% { transform: translate(0, 0); } 30% { transform: translate(9px, -11px); }",
    "  55% { transform: translate(-3px, -4px); } 80% { transform: translate(-10px, 9px); } }",
    "@keyframes lava3 { 0%, 100% { transform: translate(0, 0); } 25% { transform: translate(-11px, -8px); }",
    "  50% { transform: translate(10px, 10px); } 75% { transform: translate(2px, -12px); } }",
    ".lava.pop { animation: pop .42s ease-out forwards; }",
    "@keyframes pop { 0% { scale: 1; opacity: 1; } 35% { scale: 1.45; opacity: 1; } 100% { scale: 2.1; opacity: 0; } }",
    ".spray { position: absolute; left: 16px; top: 16px; width: 4px; height: 4px; border-radius: 50%;",
    "  background: var(--drop-mid); box-shadow: 0 0 6px var(--glow); opacity: 0;",
    "  animation: spray .5s ease-out forwards; }",
    "@keyframes spray { 0% { opacity: 1; transform: translate(0, 0) scale(1); }",
    "  100% { opacity: 0; transform: translate(var(--dx), var(--dy)) scale(.3); } }",
    "/* the splash finishes as a free ghost outside the bubble, so no reply waits for the pop */",
    ".drop-ghost { position: fixed; width: 36px; height: 36px; z-index: 70; pointer-events: none; }",
    "/* /home only: a card keeps its place while its drop waits in the middle of it */",
    "body.drops article.card { position: relative; }",
    "body.drops article.card .data { opacity: 0; transition: opacity .45s ease; }",
    "body.drops article.card.landed .data { opacity: 1; }",
    "body.drops article.card .drop-box { position: absolute; inset: 0; margin: auto; z-index: 5; }"
  ].join("\n");

  function injectCss() {
    if (document.getElementById("cepuk-drop-css")) return;
    var style = document.createElement("style");
    style.id = "cepuk-drop-css";
    style.textContent = CSS;
    (document.head || document.documentElement).appendChild(style);
  }

  function lampHTML() {
    return '<span class="lamp-wrap"><span class="brand-lamp logo"><span class="lava">' +
      '<span class="blob b1"></span><span class="blob b2"></span>' +
      '<span class="blob b3"></span><span class="blob b4"></span></span></span></span>';
  }

  function reducedMotion() {
    return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  // A droplet detaches from the lamp and flies into the box; the box stays invisible until the
  // flight of its OWN drop is over, so a snapshot of the page never shows two drops of one flight.
  // The flyer is in the page from the first moment (invisible, hanging under the lamp) and takes
  // off with the detach of its .b4, exactly like the approved sample: 320 ms detach, then the
  // 750 ms arc. onDone answers when the flight is over (at once when there is nothing to fly),
  // and the box sheds its .hidden right then — at the landing, or immediately with no flight.
  function flyTo(el, delayMs, onDone) {
    function go() {
      var lamp = document.querySelector(".brand-lamp");
      var target = el && el.isConnected ? el : null;
      if (!target || !lamp || reducedMotion()) {
        // nothing to fly into: the drop is already in its place, show it and never hide it
        if (el) el.classList.remove("hidden");
        if (onDone) onDone();
        return;
      }
      var b4 = lamp.querySelector(".b4");
      var flyer = document.createElement("div");
      flyer.className = "flyer";
      flyer.style.opacity = "0";
      document.body.appendChild(flyer);
      lamp.classList.remove("detach", "recoil");
      void lamp.offsetWidth;
      lamp.classList.add("detach");
      setTimeout(function () {
        if (!flyer.isConnected) return;   // the reply came first: this flight is over
        var a = (b4 && b4.isConnected ? b4 : lamp).getBoundingClientRect();
        flyer.style.left = a.left + "px";
        flyer.style.top = a.top + "px";
        flyer.style.opacity = "1";
        lamp.classList.remove("detach");
        lamp.classList.add("recoil");
        setTimeout(function () { lamp.classList.remove("recoil"); }, 460);
        flightSound(0.85 + Math.random() * 0.35);
        var to = target.getBoundingClientRect();
        var dx = to.left + to.width / 2 - (a.left + a.width / 2);
        var dy = to.top + to.height / 2 - (a.top + a.height / 2);
        var anim = flyer.animate([
          { transform: "translate(0, 0) scale(1.3, .8)" },
          { transform: "translate(" + (dx * 0.25) + "px, " + (dy * 0.05 - 30) + "px) scale(.85, 1.2)", offset: 0.25 },
          { transform: "translate(" + (dx * 0.7) + "px, " + (dy * 0.6) + "px) scale(.75, 1.35)", offset: 0.7 },
          { transform: "translate(" + dx + "px, " + dy + "px) scale(1.3, .75)", offset: 0.9 },
          { transform: "translate(" + dx + "px, " + dy + "px) scale(1, 1)" }
        ], { duration: 750, easing: "cubic-bezier(.45, 0, .3, 1)" });
        anim.onfinish = function () {
          flyer.remove();
          if (el) el.classList.remove("hidden");   // the drop arrived: the box shows what it holds
          if (onDone) onDone();
        };
      }, 320);
    }
    if (delayMs > 0) setTimeout(go, delayMs);
    else go();
  }

  // The burst: the box itself is gone at once and the splash runs on as a free .drop-ghost —
  // the .lava pops in .42 s and seven sprays scatter — so the waiting text or the reply never
  // waits for the pop. An answer means the waiting is over: a droplet still on its way is
  // cancelled here, it has nothing left to fly into.
  function pop(el, opts) {
    var options = opts || {};
    if (options.sound !== false) play("answer", options.volume == null ? 0.55 : options.volume);
    Array.prototype.forEach.call(document.querySelectorAll(".flyer"), function (f) { f.remove(); });
    if (!el || !el.isConnected) return;
    var r = el.getBoundingClientRect();
    var ghost = el.cloneNode(true);
    ghost.classList.remove("drop-box", "hidden");
    ghost.classList.add("drop-ghost");
    ghost.style.left = r.left + "px";
    ghost.style.top = r.top + "px";
    document.body.appendChild(ghost);
    var lava = ghost.querySelector(".lava");
    if (lava) lava.classList.add("pop");
    for (var i = 0; i < 7; i++) {
      var s = document.createElement("span");
      s.className = "spray";
      var ang = (i / 7) * Math.PI * 2;
      var rad = 15 + Math.random() * 7;
      s.style.setProperty("--dx", Math.cos(ang) * rad + "px");
      s.style.setProperty("--dy", Math.sin(ang) * rad + "px");
      ghost.appendChild(s);
    }
    el.remove();
    setTimeout(function () { ghost.remove(); }, 520);
  }

  injectCss();
  window.cepukDrop = {
    lampHTML: lampHTML,
    flyTo: flyTo,
    pop: pop,
    flightSound: flightSound,
    play: play,
    loading: loading
  };
})();
