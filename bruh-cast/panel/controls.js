/* Room controls on the page: the devices that have them, and what each room holds.
 * Uses `$`, `el`, `act`, `api`, `toast` and `state` of app.js. */
"use strict";

const PARTS = {
  lights: "Lights", knob: "Dial", blinds: "Blinds", lock: "Lock", switches: "Switches", scenes: "Scene keys",
  more: "Also allowed",
};
const TIMES = { morning: "5 to 11 AM", day: "11 AM to 5 PM", evening: "After 5 PM, or after sunset", night: "9 PM to 5 AM" };
let controlsDrawn = "";

function drawControls() {
  const now = JSON.stringify(state.controls);
  if (now === controlsDrawn) return;
  controlsDrawn = now;
  const { screens, rooms, install } = state.controls;
  const named = Object.fromEntries(rooms.map((r) => [r.id, r.name]));
  $("#controlScreens").replaceChildren(...screens.map((s) => el("li", {},
    el("span", { class: s.connected ? "dot on" : "dot" }),
    el("div", { class: "what" }, el("strong", { text: s.name }),
      el("span", { class: "muted", text: `${named[s.room] || "No room picked"}${s.connected ? "" : " · Not connected"}` }),
      s.old && el("span", { class: "muted", text: "It draws the standard layout until its add-on is updated: System › Add-ons on its setup page." }),
      s.problem && el("span", { class: "bad", text: s.problem })),
    s.room && el("button", { class: "btn small", text: "Layout", onclick: () => openLayout(s.room, named[s.room] || "Room") }),
    s.room && el("button", { class: "btn small", text: "Edit room", onclick: () => openRoom(s.room, named[s.room] || "Room") }),
    el("button", { class: s.room ? "btn small" : "btn small primary", text: s.room ? "Settings" : "Pick its room", onclick: () => openControl(s, rooms) }))));
  $("#controlInstall").textContent = install || "Port 8112 is turned off, so a device cannot get it. Turn it on under the app's Configuration › Network.";
}

function openControl(screen, rooms) {
  const form = $("#controlForm");
  const f = form.elements;
  $("#controlTitle").textContent = screen.name;
  f.name.value = screen.name;
  f.room.replaceChildren(...rooms.map((r) => el("option", { value: r.id, text: r.name })));
  f.room.value = screen.room;
  f.idle.value = screen.idle;
  for (const key of ["back", "first", "card"]) f[key].checked = screen[key];
  form.onsubmit = async (event) => {
    event.preventDefault();
    const next = { name: f.name.value.trim(), room: f.room.value, idle: Number(f.idle.value), back: f.back.checked, first: f.first.checked, card: f.card.checked };
    const changes = Object.fromEntries(Object.entries(next).filter(([k, v]) => v !== screen[k]));
    if (!Object.keys(changes).length || await act("controls_set", { id: screen.id, changes }, $(".primary", form))) $("#controlDialog").close();
  };
  const remove = $("#controlRemove");
  remove.textContent = "Remove";
  remove.onclick = async () => {
    if (remove.textContent !== "Really remove?") { remove.textContent = "Really remove?"; return; }
    if (await act("controls_remove", { id: screen.id }, remove)) $("#controlDialog").close();
  };
  $("#controlDialog").showModal();
}

