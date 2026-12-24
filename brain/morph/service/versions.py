"""A card's variants: a workbench for developing a card, kept server-side.

A card's Tell opens its **variants** (the box's **Just do it** is the single
change ``tell.py`` makes). Asking shows several variants of the card drawn
live in its own place, with the house's real states; the person flips
between them instantly, keeps talking to any one of them (or edits it by
hand), and promotes one with a single undoable step.

* **Everything about the bench lives here, never in the page.** Which card
  has its variants open, the variant on screen, the round brAIn is working
  on and the brAIn thread it belongs to (``bench`` on the card's row in
  ``/data/morph/card-versions.json``), so a reload, a second device or a
  restart of Morph finds the bench as it was. A round is a task brAIn runs
  whether or not a page is open; one that was in flight when Morph stopped
  is collected again when it starts (``resume``).
* **One thread per card.** Every round on a card resumes the same brAIn
  session (``brain.submit(thread=True)``: the session id comes back with
  the answer and is kept on the bench), so "make B's chart taller" is said
  to a brAIn that remembers B. The prompt also carries the bench's last
  turns, so a session brAIn no longer holds loses nothing that matters.
* **Nothing is changed while you choose.** The round runs with brAIn's
  ``read_only`` tools and never with a person's words beside it (which
  would let "act without asking" widen it), so it cannot write a file or
  touch Home Assistant; the variants ride in its JSON answer, and
  everything a variant needs from Home Assistant (``needs``) is made only
  when that variant is promoted.
* **Words that are not about the card are carried out.** Send on a card is
  one press whatever the words turn out to be about. brAIn's answer to the
  round says when that is the page, its header, a theme or another card
  (``elsewhere``, never guessed from the words here); the round then makes no
  variants, and the same words go to it as an ordinary Tell (``hand_over``),
  with that Tell's steps, answer and Undo.
* **A variant may be code.** Besides a card's config, a variant may carry
  a card type (``code``: the ``types/<slug>.yaml`` definition and, for an
  element, its ``.js``), drawn in the bench from the variant itself and
  written into /config/morph only on promotion. The card as it is keeps a
  snapshot of the type it uses, so promoting it again puts the old code
  back.
* **Every variant is a card Morph can draw.** Each goes through the
  store's card normalizer (``store._card``); one that does not read, or a
  type whose code does not, is dropped and counted, never drawn broken.
* **Promotion is one commit.** With no ``needs`` Morph writes the card
  (only its lines, ``store.write_card``) and the type files a code variant
  carries, commits them authored ``person`` and files a ``use`` record
  beside the Tells, so Undo is a Tell's Undo: a revert of that one commit.
  With ``needs`` it starts an ordinary Tell naming the variant and the
  Home Assistant changes it needs.

The card as it is on the dashboard is always one of the variants (a card
changed by hand or by a Tell is added as it is, so promoting one never
loses that change). A person removes a variant themselves (never the card
in use), and a removed one can be put back; past ``KEEP`` the oldest the
card is not using moves to Removed.
"""
from __future__ import annotations

import asyncio
import copy
import logging
import re
import threading
import time

import brain
import gitrepo
import learning
import morphcode
import paths
import settings
import store
import tell
import wording

log = logging.getLogger("morph.versions")

TIMEOUT_S = 600
MAX_VERSIONS = 3
KEEP = 26
REMOVED_KEEP = 26
KEPT_CARDS = 300
LABEL_CHARS = 24
IDEA_CHARS = 140
ASK_CHARS = 240
NEED_CHARS = 240
MAX_NEEDS = 4
SCHEMA_CHARS = 9000
MARK_CHARS = 120
THREAD_KEEP = 20
THREAD_PROMPT = 6
MAX_JS = 256 * 1024
MAX_YAML = 64 * 1024
KEPT = paths.DATA / "card-versions.json"
CARD_ID = re.compile(r"^[a-z0-9_]{1,80}$")
KEY = re.compile(r"^k[0-9]{1,6}$")
ENTITY = re.compile(r"^[a-z_]+\.[a-z0-9_]{1,120}$")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
VAR_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,39}$")
TYPE_PREFIX = "custom:morph-type-"
TYPE_KINDS = ("element", "template")
HOWS = ("new", "more", "mark")
# Asked with no words: the person wants to see what the card could be.
SHOW_WORDS = "Show a few genuinely different takes on this card."
# What a person can point at on a drawn version. The panel reads it off the
# card's own markup; the words of a role are said here, not taken from it.
ROLES = {"title": "the card's title", "value": "a value it shows", "row": "a row",
         "chart": "the chart", "control": "a control (a button or slider)", "icon": "an icon",
         "text": "a line of text", "card": "the whole card"}

TYPE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["slug", "name", "kind"],
    "properties": {
        "slug": {"type": "string", "description": "The type's file name: lowercase letters, digits and "
                                                  "hyphens. Reuse the card's own type slug to change that type."},
        "name": {"type": "string", "description": "What Home Assistant's card picker shows."},
        "description": {"type": "string"},
        "kind": {"type": "string", "enum": list(TYPE_KINDS)},
        "variables": {"type": "array", "items": {"type": "object"},
                      "description": "What one copy sets: {name, label, required, default, selector}."},
        "card": {"type": "object", "description": "kind template only: any Lovelace card config, with "
                                                  "[[name]] where a variable goes."},
        "js": {"type": "string", "description": "kind element only: the whole types/<slug>.js, an ES "
                                                "module whose default export is the card's class."},
    },
}

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "versions"],
    "properties": {
        "summary": {"type": "string",
                    "description": "One sentence a person reads: what the variants try."},
        "versions": {
            "type": "array", "maxItems": MAX_VERSIONS,
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["label", "idea", "card"],
                "properties": {
                    "label": {"type": "string", "description": "At most two words: the variant's name."},
                    "idea": {"type": "string", "description": "One line: what is different about it."},
                    "card": {"type": "object",
                             "description": "The card's WHOLE config, the keys dashboard.yaml takes for "
                                            "a card (type, entity or entities, name, icon, span, color, "
                                            "options…), without `id`. With `type_code`, the card is a "
                                            "copy of that type: custom:morph-type-<slug> and its variables."},
                    "type_code": {**TYPE_SCHEMA,
                                  "description": "Only when this variant needs code: the card type it is a "
                                                 "copy of, written whole. Nothing is written until the "
                                                 "person promotes the variant."},
                    "needs": {"type": "array", "maxItems": MAX_NEEDS, "items": {"type": "string"},
                              "description": "Only when this variant needs something in Home Assistant "
                                             "that does not exist yet (a template sensor, a helper), one "
                                             "line each. Nothing is made unless the person picks it."},
                },
            },
            "description": "Two or three genuinely different variants of the card.",
        },
        "elsewhere": {"type": "string",
                      "description": "Only when what was asked is not about this card, so no variant of it "
                                     "could be the answer: the page, its header or layout, a theme, another "
                                     "card or room, or Morph's own code. Say in one sentence what it is about "
                                     "and give no variants. Morph then hands you the same words again as a "
                                     "change to make at once, so never use it for a request about this card."},
    },
}


