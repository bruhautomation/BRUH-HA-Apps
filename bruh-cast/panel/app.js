/* BRUH Cast: the page.
 *
 * Every URL is relative: ingress serves this under /api/hassio_ingress/<token>/.
 */
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const el = (tag, attrs = {}, ...kids) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  node.append(...kids.flat().filter((kid) => kid));
  return node;
};

let state = null;
let toastTimer = 0;

function toast(text, bad = false) {
  const box = $("#toast");
  // Over an open dialog, which sits above everything else on the page.
  const open = $("dialog[open]");
  (open || document.body).append(box);
  box.textContent = text;
  box.className = bad ? "toast bad" : "toast";
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, bad ? 9000 : 4000);
}

async function api(path, body) {
  const res = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error((data && data.error) || `The app answered ${res.status}.`);
  return data;
}

/* One press: the button waits, the answer is said, the page is read again. */
async function act(action, body, button) {
  if (button) button.disabled = true;
  try {
    const said = await api(`api/do/${action}`, body);
    toast(said.message);
    return true;
  } catch (err) {
    toast(err.message, true);
    return false;
  } finally {
    if (button) button.disabled = false;
    refresh();
  }
}

/* -- what can be shown ----------------------------------------------------- */

function choices() {
  const out = [];
  for (const board of state.dashboards) {
    out.push({ title: board.title, target: board.path, under: "" });
    for (const view of board.views) out.push({ title: view.title, target: view.path, under: board.title });
  }
  for (const page of state.pages) out.push({ title: page.name, target: `web:${page.name}`, under: "", web: true });
  return out;
}

function openShow(screen) {
  $("#showTitle").textContent = `Show on ${screen.name}`;
  $("#showFind").value = "";
  const list = $("#choices");
  const draw = () => {
    const want = $("#showFind").value.trim().toLowerCase();
    list.replaceChildren(...choices()
      .filter((c) => !want || `${c.under} ${c.title}`.toLowerCase().includes(want))
      .map((c) => el("button", {
        class: c.under && !want ? "choice view" : "choice", type: "button",
        onclick: () => {
          $("#showDialog").close();
          toast(`Putting ${c.title} on ${screen.name}…`);
          act("show", { screen: screen.id, target: c.target, seconds: Number($("#showFor").value) });
        },
      }, el("span", { text: c.title }), el("span", { class: "muted", text: c.web ? "Web page" : (want && c.under) || "" }))));
    if (!list.children.length) list.append(el("p", { class: "choice muted", text: "Nothing by that name." }));
  };
  $("#showFind").oninput = draw;
  draw();
  $("#showDialog").showModal();
}

/* -- a screen's settings --------------------------------------------------- */

function openSettings(screen) {
  const form = $("#setForm");
  $("#setTitle").textContent = screen.name;
  form.elements.name.value = screen.name;
  const home = form.elements.home;
  const all = choices();
  if (screen.home && !all.some((c) => c.target === screen.home)) all.unshift({ title: screen.home_title || screen.home, target: screen.home, under: "" });
  home.replaceChildren(...all.map((c) => el("option", { value: c.target, text: c.under ? `${c.under} / ${c.title}` : c.title })));
  home.value = screen.home;
  form.elements.kiosk.checked = screen.kiosk;
  form.elements.zoom.value = screen.zoom;
  form.elements.theme.value = screen.theme;
  const back = form.elements.return_minutes;
  if (![...back.options].some((o) => Number(o.value) === screen.return_minutes)) {
    back.append(el("option", { value: screen.return_minutes, text: `After ${screen.return_minutes} minutes without a touch` }));
  }
  back.value = screen.return_minutes;
  const zoom = () => { $("#zoomOut").textContent = `${Math.round(form.elements.zoom.value * 100)}%`; };
  form.elements.zoom.oninput = zoom;
  zoom();
  form.onsubmit = async (event) => {
    event.preventDefault();
    const next = {
      name: form.elements.name.value.trim(), home: home.value, kiosk: form.elements.kiosk.checked,
      zoom: Number(form.elements.zoom.value), theme: form.elements.theme.value, return_minutes: Number(back.value),
    };
    const changes = Object.fromEntries(Object.entries(next).filter(([k, v]) => v !== screen[k]));
    if (!Object.keys(changes).length || await act("set", { screen: screen.id, changes }, $(".primary", form))) $("#setDialog").close();
  };
  const remove = $("#removeBtn");
  remove.textContent = "Remove screen";
  remove.onclick = async () => {
    if (remove.textContent !== "Really remove?") { remove.textContent = "Really remove?"; return; }
    if (await act("remove", { screen: screen.id }, remove)) $("#setDialog").close();
  };
  $("#setDialog").showModal();
}

/* -- drawing --------------------------------------------------------------- */

const cards = new Map();

