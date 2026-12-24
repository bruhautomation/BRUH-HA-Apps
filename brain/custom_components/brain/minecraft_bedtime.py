"""brAIn's Minecraft faculty: bedtime.

There are two, and either is enough: the switch (or another entity) every
child shares, and a time of a child's own on the evenings picked for it. At
bedtime nothing new starts for a child. The switch has no time ahead of it,
so it says goodnight to every child who is on when it comes on; a child's own
is said ten minutes before and at the time, by name, to them alone, each once
an evening.

One part of `minecraft.Companion`, which holds the state.
"""
from __future__ import annotations

try:
    from . import minecraft_rules as rules
except ImportError:  # loaded by path, outside the package (tests)
    import minecraft_rules as rules  # type: ignore[no-redef]


class Bedtime:
    async def _bedtime(self, settings: dict, who: dict | None = None) -> bool | None:
        """True at bedtime, False otherwise, None when the switch cannot be
        read. `who` is the child it is asked for, whose own bedtime counts
        beside the switch; without one, the switch alone."""
        if who and rules.past_bedtime(settings["people"], who.get("person"), self.wall()):
            return True
        rule = rules.bedtime_rule(settings.get("bedtime_entity"))
        if rule is None:
            return False
        return rules.is_bedtime(rule, self.state_of(rule[0]))

    async def _bedtimes(self, settings: dict, name: str) -> None:
        """The minute's goodnights, and the word ten minutes before one."""
        switch = await self._bedtime(settings)
        st = await self._state()
        local = self.wall()
        evening = rules.evening_of(local).strftime("%Y-%m-%d")
        # What each child was told of their own bedtime this evening: "soon",
        # then "night".
        told = {p: r["said"] for p, r in (st.get("beds") or {}).items()
                if r.get("evening") == evening}
        own = rules.bedtimes(settings["people"], local)
        roster = rules.Roster(settings["people"])
        children: dict[str, list[str]] = {}
        for player in self.online:
            who = roster.who(player)
            if who["role"] == "child":
                children.setdefault(who["person"], []).append(player)

        async def keep(**extra) -> None:
            await self._bump("", beds={p: {"evening": evening, "said": s}
                                       for p, s in told.items()}, **extra)

        if switch and not st.get("bedtime_said") and settings["enabled"]:
            players = [p for person, on in children.items() if told.get(person) != "night"
                       for p in on]
            if players:
                await self.say(players, rules.CANNED["goodnight"], settings, name, roster,
                               chime=True)
            await self._bump("", bedtime_said=True)
        elif switch is False and st.get("bedtime_said"):
            # A bedtime that came while the switch was on has had its goodnight.
            told.update({p: "night" for p, left in own.items() if left <= 0})
            await keep(bedtime_said=False)
        if switch or not settings["enabled"] or st.get("paused"):
            return
        for person, left in own.items():
            before = told.get(person)
            if -rules.BEDTIME_LATE < left <= 0 and before != "night":
                said, line = "night", rules.CANNED["bedtime"].format(person=person)
            elif 1 < left <= rules.BEDTIME_SOON and not before:
                said = "soon"
                line = rules.CANNED["bedtime_soon"].format(minutes=left, person=person)
            else:
                continue
            heard = await self.say(children.get(person) or [], line, settings, name, roster,
                                   chime=True)
            if heard:
                told[person] = said
                await keep()
                await self._log(kind="bedtime", person=person, player=heard[0], said="",
                                reply=line, status="said")
