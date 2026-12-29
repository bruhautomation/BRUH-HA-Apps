#!/usr/bin/env python3
"""Morph's service: the half of Morph that owns the files.

It runs in brAIn's container (brAIn's run.sh, ``start_morph``) since brAIn
4.0, and does nothing until the Morph dashboard is switched on in brAIn's
⚙ › Features: the switch is read every few seconds, so turning it on needs
no restart, and turning it off stops every loop at its next pass.

One asyncio process, five jobs:

* **requests** — the integration drops a JSON file in
  ``/config/.morph/requests`` for anything that WRITES (a save from Edit,
  Undo, a Tell, a setting, an answer to a suggestion); this answers in
  ``responses``. Reads never come here: the integration reads the mirrors
  in ``/config/.morph`` directly, so opening the dashboard is a file read.
* **the watcher** — looks every couple of seconds whether a file moved, and
  only then commits a change nobody announced (brAIn editing in a chat,
  somebody with a text editor), keeps Home Assistant's dashboards in step
  and republishes the mirror, which is what makes a change appear live.
* **learning** — loop one in `learning.py`, on its own schedule.
* **devloop** — loop two in `devloop.py`: the outbox brAIn reads.
* **health** — a loopback-only ``/api/health`` that run.sh polls.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import brain  # noqa: E402
import cardrules  # noqa: E402
import codemerge  # noqa: E402
import convert  # noqa: E402
import converse  # noqa: E402
import devloop  # noqa: E402
import generator  # noqa: E402
import gitrepo  # noqa: E402
import ha  # noqa: E402
import learning  # noqa: E402
import lovelace  # noqa: E402
import morphcode  # noqa: E402
import paths  # noqa: E402
import places  # noqa: E402
import readings  # noqa: E402
import rules  # noqa: E402
import settings  # noqa: E402
import store  # noqa: E402
import tell  # noqa: E402
import themefiles  # noqa: E402
import versions  # noqa: E402

log = logging.getLogger("morph")

VERSION = os.environ.get("ADDON_VERSION", "dev")
REDO_PATH = "Morph's own code"
REQUEST_POLL_S = 0.25
WATCH_S = 2.0
# With no file moved the watcher still does everything once this often, for a
# change it could not see; sooner while something is unfinished (RESEND_S).
FULL_S = 300.0
STATE_S = 15.0
TICK_S = 60.0
MAX_REQUEST_AGE_S = 600
# How often a switched-off service looks at the switch again.
OFF_POLL_S = 5.0
OFF_ERROR = "The Morph dashboard is switched off in brAIn's ⚙ › Features."

STATE: dict = {"bootstrapped": False, "last_revision": "", "generate_note": ""}

# One writer at a time in /config/morph: a save and the watcher's
# "edited outside Morph" commit must never interleave, or a person's save
# is committed under the wrong author and its own commit finds nothing.
LOCK = asyncio.Lock()
READ_ONLY_KINDS = ("convert", "history", "tell", "tell_answer", "learn_now", "tell_issue", "report", "report_withdraw", "converse",
                   "versions", "versions_bench", "versions_open", "versions_source",
                   "versions_edit")


# ------------------------------------------------------------- bootstrap

def install_docs() -> None:
    """AGENTS.md is Morph's to keep current (it describes the code that
    reads the dashboard), so it is replaced when the release changes it (it
    names no version, or every release would be a change in the history);
    CLAUDE.md only points at it; LEARNED.md is the household's and is
    created once and never overwritten here."""
    paths.MORPH_DIR.mkdir(parents=True, exist_ok=True)
    paths.CARDS_DIR.mkdir(parents=True, exist_ok=True)
    for name in ("AGENTS.md", "CLAUDE.md"):
        src = paths.DEFAULTS / name
        dst = paths.MORPH_DIR / name
        if not src.exists():
            continue
        new = src.read_text(encoding="utf-8")
        try:
            old = dst.read_text(encoding="utf-8")
        except OSError:
            old = ""
        if old != new:
            paths.write_text(dst, new)
        if name == "AGENTS.md":
            # The house's own cards were written under the rules of their
            # day: a change of the rules asks once to check them again. A
            # card type (types/<slug>.js) is card code under the same
            # contract, so it is listed beside the card files: left out, a
            # house-made card built as a type never met a rule change.
            code = [f"cards/{p.name}" for p in sorted(paths.CARDS_DIR.glob("*.js"))]
            code += [f"types/{p.name}" for p in sorted(paths.TYPES_DIR.glob("*.js"))]
            cardrules.changed(cardrules.rules_in(new), code)
    readme = paths.CARDS_DIR / "README.md"
    if not readme.exists() and (paths.DEFAULTS / "cards-README.md").exists():
        shutil.copyfile(paths.DEFAULTS / "cards-README.md", readme)
    if not paths.LEARNED.exists():
        learning.write_lessons([], commit=False)
    themefiles.install()
    paths.DASHBOARDS_DIR.mkdir(parents=True, exist_ok=True)
    paths.TYPES_DIR.mkdir(parents=True, exist_ok=True)


async def _history(fn, *args) -> str:
    """A git step nobody pressed a button for. One that fails (a full disk,
    a damaged repository) is logged and filed once and Morph goes on: the
    files are as they are, the page is drawn from them, and the next pass
    tries again. A step somebody is waiting for answers with its error."""
    try:
        out = await asyncio.to_thread(fn, *args)
        STATE.pop("history_error", None)
        return out or ""
    except Exception as exc:  # noqa: BLE001 — said once, never a service that will not start
        if STATE.get("history_error") != str(exc):
            STATE["history_error"] = str(exc)
            log.exception("history")
            devloop.note_exception("History", exc)
        return ""


async def bootstrap() -> None:
    await _history(gitrepo.ensure)
    # What was edited while Morph was not running (by hand, or by a Tell cut
    # off by this restart) is a commit of its own, never part of Morph's.
    if paths.DASHBOARD.exists():
        await _history(gitrepo.commit_pending)
    await _history(themefiles.refresh)
    await _history(codemerge.refresh)
    await asyncio.to_thread(paths.tidy_scratch, paths.MORPH_DIR, paths.SHARED, paths.DATA)
    await asyncio.to_thread(learning.restore_clipped_lessons)
    await asyncio.to_thread(install_docs)
    if not paths.DASHBOARD.exists():
        house = await ha.house()
        if house is None:
            STATE["generate_note"] = ("Home Assistant did not answer, so the first dashboard is "
                                      "empty. Morph will try again in a minute.")
            await asyncio.to_thread(store.write, store.empty())
            STATE["retry_generate"] = True
        else:
            dash = generator.build(house)
            await asyncio.to_thread(store.write, dash)
            STATE["generate_note"] = ""
    await _history(gitrepo.commit, f"Morph {VERSION}", "morph")
    await asyncio.to_thread(publish)
    STATE["bootstrapped"] = True


async def retry_generate() -> None:
    """The first dashboard was written empty because Core was not up yet.
    Fill it once Core answers — but only while nobody has put anything in
    it, because then it is somebody's dashboard."""
    dash, _, _ = await asyncio.to_thread(store.read)
    if dash.get("floors"):
        STATE.pop("retry_generate", None)
        return
    house = await ha.house()
    if house is None:
        return
    await asyncio.to_thread(store.write, generator.build(house))
    await asyncio.to_thread(gitrepo.commit, "Built the first dashboard from the house", "morph")
    STATE.pop("retry_generate", None)
    STATE["generate_note"] = ""


