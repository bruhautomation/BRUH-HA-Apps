// -------------------------------------------------- dashboard card modal


function copyFallback(text) {
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
  ta.remove();
  return ok;
}

function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    return navigator.clipboard.writeText(text).then(() => true, () => copyFallback(text));
  }
  return Promise.resolve(copyFallback(text));
}

// ------------------------------------------------------------ share modal
// Taking a card somewhere else, two ways. As a picture: the card's face —
// title, answer, numbers and chart, no menus and no token count — drawn to
// a PNG you can paste into a message. On a dashboard: brAIn adds a Webpage
// card to the dashboard and view you pick, which is what used to be a
// block of YAML and four steps in another app. The YAML is still here for
// the one case brAIn cannot write, a dashboard kept in YAML.
//
// The chart is model-authored script in a sandboxed frame with no origin
// of its own, so nothing out here can read it. The frame draws ITSELF
// (`snapInFrame`, injected into its srcdoc) and posts back a PNG; this side
// only ever sees pixels. It is a fresh frame at one fixed width rather than
// the one on screen, so a card shared from a phone is the same picture as
// one shared from a desktop.

let cardInfoCache = null;
const shareState = {
  insight: null, blob: null, url: null, dashboards: [], seq: 0, info: null,
};
const SHARE_WIDTH = 720;
const SNAP_FRAME_WIDTH = 664;