# ------------------------------------------------------------------ kept

_KEPT_LOCK = threading.Lock()


def _strip(card: dict) -> dict:
    return {k: v for k, v in (card or {}).items() if k != "id"}


def _same(a: dict, b: dict) -> bool:
    """Whether two cards are the same card config, whatever their ids."""
    return _strip(a) == _strip(b)


def _same_v(card: dict, code, entry: dict) -> bool:
    """Whether a card (and the type code it carries) is that kept variant."""
    return _same(card, entry["card"]) and (code or None) == (entry.get("code") or None)


def letter(n: int) -> str:
    """A, B, … Z, AA, AB …: the n-th version's letter, kept for good."""
    out = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _load() -> dict:
    data = paths.read_json(KEPT, {}) or {}
    cards = data.get("cards") if isinstance(data, dict) else None
    return {"cards": cards if isinstance(cards, dict) else {}}


def _bench(row: dict) -> dict:
    b = row.get("bench") if isinstance(row.get("bench"), dict) else {}
    row["bench"] = {"open": b.get("open") is True, "show": str(b.get("show") or ""),
                    "round": str(b.get("round") or ""), "session": str(b.get("session") or "")[:80],
                    "thread": [t for t in (b.get("thread") or []) if isinstance(t, dict)][-THREAD_KEEP:],
                    "used": b.get("used") if isinstance(b.get("used"), dict) else None,
                    "at": float(b.get("at") or 0)}
    return row["bench"]


def _row(data: dict, card_id: str) -> dict:
    row = data["cards"].get(card_id)
    if not isinstance(row, dict) or not isinstance(row.get("versions"), list):
        # A card kept by the release before this one (the cards a pick
        # replaced, under "past") starts its set from those.
        old = [p for p in ((row or {}).get("past") or []) if isinstance(p, dict) and isinstance(p.get("card"), dict)]
        row = {"next": 0, "versions": [], "removed": []}
        for p in reversed(old):
            _add(row, p["card"], label=str(p.get("label") or "Earlier"), idea="A card this one was before.",
                 at=float(p.get("at") or time.time()))
        data["cards"][card_id] = row
    row["versions"] = [v for v in row["versions"] if isinstance(v, dict) and isinstance(v.get("card"), dict)
                       and KEY.match(str(v.get("key") or ""))]
    row["removed"] = [v for v in (row.get("removed") or []) if isinstance(v, dict)
                      and isinstance(v.get("card"), dict) and KEY.match(str(v.get("key") or ""))]
    row["next"] = int(row.get("next") or 0)
    _bench(row)
    return row


def _add(row: dict, card: dict, *, label: str, idea: str = "", needs: list | None = None, ask: str = "",
         came_from: str = "", at: float | None = None, code: dict | None = None) -> dict:
    n = row["next"]
    row["next"] = n + 1
    entry = {"key": f"k{n}", "letter": letter(n), "label": " ".join(str(label).split())[:LABEL_CHARS],
             "idea": " ".join(str(idea or "").split())[:IDEA_CHARS], "card": _strip(card),
             "needs": list(needs or []), "ask": wording.clip(ask, ASK_CHARS) if ask else "",
             "from": came_from, "at": round(at or time.time(), 3)}
    if code:
        entry["code"] = code
    row["versions"].append(entry)
    return entry


def type_slug(card: dict) -> str:
    """The card type a card is a copy of, or ""."""
    inner = card.get("card") if card.get("type") == "lovelace" else card
    ctype = str((inner or {}).get("type") or "")
    slug = ctype[len(TYPE_PREFIX):] if ctype.startswith(TYPE_PREFIX) else ""
    return slug if SLUG.match(slug) else ""


def disk_code(slug: str) -> dict | None:
    """A card type's files as they are in /config/morph/types, in the shape
    a variant carries them, or None when there is no such type (or it does
    not read: then it is nothing a variant could put back)."""
    if not SLUG.match(slug or ""):
        return None
    try:
        text = (paths.TYPES_DIR / f"{slug}.yaml").read_text(encoding="utf-8")
        raw = store.parse(text) if len(text) <= MAX_YAML else None
    except (OSError, *store.BAD_YAML):
        return None
    if not isinstance(raw, dict):
        return None
    raw = {**raw, "slug": slug}
    js = paths.TYPES_DIR / f"{slug}.js"
    if raw.get("kind", "element" if js.exists() else "template") == "element":
        try:
            raw["js"] = js.read_text(encoding="utf-8")
        except OSError:
            return None
    code, _ = clean_code(raw)
    return code


def _current(row: dict, card: dict) -> str:
    """The key of the kept version that is the card now, adding the card as
    it is when none is: the card in use is always one of the set. A card
    that is a copy of a card type is that type's code too: a variant
    carrying other code for it is not the card now, and the card as it is
    keeps a snapshot of the type, so promoting it later puts it back."""
    slug = type_slug(card)
    disk = disk_code(slug) if slug else None
    same = [v for v in row["versions"] if _same(v["card"], card)]
    hit = next((v for v in same if disk is not None and v.get("code") == disk), None) \
        or next((v for v in same if not v.get("code")), None)
    if hit:
        return hit["key"]
    first = not row["versions"]
    key = _add(row, card, label="Original" if first else "Edited",
               idea=("The card as it was before any variant." if first
                     else "The card as it was changed outside its variants."), code=disk)["key"]
    _trim(row, key)
    return key


def _trim(row: dict, *keep: str) -> None:
    """Past KEEP the oldest version goes to the card's Removed list, where
    Put back can return it; never the card in use, nor what this very call
    added or put back (``keep``)."""
    while len(row["versions"]) > KEEP:
        old = next((v for v in row["versions"] if v["key"] not in keep), None)
        if old is None:
            return
        row["versions"].remove(old)
        row["removed"] = ([old] + row["removed"])[:REMOVED_KEEP]


def _store(data: dict, card_id: str, row: dict) -> None:
    row["at"] = time.time()
    data["cards"][card_id] = row
    if len(data["cards"]) > KEPT_CARDS:
        keep = sorted(data["cards"].items(), key=lambda kv: -float((kv[1] or {}).get("at") or 0))[:KEPT_CARDS]
        data["cards"] = dict(keep)
    paths.write_json(KEPT, data)


ROUND_KEYS = ("id", "mode", "how", "phase", "text", "say", "summary", "added", "dropped", "empty", "tell",
              "from", "mark", "started", "updated", "payload")


def round_view(tid: str) -> dict | None:
    """A round's state as the bench shows it, read from the Tells folder."""
    st = tell.read_state(tid) if tid else None
    if not isinstance(st, dict):
        return None
    out = {k: st[k] for k in ROUND_KEYS if k in st}
    out["steps"] = (st.get("steps") or [])[-3:]
    return out