# ---------------------------------------------------------------- mirrors

def publish() -> dict:
    mirror = store.publish(gitrepo.head())
    STATE["last_revision"] = mirror["revision"]
    publish_state()
    return mirror


tell.ON_PUBLISH = publish


def publish_state() -> None:
    """state.json, written only when it says something new: an open
    dashboard reads it again each time it moves."""
    s = settings.load()
    paths.write_json_if_changed(paths.STATE, {
        "version": VERSION,
        "at": time.time(),
        "head": gitrepo.head(),
        "settings": s,
        "brain": brain.status(),
        "learning": {**learning.state(), "scorecard": learning.scorecard(),
                     # Marked with who wrote each, so the Settings editor
                     # saves a line back with the source it had, and under
                     # the part of the page it is about.
                     "lessons": places.shown(learning.read_lesson_rows(), store.read()[0]),
                     # What the household kept as it is (a No, an undo or a
                     # restore), each with Forget in ⚙ › Dashboard.
                     "keeps": learning.keeps_listing()},
        "suggestions": learning.listing(),
        # What brAIn is doing for Morph right now, so a tell that is still
        # running is visible after its box was closed or the page reloaded.
        "activity": tell.activity(),
        "devloop": devloop.status(),
        # Morph's own files this house has changed, and whether each is in
        # use (morphcode.py); code.json is what the integration serves from.
        "code": morphcode.publish(VERSION),
        "note": STATE.get("generate_note", ""),
    })


# --------------------------------------------------------------- requests

def _save_lessons(lines: list[str]) -> None:
    """The household's rules as ⚙ › Dashboard saved them."""
    learning.write_lessons(places.typed(lines, store.read()[0], learning.read_lesson_rows()))


