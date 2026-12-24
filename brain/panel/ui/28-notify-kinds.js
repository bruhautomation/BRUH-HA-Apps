// ---------------------------------------------------------------------------
// ⚙ › Notifications › By kind: which phones hear which kind of message, how
// it sounds and when it waits (panel/notify_kinds.py). One row a kind, closed
// on what it does now, opened to change it. A kind nobody changed follows the
// phone and the quiet hours above it, and says so.
// ---------------------------------------------------------------------------
const NOTIFY_KINDS = [
  ["safety", "Safety", "Leaks, smoke, doors and locks, and anything else that cannot wait."],
  ["chores", "Chores", "Washing that has finished, a tank that needs emptying."],
  ["kids", "Kids", "What the children should hear, from your own automations."],
  ["info", "Everything else", "Whatever is none of the above."],
];
// What the table was last drawn from, and the rows left open: a save redraws
// it under the finger that made it.
const notifyKinds = { setup: null, table: {}, open: new Set() };

const kindHour = (h) => `${String(h).padStart(2, "0")}:00`;

function kindPhoneName(service) {
  const known = ((notifyPhones && notifyPhones.candidates) || []).find((c) => c.service === service);
  return known ? known.label || service : service;
}

// The phones a kind goes to now, as notify_kinds.route works them out.
function kindPhones(kind) {
  const main = (notifyKinds.setup && notifyKinds.setup.service) || "";
  const named = (notifyKinds.table[kind] || {}).phones || [];
  const all = kind === "safety" ? [main, ...named] : named.length ? named : [main];
  return [...new Set(all.filter(Boolean))];
}

function kindHours(kind) {
  if (kind === "safety") return null;
  const own = (notifyKinds.table[kind] || {}).quiet;
  if (own === "none") return null;
  if (own) return own;
  const d = notifyKinds.setup || {};
  const [from, to] = [d.notify_quiet_start, d.notify_quiet_end];
  const set = (v) => v != null && v !== "";
  return set(from) && set(to) && Number(from) !== Number(to) ? [Number(from), Number(to)] : null;
}

function kindSoundName(kind, sound) {
  return sound === "loud" ? "Loud, even on silent"
    : sound === "silent" ? "No sound" : "The phone’s own sound";
}

function kindSummary(kind) {
  const phones = kindPhones(kind).map(kindPhoneName);
  if (!phones.length) return kind === "safety" ? "Home Assistant’s own notifications" : "Nobody";
  const sound = (notifyKinds.table[kind] || {}).sound;
  const hours = kindHours(kind);
  return [phones.join(", "), sound ? kindSoundName(kind, sound) : "",
    hours ? `Quiet ${kindHour(hours[0])}–${kindHour(hours[1])}`
      : kind === "safety" ? "Urgent ones at any hour" : "At any hour",
  ].filter(Boolean).join(" · ");
}

async function saveKind(kind, change, said) {
  const row = { ...notifyKinds.table[kind], ...change };
  const data = await saveSettings(
    { notify_kinds: { ...notifyKinds.table, [kind]: row } }, said);
  if (data) notifyKinds.table = data.settings.notify_kinds || {};
  loadNotifySetup();
}

function kindSelect(id, label, options, value, onChange) {
  const name = el("label", null, label);
  name.htmlFor = id;
  const sel = el("select", "sel selin");
  sel.id = id;
  options.forEach(([v, text]) => {
    const o = el("option", null, text);
    o.value = v;
    sel.appendChild(o);
  });
  sel.value = value;
  sel.addEventListener("change", () => onChange(sel.value));
  return [name, sel];
}