async function openRoom(id, title) {
  let room;
  try {
    room = await api(`api/rooms/${encodeURIComponent(id)}`);
  } catch (err) {
    toast(err.message, true);
    return;
  }
  $("#roomTitle").textContent = title;
  const wanted = Object.fromEntries(Object.keys(PARTS).map((p) => [p, room.plan[p].map((r) => ({ ...r }))]));
  const names = {};
  for (const rows of Object.values(room.choices)) for (const r of rows) names[r.id] = r.name;

  const part = (key) => {
    const box = el("section", { class: "part" });
    const redraw = () => {
      const rows = wanted[key];
      const move = (i, by) => { rows.splice(i + by, 0, ...rows.splice(i, 1)); redraw(); };
      const left = room.choices[key].filter((c) => !rows.some((r) => r.id === c.id));
      const group = (label, list) => list.length && el("optgroup", { label }, list.map((c) => el("option", { value: c.id, text: c.name })));
      box.replaceChildren(el("h3", { text: PARTS[key] }), ...rows.map((r, i) => el("div", { class: "room-row" },
        el("input", { type: "text", maxlength: 30, value: r.name, title: `${names[r.id] || ""} (${r.id})`, "aria-label": `Name for ${names[r.id] || r.id}`,
          oninput: (e) => { r.name = e.target.value; } }),
        rows.length > 1 && el("button", { type: "button", class: "btn small", text: "↑", "aria-label": `Move ${r.name} up`, disabled: i === 0, onclick: () => move(i, -1) }),
        el("button", { type: "button", class: "btn small", text: "Remove", "aria-label": `Remove ${r.name}`, onclick: () => { rows.splice(i, 1); redraw(); } }))),
      ...(rows.length < room.limits[key] && left.length ? [el("select", {
        "aria-label": `Add to ${PARTS[key]}`,
        onchange: (e) => { const c = left.find((x) => x.id === e.target.value); if (c) { rows.push({ id: c.id, name: "" }); redraw(); } },
      }, el("option", { value: "", text: "Add…" }), group("In this room", left.filter((c) => c.here)), group("Elsewhere", left.filter((c) => !c.here)))] : []),
      ...(!rows.length && !left.length ? [el("p", { class: "muted", text: "Home Assistant has none." })] : []));
      if (key === "lock") box.append(el("p", { class: "muted", text: "A lock and switches take the blinds' place, so they show in a room without blinds. A lock that wants a code cannot be here." }));
      if (key === "more") box.append(el("p", { class: "muted", text: "Things a layout of yours may use besides the room's own: another room's light, a lock, a switch, a script, an alarm, a camera. They are not in the standard layout." }));
    };
    redraw();
    return box;
  };

  const keys = el("section", { class: "part" }, el("h3", { text: "The key that changes with the day" }));
  const nowInputs = {};
  for (const [time, when] of Object.entries(TIMES)) {
    const row = room.now[time];
    const name = el("input", { type: "text", maxlength: 24, value: row.name, "aria-label": `Name, ${when}` });
    const run = el("select", { "aria-label": `Scene, ${when}` }, el("option", { value: "", text: "No scene" }),
      room.choices.scenes.map((c) => el("option", { value: c.id, text: c.name })));
    run.value = row.run;
    const blinds = el("select", { "aria-label": `Blinds, ${when}` }, el("option", { value: "", text: "Leave blinds" }),
      el("option", { value: "open", text: "Open blinds" }), el("option", { value: "close", text: "Close blinds" }));
    blinds.value = row.blinds;
    nowInputs[time] = { name, run, blinds };
    keys.append(el("div", { class: "field" }, el("span", { text: when }), el("div", { class: "room-now" }, name, run, blinds)));
  }
  $("#roomParts").replaceChildren(...Object.keys(PARTS).map(part), keys);

  // Only what somebody changed is kept, so the rest goes on being found by itself.
  const before = { ...Object.fromEntries(Object.keys(PARTS).map((p) => [p, JSON.stringify(room.plan[p])])), now: JSON.stringify(readNow()) };
  function readNow() {
    return Object.fromEntries(Object.entries(nowInputs).map(([k, i]) => [k, { name: i.name.value, run: i.run.value, blinds: i.blinds.value }]));
  }
  const form = $("#roomForm");
  form.onsubmit = async (event) => {
    event.preventDefault();
    const next = { ...wanted, now: readNow() };
    const changed = Object.fromEntries(Object.entries(next).filter(([k, v]) => JSON.stringify(v) !== before[k]));
    if (!Object.keys(changed).length || await act("controls_room", { room: id, wanted: changed }, $(".primary", form))) $("#roomDialog").close();
  };
  const reset = $("#roomReset");
  reset.hidden = !room.chosen;
  reset.onclick = async () => { if (await act("controls_room", { room: id, wanted: null }, reset)) $("#roomDialog").close(); };
  $("#roomDialog").showModal();
}

/* What a room's controls look like: a picture of each page, and the file behind it. */
async function openLayout(room, title) {
  const text = $("#layoutText");
  let now = {};
  let page = 1;
  let shown = 0;
  $("#layoutTitle").textContent = title;
  $("#layoutMore").open = false;

  const ask = async (what, button) => {
    const mine = ++shown;
    if (button) button.disabled = true;
    try {
      const said = await api("api/do/layout", { room, page, ...what });
      if (mine !== shown) return;
      if (said.text !== undefined) { text.value = said.text; now = said; }
      draw(said);
      say(what.do === "get" ? "" : said.message);
    } catch (err) {
      say(err.message, true);
    } finally {
      if (button) button.disabled = false;
      $("#layoutUndo").disabled = !now.undo;
      $("#layoutStandard").disabled = !now.own;
    }
  };
  // Said here and not in a toast, which is behind an open dialog.
  const say = (words, wrong) => { $("#layoutSaid").textContent = words; $("#layoutSaid").className = wrong ? "bad" : "muted"; };
  const trying = () => (text.value === now.text ? { do: "get" } : { do: "try", text: text.value });
  const draw = (said) => {
    $("#layoutPicture").src = `data:image/png;base64,${said.picture}`;
    $("#layoutPicture").alt = `${title}, ${said.pages[page - 1]}`;
    $("#layoutPages").replaceChildren(...(said.pages.length > 1 ? said.pages.map((name, i) => el("button", {
      type: "button", class: "btn small", text: name, "aria-pressed": String(i + 1 === page),
      onclick: (e) => { page = i + 1; ask(trying(), e.target); } })) : []));
    $("#layoutProblem").textContent = said.problem;
    $("#layoutFile").textContent = said.file;
  };
  $("#layoutUndo").onclick = (e) => { page = 1; ask({ do: "undo" }, e.target); };
  $("#layoutStandard").onclick = (e) => { page = 1; ask({ do: "standard" }, e.target); };
  $("#layoutTry").onclick = (e) => ask(trying(), e.target);
  $("#layoutSave").onclick = (e) => ask({ do: "save", text: text.value }, e.target);
  $("#layoutPicture").removeAttribute("src");
  $("#layoutPages").replaceChildren();
  $("#layoutProblem").textContent = "";
  say("");
  text.value = "";
  $("#layoutDialog").showModal();
  await ask({ do: "get" });
}