async def handle(kind: str, p: dict) -> dict:
    if kind == "save":
        _, _, text = await asyncio.to_thread(store.read)
        base = str(p.get("base") or "")
        if base and base != store.revision(text):
            return {"ok": False, "conflict": True,
                    "error": "The dashboard changed while you were editing (brAIn, probably). "
                             "It has been reloaded; make the change again."}
        await asyncio.to_thread(gitrepo.commit_pending)
        await asyncio.to_thread(store.write, p.get("dashboard") or {})
        sha = await asyncio.to_thread(gitrepo.commit, str(p.get("message") or "Edited the dashboard"),
                                      p.get("who") if p.get("who") in ("person", "learning") else "person")
        await asyncio.to_thread(publish)
        return {"ok": True, "commit": sha, "revision": STATE["last_revision"]}
    if kind == "save_yaml":
        text = str(p.get("text") or "")
        _, problems = store.load_text(text)
        if problems and any("could not be read" in x for x in problems):
            return {"ok": False, "error": problems[0]}
        await asyncio.to_thread(gitrepo.commit_pending)
        await asyncio.to_thread(paths.write_text, paths.DASHBOARD, text)
        sha = await asyncio.to_thread(gitrepo.commit, "Edited dashboard.yaml", "person")
        await asyncio.to_thread(publish)
        return {"ok": True, "commit": sha, "problems": problems}
    if kind == "entity_renamed":
        # Home Assistant gave an entity a new id (the integration hears its
        # registry, #2085). While a Tell is writing, the rename waits for
        # the watcher, so the Tell's own change is never committed under it.
        STATE.setdefault("renames", []).append((str(p.get("old") or ""), str(p.get("new") or "")))
        return {"ok": True, "changed": [] if tell._RUNNING else await asyncio.to_thread(follow_renames)}
    if kind == "convert":
        # Morph's own dashboard as a Home Assistant one (convert.py): the
        # config and what could not come along. The browser creates the
        # dashboard (Home Assistant's own command) and saves this into it.
        dash, problems, _ = await asyncio.to_thread(store.read)
        if not (dash.get("floors") or []):
            return {"ok": False, "error": "There is no Morph dashboard to bring over."}
        # The choices the bring-over sheet offers: a tab per floor or per
        # room, the room rail, and whether it stays a mirror of dashboard.yaml.
        config, report = convert.to_lovelace(dash, house=tuple(morphcode.card_types()),
                                             tabs=str(p.get("tabs") or "floor"), rail=p.get("rail") is not False,
                                             mirror=p.get("mirror") is True,
                                             classes=await ha.device_classes() if convert.asks_class(dash) else {})
        return {"ok": True, "config": config, "report": report, "url_path": convert.URL_PATH,
                "title": dash.get("title") or "Home"}
    if kind in ("restore", "history") and p.get("dashboard"):
        # One Home Assistant dashboard's own history (lovelace.py): its
        # YAML's commits, and a restore of that file alone.
        key = str(p.get("dashboard") or "")
        if not lovelace.KEY_RE.match(key):
            return {"ok": False, "error": "That is not a dashboard brAIn keeps."}
        rel = lovelace.rel(key)
        if kind == "history":
            return {"ok": True, "log": await asyncio.to_thread(gitrepo.log, int(p.get("limit") or 80), rel)}
        ok, detail = await asyncio.to_thread(gitrepo.restore_path, str(p.get("sha") or ""), rel,
                                             str(p.get("title") or "the dashboard")[:80])
        if ok:
            await sync_dashboards()
        return {"ok": ok, "commit": detail} if ok else {"ok": False, "error": detail}
    if kind in ("undo_commit", "restore"):
        fn = gitrepo.revert if kind == "undo_commit" else gitrepo.restore
        ok, detail = await asyncio.to_thread(fn, str(p.get("sha") or ""))
        await asyncio.to_thread(publish)
        return {"ok": ok, "commit": detail} if ok else {"ok": False, "error": detail}
    if kind == "history":
        return {"ok": True, "log": await asyncio.to_thread(gitrepo.log, int(p.get("limit") or 80))}
    if kind == "tell":
        # No scope off the wire: a request from the panel is a dashboard
        # request, and its words decide whether it may reach the house.
        st = tell.start(p.get("target") or {}, str(p.get("text") or ""), str(p.get("previous") or ""),
                        shot=str(p.get("shot") or ""), view=p.get("view"),
                        context=str(p.get("context") or ""))
        await asyncio.to_thread(publish_state)
        return {"ok": "error" not in st, **st}
    if kind == "versions":
        # A card's versions round (versions.py): read-only for brAIn, unless
        # the words turn out not to be about the card (`hand_over`), and
        # the card is named by its id and the version it is built on by its
        # key in the card's kept set, read there.
        st = versions.start(p.get("target") or {}, str(p.get("text") or ""), view=p.get("view"),
                            base_from=p.get("base") if isinstance(p.get("base"), dict) else None,
                            mark=p.get("mark"), shot=str(p.get("shot") or ""))
        await asyncio.to_thread(publish_state)
        return {"ok": "error" not in st, **st}
    if kind == "versions_bench":
        # A card's variants and its bench (reading it adds the card as it is
        # when that is not one of them), or open, close or flip it: the bench
        # lives in Morph's own state, never /config/morph, so a reload finds
        # it as it was.
        opened = p.get("open") if isinstance(p.get("open"), bool) else None
        show = str(p["show"]) if p.get("show") else None
        return await asyncio.to_thread(versions.bench, str(p.get("card") or ""), open_=opened, show=show)
    if kind == "versions_open":
        return await asyncio.to_thread(versions.open_bench)
    if kind == "versions_source":
        return await asyncio.to_thread(versions.source, str(p.get("card") or ""), str(p.get("key") or ""))
    if kind == "versions_edit":
        code = p.get("code")
        return await asyncio.to_thread(versions.edit, str(p.get("card") or ""), str(p.get("key") or ""),
                                       str(p.get("yaml") or ""), code if isinstance(code, str) else None)
    if kind == "versions_undo":
        out = await asyncio.to_thread(versions.undo_use, str(p.get("card") or ""), str(p.get("id") or ""))
        await asyncio.to_thread(publish)
        return out
    if kind == "versions_remove":
        return await asyncio.to_thread(versions.remove, str(p.get("card") or ""), str(p.get("key") or ""),
                                       p.get("back") is True)
    if kind == "versions_use":
        # In the loop, not a thread: a version that needs Home Assistant
        # changes starts an ordinary Tell, which makes its task here.
        out = versions.use({k: p.get(k) for k in ("card", "key", "seen", "over")})
        await asyncio.to_thread(publish_state)
        return out
    if kind == "tell_answer":
        st = tell.answer_question(str(p.get("id") or ""), p.get("choice"))
        await asyncio.to_thread(publish_state)
        return {"ok": "error" not in st, **st}
    if kind == "tell_issue":
        out = await asyncio.to_thread(tell.answer_issue, str(p.get("id") or ""), str(p.get("verb") or ""))
        await asyncio.to_thread(devloop.publish, VERSION)
        await asyncio.to_thread(publish_state)
        return out
    if kind == "report":
        context = f"Morph {VERSION} · dashboard at {gitrepo.head() or 'no commit yet'}"
        out = await asyncio.to_thread(devloop.note_request, str(p.get("text") or ""),
                                      bool(p.get("ui")), context)
        await asyncio.to_thread(devloop.publish, VERSION)
        await asyncio.to_thread(publish_state)
        return out
    if kind == "report_withdraw":
        out = await asyncio.to_thread(devloop.withdraw, str(p.get("fp") or ""))
        await asyncio.to_thread(devloop.publish, VERSION)
        await asyncio.to_thread(publish_state)
        return out
    if kind == "tell_undo":
        out = tell.undo(str(p.get("id") or ""))
        await asyncio.to_thread(publish)
        await sync_dashboards()
        return out
    if kind == "settings":
        s = await asyncio.to_thread(settings.update, p.get("patch") or {})
        await asyncio.to_thread(publish_state)
        return {"ok": True, "settings": s}
    if kind == "suggestion":
        verb = str(p.get("verb") or "")
        sid = str(p.get("id") or "")
        item = await asyncio.to_thread(learning.wanted, sid)
        # A change to Morph's own code is made here like any other (brAIn
        # changes this house's copy of Morph, and the Tell then asks whether
        # to send it on); "send" alone files it without making it.
        if verb == "do":
            if not item:
                return {"ok": False, "error": "That suggestion is gone."}
            # The target is the card or section the suggestion is about, named
            # as the panel names it; the suggestion's title rides as the
            # origin, not as the name of a card that does not exist.
            target = await asyncio.to_thread(
                tell.target_for, "card" if item.get("card") else "section" if item.get("section") else "dashboard",
                item.get("card") or item.get("section") or "")
            st = tell.start(target, item["change"], origin="suggestion", note=item["title"])
            if "error" in st:
                return {"ok": False, "error": st["error"]}
            await asyncio.to_thread(learning.mark_doing, sid, st["id"])
            await asyncio.to_thread(publish_state)
            return {"ok": True, "tell": st["id"]}
        if verb == "keep":
            # Two household rules that cannot both be followed: which one holds.
            out = await asyncio.to_thread(rules.answer, sid, p.get("rule"))
        else:
            out = await asyncio.to_thread(learning.decide, sid, verb, str(p.get("note") or ""))
        if verb == "send":
            await asyncio.to_thread(devloop.publish, VERSION)
        await asyncio.to_thread(publish_state)
        return out
    if kind == "learn_now":
        if not learn(pressed=True):
            return {"ok": False, "error": "A learning pass is already running."}
        return {"ok": True}
    if kind == "regenerate":
        house = await ha.house()
        if house is None:
            return {"ok": False, "error": "Home Assistant did not answer, so nothing was rebuilt."}
        await asyncio.to_thread(gitrepo.commit_pending)
        await asyncio.to_thread(store.write, generator.build(house))
        sha = await asyncio.to_thread(gitrepo.commit, "Rebuilt the dashboard from the house", "person")
        await asyncio.to_thread(publish)
        return {"ok": True, "commit": sha}
    if kind == "code_reset":
        name = str(p.get("name") or "")
        await asyncio.to_thread(gitrepo.commit_pending)
        ok, err = await asyncio.to_thread(morphcode.reset, name)
        if not ok:
            return {"ok": False, "error": err}
        sha = await asyncio.to_thread(gitrepo.commit, f"Put back Morph's own {name}", "person")
        await asyncio.to_thread(publish_state)
        return {"ok": True, "commit": sha}
    if kind == "code_redo":
        name = str(p.get("name") or "")
        # A second press while brAIn is still at it shows the same request
        # rather than starting another one on the same file.
        for a in tell.activity():
            if a.get("path") == REDO_PATH and a.get("label") == name:
                return {"ok": True, "already": True, **(tell.read_state(a["id"]) or {"id": a["id"]})}
        if name not in morphcode.paused():
            return {"ok": False, "error": "That change is not paused."}
        sha = await _merge_plain(name)
        if name not in morphcode.paused():
            return {"ok": True, "commit": sha, "merged": True}
        history = [c["message"] for c in await asyncio.to_thread(gitrepo.log, 12, f"frontend/{name}")]
        st = tell.start({"kind": "code", "id": name, "label": name, "path": REDO_PATH},
                        morphcode.redo_words(name, VERSION, history), origin="redo")
        await asyncio.to_thread(publish_state)
        return {"ok": "error" not in st, **st}
    if kind == "code_merge_all":
        # Update: every copy an update paused, in ONE Tell and one commit,
        # rather than one press (and one commit) per file. Conflicts come
        # back as questions; the rest is put back in use.
        for a in tell.activity():
            if a.get("kind") == "code" and a.get("target") == morphcode.MERGE_ALL:
                return {"ok": True, "already": True, **(tell.read_state(a["id"]) or {"id": a["id"]})}
        if not morphcode.paused():
            return {"ok": False, "error": "Nothing is paused."}
        sha = await _merge_plain()
        names = morphcode.paused()
        if not names:
            return {"ok": True, "commit": sha, "merged": True}
        histories = {}
        for name in names:
            histories[name] = [c["message"] for c in await asyncio.to_thread(gitrepo.log, 12, f"frontend/{name}")]
        st = tell.start({"kind": "code", "id": morphcode.MERGE_ALL, "label": "paused copies", "path": REDO_PATH},
                        morphcode.redo_all_words(names, VERSION, histories), origin="redo",
                        person_words="Merge all paused copies")
        await asyncio.to_thread(publish_state)
        return {"ok": "error" not in st, **st}
    if kind == "converse":
        # Ask's conversation with brAIn (converse.py): no commit, nothing
        # on the dashboard; the session rides back for the next turn.
        # The readings the card's context is about are checked against the
        # house first: a device that looks dead is said to brAIn as one, so
        # its flat 0% is never written back as a reading (#1468). The same
        # read keeps the state of each entity the card sent, so the card can
        # tell later that the house has moved on from the answer.
        context = str(p.get("context") or "")
        ents = [str(e)[:255] for e in p.get("entities") or [] if isinstance(e, str)][:readings.MAX_ENTITIES] \
            if isinstance(p.get("entities"), list) else []
        doubts, had = "", {}
        try:
            if context or ents:
                states, registry = await readings.house()
                had = readings.state_words(ents, states)
                doubts = await readings.check(context, states, registry, ents)
        except Exception:  # noqa: BLE001 — a check that fails leaves the question as it was
            log.warning("could not check the card's readings", exc_info=True)
        st = converse.start(str(p.get("text") or ""), str(p.get("session") or ""), context, doubts, ents, had)
        return {"ok": "error" not in st, **st}
    if kind == "habit":
        eid = str(p.get("entity") or "")
        if "." not in eid or len(eid) > 120:
            return {"ok": False, "error": "Not an entity."}
        s = await asyncio.to_thread(settings.habit, eid, bool(p.get("used")))
        if not p.get("used"):
            # One line per entity, its weight kept current: a line per ignored
            # prediction filled LEARNED.md with the same lesson (#2413).
            await asyncio.to_thread(learning.add_lesson, f"The prediction for {eid} was ignored; it is weighed {s['habit_weights'].get(eid, 1):.2g} now", "learned",
                                    f"The prediction for {eid} was ignored;")
        await asyncio.to_thread(publish_state)
        return {"ok": True}
    if kind == "lesson_add":
        text = " ".join(str(p.get("text") or "").split())[:300]
        if not text and not p.get("replaces"):
            return {"ok": False, "error": "Nothing to write."}
        await asyncio.to_thread(rules.pressed, text, p.get("replaces"))
        await asyncio.to_thread(publish_state)
        return {"ok": True}
    if kind == "keep_clear":
        if not await asyncio.to_thread(learning.clear_keep, str(p.get("key") or "")[:200]):
            return {"ok": False, "error": "That is not kept any more."}
        await asyncio.to_thread(publish_state)
        return {"ok": True}
    if kind == "lessons":
        await asyncio.to_thread(_save_lessons, [str(x) for x in (p.get("lessons") or [])])
        await asyncio.to_thread(publish_state)
        return {"ok": True}
    return {"ok": False, "error": f"Unknown request {kind!r}"}