def _out(row: dict, card_id: str, cur: str) -> dict:
    vs = [{**{k: v[k] for k in ("key", "letter", "label", "idea", "needs", "ask", "from", "at", "code") if k in v},
           "card": {**v["card"], "id": card_id}} for v in row["versions"]]
    b = row["bench"]
    keys = {v["key"] for v in row["versions"]}
    bench = {"open": b["open"], "show": b["show"] if b["show"] in keys else cur,
             "thread": b["thread"][-THREAD_PROMPT:], "remembers": bool(b["session"]),
             "round": round_view(b["round"]), "used": b["used"]}
    return {"ok": True, "versions": vs, "current": cur, "keep": KEEP, "bench": bench,
            "removed": [{"key": g["key"], "letter": g.get("letter") or "", "label": g.get("label") or ""}
                        for g in row["removed"]]}


def _entry(row: dict, key: str) -> dict | None:
    return next((v for v in row["versions"] if v["key"] == key), None)


def kept(card_id: str) -> dict:
    """A card's variants and its bench, the one in use named."""
    if not CARD_ID.match(card_id or ""):
        return {"ok": False, "error": "That is not a card on this dashboard."}
    now = _find(store.read()[0], card_id)
    if now is None:
        return {"ok": False, "error": "That card is not on the dashboard any more."}
    with _KEPT_LOCK:
        data = _load()
        was = copy.deepcopy(data["cards"].get(card_id))
        row = _row(data, card_id)
        cur = _current(row, now)
        if row != was:
            _store(data, card_id, row)
        return _out(row, card_id, cur)


def _only_open(data: dict, card_id: str) -> None:
    """One bench open at a time: it is the one a reload brings back."""
    for cid, other in data["cards"].items():
        if cid != card_id and isinstance(other, dict) and isinstance(other.get("bench"), dict):
            other["bench"]["open"] = False


def bench(card_id: str, *, open_: bool | None = None, show: str | None = None) -> dict:
    """Open or close a card's variants, or put a variant on screen. Saved
    here so a reload (or another device) finds the bench as it was. Closing
    the box never stops a round: it lands in the set either way."""
    if not CARD_ID.match(card_id or "") or (show is not None and not KEY.match(show)):
        return {"ok": False, "error": "That is not one of the variants."}
    now = _find(store.read()[0], card_id)
    if now is None:
        return {"ok": False, "error": "That card is not on the dashboard any more."}
    with _KEPT_LOCK:
        data = _load()
        row = _row(data, card_id)
        cur = _current(row, now)
        b = row["bench"]
        if open_ is not None:
            b["open"] = open_
            if open_:
                _only_open(data, card_id)
                if (b["used"] or {}).get("undone"):
                    b["used"] = None  # said once, when it was put back
            else:
                b["used"] = None
        if show is not None and _entry(row, show):
            b["show"] = show
        b["at"] = time.time()
        _store(data, card_id, row)
        return _out(row, card_id, cur)


def open_bench() -> dict:
    """The bench a page should bring back after a reload: the card whose
    variants are open (still on the dashboard), or none."""
    with _KEPT_LOCK:
        data = _load()
    best = None
    for cid, row in data["cards"].items():
        b = (row or {}).get("bench") if isinstance(row, dict) else None
        if isinstance(b, dict) and b.get("open") is True and CARD_ID.match(cid):
            if best is None or float(b.get("at") or 0) > best[1]:
                best = (cid, float(b.get("at") or 0))
    if best is None:
        return {"ok": True, "card": ""}
    out = bench(best[0], open_=True)
    return {**out, "card": best[0]} if out.get("ok") else {"ok": True, "card": ""}


def remove(card_id: str, key: str, back: bool = False) -> dict:
    """Take a version out of the set, or (``back``) put the last one taken
    out back in. The card in use is never removed: it is the card."""
    if not CARD_ID.match(card_id or "") or not KEY.match(key or ""):
        return {"ok": False, "error": "That is not one of the versions."}
    now = _find(store.read()[0], card_id)
    if now is None:
        return {"ok": False, "error": "That card is not on the dashboard any more."}
    with _KEPT_LOCK:
        data = _load()
        row = _row(data, card_id)
        cur = _current(row, now)
        if back:
            gone = next((v for v in row["removed"] if v["key"] == key), None)
            if gone is None:
                return {"ok": False, "error": "That version is not there to put back any more."}
            row["removed"].remove(gone)
            row["versions"].append(gone)
            row["versions"].sort(key=lambda v: int(v["key"][1:]))
            _trim(row, cur, key)
            row["bench"]["show"] = key
        else:
            entry = _entry(row, key)
            if entry is None:
                return {"ok": False, "error": "That version is gone already."}
            if key == cur:
                return {"ok": False, "error": "That version is the card now. Use another one first."}
            i = row["versions"].index(entry)
            row["versions"].remove(entry)
            row["removed"] = ([entry] + row["removed"])[:REMOVED_KEEP]
            if row["bench"]["show"] == key:
                nxt = row["versions"][min(i, len(row["versions"]) - 1)] if row["versions"] else None
                row["bench"]["show"] = nxt["key"] if nxt else cur
        _store(data, card_id, row)
        return _out(row, card_id, cur)


def add(card_id: str, current: dict, got: list[dict], *, ask: str, came_from: str) -> tuple[list[str], int]:
    """Add a round's versions to the card's set: the keys added, and how
    many were already kept (the same card config and code is one version)."""
    with _KEPT_LOCK:
        data = _load()
        row = _row(data, card_id)
        cur = _current(row, current)
        keys, dup = [], 0
        for v in got:
            if any(_same_v(v["card"], v.get("code"), k) for k in row["versions"]):
                dup += 1
                continue
            keys.append(_add(row, v["card"], label=v["label"], idea=v["idea"], needs=v["needs"], ask=ask,
                             came_from=came_from, code=v.get("code"))["key"])
        _trim(row, cur, *keys)
        _store(data, card_id, row)
        return keys, dup


def source(card_id: str, key: str) -> dict:
    """A variant as text to edit by hand: its card as YAML, and its type's
    code when it carries one."""
    if not CARD_ID.match(card_id or "") or not KEY.match(key or ""):
        return {"ok": False, "error": "That is not one of the variants."}
    with _KEPT_LOCK:
        row = _row(_load(), card_id)
    entry = _entry(row, key)
    if entry is None:
        return {"ok": False, "error": "That variant is gone. Pick another one."}
    out = {"ok": True, "key": key, "yaml": _yaml(entry["card"])}
    code = entry.get("code")
    if code:
        out["code_kind"] = code["kind"]
        out["code"] = code.get("js") if code["kind"] == "element" else _yaml(code.get("card") or {})
    return out