function kindPhoneList(kind) {
  const main = (notifyKinds.setup && notifyKinds.setup.service) || "";
  const ticked = kindPhones(kind);
  const known = ((notifyPhones && notifyPhones.candidates) || []).map((c) => c.service);
  const box = el("div", "setcams");
  [...new Set([...known, ...ticked])].forEach((service) => {
    const row = el("label", "setcam");
    const input = el("input", "tog");
    input.type = "checkbox";
    input.id = `setKindPhone-${kind}-${service}`;
    input.checked = ticked.includes(service);
    const words = el("span", null, kindPhoneName(service));
    if (kind === "safety" && service === main) {
      input.disabled = true;
      words.appendChild(el("span", "subtext", "Always, as the phone chosen above"));
    }
    input.addEventListener("change", () => {
      const now = ticked.filter((s) => s !== service).concat(input.checked ? service : []);
      // The chosen phone on its own is what no choice means, and it follows
      // that choice when it changes. Nothing ticked is the same.
      const same = kind === "safety" ? now.filter((s) => s !== main)
        : now.length === 1 && now[0] === main ? [] : now;
      saveKind(kind, { phones: same }, !now.length && main
        ? `Saved: with no phone ticked it goes to ${kindPhoneName(main)}`
        : `Saved: goes to ${now.map(kindPhoneName).join(", ") || "nobody"}`);
    });
    row.append(input, words);
    box.appendChild(row);
  });
  return box;
}

function kindHoursFields(kind) {
  const own = (notifyKinds.table[kind] || {}).quiet;
  const mode = own === "none" ? "none" : own ? "own" : "";
  const fields = kindSelect(`setKindQuiet-${kind}`, "Quiet hours", [
    ["", "The ones above"], ["none", "None: at any hour"], ["own", "Its own"],
  ], mode, (v) => saveKind(kind, {
    quiet: v === "own" ? kindHours(kind) || [21, 7] : v || null }, "Saved quiet hours"));
  if (mode !== "own") return fields;
  const row = el("div", "obquiet");
  const pick = (i, name) => {
    const sel = el("select", "sel selin");
    sel.id = `setKindHour-${kind}-${i}`;
    sel.setAttribute("aria-label", name);
    hourOptions(sel, own[i]);
    sel.firstChild.remove();          // "not set" is the list above's to say
    sel.value = String(own[i]);
    sel.addEventListener("change", () => saveKind(kind, {
      quiet: own.map((h, j) => (j === i ? Number(sel.value) : h)) }, "Saved quiet hours"));
    return sel;
  };
  row.append(el("span", null, "From"), pick(0, "Quiet hours start"),
    el("span", null, "until"), pick(1, "Quiet hours end"));
  return [...fields, row];
}

function kindRow([kind, name, what]) {
  const fold = el("details", "kindrow");
  fold.open = notifyKinds.open.has(kind);
  fold.addEventListener("toggle", () =>
    notifyKinds.open[fold.open ? "add" : "delete"](kind));
  const head = el("summary");
  head.append(el("b", null, name), el("span", "subtext", kindSummary(kind)));
  const body = el("div", "kindbody");
  const loud = kind === "safety";
  const sound = (notifyKinds.table[kind] || {}).sound || "";
  body.append(el("p", "hint tight", what), kindPhoneList(kind),
    ...kindSelect(`setKindSound-${kind}`, "Sound",
      ["", loud ? "loud" : "silent"].map((s) => [s, kindSoundName(kind, s)]),
      sound, (v) => saveKind(kind, { sound: v }, "Saved the sound")));
  if (loud) {
    body.append(el("p", "hint tight", "A safety message from an automation always counts as "
      + "urgent. To be loud, an iPhone needs critical alerts allowed for the Home Assistant app."));
  } else {
    body.append(...kindHoursFields(kind));
  }
  fold.append(head, body);
  return fold;
}

function paintNotifyKinds(d) {
  notifyKinds.setup = d;
  notifyKinds.table = d.kinds || {};
  const box = $("#setNotifyKinds");
  const at = box.contains(document.activeElement) ? document.activeElement.id : "";
  box.textContent = "";
  const any = kindPhones("safety").length || Object.keys(notifyKinds.table).length
    || ((notifyPhones && notifyPhones.candidates) || []).length;
  box.hidden = !any;
  if (!any) return;
  const group = el("div", "setgroup");
  group.append(...NOTIFY_KINDS.map(kindRow));
  box.append(el("h4", "sethead", "By kind"),
    el("p", "hint tight", "brAIn’s own messages follow this. So does an automation that uses the "
      + "action “brAIn: Send a message” and picks a kind."), group);
  const same = at && document.getElementById(at);
  if (same) same.focus({ preventScroll: true });
}
