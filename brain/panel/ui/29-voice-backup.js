// ---------------------------------------------------------------------------
// ⚙ › Chat & terminal › Backup voice: what speaks for an assistant when its
// own text-to-speech cannot (areas/voice_backup.py). Drawn only in a house
// with an engine that could stand in, or where one already does.
// ---------------------------------------------------------------------------
async function loadVoiceBackup() {
  let d;
  try { d = await api("/api/voice-backup"); } catch (e) { return; }
  paintVoiceBackup(d);
}

function voiceBackupRow(p) {
  const id = `setVoiceBackup-${p.id}`;
  const label = el("label", null, `When ${p.voice.name} cannot speak for ${p.name}`);
  label.htmlFor = id;
  const sel = el("select", "sel selin");
  sel.id = id;
  const on = p.backup;
  const choices = on && !p.choices.some((c) => c.id === on.id) ? [on, ...p.choices] : p.choices;
  [{ id: "", name: "No backup" }, ...choices].forEach((c) => {
    const o = el("option", null, c.name);
    o.value = c.id;
    sel.appendChild(o);
  });
  sel.value = on ? on.id : "";
  sel.addEventListener("change", async () => {
    sel.disabled = true;
    try {
      paintVoiceBackup(await api("/api/voice-backup", {
        method: "POST", body: JSON.stringify({ pipeline: p.id, backup: sel.value }),
      }));
      toast(sel.value ? `Saved: ${sel.selectedOptions[0].textContent} speaks when ${p.voice.name} cannot`
        : `Saved: ${p.name} speaks through ${p.voice.name} alone`);
    } catch (e) {
      sel.disabled = false;
      sel.value = on ? on.id : "";
      toast(`Not changed. ${e.message || e}`);
    }
  });
  const out = [label, sel];
  if (on && p.since) {
    out.push(el("p", "hint tight", `${on.name} has been speaking since `
      + `${fmtWhen(p.since)}. ${p.voice.name} is asked first each time.`));
    if (p.why) {
      const fold = el("details", "techdetails detailsfold");
      const body = el("div", "detailsbody");
      body.append(el("p", "hint", p.why));
      fold.append(el("summary", null, `What ${p.voice.name} said`), body);
      out.push(fold);
    }
  }
  return out;
}

function paintVoiceBackup(d) {
  const box = $("#setVoiceBackup");
  const rows = ((d && d.pipelines) || []).filter((p) => p.backup || p.choices.length);
  const at = box.contains(document.activeElement) ? document.activeElement.id : "";
  box.textContent = "";
  box.hidden = !rows.length;
  if (!rows.length) return;
  box.append(el("h4", "sethead", "Backup voice"),
    el("p", "hint tight", "A second text-to-speech engine for replies the first one cannot speak, "
      + "such as when its credits run out. Choosing one changes that assistant’s text-to-speech in "
      + "Home Assistant to one that uses both. “No backup” puts it back."),
    ...rows.flatMap(voiceBackupRow));
  const same = at && document.getElementById(at);
  if (same) same.focus({ preventScroll: true });
}
