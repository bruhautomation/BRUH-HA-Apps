// Runs in every document a screen's page loads, before the page's own code.
// `CAST` is what the server fills in (view.py): the site it is kept on, the
// sign-in, the panels it may show, and whether the header is hidden.
(() => {
  const CAST = "__CAST__";
  const top = window.top === window;

  // ---- One window: a link that wants another opens here, or not at all.
  window.open = () => null;
  const here = (e) => {
    const el = e.target && e.target.closest && e.target.closest("a[target], area[target], form[target]");
    if (el) el.removeAttribute("target");
  };
  addEventListener("click", here, true);
  addEventListener("submit", here, true);

  // ---- Text fields. The screen shows pictures, so it has to be told when a
  // field takes the keyboard. Only after a touch: a field a page focuses by
  // itself does not put a keyboard over a page nobody is using. The text of a
  // password, a code or a card never leaves the page.
  const TYPED = ["text", "search", "email", "url", "tel", "password", "number"];
  // Focus moving between two parts of Home Assistant is never told outside its
  // own shadow root, so what has the focus is looked at, not listened for.
  const focused = () => {
    let el = document.activeElement;
    while (el && el.shadowRoot && el.shadowRoot.activeElement) el = el.shadowRoot.activeElement;
    if (!el || el.disabled || el.readOnly) return null;
    if (el.tagName === "TEXTAREA") return el;
    return el.tagName === "INPUT" && TYPED.includes((el.type || "text").toLowerCase()) ? el : null;
  };
  const tell = (what) => { try { window.castField(JSON.stringify(what)); } catch (err) { /* nobody listens */ } };
  let field = null;
  let touchedAt = 0;
  let watching = 0;
  const raise = (el) => {
    const kind = el.tagName === "TEXTAREA" ? "textarea" : (el.type || "text").toLowerCase();
    const secret = kind === "password"
      || /password|one-time-code|cc-/i.test(el.getAttribute("autocomplete") || "");
    const host = el.getRootNode().host;
    const label = el.getAttribute("aria-label") || el.placeholder || (host && host.label) || "";
    try { el.setSelectionRange(el.value.length, el.value.length); } catch (err) { /* a number has none */ }
    tell({ up: true, kind, value: secret ? "" : String(el.value || "").slice(0, 500), label: String(label).slice(0, 80) });
  };
  const look = () => {
    const el = focused();
    const now = Date.now();
    if (el && el !== field && now - touchedAt < 3000) {
      field = el;
      raise(el);
    } else if (field && el !== field) {
      field = null;
      // Gone into a frame on the page: that frame's own copy of this says so.
      if (!document.activeElement || document.activeElement.tagName !== "IFRAME") tell({ up: false });
    }
    // Focus can follow a touch by a second or more; after that only a field
    // that has the keyboard is worth watching.
    if (!field && now - touchedAt > 3000) {
      clearInterval(watching);
      watching = 0;
    }
  };
  addEventListener("pointerdown", () => {
    touchedAt = Date.now();
    if (!watching) watching = setInterval(look, 100);
  }, true);
  addEventListener("click", () => setTimeout(look, 0), true);

  // ---- A page the screen moves itself (slide.py): what scrolls up and down
  // under a finger, and what is over it that does not move with it.
  let sliding = null;
  const up = (el) => el.assignedSlot || el.parentElement || (el.getRootNode().host || null);
  const inside = (el, of) => { for (; el; el = up(el)) if (el === of) return true; return false; };
  const deepest = (x, y) => {
    let el = document.elementFromPoint(x, y);
    while (el && el.shadowRoot) {
      const next = el.shadowRoot.elementFromPoint(x, y);
      if (!next || next === el) break;
      el = next;
    }
    return el;
  };
  const scroller = (x, y) => {
    for (let el = deepest(x, y); el; el = up(el)) {
      if (el.tagName === "IFRAME" || el.tagName === "INPUT") return null;
      const css = getComputedStyle(el);
      if (/none|pan-x/.test(css.touchAction)) return null;       // it takes the drag itself
      const page = el === document.scrollingElement;
      if ((page || /auto|scroll/.test(css.overflowY)) && el.scrollHeight > el.clientHeight + 1) return el;
    }
    return null;
  };
  // Fixed to the window, though it is inside what scrolls.
  const pinned = (el, what) => {
    if (getComputedStyle(el).position !== "fixed") return false;
    for (let at = up(el); at && at !== what; at = up(at)) {
      const css = getComputedStyle(at);
      if (css.transform !== "none" || css.filter !== "none" || /paint|layout|strict|content/.test(css.contain)) return false;
    }
    return true;
  };
  const over = (what, area) => {
    const found = [];
    const walk = (root) => {
      for (const el of root.children) {
        if (el.shadowRoot) walk(el.shadowRoot);
        const css = getComputedStyle(el);
        if (css.display === "none") continue;
        if (css.position !== "static" && css.visibility !== "hidden" && css.opacity !== "0") {
          const r = el.getBoundingClientRect();
          const box = [Math.max(r.left, area[0]), Math.max(r.top, area[1]),
                       Math.min(r.right, area[2]), Math.min(r.bottom, area[3])];
          const seen = box[2] - box[0] > 0.5 && box[3] - box[1] > 0.5;
          const stuck = css.position === "sticky" && css.top !== "auto"
            && Math.abs(r.top - area[1] - parseFloat(css.top)) < 1;
          if (seen && !inside(what, el) && (stuck || !inside(el, what) || pinned(el, what))) {
            // Asked with fingers let through to it, or a shade that takes none is not seen.
            const was = [el.style.getPropertyValue("pointer-events"), el.style.getPropertyPriority("pointer-events")];
            el.style.setProperty("pointer-events", "auto", "important");
            const on = [[0.5, 0.5], [0.1, 0.1], [0.9, 0.1], [0.1, 0.9], [0.9, 0.9]].some(([fx, fy]) =>
              inside(deepest(box[0] + (box[2] - box[0]) * fx, box[1] + (box[3] - box[1]) * fy), el));
            el.style.removeProperty("pointer-events");
            if (was[0]) el.style.setProperty("pointer-events", was[0], was[1]);
            if (on) {
              found.push({ el, box });
              continue;
            }
          }
        }
        walk(el);
      }
    };
    walk(document.body);
    return found.slice(0, 64);
  };
  window.castSlide = (x, y) => {
    const el = document.fullscreenElement ? null : scroller(x, y);
    if (!el) return null;
    const page = el === document.scrollingElement;
    const r = page ? { left: 0, top: 0 } : el.getBoundingClientRect();
    const left = r.left + (page ? 0 : el.clientLeft);
    const top = r.top + (page ? 0 : el.clientTop);
    const area = [Math.max(left, 0), Math.max(top, 0),
                  Math.min(left + el.clientWidth, innerWidth), Math.min(top + el.clientHeight, innerHeight)];
    if (sliding) window.castSlideDone(null);
    const same = !!sliding && sliding.el === el;
    sliding = { el, still: over(el, area) };
    return { same, x: left, y: top, w: el.clientWidth, h: el.clientHeight, at: el.scrollTop,
             max: el.scrollHeight - el.clientHeight,
             still: sliding.still.map(({ box }) => [box[0], box[1], box[2] - box[0], box[3] - box[1]]) };
  };
  window.castSlideTo = (at) => {
    if (!sliding || !sliding.el.isConnected) return null;
    if (!sliding.hid) {
      for (const one of sliding.still) {
        one.was = one.el.getAttribute("style");
        one.el.style.setProperty("transition", "none", "important");
        one.el.style.setProperty("opacity", "0", "important");
      }
      sliding.hid = true;
    }
    sliding.el.scrollTo({ top: at, behavior: "instant" });
    return [sliding.el.scrollTop, scrollX, scrollY];
  };
  window.castSlideDone = (at) => {
    if (!sliding) return;
    if (at !== null) sliding.el.scrollTo({ top: at, behavior: "instant" });
    if (sliding.hid) {
      for (const one of sliding.still) {
        if (one.was === null) one.el.removeAttribute("style");
        else one.el.setAttribute("style", one.was);
      }
      sliding.hid = false;
    }
  };

  // ---- Full screen. A page can fill the screen with one part of itself and
  // count on Escape to end it, which a Cast screen does not have. So while a
  // part fills it, and only then, a way out is drawn over it. A frame that
  // fills the screen does so in the page around it too, so the page's own
  // window is the one place this has to be. The browser lets nothing outside
  // that part be touched, so view.py asks here about a touch before the page
  // has it.
  if (top) {
    const unfill = document.exitFullscreen.bind(document);
    window.castUnfill = async () => {
      let left = 9;       // a part can fill the screen inside another that does
      while (document.fullscreenElement && left--) await unfill().catch(() => {});
    };
    let out = null;
    window.castOut = (x, y) => {
      if (!document.fullscreenElement || !out) return false;
      const r = out.getBoundingClientRect();
      const on = x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
      if (on) window.castUnfill();
      return on;
    };
    const css = (el, rules) => { for (const name in rules) el.style.setProperty(name, rules[name], "important"); };
    const make = () => {
      const SVG = "http://www.w3.org/2000/svg";
      const side = CAST.edges ? "calc(4.2vw + 4px)" : "16px";
      const mark = document.createElement("div");
      mark.popover = "manual";
      css(mark, { all: "initial", position: "fixed", inset: `16px ${side} auto auto`, display: "block",
                  width: "48px", height: "48px", "border-radius": "50%", background: "rgba(11, 16, 22, 0.72)",
                  "box-shadow": "0 0 0 1px rgba(255, 255, 255, 0.4)" });
      const cross = document.createElementNS(SVG, "svg");
      cross.setAttribute("viewBox", "0 0 48 48");
      css(cross, { display: "block", width: "48px", height: "48px" });
      const line = document.createElementNS(SVG, "path");
      line.setAttribute("d", "M17 17l14 14M31 17L17 31");
      css(line, { stroke: "#fff", "stroke-width": "2.5px", "stroke-linecap": "round", fill: "none" });
      cross.append(line);
      mark.attachShadow({ mode: "closed" }).append(cross);
      return mark;
    };
    addEventListener("fullscreenchange", () => {
      const full = !!document.fullscreenElement;
      if (out) out.remove();
      out = full ? make() : null;
      if (full) {
        (document.body || document.documentElement).append(out);
        out.showPopover();      // over what fills the screen, which nothing else on the page is
      }
      try { window.castFull(full ? "1" : ""); } catch (err) { /* nobody listens */ }
    }, true);
  }

  // ---- Home Assistant, and only its own window: a card can frame another
  // page, and that page gets none of this.
  if (!top || !CAST.house || location.origin !== CAST.origin) return;
  localStorage.setItem("hassTokens", CAST.tokens);
  localStorage.setItem("dockedSidebar", '"always_hidden"');

  // A TECHO5 screen keeps a finger that starts at its side, 40 of
  // every 960 pixels, for itself. brAIn's dashboard then opens its rooms with a tap.
  if (CAST.edges) {
    const inset = () => document.documentElement
      && document.documentElement.style.setProperty("--morph-rail-inset", "calc(4.2vw + 4px)");
    inset();
    addEventListener("DOMContentLoaded", inset);
  }

  const allowed = (url) => {
    try {
      const to = new URL(url, location.href);
      const first = to.pathname.split("/").filter(Boolean)[0];
      return to.origin === location.origin && (first === undefined || CAST.panels.includes(first));
    } catch (err) {
      return false;
    }
  };
  for (const name of ["pushState", "replaceState"]) {
    const real = history[name].bind(history);
    history[name] = (state, title, url) => {
      if (url === undefined || url === null || allowed(url)) real(state, title, url);
    };
  }

  // Moves the frontend itself, with no reload. False: it is not up yet.
  window.castGo = (path) => {
    const app = document.querySelector("home-assistant");
    if (!app || !app.hass || !allowed(path)) return false;
    history.pushState(null, "", path);
    dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    return true;
  };

  // Whether a page is up: signed in, and past the loading screens.
  window.castLoaded = () => {
    const app = document.querySelector("home-assistant");
    if (!app || !app.hass || document.getElementById("ha-launch-screen")) return false;
    const main = app.shadowRoot && app.shadowRoot.querySelector("home-assistant-main");
    const panels = main && main.shadowRoot && main.shadowRoot.querySelector("partial-panel-resolver");
    const panel = panels && panels.firstElementChild;
    return !!panel && panel.tagName !== "HASS-LOADING-SCREEN";
  };

  // ---- The header, hidden. Each bar is inside its component's own shadow
  // root, which no style on the page reaches, so a style goes into the root
  // as it is made, before anything is drawn.
  let bare = CAST.kiosk;
  const BARS = {
    "HUI-ROOT": ".header{display:none!important}",
    "HA-TOP-APP-BAR-FIXED": "header{display:none!important} .mdc-top-app-bar--fixed-adjust,.content{padding-top:0!important}",
    "HASS-LOADING-SCREEN": ".toolbar{display:none!important}",
  };
  const styles = [];
  const attach = Element.prototype.attachShadow;
  Element.prototype.attachShadow = function castAttach(init) {
    const root = attach.call(this, init);
    if (BARS[this.tagName]) {
      const style = document.createElement("style");
      style.textContent = `:host{--header-height:0px!important} ${BARS[this.tagName]}`;
      style.media = bare ? "all" : "not all";
      root.appendChild(style);
      styles.push(new WeakRef(style));
    }
    return root;
  };
  window.castBare = (on) => {
    bare = on;
    for (const ref of styles) {
      const style = ref.deref();
      if (style) style.media = on ? "all" : "not all";
    }
  };
})();