async def _merge_plain(name: str = "") -> str:
    """Update, pressed on a paused copy (or on all of them): the merge that
    needs nobody (codemerge.py) first, so only what it cannot bring together
    is a run of brAIn's. Not while a Tell is writing, whose one commit this
    would take."""
    if tell._RUNNING:
        return ""
    await _history(gitrepo.commit_pending)
    sha = await _history(codemerge.refresh, name, True)
    if sha:
        await asyncio.to_thread(publish)
    return sha


async def requests_loop() -> None:
    paths.REQUESTS.mkdir(parents=True, exist_ok=True)
    paths.RESPONSES.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            for f in sorted(paths.REQUESTS.glob("*.json")):
                await _one(f)
        except Exception as exc:  # noqa: BLE001 — the loop must outlive one bad file
            log.exception("request loop")
            devloop.note_exception("Service", exc)
        await asyncio.sleep(REQUEST_POLL_S)


async def _one(f: Path) -> None:
    try:
        req = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        if time.time() - f.stat().st_mtime > 5:
            f.unlink(missing_ok=True)
        return
    f.unlink(missing_ok=True)
    rid = str(req.get("id") or "")
    if not rid.isalnum() or len(rid) > 64:
        return
    if time.time() - float(req.get("ts") or time.time()) > MAX_REQUEST_AGE_S:
        return
    kind = str(req.get("kind") or "")
    if not settings.morph_on():
        paths.write_json(paths.RESPONSES / f"{rid}.json", {"ok": False, "error": OFF_ERROR})
        return
    try:
        if kind in READ_ONLY_KINDS:
            out = await handle(kind, req.get("payload") or {})
        else:
            async with LOCK:
                out = await handle(kind, req.get("payload") or {})
    except Exception as exc:  # noqa: BLE001
        log.exception("request %s failed", req.get("kind"))
        devloop.note_exception(f"Request {kind}"[:40], exc)
        out = {"ok": False, "error": f"Morph could not do that: {exc}"}
    paths.write_json(paths.RESPONSES / f"{rid}.json", out)


