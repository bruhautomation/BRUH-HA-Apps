"""The trees this add-on knows, and everything it does to them.

A *tree* is any Twinkly (a tree, a string, curtains, icicles, a Squares
panel): the add-on treats them all as so many bulbs in a shape. Known trees
are kept in /data/trees.json with their settings:

* `manage_memory` — whether BRUH Twinkly may clear the tree's memory when a
  look does not fit. Off until a person says yes: clearing also removes
  effects that were put there with the Twinkly app.
* `lineup` — the looks a person chose to keep on the tree. When the memory
  is cleared to make room, these are written back after the look that was
  asked for.
* `frame_cost` — how many of the tree's own memory units one frame of ours
  takes, learned from the first upload (the units are the firmware's and are
  not documented; 1.0 until measured).

A tree's name is the one the household gave it, wherever they gave it: the
name of its light or device in Home Assistant (the integration writes those
to /config/.bruh_twinkly/names.json, `HA_NAMES`), else a Rename here, else
the name the Twinkly app gave the device.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import time

import aiohttp
import numpy as np

import effects
from store import read_json, write_json
from twinkly import Twinkly, TwinklyError

_LOG = logging.getLogger("twinkly.trees")

MAX_MOVIES = 15           # the firmware keeps at most this many movies
WRITTEN_MAX = 60          # movie ids remembered per tree as written from which look
STATUS_TTL_S = 3.0
IDENTITY_TTL_S = 24 * 3600  # how often the model, firmware and bulb map are read again
SILENT_TTL_S = 30.0       # how long lights that did not answer are left alone by the polls
MISSES = 4                # misses in a row before lights count as not answering
RETRY_S = 10.0            # how soon they are asked again until then
ASK_S = 15.0              # one status in all; Home Assistant waits 20 s for every set's
LIVE_CHECK_S = 5.0        # how often the live preview checks its token
LIVE_IDLE_S = 45.0        # a preview nobody is watching stops after this
LIVE_MAX_S = 15 * 60
LIVE_BUDGET = 900
LEGACY_BUDGET = 300
# Written by the integration, read here: the names given in Home Assistant.
HA_NAMES = os.path.join(os.environ.get("TWINKLY_SHARED", "/config/.bruh_twinkly"), "names.json")


class NeedsRoom(TwinklyError):
    """The look does not fit and the add-on may not clear the memory."""


def _cap(value) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


class Tree:
    def __init__(self, entry: dict, session: aiohttp.ClientSession):
        self.id = entry["id"]
        self.host = entry["host"]
        self.details = entry.get("details") or {}
        self.device_name = entry.get("name") or "Twinkly"
        if "given_name" in entry:
            self.given_name = entry.get("given_name") or ""
            # 0.1.x saved the stand-in below as if somebody had typed it, so
            # lights added then kept it over the name they carry.
            if self.given_name == "Twinkly" and self.details.get("device_name"):
                self.given_name = ""
        else:
            # Saved before the two were kept apart: a name that is not the
            # device's own was a Rename here.
            own = self.details.get("device_name") or ""
            self.given_name = self.device_name if own and self.device_name != own else ""
            if self.given_name:
                self.device_name = own
        self.ha_name = ""
        self.firmware = entry.get("firmware") or ""
        self.settings = {"manage_memory": False, "lineup": [], "frame_cost": 1.0,
                         **(entry.get("settings") or {})}
        self.recent = list(entry.get("recent") or [])
        # unique_id -> the look it was written from. A look's id is a hash of
        # its settings, so after an edit the old movie no longer matches any
        # look; this is how it is still known as an older version of it.
        written = entry.get("written")
        self.written = {str(k): str(v) for k, v in written.items()} if isinstance(written, dict) else {}
        # unique_id -> the name of that look as it was written: the lights are
        # sent a short one (twinkly.movie_name), and a look since deleted has
        # no other place to take its name from.
        names = entry.get("names")
        self.names = {str(k): str(v) for k, v in names.items()} if isinstance(names, dict) else {}
        # The memory was cleared to make room and the kept looks are not all
        # back yet, because a write failed: the next look sent brings them.
        self.owed = bool(entry.get("owed"))
        # The names the lights' memory carries, as last read: Create's and
        # Looks.save's suggested names avoid them.
        self.stored_names: list[str] = []
        self.layout = entry.get("layout") or {}
        self.client = Twinkly(self.host, session)
        self.client.details = dict(self.details)
        self.client.firmware = self.firmware
        self._shape: effects.Shape | None = None
        self._status: dict | None = None
        self._status_at = 0.0
        self._status_ttl = STATUS_TTL_S
        self._known: dict | None = None  # the last status they gave, shown through a missed answer
        self.misses = 0                  # how many times in a row they have not answered
        self._missed_at = self._silent_since = 0.0
        self._retry: asyncio.Task | None = None
        self.identity_at = float("-inf")
        self.live: Live | None = None
        self.asked = 0  # counts what ends a preview; see start_live
        self.last_error = ""

    def to_json(self) -> dict:
        return {"id": self.id, "host": self.host, "name": self.device_name,
                "given_name": self.given_name, "details": self.details,
                "firmware": self.firmware, "settings": self.settings, "recent": self.recent[:12],
                "layout": self.layout, "written": self.written, "names": self.names,
                "owed": self.owed}

    @property
    def name(self) -> str:
        return self.ha_name or self.given_name or self.device_name

    def answers_to(self, low: str) -> bool:
        return low in {n.lower() for n in (self.ha_name, self.given_name, self.device_name) if n}

    @property
    def leds(self) -> int:
        return int(self.details.get("number_of_led") or 0)

    @property
    def profile(self) -> str:
        return self.client.profile

    @property
    def shape(self) -> effects.Shape:
        if self._shape is None or self._shape.n != self.leds:
            self._shape = effects.Shape(self.leds, self.layout.get("coordinates"),
                                        self.layout.get("source", ""))
        return self._shape

    def summary(self) -> dict:
        d = self.details
        return {
            "id": self.id, "host": self.host, "name": self.name,
            "device_name": self.device_name, "ha_named": bool(self.ha_name),
            "product": d.get("product_name") or "Twinkly",
            "product_code": d.get("product_code") or "",
            "leds": self.leds, "profile": self.profile,
            # Amber, warm and cool white chips in place of red, green and blue.
            "white_only": str(d.get("led_profile") or "").upper() == "AWW",
            "firmware": self.firmware,
            "mapped": self.shape.mapped,
            "settings": self.settings,
        }

    # -- reading --

    async def refresh_identity(self) -> None:
        """Model, firmware and the bulb map. Asked when added, at start, by
        Find my lights, once a day and when the lights are back after a
        silence: mapping them in the Twinkly app says nothing to us."""
        self.identity_at = time.monotonic()
        details = await self.client.gestalt()
        self.details = details
        self.device_name = details.get("device_name") or self.device_name
        self.firmware = await self.client.firmware_version() or self.firmware
        layout = await self.client.layout()
        if layout:
            self.layout = layout
            self._shape = None

    async def status(self, force: bool = False) -> dict:
        asked = time.monotonic()
        if not force and self._status and asked - self._status_at < self._status_ttl:
            return self._status
        try:
            async with asyncio.timeout(ASK_S):
                mode = await self.client.mode()
                brightness = await self.client.brightness()
                memory = await self.client.movies()
                current = await self.client.current_movie() if memory is not None else None
            status = {"online": True, "mode": mode.get("mode", ""), "brightness": brightness,
                      "memory": memory, "current_movie": current}
            self.last_error = ""
            if memory is not None:
                self.stored_names = [self.stored_name(m) for m in memory.get("movies") or []]
            self._known = status
            if self.misses:
                _LOG.info("%s answers again after %d seconds.", self.name,
                          time.monotonic() - self._silent_since)
                self.misses = 0
        except (TwinklyError, TimeoutError) as err:
            error = str(err) or f"The tree at {self.host} took too long to answer."
            self.last_error = error
            self._missed(asked, error)
            if self._known and self.misses < MISSES:
                self._status, self._status_at, self._status_ttl = self._known, time.monotonic(), RETRY_S
                return self._status
            status = {"online": False, "error": error}
            self.identity_at = float("-inf")
        self._status, self._status_at = status, time.monotonic()
        # Waited for, not refused: do not make every poll wait for it again.
        silent = not status["online"] and self._status_at - asked > 2
        self._status_ttl = SILENT_TTL_S if silent else STATUS_TTL_S
        return status

    def _missed(self, asked: float, error: str) -> None:
        """Count a miss, and ask again soon while there are few. Requests that
        were out at the same time are one miss."""
        if self.misses and asked < self._missed_at:
            return
        self.misses += 1
        self._missed_at = time.monotonic()
        if self.misses == 1:
            self._silent_since = asked
            _LOG.info("%s did not answer, asking again in %d seconds: %s", self.name, RETRY_S, error)
        elif self.misses == MISSES:
            _LOG.warning("%s has stopped answering (%d times in a row): %s", self.name, MISSES, error)
        if self.misses < MISSES and (self._retry is None or self._retry.done()):
            self._retry = asyncio.create_task(self._ask_again())

    async def _ask_again(self) -> None:
        while 0 < self.misses < MISSES:
            await asyncio.sleep(RETRY_S)
            if self.misses:
                await self.status(force=True)

    def stop_asking(self) -> None:
        if self._retry:
            self._retry.cancel()

    def forget_status(self, **now) -> None:
        """Ask again next time. `now` is what the lights were just told, so an
        answer missed right after it does not show what they did before."""
        self._status = None
        if self._known and now:
            self._known = {**self._known, **now}

    def stored_name(self, movie: dict) -> str:
        """The name of a movie in memory: the look's own as it was written,
        or what the lights call one this add-on did not write."""
        uid = str(movie.get("unique_id", "")).upper()
        return self.names.get(uid) or str(movie.get("name") or "Unnamed")

    async def before(self) -> dict:
        """What the lights are doing, for put_back; {} when they do not say."""
        try:
            before = await self.client.mode()
            if before.get("mode") == "movie":
                before["movie_id"] = await self.client.current_movie()
            return before
        except TwinklyError:
            return {}

    async def put_back(self, before: dict) -> None:
        mode = before.get("mode")
        if mode == "movie":
            await self.client.play_movie(before.get("movie_id"))
        elif mode and mode != "rt":
            await self.client.set_mode(mode)
        else:
            await self.client.set_mode("movie")

    def budget(self, memory: dict | None) -> int:
        """Frames one look may use on this tree."""
        if memory is None:
            return LEGACY_BUDGET
        total = _cap(memory.get("max_capacity"))
        cost = max(0.01, float(self.settings.get("frame_cost") or 1.0))
        if not total:
            return effects.DEFAULT_BUDGET
        # Leave room for about four looks; never too few frames to move well.
        return int(max(90, min(600, total / cost / 4)))


class Trees:
    def __init__(self, path: str, session: aiohttp.ClientSession, looks):
        self.path = path
        self.session = session
        self.looks = looks
        self.items: dict[str, Tree] = {}
        self._ha_names_seen: float | None = None
        for entry in read_json(path, []):
            if isinstance(entry, dict) and entry.get("id") and entry.get("host"):
                self.items[entry["id"]] = Tree(entry, session)

    def save(self) -> None:
        write_json(self.path, [t.to_json() for t in self.items.values()])

    def list(self) -> list[Tree]:
        self._read_ha_names()
        return list(self.items.values())

    def _read_ha_names(self) -> None:
        """Take the names given in Home Assistant, when the integration has
        written them since the last look (one stat otherwise)."""
        try:
            seen = os.stat(HA_NAMES).st_mtime
        except OSError:
            seen = None
        if seen == self._ha_names_seen:
            return
        self._ha_names_seen = seen
        data = {}
        if seen is not None:
            try:  # the integration's file: never moved aside, as read_json would
                with open(HA_NAMES, encoding="utf-8") as fh:
                    data = json.load(fh)
            except (OSError, ValueError):
                self._ha_names_seen = None  # half written: read it again next time
                return
        names = data.get("trees") if isinstance(data, dict) else None
        names = names if isinstance(names, dict) else {}
        for tree in self.items.values():
            given = names.get(tree.id)
            tree.ha_name = " ".join(given.split())[:80] if isinstance(given, str) else ""

    def get(self, ref: str | None) -> Tree:
        """A tree by id, host or name; the only one when none is named."""
        trees = self.list()
        if not trees:
            raise TwinklyError("No Twinkly has been added yet. Open BRUH Twinkly and press Find my lights.")
        ref = str(ref or "").strip()
        if not ref:
            if len(trees) == 1:
                return trees[0]
            raise TwinklyError("Say which Twinkly: " + ", ".join(t.name for t in trees) + ".")
        low = ref.lower()
        for tree in trees:
            if low in (tree.id.lower(), tree.host.lower()) or tree.answers_to(low):
                return tree
        partial = [t for t in trees if low in t.name.lower()]
        if len(partial) == 1:
            return partial[0]
        raise TwinklyError(f"There is no Twinkly called {ref}. Known: "
                           + ", ".join(t.name for t in trees) + ".")

    async def add(self, host: str) -> Tree:
        host = host.strip()
        probe = Twinkly(host, self.session)
        details = await probe.gestalt()
        tree_id = str(details.get("mac") or details.get("uuid") or host).replace(":", "").lower()
        existing = self.items.get(tree_id)
        if existing:
            existing.host = host
            existing.client = Twinkly(host, self.session)
            tree = existing
        else:
            tree = Tree({"id": tree_id, "host": host, "details": details, "given_name": "",
                         "name": details.get("device_name")}, self.session)
            self.items[tree_id] = tree
        await tree.refresh_identity()
        self.save()
        return tree

    async def reread(self, tree: Tree) -> None:
        """Model, firmware and bulb map again, for lights already added."""
        try:
            await tree.refresh_identity()
        except TwinklyError as err:
            _LOG.info("Could not read what %s is: %s", tree.name, err)
        self.save()

    def remove(self, tree_id: str) -> None:
        tree = self.items.pop(tree_id, None)
        if tree:
            tree.stop_asking()
        if tree and tree.live:
            tree.live.cancel()
        self.save()

    # -- which look is which --

    def stored_names(self) -> set[str]:
        """Every name the lights' memories carry, as last read (no request)."""
        return {n.lower() for t in self.items.values() for n in t.stored_names}

    def uid_map(self, tree: Tree) -> dict[str, dict]:
        """Whose movie is whose. Of looks drawn alike, a person's own wins over
        a built-in one, and the newest of theirs over an older."""
        out = {}
        for look in sorted(self.looks.all(), key=lambda lk: lk.get("preset", False)):
            try:
                out.setdefault(effects.movie_uid(look, tree.leds, tree.profile), look)
            except ValueError:
                continue
        return out

    async def describe(self, tree: Tree, force: bool = False) -> dict:
        """Everything the page shows about one tree."""
        status = await tree.status(force)
        if status.get("online") and not tree.misses and time.monotonic() - tree.identity_at > IDENTITY_TTL_S:
            await self.reread(tree)
        info = tree.summary()
        info["online"] = status.get("online", False)
        info["error"] = status.get("error", "")
        info["missed"] = bool(status.get("online") and tree.misses)
        info["live"] = tree.live.look_name if tree.live and not tree.live.done else ""
        if not status.get("online"):
            return info
        info["mode"] = status.get("mode", "")
        info["brightness"] = status.get("brightness")
        memory = status.get("memory")
        uids = self.uid_map(tree)
        by_id = {lk["id"]: lk for lk in self.looks.all()}
        playing = None
        movies = []
        if memory is not None:
            for movie in memory["movies"]:
                uid = str(movie.get("unique_id", "")).upper()
                look = uids.get(uid)
                stored_name = tree.stored_name(movie)
                # A look is shown by its name now, not the one it was written
                # under (a rename keeps the movie). A movie written from a look
                # since edited or deleted is ours but no longer that look.
                owner = None if look else by_id.get(tree.written.get(uid, ""))
                row = {"id": movie.get("id"),
                       "name": (look or owner or {}).get("name") or stored_name,
                       "stored_name": stored_name,
                       "frames": movie.get("frames_number"), "fps": movie.get("fps"),
                       "look": look["id"] if look else None,
                       "older": owner["id"] if owner else None,
                       "ours": bool(look) or uid in tree.written}
                movies.append(row)
                if status.get("current_movie") is not None and movie.get("id") == status["current_movie"]:
                    playing = row
            info["memory"] = {
                "movies": movies,
                "free": _cap(memory.get("available_frames")),
                "total": _cap(memory.get("max_capacity")),
                "budget": tree.budget(memory),
                "frame_cost": tree.settings.get("frame_cost", 1.0),
                "full_list": len(movies) >= MAX_MOVIES,
            }
        else:
            info["memory"] = None
        if info["mode"] == "movie" and playing:
            name = f"{playing['name']} (older version)" if playing["older"] else playing["name"]
            info["playing"] = {"name": name, "look": playing["look"], "movie": playing["id"]}
        elif info["mode"] == "movie" and memory is None and tree.recent:
            look = self.looks.get(tree.recent[0])
            info["playing"] = {"name": look["name"] if look else "A look", "look": tree.recent[0]}
        elif info["mode"] == "rt":
            info["playing"] = {"name": info["live"] or "Live from another app", "look": None}
        elif info["mode"] in ("color", "effect", "playlist", "demo"):
            names = {"color": "A single color", "effect": "A Twinkly effect",
                     "playlist": "A Twinkly playlist", "demo": "Twinkly's demo"}
            info["playing"] = {"name": names[info["mode"]], "look": None}
        else:
            info["playing"] = None
        return info

    # -- doing --

    async def power(self, tree: Tree, on: bool) -> str:
        if on and tree.misses:
            # Shown on from an earlier answer, so Home Assistant asks to be
            # sure: silence is an error here, and lights that are on keep
            # playing what they play.
            mode = (await tree.client.mode()).get("mode")
            tree.forget_status()
            if mode != "off":
                return f"{tree.name} is on."
        await self._end_live(tree)
        async with tree.client.lock:
            if not on:
                await tree.client.set_mode("off")
                tree.forget_status(mode="off")
                return f"{tree.name} is off."
            memory = await tree.client.movies()
            has_movies = memory is None or bool(memory["movies"])
            if has_movies:
                await tree.client.set_mode("movie")
                tree.forget_status(mode="movie")
                return f"{tree.name} is on."
        if tree.recent and self.looks.get(tree.recent[0]):
            return await self.play(tree, self.looks.get(tree.recent[0]))
        return await self.play(tree, self.looks.get("warm-white"))

    async def set_brightness(self, tree: Tree, percent: int) -> str:
        await tree.client.set_brightness(percent)
        tree.forget_status(brightness=int(percent))
        return f"{tree.name} brightness is {int(percent)}%."

    async def play(self, tree: Tree, look: dict, progress=None) -> str:
        """Make the tree play a look, writing it into memory if it is not there."""
        if look is None:
            raise TwinklyError("There is no such look.")
        # A preview running when the look is sent is stopped where it is, not
        # put back: the look about to be written replaces it. If the write
        # fails (no room, the tree stopped answering), the tree goes back to
        # what it played before the preview instead of a frozen preview frame.
        live = tree.live if tree.live and not tree.live.done else None
        await self._end_live(tree)
        async with tree.client.lock:
            undo = {"before": live.before} if live and live.switched else {}
            try:
                return await self._play(tree, look, undo, progress)
            except Exception:
                if "before" in undo:
                    await self._go_back(tree, undo, skip={look["id"]})
                raise

    async def _play(self, tree: Tree, look: dict, undo: dict, progress=None) -> str:
        """`undo` is filled in as the tree is changed, for _go_back."""
        say = progress or (lambda *_: None)
        if not tree.leds:
            await tree.refresh_identity()
        uid = effects.movie_uid(look, tree.leds, tree.profile)
        memory = await tree.client.movies()
        if memory is not None:
            undo["movies"] = memory["movies"]
            for movie in memory["movies"]:
                if str(movie.get("unique_id", "")).upper() == uid:
                    await tree.client.play_movie(movie.get("id"))
                    self._played(tree, look)
                    note = await self._pay_back(tree, look, movie.get("id"), say) if tree.owed else ""
                    tree.forget_status(mode="movie", current_movie=movie.get("id"))
                    return f"{tree.name} is playing {look['name']}.{note}"
        say(f"Preparing {look['name']} for {tree.name}…", 0.1)
        frames, plan = await asyncio.to_thread(effects.render, look, tree.shape, tree.budget(memory))
        data = effects.encode(frames, tree.profile)
        clear = memory is not None and not self._fits(tree, memory, plan.frames)
        if clear and not tree.settings.get("manage_memory"):
            raise NeedsRoom(
                f"{tree.name}'s memory is full. Let BRUH Twinkly manage the tree's memory "
                "(it clears the looks stored on the tree and writes back the ones you keep), "
                "or clear the memory yourself on the My lights tab in BRUH Twinkly.")
        if "before" not in undo:
            undo["before"] = await tree.before()
        if clear:
            say(f"Making room on {tree.name}…", 0.2)
            self._owe(tree, True)
            await tree.client.delete_movies()
            memory = await tree.client.movies()
        say(f"Writing {look['name']} to {tree.name}…", 0.35)
        movie_id = await self._upload(tree, look, uid, data, plan, memory)
        await tree.client.play_movie(movie_id)
        self._played(tree, look)
        note = f" {plan.note}" if plan.note else ""
        if tree.owed:
            note += await self._pay_back(tree, look, movie_id, say)
        tree.forget_status(mode="movie", current_movie=movie_id)
        return f"{tree.name} is playing {look['name']}.{note}"

    def _owe(self, tree: Tree, owed: bool) -> None:
        if tree.owed != owed:
            tree.owed = owed
            self.save()

    async def _pay_back(self, tree: Tree, look: dict, movie_id, say) -> str:
        """Write the kept looks back beside a look that is playing. That look
        plays whatever happens here, so a failure is a sentence, not an error."""
        try:
            back, kept = await self._write_lineup(tree, skip={look["id"]}, say=say)
            self._owe(tree, False)
            note = "" if back == kept else f" {back} of {kept} kept looks were written back; the rest did not fit."
        except TwinklyError as err:
            _LOG.warning("Writing the kept looks back to %s stopped: %s", tree.name, err.for_log())
            note = (" Not all the kept looks could be written back. Use Write the kept looks to my lights "
                    "on the My lights tab in BRUH Twinkly.")
        try:  # a write may have switched the lights off or to another look
            await tree.client.play_movie(movie_id)
        except TwinklyError as err:
            _LOG.warning("%s did not go back to %s: %s", tree.name, look["name"], err.for_log())
        return note

    async def _go_back(self, tree: Tree, undo: dict, skip=frozenset()) -> None:
        """A write failed: the lights go back to what they were doing.

        If the memory was cleared for it, the kept looks go back in first, as
        far as the tree takes them, and the look that was playing is found
        among them; if it is not there, another of them plays."""
        before = undo["before"]
        try:
            if tree.owed:
                try:
                    await self._write_lineup(tree, skip=skip)
                except TwinklyError as err:
                    _LOG.warning("Writing the kept looks back to %s stopped: %s", tree.name, err.for_log())
                if before.get("mode") == "movie":
                    was = {m.get("id"): m.get("unique_id") for m in undo.get("movies") or []}
                    now = {m.get("unique_id"): m.get("id")
                           for m in (await tree.client.movies() or {"movies": []})["movies"]}
                    if not now:
                        return
                    uid = was.get(before.get("movie_id"))
                    before = {**before, "movie_id": now[uid] if uid in now else next(iter(now.values()))}
            await tree.put_back(before)
        except TwinklyError as err:
            _LOG.info("Could not put %s back after a write that failed: %s", tree.name, err.for_log())
        finally:
            tree.forget_status()

    async def play_stored(self, tree: Tree, movie_id: int) -> str:
        """Play something already in the tree's memory, ours or the Twinkly app's."""
        await self._end_live(tree)
        async with tree.client.lock:
            await tree.client.play_movie(int(movie_id))
        tree.forget_status(mode="movie", current_movie=int(movie_id))
        return f"{tree.name} is playing it."

    def _fits(self, tree: Tree, memory: dict, frames: int) -> bool:
        if len(memory["movies"]) >= MAX_MOVIES:
            return False
        free = _cap(memory.get("available_frames"))
        if free is None:
            return True
        return frames * float(tree.settings.get("frame_cost") or 1.0) <= free

    def _share(self, tree: Tree, memory: dict, looks: int) -> int:
        """Frames for the next look when this many still have to go in."""
        share = tree.budget(memory)
        free = _cap(memory.get("available_frames"))
        if free:
            cost = float(tree.settings.get("frame_cost") or 1.0)
            share = int(max(60, min(share, free / cost / max(1, looks))))
        return share

    async def _upload(self, tree: Tree, look: dict, uid: str, data: bytes, plan, memory) -> int | None:
        before = _cap((memory or {}).get("available_frames"))
        movie_id = await tree.client.upload(name=look["name"], uid=uid, data=data,
                                            frames=plan.frames, fps=plan.fps)
        if look.get("id"):
            tree.written.pop(uid, None)
            tree.written[uid] = look["id"]
            tree.names[uid] = look["name"]
            for old in list(tree.written)[:-WRITTEN_MAX]:
                del tree.written[old]
            tree.names = {k: v for k, v in tree.names.items() if k in tree.written}
            self.save()
        if before is not None and memory is not None:
            after = await tree.client.movies()
            left = _cap((after or {}).get("available_frames"))
            if left is not None and before > left and plan.frames > 1:
                cost = round((before - left) / plan.frames, 4)
                if 0.01 <= cost <= 100 and cost != tree.settings.get("frame_cost"):
                    tree.settings["frame_cost"] = cost
                    self.save()
        return movie_id

    async def _write_lineup(self, tree: Tree, skip=frozenset(), say=None) -> tuple[int, int]:
        """Write the looks a person keeps on the tree, as many as fit.

        Returns how many of them the tree now holds, and how many there are."""
        written = 0
        lineup = [self.looks.get(ref) for ref in tree.settings.get("lineup") or []]
        lineup = [lk for lk in lineup if lk and lk["id"] not in skip]
        for index, look in enumerate(lineup):
            memory = await tree.client.movies()
            if memory is None:
                break
            uid = effects.movie_uid(look, tree.leds, tree.profile)
            if any(str(m.get("unique_id", "")).upper() == uid for m in memory["movies"]):
                written += 1
                continue
            share = self._share(tree, memory, len(lineup) - index)
            frames, plan = await asyncio.to_thread(effects.render, look, tree.shape, share)
            if not self._fits(tree, memory, plan.frames):
                continue
            if say:
                say(f"Keeping {look['name']} on {tree.name}…", 0.5 + 0.45 * index / max(1, len(lineup)))
            await self._upload(tree, look, uid, effects.encode(frames, tree.profile), plan, memory)
            written += 1
        return written, len(lineup)

    async def write_lineup(self, tree: Tree, look_ids: list[str], progress=None) -> str:
        """Replace everything in the tree's memory with these looks."""
        looks = [self.looks.get(ref) for ref in look_ids]
        missing = [ref for ref, lk in zip(look_ids, looks) if lk is None]
        if missing:
            raise TwinklyError("Unknown looks: " + ", ".join(missing))
        if not looks:
            raise TwinklyError("Choose at least one look to keep on the tree.")
        if len(looks) > MAX_MOVIES:
            raise TwinklyError(f"A tree keeps at most {MAX_MOVIES} looks.")
        await self._end_live(tree)
        tree.settings["lineup"] = [lk["id"] for lk in looks]
        self.save()
        say = progress or (lambda *_: None)
        async with tree.client.lock:
            memory = await tree.client.movies()
            if memory is None:
                raise TwinklyError(f"{tree.name}'s firmware keeps one look at a time; "
                                   "update it with the Twinkly app to keep several.")
            say(f"Clearing {tree.name}'s memory…", 0.05)
            undo = {"before": await tree.before(), "movies": memory["movies"]}
            self._owe(tree, True)
            try:
                written = await self._write_looks(tree, looks, say)
            except Exception:
                await self._go_back(tree, undo)
                raise
            self._owe(tree, False)
            tree.forget_status()
        if len(written) < len(looks):
            return (f"Wrote {len(written)} of {len(looks)} looks to {tree.name}; the rest did not fit. "
                    "Stop keeping one to make room.")
        return f"{tree.name} now keeps {', '.join(written)}."

    async def _write_looks(self, tree: Tree, looks: list[dict], say) -> list[str]:
        await tree.client.delete_movies()
        first_id = None
        written = []
        for index, look in enumerate(looks):
            memory = await tree.client.movies() or {"movies": [], "available_frames": None}
            share = self._share(tree, memory, len(looks) - index)
            frames, plan = await asyncio.to_thread(effects.render, look, tree.shape, share)
            if not self._fits(tree, memory, plan.frames):
                continue
            say(f"Writing {look['name']} ({index + 1} of {len(looks)})…",
                0.1 + 0.85 * index / len(looks))
            uid = effects.movie_uid(look, tree.leds, tree.profile)
            movie_id = await self._upload(tree, look, uid, effects.encode(frames, tree.profile),
                                          plan, memory)
            if first_id is None:
                first_id = movie_id
            written.append(look["name"])
        if written:
            await tree.client.play_movie(first_id)
            self._played(tree, looks[0])
        return written

    async def clear(self, tree: Tree) -> str:
        await self._end_live(tree)
        async with tree.client.lock:
            await tree.client.delete_movies()
            self._owe(tree, False)
        tree.forget_status(mode="off")
        return f"{tree.name}'s memory is empty. Play a look to put one back."

    def _played(self, tree: Tree, look: dict) -> None:
        tree.recent = [look["id"], *[r for r in tree.recent if r != look["id"]]][:12]
        self.save()

    # -- live preview --

    async def _end_live(self, tree: Tree, restore: bool = False) -> None:
        tree.asked += 1
        if tree.live:
            await tree.live.stop(restore=restore)

    async def start_live(self, tree: Tree, look: dict, name: str = "", hold: float | None = None) -> dict:
        """Stream a look. `hold` is how long it runs without a ping (the page
        pings; Home Assistant asks once and says for how long)."""
        asked = tree.asked
        frames, plan = await asyncio.to_thread(effects.render, look, tree.shape, LIVE_BUDGET)
        packets = _frames_for_rt(frames, tree.profile)
        if tree.asked != asked:  # turned off, or given something to play, while this was drawn
            return {"fps": plan.fps, "frames": plan.frames}
        if tree.live and not tree.live.done:
            tree.live.replace(packets, plan.fps, name or look.get("name") or "Preview", hold)
            return {"fps": plan.fps, "frames": plan.frames}
        live = Live(tree, packets, plan.fps, name or look.get("name") or "Preview", idle=hold)
        tree.live = live
        await live.start()
        tree.forget_status()
        return {"fps": plan.fps, "frames": plan.frames}

    async def stop_live(self, tree: Tree) -> None:
        await self._end_live(tree, restore=True)
        tree.forget_status()

    async def identify(self, tree: Tree) -> None:
        """Three slow white pulses, then back to what it was doing."""
        n = tree.leds or 1
        fps = 15
        t = np.arange(fps * 4) / fps
        env = np.clip(np.sin(math.pi * (t % 1.3) / 1.3), 0, 1)[:, None, None]
        frames = np.broadcast_to(np.array([1.0, 0.9, 0.8]), (len(t), n, 3)) * env
        packets = _frames_for_rt(frames.astype(np.float32), tree.profile)
        if tree.live and not tree.live.done:
            await tree.live.stop(restore=True)
        live = Live(tree, packets, fps, "Identify", once=True)
        tree.live = live
        await live.start()