// Runs INSIDE the chart's frame, as source text: nothing here may close
// over anything from the panel. It clones the page, inlines the few
// computed styles an animation leaves behind (a line drawn in with a dash
// offset is invisible without them once animations are switched off), and
// draws the clone through an SVG foreignObject onto a canvas.
function snapInFrame(ID) {
  function styles() {
    var out = [];
    var tags = document.querySelectorAll("style");
    for (var i = 0; i < tags.length; i++) out.push(tags[i].textContent);
    return out.join("\n");
  }
  function snap(scale) {
    return new Promise(function (resolve, reject) {
      var body = document.body;
      var w = Math.ceil(document.documentElement.clientWidth || body.scrollWidth);
      var h = Math.ceil(Math.max(body.scrollHeight, body.getBoundingClientRect().height));
      var clone = body.cloneNode(true);
      var src = body.getElementsByTagName("*");
      var dst = clone.getElementsByTagName("*");
      var keep = ["opacity", "transform", "transform-origin", "stroke-dasharray",
        "stroke-dashoffset", "fill-opacity", "stroke-opacity", "visibility", "clip-path"];
      for (var i = 0; i < src.length && i < dst.length; i++) {
        var node = src[i];
        if (node.tagName && node.tagName.toLowerCase() === "canvas") {
          try {
            var pic = document.createElement("img");
            pic.src = node.toDataURL();
            pic.setAttribute("style", "width:" + node.clientWidth + "px;height:" + node.clientHeight + "px");
            dst[i].parentNode.replaceChild(pic, dst[i]);
          } catch (e) { /* a tainted canvas is left out of the picture */ }
          continue;
        }
        var anims = node.getAnimations ? node.getAnimations() : [];
        if (!anims.length) continue;
        var cs = getComputedStyle(node);
        var inline = "";
        for (var j = 0; j < keep.length; j++) {
          var v = cs.getPropertyValue(keep[j]);
          if (v) inline += keep[j] + ":" + v + " !important;";
        }
        dst[i].setAttribute("style", (dst[i].getAttribute("style") || "") + ";" + inline);
      }
      var scripts = clone.getElementsByTagName("script");
      for (var k = scripts.length - 1; k >= 0; k--) scripts[k].parentNode.removeChild(scripts[k]);
      var text = styles();
      var css = text.replace(/(^|[\s,}>])(?::root|html|body)(?=[\s,{:.#\[>])/g, "$1.brsnap");
      var names = text.match(/--[\w-]+/g) || [];
      var rootStyle = getComputedStyle(document.documentElement);
      var vars = "";
      var seen = {};
      for (var n = 0; n < names.length; n++) {
        if (seen[names[n]]) continue;
        seen[names[n]] = 1;
        var val = rootStyle.getPropertyValue(names[n]);
        if (val) vars += names[n] + ":" + val.trim() + ";";
      }
      var bs = getComputedStyle(body);
      var wrap = document.createElement("div");
      wrap.className = "brsnap";
      wrap.setAttribute("style", vars + "width:" + w + "px;margin:0;font-family:" + bs.fontFamily
        + ";color:" + bs.color + ";font-size:" + bs.fontSize + ";line-height:" + bs.lineHeight + ";");
      var sheet = document.createElement("style");
      sheet.textContent = css + "\n*{animation:none !important;transition:none !important}";
      wrap.appendChild(sheet);
      while (clone.firstChild) wrap.appendChild(clone.firstChild);
      var xml = new XMLSerializer().serializeToString(wrap);
      var svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + w + '" height="' + h
        + '"><foreignObject x="0" y="0" width="100%" height="100%">' + xml + "</foreignObject></svg>";
      var img = new Image();
      img.onload = function () {
        try {
          var canvas = document.createElement("canvas");
          canvas.width = w * scale;
          canvas.height = h * scale;
          var ctx = canvas.getContext("2d");
          ctx.scale(scale, scale);
          ctx.drawImage(img, 0, 0);
          resolve({ png: canvas.toDataURL("image/png"), w: w, h: h });
        } catch (e) { reject(e); }
      };
      img.onerror = function () { reject(new Error("the chart could not be drawn")); };
      img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
    });
  }
  window.addEventListener("message", function (ev) {
    var d = ev.data;
    if (!d || d.type !== "bruh-snap" || d.id !== ID || ev.source !== parent) return;
    snap(d.scale || 2).then(function (r) {
      parent.postMessage({ type: "bruh-snapped", id: ID, png: r.png, w: r.w, h: r.h }, "*");
    }, function (e) {
      parent.postMessage({ type: "bruh-snapped", id: ID, error: String((e && e.message) || e) }, "*");
    });
  });
}

const SNAP_SNIPPET = (id) =>
  `<script>(${snapInFrame.toString()})(${jsonInScript(id)});<\/script>`;

function askSnap(frame, frameId) {
  return new Promise((resolve, reject) => {
    let timer = null;
    const onMsg = (ev) => {
      const d = ev.data;
      if (!d || d.type !== "bruh-snapped" || d.id !== frameId) return;
      if (ev.source !== frame.contentWindow) return;
      done();
      if (d.error || !d.png) reject(new Error(d.error || "no picture"));
      else resolve(d);
    };
    const done = () => {
      clearTimeout(timer);
      window.removeEventListener("message", onMsg);
    };
    timer = setTimeout(() => { done(); reject(new Error("the chart did not answer")); }, 8000);
    window.addEventListener("message", onMsg);
    frame.contentWindow.postMessage({ type: "bruh-snap", id: frameId, scale: 2 }, "*");
  });
}

async function snapChart(insight) {
  if (!insight.html) return null;
  const frame = document.createElement("iframe");
  frame.setAttribute("sandbox", "allow-scripts");
  frame.setAttribute("aria-hidden", "true");
  frame.setAttribute("tabindex", "-1");
  frame.className = "snapframe";
  frame.style.width = `${SNAP_FRAME_WIDTH}px`;
  const frameId = `snap-${state.frameSeq++}`;
  frame.dataset.frame = frameId;
  frame.srcdoc = cardDoc(insight.html, frameId) + SIZE_SNIPPET(frameId) + SNAP_SNIPPET(frameId);
  document.body.appendChild(frame);
  try {
    await new Promise((res) => {
      frame.addEventListener("load", res, { once: true });
      setTimeout(res, 5000);
    });
    // The contract allows a draw-in of up to 800ms; a picture taken during
    // it is a chart half drawn.
    await new Promise((res) => setTimeout(res, 1100));
    return await askSnap(frame, frameId);
  } finally {
    frame.remove();
  }
}

// A PNG the chart's frame sent, as pixels. Only a base64 PNG data URL is
// accepted, it is decoded here rather than loaded, and anything else is no
// chart at all.
async function chartBitmap(png) {
  const m = typeof png === "string"
    && png.match(/^data:image\/png;base64,([A-Za-z0-9+/]+={0,2})$/);
  if (!m) return null;
  try {
    const raw = atob(m[1]);
    const bytes = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i += 1) bytes[i] = raw.charCodeAt(i);
    return await createImageBitmap(new Blob([bytes], { type: "image/png" }));
  } catch (e) {
    return null;
  }
}

function shareEyebrow(insight) {
  if (insight.eyebrow) return insight.eyebrow;
  const named = insight.category_title;
  if (named && named !== "Custom") return named;
  const cats = (state.status && state.status.categories) || [];
  const cat = cats.find((c) => c.id === insight.category);
  return cat ? cat.title : "";
}

// The card's face, laid out in the panel's own colours and drawn to a PNG.
async function composeCardImage(insight, chart) {
  const root = getComputedStyle(document.documentElement);
  const v = (name, fallback) => root.getPropertyValue(name).trim() || fallback;
  const surface = v("--surface", "#ffffff");
  const ink = v("--ink", "#0a1622");
  const ink2 = v("--ink-2", "#33506a");
  const ink3 = v("--ink-3", "#7e96aa");
  const tile = v("--surface-2", "#e8f1f8");
  const line = v("--hairline", "rgba(10,22,34,0.1)");
  const font = 'system-ui,-apple-system,"Segoe UI",sans-serif';
  const add = (parent, tag, style, text) => {
    const node = document.createElement(tag);
    node.setAttribute("style", style);
    if (text != null) node.textContent = text;
    if (parent) parent.appendChild(node);
    return node;
  };
  const box = add(null, "div", `width:${SHARE_WIDTH}px;box-sizing:border-box;`
    + `padding:26px 28px 20px;background:${surface};color:${ink};font-family:${font};`
    + "display:flex;flex-direction:column;gap:14px");
  const head = add(box, "div", "display:flex;flex-direction:column;gap:3px");
  const eyebrow = shareEyebrow(insight);
  if (eyebrow) add(head, "div", `font-size:12px;font-weight:600;color:${ink3}`, eyebrow);
  add(head, "div", "font-size:20px;font-weight:600;line-height:1.4", insight.title || "");
  if (insight.summary) {
    const [lead, rest] = splitLead(insight.summary);
    const sum = add(box, "div", `font-size:14px;line-height:1.45;color:${ink2}`);
    if (lead) add(sum, "strong", `color:${ink}`, lead);
    sum.appendChild(document.createTextNode(lead ? ` ${rest}` : rest));
  }
  const hls = (insight.highlights || []).filter((h) => h && h.label).slice(0, 6);
  if (hls.length) {
    const cols = hls.length <= 4 ? hls.length : 3;
    const grid = add(box, "div", "display:grid;gap:8px;"
      + `grid-template-columns:repeat(${cols},minmax(0,1fr))`);
    hls.forEach((h) => {
      const t = add(grid, "div", `background:${tile};border-radius:10px;padding:10px 12px;`
        + "display:flex;flex-direction:column;gap:3px");
      const made = madeAt(insight);
      add(t, "div", `font-size:12px;color:${ink3}`, tileNow(h.label, made));
      add(t, "div", "font-size:20px;font-weight:600;line-height:1.2",
        tileNow(h.value != null ? h.value : "—", made));
      if (h.delta) add(t, "div", `font-size:12px;color:${ink2}`, tileNow(h.delta, made));
    });
  }
  // The chart is NOT an <img> in the markup. Its PNG arrives in a message
  // from a frame running model-authored script, so nothing it sends is
  // ever used as a URL: the bytes are decoded into a bitmap, a spacer of
  // the right height holds its place in the layout, and the bitmap is
  // painted onto the canvas at the spacer's position afterwards.
  const bitmap = chart ? await chartBitmap(chart.png) : null;
  let spacer = null;
  if (bitmap) {
    const inner = SHARE_WIDTH - 56;
    spacer = add(box, "div", `width:${inner}px;`
      + `height:${Math.round(inner * bitmap.height / bitmap.width)}px`);
  }
  const foot = add(box, "div", `display:flex;justify-content:space-between;`
    + `padding-top:10px;border-top:1px solid ${line};font-size:12px;color:${ink3}`);
  add(foot, "span", "font-weight:700", "brAIn");
  const when = insight.generated_at ? new Date(insight.generated_at) : null;
  add(foot, "span", "", when && !isNaN(when.getTime())
    ? `Analysed ${shortDate(when.getTime() / 1000)}, ${fmtClock(when.getTime() / 1000)}`
    : "");

  const holder = add(document.body, "div", "position:fixed;left:-20000px;top:0");
  holder.appendChild(box);
  try {
    const height = Math.ceil(box.getBoundingClientRect().height);
    const slot = spacer ? {
      x: spacer.offsetLeft, y: spacer.offsetTop,
      w: spacer.offsetWidth, h: spacer.offsetHeight,
    } : null;
    const xml = new XMLSerializer().serializeToString(box);
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${SHARE_WIDTH}" `
      + `height="${height}"><foreignObject x="0" y="0" width="100%" height="100%">`
      + `${xml}</foreignObject></svg>`;
    const img = new Image();
    await new Promise((res, rej) => {
      img.onload = res;
      img.onerror = () => rej(new Error("the card could not be drawn"));
      img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
    });
    const scale = 2;
    const canvas = document.createElement("canvas");
    canvas.width = SHARE_WIDTH * scale;
    canvas.height = height * scale;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = surface;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.scale(scale, scale);
    ctx.drawImage(img, 0, 0);
    if (bitmap && slot) ctx.drawImage(bitmap, slot.x, slot.y, slot.w, slot.h);
    return await new Promise((res, rej) => canvas.toBlob(
      (b) => (b ? res(b) : rej(new Error("no image"))), "image/png"));
  } finally {
    holder.remove();
  }
}

async function drawShare(seq) {
  const shot = $("#shareShot");
  const note = $("#shareShotNote");
  const insight = shareState.insight;
  let chart = null;
  let chartErr = "";
  try {
    chart = await snapChart(insight);
  } catch (e) {
    chartErr = e.message;
  }
  if (seq !== shareState.seq) return;
  let blob = null;
  try {
    blob = await composeCardImage(insight, chart);
  } catch (e) {
    if (seq !== shareState.seq) return;
    shot.textContent = "";
    shot.appendChild(el("span", "hint",
      `This browser would not draw the card as a picture (${e.message}). `
      + "Adding it to a dashboard below still works."));
    return;
  }
  if (seq !== shareState.seq) return;
  if (shareState.url) URL.revokeObjectURL(shareState.url);
  shareState.blob = blob;
  shareState.url = URL.createObjectURL(blob);
  shot.textContent = "";
  const img = el("img");
  img.src = shareState.url;
  img.alt = `Picture of the card “${insight.title || ""}”`;
  shot.appendChild(img);
  $("#shareCopy").disabled = false;
  $("#shareDownload").disabled = false;
  // Said, never silent: a picture with the chart missing looks like a
  // card that never had one.
  note.textContent = chartErr
    ? `The chart could not be included (${chartErr}) — the picture has the `
      + "answer and the numbers."
    : "";
  note.classList.toggle("hidden", !chartErr);
}

async function copyShareImage() {
  const blob = shareState.blob;
  if (!blob) return;
  try {
    if (!navigator.clipboard || !window.ClipboardItem || !window.isSecureContext) {
      throw new Error("no clipboard");
    }
    await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })]);
    toast("Copied — paste the picture anywhere");
  } catch (e) {
    // Home Assistant's ingress frame and several phones refuse an image on
    // the clipboard outright, with no way to ask first. The picture is on
    // screen, which is the fallback: right-click or long-press it.
    toast("This browser won't let brAIn copy a picture — right-click or "
      + "long-press the picture above to copy it, or use Download");
  }
}