def follow_renames() -> list[str]:
    """Point the dashboard and the house's card files at the entities Home
    Assistant renamed (store.follow_rename), in ONE commit, which is the
    Undo. Runs under LOCK, with no Tell running. Answers the files changed."""
    pending, STATE["renames"] = STATE.get("renames") or [], []
    if not pending:
        return []
    gitrepo.commit_pending()
    changed: set = set()
    moved = []
    for old, new in pending:
        files = store.follow_rename(old, new)
        if files:
            changed.update(files)
            moved.append(f"{old} → {new}")
    if changed:
        gitrepo.commit(f"Followed {'an entity' if len(moved) == 1 else 'entities'} Home Assistant renamed: "
                       + ", ".join(moved[:5]), "morph")
        publish()
    return sorted(changed)


# --------------------------------------------------------- watcher, ticks

def look() -> dict:
    """Every file the watcher answers for (the dashboard folder and what
    Home Assistant last said about its own dashboards) as when it was
    written, how long it is and which file it is. Names only: a pass that
    reads, parses and asks git is worth it when one of these moved."""
    seen: dict = {}
    folders = [str(paths.MORPH_DIR), str(paths.LL_MIRROR)]
    while folders:
        try:
            with os.scandir(folders.pop()) as entries:
                for e in entries:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if e.name != ".git":
                                folders.append(e.path)
                            continue
                        st = e.stat()
                        seen[e.path] = (st.st_mtime_ns, st.st_size, st.st_ino)
                    except OSError:
                        seen[e.path] = None  # a link to nothing, or gone since it was listed
        except OSError:
            continue  # no such folder yet
    return seen