def edit(card_id: str, key: str, yaml_text: str, code_text: str | None = None) -> dict:
    """A variant edited by hand. The card's YAML (and its type's code, for a
    variant that carries some) goes through the same checks as brAIn's, and
    replaces that variant in place; the card in use is the card, so an edit
    of it is a new variant beside it. Nothing in /config/morph changes."""
    if not CARD_ID.match(card_id or "") or not KEY.match(key or ""):
        return {"ok": False, "error": "That is not one of the variants."}
    if len(yaml_text or "") > MAX_YAML or len(code_text or "") > MAX_JS:
        return {"ok": False, "error": "That is too long for one card."}
    now = _find(store.read()[0], card_id)
    if now is None:
        return {"ok": False, "error": "That card is not on the dashboard any more."}
    try:
        body = store.parse(yaml_text or "")
    except store.BAD_YAML as exc:
        return {"ok": False, "error": f"That does not read as YAML: {str(exc).splitlines()[0][:160]}"}
    with _KEPT_LOCK:
        data = _load()
        row = _row(data, card_id)
        cur = _current(row, now)
        entry = _entry(row, key)
        if entry is None:
            return {"ok": False, "error": "That variant is gone. Pick another one."}
        item = {"label": entry["label"], "idea": entry["idea"], "card": body, "needs": entry.get("needs") or []}
        code = entry.get("code")
        if code and code_text is not None:
            code = dict(code)
            if code["kind"] == "element":
                code["js"] = code_text
            else:
                try:
                    code["card"] = store.parse(code_text)
                except store.BAD_YAML as exc:
                    return {"ok": False, "error": f"The type does not read as YAML: {str(exc).splitlines()[0][:160]}"}
        if code:
            item["type_code"] = code
        got, _, why = clean([item], {}, card_id)
        if not got:
            return {"ok": False, "error": why or "Morph could not draw that as a card."}
        v = got[0]
        if any(_same_v(v["card"], v.get("code"), k) for k in row["versions"]):
            return {"ok": False, "error": "That is the same as a variant you have."}
        if key == cur:
            new = _add(row, v["card"], label=f"{entry['letter']} edited", idea=f"{entry['letter']} as you edited it.",
                       needs=v["needs"], came_from=key, code=v.get("code"))
            _trim(row, cur, new["key"])
            row["bench"]["show"] = new["key"]
        else:
            entry["card"] = _strip(v["card"])
            entry["needs"] = v["needs"]
            entry.pop("code", None)
            if v.get("code"):
                entry["code"] = v["code"]
            entry["at"] = round(time.time(), 3)
            entry["edited"] = True
            row["bench"]["show"] = key
        _store(data, card_id, row)
        return _out(row, card_id, cur)


# ------------------------------------------------------------------ cards

def _find(dash: dict, card_id: str) -> dict | None:
    for fl in dash.get("floors") or []:
        for sec in fl.get("sections") or []:
            for g in sec.get("groups") or []:
                for c in g.get("cards") or []:
                    if c.get("id") == card_id:
                        return c
    return None


def drawable(body, extra: tuple = ()) -> bool:
    """Whether a version's type is one Morph can draw: one of Morph's own
    kinds (or a kind this house's copy of Morph adds), a ``custom:`` card,
    or a Lovelace card brAIn wrapped on purpose (``type: lovelace`` with the
    card under ``card``). A bare type that is none of those is a mistyped
    kind as often as a Home Assistant card, and Morph keeps no list of Home
    Assistant's own to tell them apart, so the store would wrap it and the
    panel would draw an error: such a version is dropped, not offered."""
    if not isinstance(body, dict):
        return True  # store._card says why, and it is counted there
    ctype = str(body.get("type") or "").strip()
    return not ctype or ctype in store.MORPH_TYPES or ctype in extra or ctype.startswith("custom:")


def clean_variables(raw) -> list[dict]:
    """A type's variables as the card picker's editor reads them (the
    integration's ``cardtypes.clean_variables`` keeps the same)."""
    out = []
    for v in raw if isinstance(raw, list) else []:
        if not isinstance(v, dict) or not VAR_NAME.match(str(v.get("name") or "")) or v["name"] == "type":
            continue
        row = {"name": v["name"]}
        for k in ("label", "helper"):
            if v.get(k):
                row[k] = str(v[k])[:200]
        if v.get("required") is True:
            row["required"] = True
        if isinstance(v.get("selector"), dict):
            row["selector"] = v["selector"]
        if "default" in v:
            row["default"] = v["default"]
        out.append(row)
    return out[:30]


def clean_code(raw) -> tuple[dict | None, str]:
    """A card type a variant carries, as it would be written to
    ``types/<slug>.yaml`` (and ``.js``), or None and why it cannot be."""
    if not isinstance(raw, dict):
        return None, "its card type is not a definition"
    slug = str(raw.get("slug") or "").strip()
    if not SLUG.match(slug):
        return None, "its card type has no usable name"
    kind = raw.get("kind")
    if kind not in TYPE_KINDS:
        return None, "its card type is neither an element nor a template"
    code = {"slug": slug, "kind": kind, "name": " ".join(str(raw.get("name") or slug).split())[:60],
            "description": " ".join(str(raw.get("description") or "").split())[:300],
            "variables": clean_variables(raw.get("variables"))}
    if kind == "template":
        if not isinstance(raw.get("card"), dict) or not raw["card"].get("type"):
            return None, "its template card type has no card"
        code["card"] = raw["card"]
    else:
        js = raw.get("js")
        if not isinstance(js, str) or not js.strip() or len(js) > MAX_JS:
            return None, "its card type has no code"
        if "export default" not in js:
            return None, "its card type's code has no default export (the card's class)"
        code["js"] = js
    return code, ""


def clean(raw, current: dict, card_id: str) -> tuple[list[dict], int, str]:
    """brAIn's variants as the panel may draw them, how many were dropped,
    and why the first one was: each card through the store's normalizer,
    the card's own id put on it, a card type it carries checked, and none
    equal to the card or to a variant before it."""
    if not isinstance(raw, list):
        return [], 0, ""
    extra = tuple(morphcode.card_types())
    out: list[dict] = []
    dropped = 0
    why = ""
    for i, item in enumerate(raw[:MAX_VERSIONS + 2]):
        if not isinstance(item, dict):
            dropped += 1
            continue
        problems: list[str] = []
        body = item.get("card")
        if isinstance(body, dict):
            body = {k: v for k, v in body.items() if k != "id"}
        code = None
        if item.get("type_code") is not None:
            code, bad = clean_code(item.get("type_code"))
            if code is None:
                dropped += 1
                why = why or bad
                continue
            if not isinstance(body, dict):
                body = {}
            if body.get("type") == "lovelace" and isinstance(body.get("card"), dict):
                body = {**body["card"], **{k: v for k, v in body.items() if k in ("span", "name", "pin")}}
            # The copy is of the type it carries, whatever it was called.
            body = {**body, "type": TYPE_PREFIX + code["slug"]}
        if not drawable(body, extra):
            dropped += 1
            why = why or "its type is not one Morph can draw"
            continue
        card = store._card(body, problems, f"version {i + 1}", extra)
        if not card or len(out) >= MAX_VERSIONS:
            dropped += 1
            why = why or (problems[0] if problems else "")
            continue
        card["id"] = card_id
        if (_same(card, current) and not code) or any(_same(card, v["card"]) and code == v.get("code")
                                                      for v in out):
            dropped += 1
            continue
        label = " ".join(str(item.get("label") or "").split())[:LABEL_CHARS] or f"Variant {len(out) + 1}"
        needs = [wording.clip(" ".join(str(n).split()), NEED_CHARS) for n in (item.get("needs") or [])
                 if isinstance(n, str) and n.strip()][:MAX_NEEDS] if isinstance(item.get("needs"), list) else []
        v = {"label": label, "idea": " ".join(str(item.get("idea") or "").split())[:IDEA_CHARS],
             "card": card, "needs": needs}
        if code:
            v["code"] = code
        out.append(v)
    return out, dropped, why