function downloadShareImage() {
  if (!shareState.url) return;
  const title = (shareState.insight && shareState.insight.title) || "brain-card";
  const name = title.toLowerCase().replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "").slice(0, 60) || "brain-card";
  const a = document.createElement("a");
  a.href = shareState.url;
  a.download = `${name}.png`;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

// How tall the dashboard card should be, as Home Assistant's Webpage card
// wants it: a percentage of its width. Read off the card as it is drawn
// here, because that is the best guess anybody has of how tall the page
// will be; a card that is not on screen gets an ordinary shape.
function shareAspect(show) {
  const id = shareState.insight && shareState.insight.id;
  const card = id && document.querySelector(`.card[data-id="${CSS.escape(id)}"]`);
  const target = card && (show === "chart" ? card.querySelector(".viz iframe") : card);
  if (!target) return show === "chart" ? 60 : 90;
  const r = target.getBoundingClientRect();
  if (!r.width || !r.height) return show === "chart" ? 60 : 90;
  const pad = show === "chart" ? 0 : -40;   // no head buttons, no foot
  return Math.round(Math.min(Math.max((r.height + pad) / r.width * 100, 25), 300));
}

function shareUrl(show) {
  const info = shareState.info;
  if (!info || !shareState.insight) return "";
  const url = `${info.local_dir}/${shareState.insight.id}${info.local_suffix}`;
  return show === "chart" ? url : url.replace(/\.html$/, ".card.html");
}