async def watch_pass(free: bool) -> None:
    """Commit, reconcile and publish what moved. ``free`` is whether nobody
    else is writing: a commit waits until then."""
    if free:
        async with LOCK:
            sha = await _history(gitrepo.commit_pending)
        if sha:
            log.info("Committed a change made outside Morph (%s)", sha)
        if STATE.get("renames"):
            async with LOCK:
                await asyncio.to_thread(follow_renames)
    await sync_dashboards()
    text = store.file_text()  # a missing file publishes as an empty dashboard below
    mods = (sorted((f.name, int(f.stat().st_mtime)) for f in paths.CARDS_DIR.glob("*.js"))
            if paths.CARDS_DIR.is_dir() else []) \
        + [("frontend/" + f.name, int(f.stat().st_mtime)) for f in morphcode.copies()] \
        + [("types/" + f.name, int(f.stat().st_mtime)) for f in sorted(paths.TYPES_DIR.glob("*.*"))]
    if store.revision(text) != STATE["last_revision"] or mods != STATE.get("modules"):
        STATE["modules"] = mods
        await asyncio.to_thread(publish)


async def watch_loop() -> None:
    last_state = again = 0.0
    seen: dict | None = None
    owed = False  # a pass that could not commit, because a Tell or a request was writing
    while True:
        if not settings.morph_on():
            await asyncio.sleep(OFF_POLL_S)
            continue
        try:
            # Looked at before the pass, so what moves during it is seen next time.
            now = await asyncio.to_thread(look)
            free = not tell._RUNNING and not LOCK.locked()
            if now != seen or (free and (owed or STATE.get("renames"))) or time.time() >= again:
                seen, again = now, time.time() + lovelace.RESEND_S + WATCH_S
                await watch_pass(free)
                owed = not free
                if not lovelace.unfinished() and not STATE.get("history_error"):
                    again = time.time() + FULL_S
            if time.time() - last_state > STATE_S:
                last_state = time.time()
                await asyncio.to_thread(publish_state)
        except Exception as exc:  # noqa: BLE001
            log.exception("watch loop")
            devloop.note_exception("Watcher", exc)
        await asyncio.sleep(WATCH_S)