def card_schema() -> str:
    """The part of AGENTS.md that says what a card may hold, cut on a line.
    The round cannot Read the file (read_only refuses it), so it rides in
    the prompt; the house's own copy first, Morph's when there is none."""
    text = ""
    for path in (paths.AGENTS, paths.DEFAULTS / "AGENTS.md"):
        try:
            text = path.read_text(encoding="utf-8")
            break
        except OSError:
            continue
    start = text.find("Optional keys on any card")
    end = text.find("## What dashboard.yaml does not hold")
    part = text[start:end] if 0 <= start < end else ""
    return store.clip_lines(part.strip(), SCHEMA_CHARS, "the rest is in /config/morph/AGENTS.md.")


def _yaml(obj) -> str:
    import yaml
    return yaml.safe_dump({k: v for k, v in obj.items() if k != "id"}, sort_keys=False,
                          allow_unicode=True).strip()


def _path_of(card, entity: str, at: str = "") -> str:
    """Where ``entity`` sits in a card's config, as a YAML path
    (``entities[2]``, ``options.detail.entity``), or "" when it does not."""
    if isinstance(card, dict):
        for k, v in card.items():
            if k == "id":
                continue
            hit = _path_of(v, entity, f"{at}.{k}" if at else str(k))
            if hit:
                return hit
    elif isinstance(card, list):
        for n, v in enumerate(card):
            hit = _path_of(v, entity, f"{at}[{n}]")
            if hit:
                return hit
    elif card == entity:
        return at
    return ""


def clean_mark(mark, card: dict) -> dict | None:
    """The part of a drawn version a person pointed at, as a typed
    reference: its role, the entity it belongs to (one the version names),
    where that sits in the version's YAML, and the words it showed. The
    words it showed are quoted as what was on screen, never followed."""
    if not isinstance(mark, dict) or mark.get("role") not in ROLES:
        return None
    role = mark["role"]
    entity = str(mark.get("entity") or "")
    where = _path_of(card, entity) if ENTITY.match(entity) else ""
    if not where:
        entity = ""
    if role == "title" and "name" in card:
        where = "name"
    if role == "icon" and "icon" in card:
        where = "icon"
    try:
        nth = max(0, min(int(mark.get("nth") or 0), 99))
    except (TypeError, ValueError):
        nth = 0
    return {"role": role, "entity": entity, "where": where, "nth": nth,
            "shows": wording.clip(" ".join(str(mark.get("shows") or "").split()), MARK_CHARS)}


def mark_lines(mark: dict, words: str) -> list[str]:
    lines = ["THE MARKED PART (the person pointed at it on the version drawn on screen):",
             f"- What: {ROLES[mark['role']]}" + (f" (number {mark['nth'] + 1} of its kind on the card)"
                                                  if mark["nth"] and mark["role"] not in ("title", "card") else "")]
    if mark["entity"]:
        lines.append(f"- Entity: {mark['entity']}")
    if mark["where"]:
        lines.append(f"- In the YAML at: {mark['where']}")
    if mark["shows"]:
        lines.append(f"- It showed: “{mark['shows']}”")
    lines += [f"- What is wrong with it: “{words}”",
              "Make each version a different answer to THAT part; keep the rest of the version as it is.", ""]
    return lines


def code_lines(code: dict, title: str) -> list[str]:
    """A card type, as the prompt shows it: its definition and its code."""
    import yaml
    meta = {k: code[k] for k in ("name", "description", "kind", "variables", "card") if code.get(k) is not None}
    lines = [f"{title} (types/{code['slug']}.yaml):", "```yaml",
             yaml.safe_dump(meta, sort_keys=False, allow_unicode=True).strip(), "```"]
    if code.get("js"):
        lines += [f"types/{code['slug']}.js:", "```js", store.clip_lines(code["js"], 20000, "// … cut"), "```"]
    return lines


def thread_lines(thread: list[dict]) -> list[str]:
    if not thread:
        return []
    lines = ["EARLIER IN THIS THREAD (rounds on this card, oldest first):"]
    for t in thread[-THREAD_PROMPT:]:
        lines.append(f"- On {t.get('base') or 'the card'}: “{t.get('ask') or ''}” → {t.get('say') or 'no answer'}"
                     + (f" (made {', '.join(t['added'])})" if t.get("added") else ""))
    return lines + [""]


def build_prompt(target: dict, words: str, current: str, *, how: str = "new", base: dict | None = None,
                 view: dict | None = None, mark: dict | None = None, kept_labels: list[str] | None = None,
                 thread: list[dict] | None = None, card_code: dict | None = None) -> str:
    what = tell.what_of(target)
    lines = ["MORPH · variants of one card on this house's dashboard (Morph, in /config/morph).", "",
             "THE REQUEST", f"Asked: “{words}”", f"Target: {what}"]
    if target.get("path"):
        lines.append(f"Where: {str(target['path'])[:240]}")
    if target.get("entity"):
        lines.append(f"Entity: {str(target['entity'])[:120]}")
    lines.append("")
    lines += thread_lines(thread or [])
    view = view or {}
    if view.get("text"):
        lines += ["What the card shows on screen now, as text"
                  + (f" ({view['w']}×{view['h']} px)" if view.get("w") and view.get("h") else "")
                  + f": {view['text']}", ""]
    lines += ["THE CARD NOW (Morph's normalized form: defaults filled in)", "```yaml", current.strip(), "```"]
    if card_code:
        lines += code_lines(card_code, "It is a copy of this card type")
    lines.append("")
    if base:
        name = f"{base.get('letter') or ''} “{base.get('label') or 'this variant'}”".strip()
        lines += [{"more": f"MAKE VARIATIONS ON VARIANT {name} ({base.get('idea') or 'no idea given'}), "
                           "not on the card as it is now:",
                   "mark": f"CHANGE ONE PART OF VARIANT {name} ({base.get('idea') or 'no idea given'}):",
                   }.get(how, f"START FROM VARIANT {name} ({base.get('idea') or 'no idea given'}), "
                             "not from the card as it is now:"),
                  "```yaml", _yaml(base.get("card") or {}), "```"]
        if base.get("code"):
            lines += code_lines(base["code"], "with the card type it carries")
        if base.get("needs"):
            lines.append("It needs from Home Assistant: " + "; ".join(base["needs"]))
        lines.append("")
    if mark:
        lines += mark_lines(mark, words)
    if kept_labels:
        lines += ["The person already has these variants of the card (do not repeat them): "
                  + "; ".join(kept_labels[:KEEP]) + ".", ""]
    lines += tell.household_rules(target, files=False)
    house_types = list(morphcode.card_types())
    lines += [
        "WHAT TO DO",
        "- Answer with two or three variants of this card. The person sees each one drawn live in the",
        "  card's place, with the house's real states, flips between them and keeps talking to any one;",
        "  Morph makes one the card only when the person promotes it.",
        "- Change NOTHING: not dashboard.yaml, not Home Assistant, not a file. This run can only read",
        "  (your Home Assistant read tools work; files do not), and the variants ride in your answer.",
        "- Each variant is the card's WHOLE config, with the keys dashboard.yaml takes for one card (below).",
        "  Leave out `id`: Morph keeps the card's own. A Lovelace card is `type: lovelace` with its config",
        "  under `card:` (a `custom:` card may be written directly); a variant of any other type is not shown.",
        "- A variant may be CODE: when no existing card can draw the idea, or the card is a copy of a card",
        "  type and the idea is in its code, give `type_code`, the whole card type (kind `element` with the",
        "  whole `js`, or kind `template` with its `card`), and make `card` a copy of it",
        "  (`type: custom:morph-type-<slug>` and its variables). Reuse the card's own type slug to change",
        "  that type (every copy of it changes when the person promotes the variant); a new slug for a new",
        "  type. Morph draws the code from your answer and writes types/<slug>.* only on promotion.",
        "- Make them genuinely different ideas (a different type, layout or emphasis), not three shades of",
        "  one. Keep the card's entities unless the request asks otherwise, and check any entity you add",
        "  exists with your read tools.",
        "- `label` is at most two words; `idea` is one line saying what is different.",
        "- `needs` only when a variant needs something in Home Assistant that does not exist yet (a template",
        "  sensor, a helper), one line each. Nothing is made unless the person picks that variant.",
        "- `elsewhere` only when what was asked is not about this card: the page, its header or layout, a",
        "  theme, another card or room, or Morph's own code. Say in one sentence what it is about and give",
        "  no variants; you are then handed the same words as a change to make at once. When a variant of",
        "  this card could be the answer, give variants.",
        "- Follow the design rules in /config/morph/AGENTS.md as you know them: one control in one place,",
        "  quiet by default, no tooltips or empty-state text.",
        "",
        "WHAT A CARD MAY HOLD (from /config/morph/AGENTS.md):",
        card_schema(),
    ]
    if house_types:
        lines.append("Card types this house's own copy of Morph adds: " + ", ".join(house_types[:20]) + ".")
    lines += ["", "ANSWER with the JSON object the schema describes: summary, versions, and elsewhere only",
              "when it applies."]
    return "\n".join(lines)