function fillShareYaml() {
  const show = $("#shareShow").value;
  const url = shareUrl(show);
  if (!url) return;
  const lines = ["type: iframe", `url: ${url}`, `aspect_ratio: ${shareAspect(show)}%`];
  if (show === "chart") {
    // Home Assistant keeps this title: a card made again and again is
    // named, not headed by today's news (`_dashboard_card`).
    const i = shareState.insight;
    lines.push(`title: ${((!i.id.startsWith("custom-") && i.category_title)
        || i.title || "Insight")
      .replace(/[:#"\n]/g, " ").trim()}`);
  }
  $("#cardYaml").textContent = lines.join("\n");
}

function onShareDash() {
  const d = shareState.dashboards[Number($("#shareDash").value)];
  const views = $("#shareView");
  views.textContent = "";
  const warn = $("#shareDashWarn");
  const reason = d ? d.reason : "";
  warn.textContent = reason;
  warn.classList.toggle("hidden", !reason);
  (d && d.views ? d.views : []).forEach((view) => {
    const opt = el("option", null, view.title);
    opt.value = String(view.index);
    views.appendChild(opt);
  });
  views.disabled = !(d && d.views && d.views.length);
  $("#shareAdd").disabled = !(d && d.editable && d.views && d.views.length);
  if (d && d.editable && !(d.views || []).length) {
    warn.textContent = "This dashboard has no views yet — add one in Home Assistant first.";
    warn.classList.remove("hidden");
  }
}