# What a sync pass commits, by what moved (lovelace.sync's `what`).
SYNC_COMMITS = {"new": ("Started keeping {title}", "morph"),
                "outside": ("Edited in Home Assistant: {title}", "outside"),
                "both": ("Edited in Home Assistant: {title}", "outside"),
                "sections": ("Morph's views are Home Assistant's sections views now: {title}", "morph"),
                "cases": ("Took brAIn's cases off {title}: they are in Needs you", "morph"),
                "mirror": ("Kept in step with the Morph dashboard: {title}", "morph"),
                "gone": ("Archived {title}: it was deleted in Home Assistant", "morph")}


async def sync_dashboards() -> list[dict]:
    """Keep every Morphed Home Assistant dashboard and its YAML in step
    (lovelace.py), and commit what Home Assistant's own editor changed.
    While a Tell runs, a change is still applied (the person watches it
    happen) but nothing is committed: the Tell's one commit takes it."""
    events = await asyncio.to_thread(lovelace.sync)
    if not tell._RUNNING and not LOCK.locked():
        events += await asyncio.to_thread(lovelace.put_away)
    await asyncio.to_thread(lovelace.write_usage)
    commits = [SYNC_COMMITS[e["what"]] for e in events if e["what"] in SYNC_COMMITS]
    if commits and not tell._RUNNING and not LOCK.locked():
        async with LOCK:
            for (message, who), e in zip(commits, [e for e in events if e["what"] in SYNC_COMMITS]):
                await _history(gitrepo.commit, message.format(title=e["title"]), who)
    for e in events:
        if e["what"] == "held":
            log.info("Dashboard %s does not read: %s", e["key"], e.get("problem"))
    return events