function card(screen) {
  let node = cards.get(screen.id);
  if (!node) {
    node = el("article", { class: "card" },
      el("button", { class: "glass", type: "button" }, el("span"), el("img", { alt: "", hidden: true })),
      el("div", { class: "card-in" },
        el("div", { class: "what" },
          el("div", { class: "name" }, el("span", { class: "dot" }), el("h3")),
          el("p", { class: "muted showing" }), el("p", { class: "trouble", hidden: true })),
        el("div", { class: "row" },
          el("button", { class: "btn show", text: "Show something" }),
          el("button", { class: "btn home", text: "Back to its dashboard" }),
          el("button", { class: "btn settings", text: "Settings" }))));
    cards.set(screen.id, node);
  }
  const on = screen.connected;
  const device = screen.kind === "device";
  $(".dot", node).className = on ? "dot on" : "dot";
  $("h3", node).textContent = screen.name;
  const until = screen.until ? ` until ${new Date(screen.until * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}` : "";
  $(".showing", node).textContent = on ? `${screen.showing_title}${until} · ${screen.size}`
    : `Not connected${screen.home_title ? ` · ${screen.home_title}` : ""}`;
  $(".trouble", node).textContent = screen.problem;
  $(".trouble", node).hidden = !screen.problem;
  $(".glass span", node).textContent = on ? "Loading…" : device ? "On its clock, or off" : "Open the address on it to connect";
  const glass = $(".glass", node);
  glass.disabled = !on && !device;
  glass.setAttribute("aria-label", `Show something on ${screen.name}`);
  glass.onclick = $(".show", node).onclick = () => openShow(screen);
  $(".show", node).hidden = !on && !device;
  $(".home", node).hidden = !(on && (screen.temporary || screen.showing !== screen.home));
  $(".home", node).onclick = (event) => act("go_home", { screen: screen.id }, event.currentTarget);
  $(".settings", node).onclick = () => openSettings(screen);
  const img = $("img", node);
  if (on) {
    const next = new Image();
    next.onload = () => { img.src = next.src; img.hidden = false; };
    next.src = `api/screens/${screen.id}/picture?w=640&t=${Date.now()}`;
  } else {
    img.hidden = true;
  }
  return node;
}

function draw() {
  const problem = $("#problem");
  problem.hidden = !state.problem;
  problem.textContent = state.problem === "signin"
    ? "BRUH Cast has no sign-in to Home Assistant yet. Set up its integration under Settings › Devices & services, and it gets one within a minute."
    : state.problem;

  const waiting = $("#waiting");
  waiting.hidden = !state.waiting.length;
  waiting.replaceChildren(...state.waiting.map((w) => el("div", { class: "card wants" },
    el("div", { class: "what" }, el("h3", { text: `${w.name} wants to be let in` }),
      el("p", { class: "muted", text: `It shows the code ${w.code.slice(0, 3)} ${w.code.slice(3)}. Check that it matches. ${w.controls ? "It will control one room." : "It will see and use your dashboards."}` })),
    el("button", { class: "btn", text: "Turn away", onclick: (e) => act("refuse", { code: w.code }, e.currentTarget) }),
    el("button", { class: "btn primary", text: "Let it in", onclick: (e) => act("approve", { code: w.code }, e.currentTarget) }))));

  $("#count").textContent = state.screens.length ? `${state.screens.filter((s) => s.connected).length} of ${state.screens.length} on` : "";
  $("#empty").hidden = state.screens.length > 0;
  const nodes = state.screens.map(card);
  const grid = $("#screens");
  if (nodes.length !== grid.children.length || nodes.some((n, i) => n !== grid.children[i])) grid.replaceChildren(...nodes);

  $("#pages").replaceChildren(...state.pages.map((p) => el("li", {},
    el("div", { class: "what" }, el("strong", { text: p.name }), el("span", { class: "muted", text: p.url })),
    el("button", { class: "btn small", text: "Remove", "aria-label": `Remove ${p.name}`, onclick: (e) => act("remove_page", { name: p.name }, e.currentTarget) }))));

  drawControls();

  $("#viewerText").textContent = state.viewer
    ? "Open this address in its browser. It shows a six-digit code: type the code here."
    : "Port 8112 is turned off, so a browser cannot connect. Turn it on under the app's Configuration › Network.";
  $("#viewerUrl").textContent = state.viewer;
  $("#codeForm").hidden = !state.viewer;
  $("#server").textContent = state.server || "Port 9555 is turned off";
  $("#devices").replaceChildren(...(state.devices.length ? state.devices.map((d) => el("div", { class: "device" },
    el("div", { class: "what" }, el("strong", { text: d.name }), el("span", { class: "muted", text: d.area })),
    el("button", { class: "btn primary", text: "Connect", onclick: async (e) => {
      toast(`Connecting ${d.name}…`);
      if (await act("connect_device", { device: d.node }, e.currentTarget)) $("#addDialog").close();
    } }))) : [el("p", { class: "muted", text: state.screens.some((s) => s.kind === "device")
    ? "Every TECHO5 device Home Assistant has is connected." : "Home Assistant has no TECHO5 device with a screen." })]));
}

let reading = false;
async function refresh() {
  if (reading) return;
  reading = true;
  try {
    state = await api("api/state");
    draw();
  } catch (err) {
    $("#problem").hidden = false;
    $("#problem").textContent = "BRUH Cast is not answering. This page keeps trying.";
  } finally {
    reading = false;
  }
}

$("#addBtn").onclick = $("#emptyAdd").onclick = () => $("#addDialog").showModal();
for (const button of document.querySelectorAll("[data-close]")) button.onclick = () => button.closest("dialog").close();
$("#codeForm").onsubmit = async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  if (await act("approve", { code: form.elements.code.value }, $("button", form))) { form.reset(); $("#addDialog").close(); }
};
$("#pageForm").onsubmit = async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const f = form.elements;
  if (await act("set_page", { name: f.name.value, url: f.url.value, refresh: Number(f.refresh.value) }, $("button", form))) form.reset();
};
$("#keyBtn").onclick = async (event) => {
  const button = event.currentTarget;
  try {
    button.replaceWith(document.createTextNode((await api("api/key")).key));
  } catch (err) {
    toast(err.message, true);
  }
};

refresh();
setInterval(() => { if (!document.hidden) refresh(); }, 4000);
