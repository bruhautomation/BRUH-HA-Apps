"""brAIn's Minecraft faculty: the choices it puts to a player.

A point with the spyglass that nobody talks about becomes two or three
ideas, and asking for a new skin two or three skins. Both go on BRUH
Minecraft's choice pads (`ask_choice`) and are kept for the answer: a pad, or
the number typed. The add-on only queues a question, so its talk is "asked"
until the add-on's own list of questions says it was shown ("offered") or is
over without ever showing ("not_shown", with why); one that is in neither
state, or no longer on the list, stays "asked".

One part of `minecraft.Companion`, which holds the state.
"""
from __future__ import annotations

import logging
from typing import Any

try:
    from . import minecraft_rules as rules
except ImportError:  # loaded by path, outside the package (tests)
    import minecraft_rules as rules  # type: ignore[no-redef]

_LOGGER = logging.getLogger(__name__)


def _service_missing(exc: BaseException) -> bool:
    """Home Assistant's "this service does not exist" (ServiceNotFound, or
    its words), as opposed to the service's own refusal."""
    if type(exc).__name__ == "ServiceNotFound":
        return True
    text = str(exc).lower()
    return "not found" in text and ("service" in text or "action" in text)


class Choices:
    # -- a choice, from asked to shown ------------------------------------------------
    async def _put(self, who: dict, offer: dict, options: list[dict], settings: dict, *,
                   said: str = "", model: str = "") -> str:
        """Put a choice to a player, keep it for the answer, and write it down
        as asked: BRUH Minecraft only queues a question, and whether it was
        shown is read from it later (`_unsettled`). The line to say when the
        add-on would not take it, else ""."""
        player, name, why = who["player"], await self.name(), ""
        answer: Any = None
        async with self._asking:
            try:
                answer = await self.call("ask_choice", {
                    "player": player, "question": offer["question"], "person": who["person"],
                    "options": options, "name": name, "by": "brAIn"}) or {}
            except Exception as exc:  # noqa: BLE001 — the add-on's refusal, in its words
                why = str(exc)[:200] or type(exc).__name__
                _LOGGER.info("minecraft: the choices for %s were refused: %s", player, why)
            question = (answer or {}).get("question")
            qid = str(question.get("id") or "") if isinstance(question, dict) else ""
            self.offers[player] = {**offer, "t": self.clock(), "question_id": qid}
            await self._log(kind=offer["kind"], person=who["person"], player=player, said=said,
                            reply=f"{offer['question']} {self._numbered(offer)}"[:600],
                            status="not_shown" if why else "asked", note=why, model=model,
                            **({"question_id": qid} if qid else {}))
        if not why:
            return ""
        await self._count_shown(False)
        return self._by_number(offer, settings, name)

    @staticmethod
    def _numbered(offer: dict) -> str:
        return ", ".join(f"{i} {idea['title'][:40]}"
                         for i, idea in enumerate(offer["ideas"], 1))

    def _by_number(self, offer: dict, settings: dict, name: str) -> str:
        """The choices as words, to be picked by their number."""
        return rules.CANNED["type_one" if settings["every_line"] else "say_one"].format(
            ideas=self._numbered(offer), name=name.lower())

    async def _unsettled(self, settings: dict, roster: rules.Roster) -> None:
        """The minute's look at the choices still only asked, in BRUH
        Minecraft's own list of questions: `asked_at` is when one was put in
        front of its player, and one that expired without it never was, its
        `note` saying why. Nothing becomes of a question while its player is
        away, so an older one is looked for only once they are back."""
        now = self.clock()
        rows = (await self._read(rules.TALKS, {})).get("talks") or []
        asked = {r["question_id"]: r.get("player") for r in rows
                 if isinstance(r, dict) and r.get("status") == "asked" and r.get("question_id")
                 and now - (r.get("t") or 0) < (rules.UNSHOWN_KEEP if r.get("player") in self.online
                                                else rules.OFFER_TTL)}
        if not asked:
            return
        listed = (await self._act("get_companion", {}) or {}).get("questions") or []
        for q in sorted((q for q in listed if isinstance(q, dict) and q.get("id") in asked),
                        key=lambda q: q.get("created_at") or 0):
            if q.get("asked_at"):
                await self._settle(q["id"], "offered")
            elif q.get("status") == "expired":
                why = " ".join(str(q.get("note") or "").split())[:200]
                if await self._settle(q["id"], "not_shown", why):
                    await self._say_choices(roster.who(asked[q["id"]]), q["id"], settings, roster)

    async def _say_choices(self, who: dict, qid: str, settings: dict,
                           roster: rules.Roster) -> None:
        """A choice that never showed, said with its ideas by number, while
        they can still be picked."""
        offer = self.offers.get(who.get("player"))
        if (not offer or offer["question_id"] != qid or not settings["enabled"]
                or who["role"] == "guest" or (await self._state()).get("paused")
                or (who["role"] == "child" and await self._bedtime(settings, who) is not False)):
            return
        offer["t"] = self.clock()
        name = await self.name()
        await self._speak(who, "", [self._by_number(offer, settings, name)], settings, name,
                          roster)

    async def _settle(self, qid: Any, status: str, note: str = "") -> bool:
        """An asked question's talk, once it is known what became of it.
        True when it was still only asked: the first word on it stands."""
        async with self._asking:        # an answer can be quicker than the record of it
            pass
        async with self._lock:
            data = await self._read(rules.TALKS, {})
            rows = data.get("talks") if isinstance(data.get("talks"), list) else []
            row = next((r for r in rows if isinstance(r, dict) and qid
                        and r.get("question_id") == qid), None)
            if row is None or row.get("status") != "asked":
                return False
            row.update(status=status, note=note)
            await self._write(rules.TALKS, {"talks": rows})
        await self._count_shown(status == "offered")
        return True

    async def _count_shown(self, shown: bool) -> None:
        """The questions in a row that never showed, by when each was known
        not to (`rules.unshown`). One nothing was learned of may have been
        seen, so a row does not reach across it."""
        now = int(self.clock())
        async with self._lock:
            st = await self._state()
            row = st.get("unshown") or []
            if row and not shown:
                talks = (await self._read(rules.TALKS, {})).get("talks") or []
                if any(t.get("status") == "asked" and row[0] < t["t"] < now - rules.OFFER_TTL
                       for t in talks):
                    row = []
            elif not row and shown:
                return
            st["unshown"] = [] if shown else [*row, now][-rules.UNSHOWN_ROW:]
            await self._write(rules.STATE, st)

    # -- the spyglass and the pads ---------------------------------------------------
    async def _point(self, who: dict, data: dict, settings: dict, now: float) -> None:
        player = who.get("player")
        if (who["role"] == "guest" or not player or not settings["enabled"]
                or data.get("verified") is False):
            return
        if who["role"] != "reader" and await self._bedtime(settings, who) is not False:
            return
        target = data.get("target") if isinstance(data.get("target"), dict) else None
        point = {"t": now, "dimension": data.get("dimension"),
                 "target": ({k: target.get(k) for k in ("x", "y", "z", "block")}
                            if target else None),
                 "room": data.get("room"), "building": data.get("building"),
                 "trusted": who.get("trusted") is True and data.get("verified") is True}
        self.points[player] = point
        self._start(self._after_point(who, point), self.waiters)

    async def _after_point(self, who: dict, point: dict) -> None:
        """No line within a few seconds of a point: the companion looks and
        offers ideas (through the desk, so it waits its turn)."""
        await self._sleep(rules.POINT_QUIET)
        player = who["player"]
        if self.points.get(player) is not point or self.last_line_at.get(player, 0) >= point["t"]:
            return
        st = await self._state()
        if st.get("paused"):
            return
        self._enqueue(who, {"kind": "point", "point": point})

    async def _offer(self, who: dict, item: dict) -> None:
        """One quick run that looks at the point and offers two or three
        ideas: a short line and the choice pads, remembered for the answer."""
        player = who["player"]
        settings = await self.settings()
        roster = rules.Roster(settings["people"])
        name = await self.name()
        who = {**who, **{k: v for k, v in roster.who(player).items() if k != "player"}}
        point = item["point"]
        tools = rules.TRUSTED_TOOLS if point.get("trusted") else rules.TALK_TOOLS
        if await self._turn_allowed(settings):
            return
        await self._bump("turns")
        model, effort = self._model_for(settings, False)
        context = await self._context(who, roster)
        try:
            answer = await self.run_task(
                prompt=self.point_prompt(who, name, context,
                                         await self._caps(who, rules.TALK_TOOLS, settings)),
                tools=tools,
                schema=rules.POINT_SCHEMA, model=model, effort=effort,
                timeout=rules.TALK_TIMEOUT, session_id=self._session(player, tools),
                **self._speaker(who, tools))
        except Exception as exc:  # noqa: BLE001 — no ideas is a quiet spyglass
            _LOGGER.warning("minecraft: no ideas for a point (%s): %s",
                            rules.run_code(exc) or type(exc).__name__, str(exc)[:300])
            return
        self._keep_session(player, tools, answer)
        data = self._data(answer)
        ideas = [dict(rules.clean_job_request(i) or {}, item=rules.pad_item(i.get("item")))
                 for i in data.get("ideas") or [] if isinstance(i, dict)
                 and rules.clean_job_request(i)][:3]
        line = self._reply(answer).strip()
        if len(ideas) < 2:
            await self._speak(who, line, [], settings, name, roster)
            return
        if player not in self.online:
            return
        await self._speak(who, line, [], settings, name, roster)
        question = (line or rules.CANNED["which"])[:200]
        options = [{"label": i["title"][:40], **({"item": i["item"]} if i["item"] else {})}
                   for i in ideas]
        refused = await self._put(who, {"kind": "point", "ideas": ideas, "scope": tools,
                                        "question": question}, options, settings,
                                  said="(pointed)", model=model or "")
        if refused:
            await self._speak(who, "", [refused], settings, name, roster)

    async def _take_offer(self, who: dict, index: int, settings: dict,
                          roster: rules.Roster) -> bool:
        """An idea picked (a pad, or "2" typed): opened as a job. False when
        there is no offer it could be."""
        player = who["player"]
        offer = self.offers.get(player)
        if not offer or self.clock() - offer["t"] > rules.OFFER_TTL:
            return False
        if not 0 <= index < len(offer["ideas"]):
            return False
        self.offers.pop(player, None)
        idea = offer["ideas"][index]
        name = await self.name()
        if offer.get("kind") == "skin":
            _worked, line = await self.apply_skin(who, idea["skin"])
            await self._speak(who, "", [line], settings, name, roster)
            return True
        request = {k: idea[k] for k in ("title", "brief", "where")}
        said = await self._open_job(who, request, offer["scope"], settings, roster)
        lines = [rules.CANNED["picked"].format(title=idea["title"])] + ([said] if said else [])
        await self._speak(who, "", lines, settings, name, roster)
        return True

    async def _answered(self, who: dict, data: dict, settings: dict,
                        roster: rules.Roster) -> None:
        """A pad answer for an offer of ideas."""
        # An answer is proof enough that the question was in front of them.
        await self._settle(data.get("question_id"), "offered")
        player = who.get("player")
        offer = self.offers.get(player) if player else None
        if not offer or who["role"] == "guest" or not settings["enabled"]:
            return
        # The pad's label is what was offered; its index (BRUH Minecraft's
        # `index`) is the fallback for a label the add-on shortened.
        chosen = " ".join(str(data.get("answer") or "").lower().split())
        index = next((i for i, idea in enumerate(offer["ideas"])
                      if idea["title"][:40].lower() == chosen), -1)
        if index < 0 and isinstance(data.get("index"), int):
            index = data["index"]
        await self._take_offer(who, index, settings, roster)

    # -- skins -----------------------------------------------------------------------
    async def _offer_skins(self, who: dict, choices: list, tools: str,
                           settings: dict) -> str:
        """Two or three skins on the choice pads (a player head on each), the
        one picked put on (`_take_offer`). A choice whose skin is not a Java
        name or a skin link is dropped, never sent to the console. The line
        to say when the game refused the question, else ""."""
        player = who["player"]
        ideas = []
        for c in choices[:3]:
            if not isinstance(c, dict):
                continue
            skin = rules.skin_value(c.get("skin"))
            label = " ".join(str(c.get("label") or "").split())[:40]
            if skin and skin != "clear" and label:
                ideas.append({"title": label, "skin": skin})
        if len(ideas) < 2 or player not in self.online:
            return ""
        # A pad's picture is an item id alone (the add-on's rule), so every
        # pad shows a player head: the pad cannot carry a skin's own face.
        return await self._put(who, {"kind": "skin", "ideas": ideas, "scope": tools,
                                     "question": "Which skin?"},
                               [{"label": i["title"], "item": "player_head"} for i in ideas],
                               settings)

    async def apply_skin(self, who: dict, skin: str) -> tuple[bool | None, str]:
        """Put one skin on one player through BRUH Minecraft's `set_skin`,
        which waits for SkinsRestorer's answer and says whether it went on —
        or, from an add-on older than it, SkinsRestorer's console command
        over `rcon_command` — remember it, and return (worked, the line to
        say)."""
        player = who.get("player")
        cmd = rules.skin_command(skin, player)
        if not cmd:
            return False, rules.SKIN_LINES["bad"]
        value = rules.skin_value(skin) or skin
        result = None
        try:
            if self.has_service("set_skin"):
                try:
                    result = await self.call("set_skin", {"player": player, "skin": value})
                except Exception as exc:  # noqa: BLE001 — an older add-on, or a refusal
                    if not _service_missing(exc):
                        raise
            if result is None:
                result = await self.call("rcon_command", {"command": cmd})
        except Exception as exc:  # noqa: BLE001 — the add-on's refusal, in its words
            _LOGGER.info("minecraft: skin for %s refused: %s", player, exc)
            return False, rules.SKIN_LINES["failed"].format(why=str(exc)[:160])
        result = result or {}
        if "worked" in result:
            worked = result["worked"]
            reply = result.get("reply") or ""
            if worked is None:
                line = rules.SKIN_LINES["unsure"].format(skin=rules.skin_label(value))
            elif worked is False:
                line = rules.SKIN_LINES["failed"].format(why=str(reply)[:160])
            else:
                # The add-on read SkinsRestorer's answer: the line is the yes.
                worked, line = rules.skin_answer(value, player, "ok")
        else:
            worked, line = rules.skin_answer(value, player, result.get("reply"))
        if worked is not False:
            await self._remember(who, "skin", skin=rules.skin_value(skin))
        return worked, line