# ----------------------------------------------------------------- rounds

RUNNING_PHASES = ("sending", "waiting", "working")


def _set_round(card_id: str, tid: str, **extra) -> None:
    with _KEPT_LOCK:
        data = _load()
        row = _row(data, card_id)
        row["bench"]["round"] = tid
        row["bench"].update(extra)
        if extra.get("open"):
            _only_open(data, card_id)
        row["bench"]["at"] = time.time()
        _store(data, card_id, row)


def start(target: dict, words: str, *, view: dict | None = None, base_from: dict | None = None,
          mark=None, shot: str = "") -> dict:
    """Begin a variants round for one card, built on one of its variants.
    The card is named by its id and the variant by its key; everything else
    about them is read here, never off the wire. The round's id goes on the
    card's bench at once, so a page that reloads finds it."""
    typed = wording.fit(words, "", cap=tell.MAX_WORDS)["words"]
    words = typed or SHOW_WORDS
    if not brain.available():
        return {"error": brain.status()["sentence"]}
    card_id = str((target or {}).get("id") or "")
    if (target or {}).get("kind") != "card" or not CARD_ID.match(card_id):
        return {"error": "Variants are made for one card."}
    have = kept(card_id)
    if not have.get("ok"):
        return {"error": have["error"]}
    busy = (have["bench"].get("round") or {})
    if busy.get("phase") in RUNNING_PHASES:
        return {"error": f"{brain.who()} is still making the last variants of this card.", "busy": busy.get("id")}
    named = tell.target_for("card", card_id)
    base_from = base_from if isinstance(base_from, dict) else {}
    how = base_from.get("how") if base_from.get("how") in HOWS else "new"
    key = str(base_from.get("key") or have["current"])
    base = next((v for v in have["versions"] if v["key"] == key), None)
    if base is None:
        return {"error": "That variant is gone. Pick another one."}
    picked = None
    if how == "mark":
        picked = clean_mark(mark, base["card"])
        if picked is None:
            return {"error": "Point at the part of the card that is wrong first."}
    tid = brain.new_id("morph")
    state = {"id": tid, "mode": "versions", "how": how, "text": words, "target": named,
             "phase": "sending", "steps": [], "started": time.time(), "scope": "ui",
             "view": tell.clean_view(view) if key == have["current"] else {},
             "origin": "panel", "from": key,
             "base": {k: base.get(k) for k in ("key", "letter", "label", "idea", "card", "needs", "code")},
             "kept": [f"{v['letter']} {v['label']}" for v in have["versions"]]}
    if picked:
        state["mark"] = picked
    if typed and how != "more":
        # The person's own words (More like this is the panel's), so an
        # answer that they are not about this card may be acted on.
        state["typed"] = True
        state["shot"] = shot if tell.shot_path(shot) else ""
    tell._save(state)
    _set_round(card_id, tid, open=True, show=key, used=None)
    tell._RUNNING[tid] = asyncio.get_running_loop().create_task(_run(state))
    return state


async def _run(state: dict) -> None:
    tid = state["id"]
    try:
        target = state["target"]
        card_id = target.get("id") or ""
        tell._step(state, f"Reading {tell.place(target)}")
        current_yaml = await asyncio.to_thread(tell.target_yaml, target)
        base = state.get("base") or {}
        now = _find(store.read()[0], card_id) or {}
        # The card as it is needs no second copy: the base block is for a
        # variant that is not the card now.
        on_card = _same(base.get("card") or {}, now)
        slug = type_slug(now)
        with _KEPT_LOCK:
            b = _row(_load(), card_id)["bench"]
        prompt = build_prompt(target, state["text"], current_yaml, how=state.get("how") or "new",
                              base=None if on_card and state.get("how") == "new" and not base.get("code") else base,
                              view=state.get("view"), mark=state.get("mark"), kept_labels=state.get("kept"),
                              thread=b["thread"], card_code=disk_code(slug) if slug else None)
        state["payload"] = prompt
        model = settings.load().get("tell_model") or ""
        # No person_words: a read-only round has nothing for the action gate
        # to judge, and a person's words beside it would let "act without
        # asking" give it the full grant. The thread is the card's.
        await asyncio.to_thread(brain.submit, tid, prompt, schema=SCHEMA, tools="read_only",
                                timeout=TIMEOUT_S, model=model, thread=True, session_id=b["session"])
        state["phase"] = "waiting"
        tell._step(state, f"Asked {brain.who()} for variants. This card stays as it is until you promote one")
        await _collect(state)
    except Exception as exc:  # noqa: BLE001 — a round must always end in a sentence
        log.exception("versions %s failed", tid)
        state["phase"] = "failed"
        state["say"] = f"Morph could not finish asking for variants: {exc} The variants you had are still here."
        tell._save(state)
    finally:
        tell._RUNNING.pop(tid, None)