async function loadShareDashboards(seq) {
  const sel = $("#shareDash");
  sel.textContent = "";
  sel.appendChild(el("option", null, "Loading…"));
  sel.disabled = true;
  $("#shareView").textContent = "";
  $("#shareAdd").disabled = true;
  let res = null;
  try {
    res = await api("api/dashboards");
  } catch (e) {
    res = { dashboards: [], error: e.message };
  }
  if (seq !== shareState.seq) return;
  shareState.dashboards = res.dashboards || [];
  sel.textContent = "";
  shareState.dashboards.forEach((d, i) => {
    const opt = el("option", null, d.editable ? d.title : `${d.title} (can't add here)`);
    opt.value = String(i);
    sel.appendChild(opt);
  });
  sel.disabled = !shareState.dashboards.length;
  const first = shareState.dashboards.findIndex((d) => d.editable);
  if (first >= 0) sel.value = String(first);
  if (res.error && !shareState.dashboards.length) {
    const warn = $("#shareDashWarn");
    warn.textContent = res.error;
    warn.classList.remove("hidden");
    return;
  }
  onShareDash();
}

async function addShareToDashboard() {
  const d = shareState.dashboards[Number($("#shareDash").value)];
  if (!d || !shareState.insight) return;
  const show = $("#shareShow").value;
  const btn = $("#shareAdd");
  btn.disabled = true;
  const note = $("#shareDashNote");
  try {
    const res = await api(`api/card/${shareState.insight.id}/dashboard`, {
      method: "POST",
      body: JSON.stringify({
        url_path: d.url_path, view: Number($("#shareView").value),
        show, aspect: shareAspect(show),
      }),
    });
    note.textContent = `Added to ${d.title} → ${res.view}. It shows the latest `
      + "run and changes whenever brAIn refreshes this card.";
    toast(`Added to ${d.title} → ${res.view}`);
  } catch (e) {
    note.textContent = e.message;
  } finally {
    btn.disabled = false;
  }
}