def learn(pressed: bool = False) -> bool:
    """Start a learning pass beside everything else this service does, which
    goes on for the minutes brAIn takes. False while one is running."""
    task = STATE.get("learning")
    if task and not task.done():
        return False
    STATE["learning"] = asyncio.get_running_loop().create_task(_learn(pressed))
    return True


async def _learn(pressed: bool) -> None:
    try:
        await _learning_pass(pressed)
    except Exception as exc:  # noqa: BLE001 — nobody waits for this task to say it failed
        log.exception("learning pass")
        devloop.note_exception("Learning", exc)


async def _learning_pass(pressed: bool) -> None:
    house = await ha.house()
    states = {s["entity_id"]: s for s in (house or {}).get("states") or []}
    # The registry a removal is checked against (an entity can be in it with
    # no state at all, while it is disabled).
    registry = {str(e.get("entity_id")): str(e.get("name") or e.get("original_name") or "")
                for e in (house or {}).get("entities") or [] if isinstance(e, dict) and e.get("entity_id")}
    await learning.run_pass(states, pressed=pressed, registry=registry)
    await asyncio.to_thread(publish_state)


def _start_suggestion(item: dict) -> str:
    """The Tell an accepted suggestion asks for, started from the tick's
    thread on the service's loop."""
    loop = STATE.get("loop")
    if not loop:
        return ""

    async def go() -> str:
        target = await asyncio.to_thread(
            tell.target_for, "card" if item.get("card") else "section" if item.get("section") else "dashboard",
            item.get("card") or item.get("section") or "")
        st = tell.start(target, item["change"], origin="suggestion", note=item["title"])
        return st.get("id") or ""
    try:
        return asyncio.run_coroutine_threadsafe(go(), loop).result(timeout=30)
    except Exception:  # noqa: BLE001 — not started is "ask again next time"
        return ""


async def tick_loop() -> None:
    while True:
        if not settings.morph_on():
            await asyncio.sleep(OFF_POLL_S)
            continue
        try:
            if STATE.get("retry_generate"):
                await retry_generate()
            await asyncio.to_thread(learning.settle_doing, tell.read_state)
            # Morph's suggestions are brAIn's cases: filed, withdrawn, and
            # their endings read back (an accepted one starts its Tell).
            await asyncio.to_thread(learning.sync_brain, _start_suggestion)
            await asyncio.to_thread(learning.prune_due)
            if learning.due():
                learn()
            await asyncio.to_thread(devloop.ingest_errors)
            await asyncio.to_thread(devloop.publish, VERSION)
            await asyncio.to_thread(tell.prune)
        except Exception as exc:  # noqa: BLE001
            log.exception("tick loop")
            devloop.note_exception("Tick", exc)
        await asyncio.sleep(TICK_S)


async def health_server() -> None:
    from aiohttp import web

    async def health(_):
        return web.json_response({"ok": True, "version": VERSION, "ready": STATE["bootstrapped"],
                                  "on": settings.morph_on()})

    app = web.Application()
    app.router.add_get("/api/health", health)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    port = int(os.environ.get("MORPH_HEALTH_PORT", "8096"))
    await web.TCPSite(runner, "127.0.0.1", port).start()


async def main() -> None:
    level = os.environ.get("MORPH_LOG_LEVEL", "info").upper()
    logging.basicConfig(level=getattr(logging, level, logging.INFO),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # A learning pass that was running when brAIn stopped never answers.
    if learning.state().get("running"):
        learning._set_state(running="")
    STATE["loop"] = asyncio.get_running_loop()
    await health_server()
    if not settings.morph_on():
        log.info("The Morph dashboard is switched off in brAIn's Features; waiting")
        while not settings.morph_on():
            await asyncio.sleep(OFF_POLL_S)
    ended = tell.end_abandoned()
    if ended:
        log.info("%d request(s) were running when Morph stopped; each says so now", ended)
    # What was being done when Morph stopped is open again before anything
    # looks at it (an update's new card rules join a check that never ended).
    learning.settle_doing(tell.read_state)
    await bootstrap()
    # A card's variants round outlives a restart: brAIn kept working on it.
    picked = versions.resume()
    if picked:
        log.info("Picked up %d variants round(s) that were running when Morph stopped", picked)
    log.info("Morph %s ready; dashboard at %s", VERSION, paths.DASHBOARD)
    await asyncio.gather(requests_loop(), watch_loop(), tick_loop())


if __name__ == "__main__":
    asyncio.run(main())