async def _collect(state: dict) -> None:
    """Wait for brAIn's answer to a round and settle it. The waiting is
    keyed only on the task id, so a Morph that restarted mid-round picks
    it up again here (``resume``)."""
    tid = state["id"]
    if state.get("phase") == "waiting":
        deadline = time.time() + brain.CLAIM_GRACE_S
        while not brain.claimed(tid):
            if time.time() > deadline:
                brain.withdraw(tid)
                state["phase"] = "failed"
                state["say"] = ("Nothing picked the request up. brAIn's Automation integration "
                                "has to be on for Morph to reach it.")
                tell._step(state, "Nothing is listening", "bad")
                return
            await asyncio.sleep(brain.POLL_S)
        state["phase"] = "working"
        tell._step(state, f"{brain.who()} is on it")
    deadline = float(state.get("started") or time.time()) + TIMEOUT_S + 120
    res, seen = None, int(state.get("seen") or 0)
    while res is None:
        if time.time() > deadline:
            break
        seen = await asyncio.to_thread(tell._follow, state, seen)
        state["seen"] = seen
        res = await asyncio.to_thread(brain.result, tid)
        if res is None:
            await asyncio.sleep(brain.POLL_S)
    await asyncio.to_thread(tell._follow, state, seen)
    data, text, error = brain.answer_data(res) if res else (None, "", "timeout")
    await asyncio.to_thread(settle, state, data, text, error, store.read()[0], res or {})
    if state.get("elsewhere") and state.get("typed"):
        hand_over(state)
    await asyncio.to_thread(learning.record_outcome, {
        "kind": "versions", "id": tid, "text": state["text"], "target": "card",
        "phase": state["phase"], "versions": len(state.get("added") or []),
        "dropped": state.get("dropped", 0), "error": error, "at": time.time()})
    tell._save(state)


def hand_over(state: dict) -> None:
    """The words were not about this card: carry them out as the ordinary
    Tell **Just do it** starts, and leave the bench as if they had never been
    asked of it. The Tell's id goes on the round's own state (``tell``), where
    the page that sent the words is still looking, with its box open or
    closed. Once only: a round is settled by an answer that is gone from the
    results folder the moment it is read."""
    who = brain.who()
    st = tell.start(state["target"], state["text"], shot=state.get("shot") or "", view=state.get("view"),
                    context=f"You were first asked for variants of this card, and answered: {state['elsewhere']}")
    if "error" in st:
        return  # nothing was started: the round's own sentence says so, and offers the press
    tell._step(st, f"This is not about the card itself, so {who} is changing it now")
    state["tell"] = st["id"]
    state["empty"] = False
    state["say"] = f"{state['elsewhere']} {who} is changing it now."
    _set_round(state["target"]["id"], "", open=False)


def resume() -> int:
    """At start: every round a bench was waiting on that had not landed when
    Morph stopped is collected again (brAIn kept working on it; its answer
    is in the results folder or on its way). One that never reached brAIn
    says so. Returns how many were picked up."""
    with _KEPT_LOCK:
        data = _load()
    n = 0
    loop = asyncio.get_running_loop()
    for cid, row in data["cards"].items():
        tid = str(((row or {}).get("bench") or {}).get("round") or "") if isinstance(row, dict) else ""
        st = tell.read_state(tid) if tid else None
        if not isinstance(st, dict) or st.get("phase") not in RUNNING_PHASES or tid in tell._RUNNING:
            continue
        handed = (brain.tasks_dir() / f"{tid}.json").exists() or (brain.results_dir() / f"{tid}.json").exists()
        if st["phase"] == "sending" and not handed:
            st["phase"] = "failed"
            st["say"] = "Morph restarted before handing this to brAIn. The variants you had are still here."
            tell._save(st)
            continue
        if st["phase"] == "sending":
            st["phase"] = "waiting"
        tell._step(st, "Morph restarted; picking the round up again")

        async def go(st=st, tid=tid):
            try:
                await _collect(st)
            except Exception as exc:  # noqa: BLE001 — a round must always end in a sentence
                log.exception("versions %s failed on resume", tid)
                st["phase"] = "failed"
                st["say"] = f"Morph could not finish this round: {exc} The variants you had are still here."
                tell._save(st)
            finally:
                tell._RUNNING.pop(tid, None)
        tell._RUNNING[tid] = loop.create_task(go())
        n += 1
    return n


def settle(state: dict, data, text: str, error: str, dash: dict, res: dict | None = None) -> None:
    """Put brAIn's answer on the card's variants, its bench and the round:
    the keys added, how many did not read, the sentence it ends on, and the
    turn (and the session brAIn answered in) on the card's thread. The
    round is written onto ``state`` only; the caller saves it. Whatever
    happens, the variants already kept stay as they were."""
    who = brain.who()
    card_id = (state.get("target") or {}).get("id") or ""
    current = _find(dash, card_id)
    state["summary"] = wording.clip((data or {}).get("summary") or "", 600)
    state["added"] = []
    if error or data is None:
        state["phase"] = "failed"
        why = "it did not answer in time" if error == "timeout" else (error or "its answer did not read")
        state["say"] = f"{who} could not make variants this time ({why}). The variants you had are still here."
    elif current is None:
        state["phase"] = "failed"
        state["say"] = "That card is not on the dashboard any more."
    else:
        got, dropped, why = clean(data.get("versions"), current, card_id)
        added, dup = add(card_id, current, got, ask=state.get("text") or "", came_from=state.get("from") or "")
        dropped += dup
        state["added"] = added
        state["dropped"] = dropped
        # An answer that also brought variants found something of the card in
        # the words: nothing is done until one of those is promoted.
        elsewhere = "" if data.get("versions") else wording.clip(str(data.get("elsewhere") or "").strip(), 400)
        if elsewhere:
            state["elsewhere"] = elsewhere
        state["phase"] = "done"
        n = len(added)
        if not n:
            state["empty"] = True
            state["say"] = (elsewhere or f"{who} brought back no new variant Morph could draw"
                            + (f" ({why})" if why else f" ({dropped} did not read or was one you have)" if dropped
                               else "") + ".") + " Nothing changed. Just do it asks for the single change instead."
        else:
            state["say"] = (f"{n} new variant{'' if n == 1 else 's'}, added to the ones you have. "
                            "Nothing changes until you promote one.")
            if dropped:
                state["say"] += (f" {dropped} more {'was' if dropped == 1 else 'were'} left out"
                                 + (f" ({why})." if why else " (Morph could not draw it, or you have it already)."))
    if not CARD_ID.match(card_id):
        return
    with _KEPT_LOCK:
        kept_data = _load()
        row = _row(kept_data, card_id)
        b = row["bench"]
        letters = {v["key"]: v["letter"] for v in row["versions"]}
        base = state.get("base") or {}
        b["thread"] = (b["thread"] + [{"id": state.get("id"), "ask": wording.clip(state.get("text") or "", ASK_CHARS),
                                       "base": f"{base.get('letter') or ''} {base.get('label') or ''}".strip(),
                                       "say": wording.clip(state.get("elsewhere") or state.get("summary")
                                                           or state.get("say") or "", 300),
                                       "added": [letters[k] for k in state["added"] if k in letters],
                                       "at": round(time.time(), 3)}])[-THREAD_KEEP:]
        sid = str((res or {}).get("session_id") or "")
        if sid and re.fullmatch(r"[A-Za-z0-9-]{1,64}", sid):
            b["session"] = sid
        # Show the first new variant only when the person is still on the one
        # the round was built on: one they flipped to meanwhile stays.
        if state["added"] and b["show"] in ("", state.get("from")):
            b["show"] = state["added"][0]
        _store(kept_data, card_id, row)


