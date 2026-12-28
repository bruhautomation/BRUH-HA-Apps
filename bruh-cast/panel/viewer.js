/* BRUH Cast: a browser as a screen.
 *
 * Draws the pictures it is sent and sends back touches and typing. It is
 * written for browsers years older than the dashboards it shows, which is
 * the point of it: an old tablet only has to draw JPEGs. So no modules, no
 * arrow functions, nothing a 2015 browser would trip on.
 */
(function () {
  "use strict";
  var PICTURE = 1, PROBLEM = 2, HALF = 3, KEYBOARD = 5;
  var MOST = 3000000;              // pixels in a picture: enough for sharp text, not a phone's every pixel
  var canvas = document.getElementById("screen"), pen = canvas.getContext("2d");
  var cover = document.getElementById("cover"), title = document.getElementById("title");
  var code = document.getElementById("code"), text = document.getElementById("text");
  var again = document.getElementById("again"), typing = document.getElementById("type");
  var socket = null, wait = 1000, drawn = false, lastHeard = 0, queue = [], drawing = false;
  var held = false, elsewhere = false;

  // ---- who this is: a secret made here and kept here. The app stores only
  // its hash, and lets it in once somebody types the code it shows.
  function secret() {
    var made = null;
    try { made = localStorage.getItem("cast.secret"); } catch (err) { /* private browsing */ }
    if (made && made.length >= 32) return made;
    var bytes = new Uint8Array(24), out = "";
    (window.crypto || window.msCrypto).getRandomValues(bytes);
    for (var i = 0; i < bytes.length; i++) out += ("0" + bytes[i].toString(16)).slice(-2);
    try { localStorage.setItem("cast.secret", out); } catch (err) { /* a new code next time */ }
    return out;
  }
  function kind() {
    var ua = navigator.userAgent;
    if (/iPad/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1)) return "iPad";
    if (/iPhone/.test(ua)) return "iPhone";
    if (/TV|Tizen|Web0S|BRAVIA|AFT/.test(ua)) return "TV";
    if (/Silk|KF[A-Z]{2,}/.test(ua)) return "Fire tablet";
    if (/Android/.test(ua)) return /Mobile/.test(ua) ? "Phone" : "Tablet";
    return "Computer";
  }
  function size() {
    var w = Math.max(window.innerWidth, 160), h = Math.max(window.innerHeight, 120);
    var d = Math.min(window.devicePixelRatio || 1, 3, Math.sqrt(MOST / (w * h)));
    d = Math.max(d, 0.5);
    return { w: Math.min(Math.round(w * d), 4096), h: Math.min(Math.round(h * d), 4096), d: Math.round(d * 1000) / 1000 };
  }

  // ---- what it says when there is no page
  function say(head, more, digits, over) {
    title.textContent = head;
    text.textContent = more || "";
    code.textContent = digits ? digits.slice(0, 3) + " " + digits.slice(3) : "";
    code.hidden = !digits;
    again.hidden = !elsewhere;
    cover.className = over && drawn ? "over" : "";
    cover.hidden = false;
  }

  // ---- the connection
  function send(what) {
    if (socket && socket.readyState === 1) socket.send(JSON.stringify(what));
  }
  function connect() {
    var mine = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws");
    socket = mine;
    mine.binaryType = "arraybuffer";
    mine.onopen = function () {
      var hello = size();
      hello.secret = secret();
      hello.name = kind();
      hello.drew = true;             // it says when a picture is up, so they never pile up
      lastHeard = Date.now();
      fit(hello);
      send(hello);
    };
    mine.onmessage = function (event) {
      if (mine !== socket) return;
      lastHeard = Date.now();
      if (typeof event.data === "string") told(JSON.parse(event.data));
      else take(new DataView(event.data));
    };
    mine.onclose = function (event) {
      if (mine !== socket) return;
      socket = null;
      queue = [];
      typing.blur();
      if (event.code === 4001) {
        elsewhere = true;
        say("This screen is open in another window", "Only one window can show it at a time.");
        return;
      }
      say("Connecting again…", "BRUH Cast is not answering. This page keeps trying.", "", true);
      setTimeout(connect, wait);
      wait = Math.min(wait * 1.6, 15000);
    };
  }
  function told(said) {
    if (said.code) {
      say("Let this screen in", "In Home Assistant, open Cast and type this code. Or tell brAIn: \u201cLet in the screen with this code.\u201d", said.code);
    } else if (said.problem) {
      say("Not yet", said.problem);
    } else if (said["in"]) {
      wait = 1000;
      say(said["in"], "Opening its dashboard\u2026", "", true);
    }
  }
  setInterval(function () {      // the app speaks every 5 seconds; silence is a dead connection
    if (socket && socket.readyState === 1 && drawn && Date.now() - lastHeard > 16000) socket.close();
  }, 4000);
  again.addEventListener("click", function () { elsewhere = false; say("Connecting…"); connect(); });

  // ---- pictures, drawn strictly in the order they came
  function fit(s) {
    if (canvas.width === s.w && canvas.height === s.h) return;
    canvas.width = s.w;
    canvas.height = s.h;
    drawn = false;
  }
  function take(view) {
    var what = view.getUint8(0);
    if (what === PICTURE || what === HALF) {
      queue.push({ half: what === HALF, x: view.getUint16(1), y: view.getUint16(3),
        jpeg: new Blob([new Uint8Array(view.buffer, 5)], { type: "image/jpeg" }) });
      next();
    } else if (what === PROBLEM) {
      say(words(view), "", "", true);
    } else if (what === KEYBOARD) {
      keyboard(JSON.parse(words(view)));
    }
  }
  function words(view) {
    var raw = "", bytes = new Uint8Array(view.buffer, 1);
    for (var i = 0; i < bytes.length; i++) raw += String.fromCharCode(bytes[i]);
    return decodeURIComponent(escape(raw));
  }
  function next() {
    if (drawing || !queue.length) return;
    drawing = true;
    var one = queue.shift(), image = new Image(), url = URL.createObjectURL(one.jpeg);
    image.onload = image.onerror = function (event) {
      if (event.type === "load") {
        var by = one.half ? 2 : 1;
        pen.drawImage(image, one.x, one.y, image.width * by, image.height * by);
        drawn = true;
        cover.hidden = true;
      }
      URL.revokeObjectURL(url);
      drawing = false;
      send({ t: "drew" });
      next();
    };
    image.src = url;
  }

  // ---- touches
  function at(event) {
    return { x: Math.round(event.clientX * canvas.width / window.innerWidth),
      y: Math.round(event.clientY * canvas.height / window.innerHeight) };
  }
  function touch(t, event) { var p = at(event); send({ t: t, x: p.x, y: p.y }); }
  var movedAt = 0, finger = null;
  function down(event) { held = true; movedAt = 0; touch("down", event); }
  function move(event) {
    if (!held || Date.now() - movedAt < 12) return;
    movedAt = Date.now();
    touch("move", event);
  }
  function up(event) {
    if (!held) return;
    held = false;
    if (movedAt) touch("move", event);
    touch("up", event);
  }
  if (window.PointerEvent) {
    canvas.addEventListener("pointerdown", function (e) {
      if (finger !== null || (e.pointerType === "mouse" && e.button)) return;
      finger = e.pointerId;
      if (canvas.setPointerCapture) canvas.setPointerCapture(finger);
      down(e);
    });
    canvas.addEventListener("pointermove", function (e) { if (e.pointerId === finger) move(e); });
    var lift = function (e) { if (e.pointerId === finger) { finger = null; up(e); } };
    canvas.addEventListener("pointerup", lift);
    canvas.addEventListener("pointercancel", lift);
  } else {
    canvas.addEventListener("touchstart", function (e) { e.preventDefault(); if (e.touches.length === 1) down(e.touches[0]); });
    canvas.addEventListener("touchmove", function (e) { e.preventDefault(); move(e.touches[0]); });
    canvas.addEventListener("touchend", function (e) { e.preventDefault(); up(e.changedTouches[0]); });
  }
  canvas.addEventListener("contextmenu", function (e) { e.preventDefault(); });
  canvas.addEventListener("wheel", function (e) {
    e.preventDefault();
    var p = at(e), by = e.deltaMode ? 24 : 1;
    send({ t: "wheel", x: p.x, y: p.y, dx: e.deltaX * by, dy: e.deltaY * by });
  });

  // ---- typing. The page's field is only a picture, so the keyboard belongs
  // to a field here that nobody sees. A browser opens a keyboard only while a
  // finger is being lifted, so it is asked for again on the next touch.
  var wanted = false, before = "";
  function keyboard(field) {
    wanted = field.up;
    if (!wanted) { typing.blur(); return; }
    typing.type = field.kind === "password" ? "password" : "text";
    typing.setAttribute("inputmode", { number: "decimal", tel: "tel", url: "url", email: "email", search: "search" }[field.kind] || "text");
    typing.value = before = field.value || "";
    typing.focus();
  }
  canvas.addEventListener("click", function () { if (wanted) typing.focus(); });
  typing.addEventListener("input", function () {
    // What changed at the end: taken away with Backspace, then typed.
    var now = typing.value, same = 0;
    while (same < now.length && same < before.length && now.charAt(same) === before.charAt(same)) same++;
    for (var i = same; i < before.length; i++) send({ t: "key", k: "Backspace" });
    if (now.length > same) send({ t: "text", s: now.slice(same) });
    before = now;
  });
  typing.addEventListener("keydown", function (e) {
    if (e.key === "Enter" || e.key === "Escape" || e.key === "Tab" || /^Arrow/.test(e.key)) {
      e.preventDefault();
      send({ t: "key", k: e.key });
    } else if (e.key === "Backspace" && !typing.value) {
      send({ t: "key", k: "Backspace" });
    }
  });
  document.addEventListener("keydown", function (e) {
    if (e.target !== typing && (/^Arrow/.test(e.key) || e.key === "Escape" || e.key === "Enter" || e.key === "Tab")) send({ t: "key", k: e.key });
  });

  // ---- turned, resized, or come back to
  var turning = 0;
  window.addEventListener("resize", function () {
    if (wanted) return;            // a phone's keyboard makes the window shorter; the page stays as it is
    clearTimeout(turning);
    turning = setTimeout(function () {
      var s = size();
      if (s.w === canvas.width && s.h === canvas.height) return;
      fit(s);
      send({ t: "size", w: s.w, h: s.h, d: s.d });
    }, 300);
  });
  function awake() {               // only over https, where a browser allows it
    if (navigator.wakeLock && document.visibilityState === "visible") navigator.wakeLock.request("screen")["catch"](function () { /* it sleeps */ });
  }
  document.addEventListener("visibilitychange", function () {
    awake();
    if (document.visibilityState === "visible" && socket && Date.now() - lastHeard > 12000) socket.close();
  });
  awake();
  connect();
})();