async function openShare(insight) {
  shareState.seq += 1;
  const seq = shareState.seq;
  shareState.insight = insight;
  shareState.blob = null;
  $("#shareTitle").textContent = `Share — ${insight.title || "card"}`;
  const shot = $("#shareShot");
  shot.textContent = "";
  shot.appendChild(el("span", "hint", "Drawing the card…"));
  $("#shareShotNote").classList.add("hidden");
  $("#shareCopy").disabled = true;
  $("#shareDownload").disabled = true;
  $("#shareDashWarn").classList.add("hidden");
  $("#shareDashNote").textContent = "";
  $("#cardYaml").textContent = "Loading…";
  openBox("#shareModal");
  drawShare(seq);
  loadShareDashboards(seq);
  try {
    if (!cardInfoCache) cardInfoCache = await api("api/card_info");
  } catch (e) {
    $("#cardYaml").textContent = "Could not load card info: " + e.message;
    return;
  }
  if (seq !== shareState.seq) return;
  shareState.info = cardInfoCache;
  if (!cardInfoCache.www_cards) {
    $("#cardYaml").textContent = "Dashboard cards are unavailable: the add-on could "
      + "not write to /config/www. Check that the /config mount is writable and "
      + "restart the add-on.";
    return;
  }
  fillShareYaml();
  // The panel shares Home Assistant's origin (ingress), so it can check
  // that /local is really being served before promising a card will load.
  try {
    const probe = await fetch(shareUrl("card"), { cache: "no-store" });
    if (!probe.ok) throw new Error(String(probe.status));
  } catch (e) {
    if (seq !== shareState.seq) return;
    const warn = $("#shareDashWarn");
    warn.textContent = "Home Assistant isn't serving brAIn's cards yet — its www "
      + "folder was just created. Restart Home Assistant once (Settings → System → "
      + "⋮ → Restart Home Assistant), then the card will load.";
    warn.classList.remove("hidden");
  }
}

$("#shareCopy").addEventListener("click", copyShareImage);
$("#shareDownload").addEventListener("click", downloadShareImage);
$("#shareDash").addEventListener("change", onShareDash);
$("#shareShow").addEventListener("change", fillShareYaml);
$("#shareAdd").addEventListener("click", addShareToDashboard);
$("#cardCopy").addEventListener("click", () => {
  copyText($("#cardYaml").textContent).then((ok) =>
    toast(ok ? "YAML copied — paste it into a dashboard card" :
      "Copy failed — select the YAML and copy manually"));
});
$("#shareClose").addEventListener("click", () => closeBox("#shareModal"));
$("#shareModal").addEventListener("click", (ev) => {
  if (ev.target === $("#shareModal")) closeBox("#shareModal");
});

// ------------------------------------------------------------------ boot

$("#reportSearch")?.addEventListener("input", (ev) => {
  state.query = ev.currentTarget.value;
  render();
});

$("#askForm")?.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const q = $("#askInput").value.trim();
  if (!q) return;
  $("#askInput").value = "";
  // No optimistic toast: whether this is a question or a study session is
  // decided server-side (LEARN_RE), and a second copy of that rule here
  // would drift into telling you the wrong thing is happening.
  await generate(null, q);
});

// Coming back to the tab/app: poll immediately — mobile webviews suspend
// timers in the background, so the completed state may be waiting for us.
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible") return;
  refreshStatus().then(async () => {
    if (anyActive()) return;
    await refreshInsights().catch(() => {});
    renderIfChanged();
  }).catch(() => {});
  api("api/auth/setup/status").then((st) => {
    if (["starting", "awaiting_code", "working"].includes(st.phase)) pollSetup();
  }).catch(() => {});
});

(async function init() {
  adoptSetupScreens();
  bindSetup();
  try {
    await Promise.all([refreshStatus(), refreshInsights()]);
  } catch (e) {
    toast("Could not reach the add-on: " + e.message);
  }
  await refreshOnboarding();
  if (!obState.onboarded) obPoll();
  render();
  fastPoll();
  // Today is where the panel lands, so its lists are fetched at boot: the
  // queue, the findings under it, the suggestions, To Do and the two
  // cards no store owns. The badge is the queue's count.
  refreshToday().then(() => { if (currentView === "findings") renderFindings(); });
  // Reports' two rows under the grid are read when Reports is opened; at
  // boot only if the panel happens to land there.
  if (currentView === "insights") {
    refreshIdeas().then(renderIdeas);
    refreshDeepReview();
  }
  // resume a guided sign-in if one is mid-flight (page reload)
  try {
    const st = await api("api/auth/setup/status");
    if (["starting", "awaiting_code", "working"].includes(st.phase)) pollSetup();
  } catch (e) { /* ignore */ }
})();