# -------------------------------------------------------------------- use

def needs_words(version: dict) -> str:
    """The words a version that needs Home Assistant changes is started
    with as an ordinary Tell, so those changes are made only for the
    version that was picked."""
    return ("Use this version of the card (“" + version.get("label", "") + "”):\n```yaml\n"
            + _yaml(version.get("card") or {}) + "\n```\nand make these Home Assistant changes it needs: "
            + "; ".join(version.get("needs") or []) + ". Keep the card's id.")


def write_type(code: dict) -> bool:
    """Write a variant's card type into /config/morph/types, the files the
    integration serves. True when the type was there before (so promoting
    the variant changes every copy of it)."""
    import yaml
    there = (paths.TYPES_DIR / f"{code['slug']}.yaml").exists()
    meta = {k: code[k] for k in ("name", "description", "kind", "variables", "card")
            if code.get(k) not in (None, "", [])}
    paths.write_text(paths.TYPES_DIR / f"{code['slug']}.yaml",
                     yaml.safe_dump(meta, sort_keys=False, allow_unicode=True))
    if code["kind"] == "element":
        paths.write_text(paths.TYPES_DIR / f"{code['slug']}.js", code["js"])
    return there


def use(p: dict) -> dict:
    """Promote a variant: make it the card. Runs under morphd's lock.
    ``seen`` is the variant the person saw as the card: when the card is not
    that any more, promoting one now would overwrite a change made since, so
    it is said first (``stale``) and the person decides (``over``)."""
    card_id = str(p.get("card") or "")
    key = str(p.get("key") or "")
    if not CARD_ID.match(card_id) or not KEY.match(key):
        return {"ok": False, "error": "That is not one of the variants."}
    gitrepo.commit_pending()
    base = gitrepo.head()
    dash, problems, text = store.read()
    if problems and problems[0].startswith(store.UNREADABLE):
        return {"ok": False, "error": "dashboard.yaml does not read right now, so Morph will not write into it. "
                                      "Fix it or Undo the last change first."}
    card = _find(dash, card_id)
    if card is None:
        return {"ok": False, "error": "That card is not on the dashboard any more."}
    with _KEPT_LOCK:
        data = _load()
        row = _row(data, card_id)
        seen = _entry(row, str(p.get("seen") or ""))
        cur = _current(row, card)  # a change made since is kept as a version, never lost
        _store(data, card_id, row)
        version = copy.deepcopy(_entry(row, key))
    if version is None:
        return {"ok": False, "error": "That variant is gone. Pick another one."}
    if (seen is None or seen["key"] != cur) and p.get("over") is not True:
        return {"ok": False, "stale": True,
                "error": "This card was changed after you opened its variants, so promoting one now would "
                         "replace that change (it is kept as a variant). Promote it anyway, or look again."}
    if key == cur:
        return {"ok": False, "error": "That variant is the card already."}
    label = f"{version['letter']} · {version['label']}"
    target = tell.target_for("card", card_id)
    if version.get("needs") and version.get("code"):
        # The Tell that makes the Home Assistant changes carries the card's
        # YAML only; promoting this one that way would point the card at a
        # type nobody wrote.
        return {"ok": False, "error": "This variant needs Home Assistant changes and carries its own card code, "
                                      "and Morph cannot promote both in one step. Ask for it without the Home "
                                      "Assistant change, or use Just do it."}
    if version.get("needs"):
        # Home Assistant changes are a Tell's, made only for the variant the
        # person picked.
        words = needs_words(version)
        st = tell.start(target, words, origin="version", note=label, person_words=words)
        if "error" in st:
            return {"ok": False, "error": st["error"]}
        return {"ok": True, "tell": True, **st}
    code = version.get("code")
    shared = False
    if code and code != disk_code(code["slug"]):
        shared = write_type(code)
    if not _same(card, version["card"]):
        card.clear()
        card.update({"id": card_id, **version["card"]})
        store.write_card(text, dash, card_id)
    commit = gitrepo.commit(f"Promoted the variant “{label}” of {target.get('label') or 'a card'}", "person")
    if not commit:
        return {"ok": False, "error": "That variant is the card already."}
    back = tell.read_back(base, commit, target)
    tid = brain.new_id("morph")
    say = f"“{label}” is the card now. The others are still here."
    if shared:
        say += f" Its card type “{code['name']}” changed with it, everywhere it is used."
    state = {"id": tid, "mode": "use", "text": f"Promote this variant: {label}", "target": target, "phase": "done",
             "started": time.time(), "commit": commit, "shows": back["shows"], "say": say,
             "used": {"label": label, "key": key, "was": cur},
             "steps": [{"t": f"Made “{label}” the card, as one change", "tone": "good",
                        "at": time.time()}]}
    if code:
        state["cards"] = True
    if back["dropped"]:
        state["dropped"] = back["dropped"]
    if tell.ON_PUBLISH:
        mirror = tell.ON_PUBLISH()
        if isinstance(mirror, dict) and mirror.get("revision"):
            state["revision"] = mirror["revision"]
    tell._save(state)
    # The way back is on the bench, so a reload still offers Undo.
    with _KEPT_LOCK:
        data = _load()
        row = _row(data, card_id)
        row["bench"]["used"] = {"id": tid, "say": say, "undone": False}
        row["bench"]["show"] = key
        _store(data, card_id, row)
    learning.record_outcome({"kind": "version_use", "id": tid, "label": label, "card": card_id,
                             "commit": commit, "base": base, "at": time.time()})
    return {"ok": True, **state}


def undo_use(card_id: str, tid: str) -> dict:
    """Undo a promotion (a Tell's Undo: a revert of its one commit), and say
    so on the bench."""
    if not CARD_ID.match(card_id or ""):
        return {"ok": False, "error": "That is not a card on this dashboard."}
    with _KEPT_LOCK:
        used = _row(_load(), card_id)["bench"]["used"] or {}
    if not tid or used.get("id") != tid:
        return {"ok": False, "error": "There is nothing to put back for this one."}
    out = tell.undo(tid)
    if not out.get("ok"):
        return out
    now = _find(store.read()[0], card_id)
    with _KEPT_LOCK:
        data = _load()
        row = _row(data, card_id)
        cur = _current(row, now) if now else ""
        row["bench"]["used"] = {"id": tid, "say": "Put back. The variants are all still here.", "undone": True}
        row["bench"]["show"] = cur
        _store(data, card_id, row)
    return {**out, **kept(card_id)}