def _frames_for_rt(frames, profile: str) -> list[bytes]:
    return [effects.encode(frames[i:i + 1], profile) for i in range(len(frames))]


class Live:
    """A look streamed to the tree frame by frame, nothing stored."""

    def __init__(self, tree: Tree, packets: list[bytes], fps: int, look_name: str, once: bool = False,
                 idle: float | None = None):
        self.tree = tree
        self.idle = float(idle or LIVE_IDLE_S)
        self.packets = packets
        self.fps = max(1, fps)
        self.look_name = look_name
        self.once = once
        self.task: asyncio.Task | None = None
        self.done = False
        self.started = time.monotonic()
        self.seen = time.monotonic()
        self.before: dict = {}
        self.switched = False  # the tree was asked for real-time mode

    def touch(self) -> None:
        self.seen = time.monotonic()

    def replace(self, packets, fps, look_name, idle: float | None = None) -> None:
        self.packets, self.fps, self.look_name = packets, max(1, fps), look_name
        self.idle = float(idle or LIVE_IDLE_S)
        self.touch()

    async def start(self) -> None:
        """Switch the tree to real-time mode and start streaming.

        If the tree does not take real-time mode, this preview is over before
        it began: it is marked done and taken off the tree, so the next tap
        starts a fresh one instead of swapping frames into a preview that
        streams nothing. Nothing needs putting back: switching to real-time
        is the last thing asked, so the tree never left what it was playing.

        It may be stopped before it has started. Then it does not start, and
        whoever stopped it decides what the lights do next.
        """
        client = self.tree.client
        try:
            async with client.lock:
                if self.done:
                    return
                self.before = await self.tree.before()
                if not client.firmware:
                    await client.firmware_version()
                if self.done:
                    return
                self.switched = True
                await client.set_mode("rt")
        except BaseException as err:
            self.done = True
            if self.tree.live is self:
                self.tree.live = None
            self.tree.forget_status()
            if isinstance(err, TwinklyError):
                _LOG.info("Live preview on %s did not start: %s", self.tree.name, err)
                raise TwinklyError(f"Could not reach {self.tree.name}. Check the lights are "
                                   "plugged in and on Wi-Fi, then try again.") from err
            raise
        if not self.done:
            self.task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        client = self.tree.client
        index = 0
        next_check = time.monotonic() + LIVE_CHECK_S
        try:
            while True:
                now = time.monotonic()
                if now - self.seen > self.idle or now - self.started > LIVE_MAX_S:
                    break
                if self.once and index >= len(self.packets):
                    break
                client.send_frame(self.packets[index % len(self.packets)])
                index += 1
                if now >= next_check:
                    next_check = now + LIVE_CHECK_S
                    # A frame with a dead token vanishes without a word, and
                    # Home Assistant's own Twinkly integration signing in is
                    # enough to kill it. Ask, and sign in again if need be.
                    try:
                        mode = await client.mode()
                        if mode.get("mode") != "rt":
                            await client.set_mode("rt")
                    except TwinklyError as err:
                        _LOG.info("Live preview on %s: %s", self.tree.name, err)
                await asyncio.sleep(1.0 / self.fps)
        except asyncio.CancelledError:
            self.done = True
            raise
        except Exception:  # noqa: BLE001 - a preview must never take the panel down
            _LOG.exception("Live preview on %s stopped", self.tree.name)
        self.done = True
        await self.restore()

    async def restore(self) -> None:
        try:
            await self.tree.put_back(self.before)
        except TwinklyError as err:
            _LOG.info("Could not put %s back after the preview: %s", self.tree.name, err)
        self.tree.forget_status()

    async def stop(self, restore: bool = True) -> None:
        if self.done:
            return
        self.done = True
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        elif restore:
            # start() is still at it: wait, so its change to real-time mode
            # cannot arrive after the lights have been put back.
            async with self.tree.client.lock:
                pass
        if restore and self.switched:
            await self.restore()

    def cancel(self) -> None:
        self.done = True
        if self.task:
            self.task.cancel()


def default_path() -> str:
    return os.path.join(os.environ.get("TWINKLY_DATA", "/data"), "trees.json")
