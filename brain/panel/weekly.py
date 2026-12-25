"""The weekly report: what the week was, once, to everybody in the house.

The morning brief and this are not the same thing with different timers,
and treating them as one is the mistake that makes weekly reports
unread. The brief asks *is there anything* and its whole design is a
refusal — it stays silent most mornings on purpose. A weekly report
asks *what happened*, and its failure mode is the opposite one: a
report that lists everything, which is the dozen unread cards it was
meant to replace with the covers taken off.

So the gathering is capped section by section here, deterministically,
before any model runs, and the model's job is to say four things rather
than to choose which four.

**"One thing to do this week" is chosen before the model, not by it.**
Asked to pick, a model picks the one it can write the best sentence
about — which is the one with the most detail, not the one that matters.
It is the worst open severity, then the longest open, and the model is
told which one it is writing about.

**A week with nothing in it is still not a report.** `worth_reporting`
floors it on *material* rather than on urgency: no energy, nothing filed
or settled either way, and nothing learned is a week where the honest
message is silence. This is the same rule the brief carries and a
different threshold, because the two are answering different questions.

**"Still open" is not "filed".** A finding raised and settled inside the
same week is no longer in the store, so counting what is left
undercounts what happened — the number is named for what it actually is
rather than dressed up as the one nobody can compute.

**The day is the gate and the hour is a preference.** Unlike the brief,
whose window closes 45 minutes after the house gets up because a brief
delivered at lunchtime is not a morning brief, a weekly report delivered
on Sunday afternoon is still that week's. Skipping the week to protect
the hour would be the wrong trade, so the window only ever opens.
"""
from __future__ import annotations

import json
import os
import re
import time

import energy
import older_words
import prompt_kit

# Read sitting down rather than off a lock screen, so longer than the
# brief — but a "report" people scroll is a report people archive.
MAX_WORDS = 150
MIN_CHARS = 60
MIN_WORDS = 8
# Four sections and a couple of lookups. This is the least time-critical
# thing the add-on runs, so it gets room rather than a race; the timeout
# is the budget and the turn cap only a runaway guard.
TIMEOUT_S = 300
MAX_TURNS = 24

# The change log the memory consolidator writes, which is the only
# record of what actually reached `memory.md` and when.
MEMORY_LOG = os.environ.get(
    "BRAIN_MEMORY_LOG", "/config/.brain/memory/memory.log.jsonl")

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday",
        "saturday", "sunday")
DEFAULT_DAY = "sunday"

# Caps per section. A section that runs long is a section that buried
# the one beside it.
MAX_LEARNED = 6
MAX_SETTLED_SOURCES = 4
WEEK_S = 7 * 86400
# A report is once a week; six days is the guard that lets a restarted
# panel still send this week's without ever sending two.
MIN_GAP_S = 6 * 86400

# Person-facing free text, read by everyone in the house as a note in
# Insights › Notes (#1902). The shared rules (no invented numbers, names, local time,
# privacy) are prompt_kit's; what is left is this report's own shape. It
# runs with reading tools, capped in words here because a report that goes
# looking turns into next week's news.
SYSTEM = prompt_kit.assemble(
    "You write one short weekly message about one home, kept as a note in "
    "brAIn's panel (the phone is only told it is there) and read by "
    "everyone in the house.",
    inputs=(
        "You are given the week's own numbers, already gathered: the "
        "energy, the problems found and answered, what was learned, and "
        "the one thing to do this week, already chosen."),
    tools=(
        "You have Home Assistant's reading tools. Use at most a few calls, "
        "to make one thing specific — the cause of an energy change, the "
        "one thing to do — never to find new material: anything you go "
        "and discover is next week's."),
    good=(
        "Under 150 words, at most three short paragraphs, in this order: "
        "the energy with ONE cause; what was found and answered, with one "
        "example; one thing that was learned; then the chosen thing with "
        "what to do about it. Write about the chosen one and no other."),
    example=(
        "\"The house used 182 kWh, 14% more than last week, most of it the "
        "heat pump on the three cold nights. Five problems were answered, "
        "including the garage freezer drifting warm, which was real. brAIn "
        "learned that the back bedroom radiator is off on purpose. This "
        "week: replace the front door lock's battery, now at 8%.\""),
    rules="""\
- Never round a number into a different claim ("about double" for 40%
  more).
- A section that was unavailable is not a zero. Leave it out entirely
  rather than reporting nothing as good news. Leave out a lookup that
  comes back unavailable or carries `old_reading` too: it is not this
  week's.
- No greeting, no sign-off, no markdown, no bullet points, no headings,
  no praise and no reassurance ("a great week for the house").
- Ask nothing, unless only the household can say. Then one question, as a
  last paragraph of its own with nothing else in it, naming what it is about
  because it is also read on its own, with up to four short answers after
  it: "Is the porch lamp meant to stay on until morning? (Yes / No)".""",
    output="Answer with the message and nothing else.",
)


# ---------------------------------------------------------------------------
# The week's own numbers
# ---------------------------------------------------------------------------

def day_index(name: str) -> int:
    """`"sunday"` as 6. Anything unreadable is the default, not Monday —
    a mistyped option must not quietly move the report to the start of
    the week, where a "week" is one day old."""
    try:
        return DAYS.index(str(name or "").strip().lower())
    except ValueError:
        return DAYS.index(DEFAULT_DAY)


def learned(path: str | None = None, since: float = 0.0,
            limit: int = MAX_LEARNED) -> dict:
    """What reached `memory.md` this week, from the consolidator's log.

    `{"added": [...], "removed": n, "available": bool}`. Removals are
    counted and not quoted: a line leaving the document is a correction,
    and quoting the wrong thing back at somebody as news is worse than
    saying a correction happened.
    """
    out: dict = {"added": [], "removed": 0, "available": False, "total": 0}
    try:
        with open(path or MEMORY_LOG, "r", encoding="utf-8") as fh:
            rows = fh.readlines()[-500:]
    except OSError:
        # No consolidation has ever run, or /config is not there. Either
        # way this is "I could not look", which is not "nothing learned".
        return out
    out["available"] = True
    added: list[str] = []
    for raw in rows:
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        ts = row.get("ts")
        if isinstance(ts, bool) or not isinstance(ts, (int, float)):
            continue
        if float(ts) <= since:
            continue
        for line in row.get("added") or []:
            if isinstance(line, str) and line.strip():
                added.append(line.strip()[:200])
        removed = row.get("removed") or []
        out["removed"] += len(removed) if isinstance(removed, list) else 0
    out["total"] = len(added)
    out["added"] = added[-limit:]
    return out


def week_findings(open_rows: list[dict], settled: list[dict],
                  since: float) -> dict:
    """What was raised and what was answered, over the window.

    `still_open` is named for what it is: a row raised and settled inside
    the same week has left the store, so nothing here can count what was
    "filed" without counting it twice or not at all.
    """
    rows = [r for r in open_rows or [] if isinstance(r, dict)]
    fresh = [r for r in rows if float(r.get("ts") or 0) > since]
    ended = [e for e in settled or []
             if isinstance(e, dict) and float(e.get("ts") or 0) > since]
    right = sum(1 for e in ended if e.get("kind") == "fixed")
    wrong = sum(1 for e in ended if e.get("kind") == "ignored")

    by: dict[str, int] = {}
    for e in ended:
        title = older_words.rule_title(e.get("source"), str(
            e.get("source_title") or e.get("source") or "").strip())
        if title:
            by[title] = by.get(title, 0) + 1
    top = sorted(by.items(), key=lambda kv: (-kv[1], kv[0]))

    return {
        "still_open": len(fresh),
        "open_now": len(rows),
        "settled": len(ended),
        "confirmed": right,
        "wrong": wrong,
        "by_source": top[:MAX_SETTLED_SOURCES],
    }


_SEVERITY = {"critical": 0, "serious": 1, "warning": 2, "info": 3}


def one_thing(open_rows: list[dict], now: float | None = None) -> dict | None:
    """The single finding this week's report should end on.

    Worst severity, then longest open. Deterministic on purpose: a model
    asked to choose picks the row it can write about, which is the one
    carrying the most detail rather than the one carrying the most
    consequence.
    """
    now = time.time() if now is None else now
    live = [r for r in open_rows or []
            if isinstance(r, dict) and r.get("status") == "open"
            and float(r.get("snooze_until") or 0) <= now]
    if not live:
        return None
    live.sort(key=lambda r: (_SEVERITY.get(r.get("severity"), 9),
                             float(r.get("ts") or 0)))
    return live[0]


# Where the week's energy went (#1324): the rooms ranked, and what is not a
# lived-in room kept apart. Two rooms at least, or "most went to" is the
# only room there is.
MIN_RANKED_ROOMS = 2
MAX_APART = 3
APART_WORDS = {"unconditioned": "which nothing heats",
               "equipment": "a machine, not a room"}


def energy_share(devices: dict, where: dict) -> list[str]:
    """One line naming the room the week's measured energy mostly went to,
    with its share, and one listing what was kept apart (#1324).

    ``devices`` is ``{statistic id: this week's use}`` (`energy.week`'s
    ``devices``); ``where`` is ``{statistic id: {"room", "apart"}}``, the
    room each device is in and, for a space the household said nothing
    heats or a device the heat model set aside as equipment, why it is
    not ranked (``"unconditioned"`` / ``"equipment"``). Shares are of every
    device measured; a device with no room counts in the whole and is
    named nowhere. No line when fewer than two rooms can be ranked."""
    whole = sum(float(v) for v in (devices or {}).values() if v and v > 0)
    if whole <= 0:
        return []
    rooms: dict[str, float] = {}
    apart: dict[tuple[str, str], float] = {}
    for sid, used in devices.items():
        spot = (where or {}).get(sid) or {}
        room = str(spot.get("room") or "")
        why = str(spot.get("apart") or "")
        if why in APART_WORDS:
            # A space is named by its room; a machine by its own name.
            name = str(spot.get("name") or "")
            label = (room or name) if why == "unconditioned" else (name or room)
            if label:
                apart[(label, why)] = apart.get((label, why), 0.0) + float(used)
        elif room:
            rooms[room] = rooms.get(room, 0.0) + float(used)
    out = []
    if len(rooms) >= MIN_RANKED_ROOMS:
        top, used = max(rooms.items(), key=lambda kv: (kv[1], kv[0]))
        out.append(f"Of the energy measured device by device, most went to "
                   f"the {top}: {round(100 * used / whole)}% of the week's")
    if out and apart:
        kept = sorted(apart.items(), key=lambda kv: -kv[1])[:MAX_APART]
        said = [f"the {label}, {APART_WORDS[why]} "
                f"({round(100 * used / whole)}%)"
                for (label, why), used in kept]
        out.append("Kept apart and not ranked with the rooms: "
                   + ", ".join(said))
    return out


def gather(open_rows: list[dict], settled: list[dict], power: dict,
           since: float, memory_path: str | None = None,
           now: float | None = None, humidity=None, where=None,
           limit=None) -> dict:
    """Everything the decision and the prompt read. No model, no network.

    ``humidity`` is one line a dehumidifier, worked out from the last
    checks pass (`checks.chores.humidity_summaries`). ``where`` is where
    each measured device is (`energy_share`). ``limit`` is what Claude's
    usage limit cost this week, already in lines
    (`usage_pressure.report_lines`)."""
    now = time.time() if now is None else now
    power = power or {}
    return {
        "since": since,
        "now": now,
        "energy": power,
        # Shares only of a device list the household made (the Energy
        # dashboard's): every energy counter in the statistics can hold a
        # device twice or a whole-house counter, and a share of that
        # counts some energy twice (`energy._metered_devices`).
        "share": energy_share(power.get("devices") or {}, where or {})
        if power.get("available") or power.get("devices_from") == "dashboard"
        else [],
        "metered": metered_lines(power, where or {}),
        "limit": [str(x) for x in limit or () if str(x).strip()][:4],
        "humidity": [str(x) for x in humidity or () if str(x).strip()][:4],
        "findings": week_findings(open_rows, settled, since),
        "learned": learned(memory_path, since),
        "one_thing": one_thing(open_rows, now),
    }


MAX_METERED = 5


def metered_lines(power: dict, where: dict) -> list[str]:
    """With no whole-house meter, what the devices that measure their own
    energy used this week, largest first, each by name and never summed
    (`energy._metered_devices`). [] when there is a whole-house meter or
    no such device."""
    if (power or {}).get("available"):
        return []
    devices = (power or {}).get("devices") or {}
    unit = str((power or {}).get("devices_unit") or "kWh")
    named = []
    for sid, used in sorted(devices.items(), key=lambda kv: -float(kv[1])):
        name = str(((where or {}).get(sid) or {}).get("name") or "").strip()
        if name and round(float(used), 1) > 0:
            named.append(f"{name} {round(float(used), 1)} {unit}")
    if not named:
        return []
    return ["No whole-house meter is set up, so there is no house total; "
            "the devices that measure their own energy used, over the last "
            "7 days: " + ", ".join(named[:MAX_METERED])]


# ---------------------------------------------------------------------------
# Whether to send, and what to say
# ---------------------------------------------------------------------------

def worth_reporting(state: dict) -> bool:
    """Whether the week holds enough to be worth a message and a turn.

    A floor on material, not on urgency — which is the whole difference
    from the brief. A house where nothing was found, nothing answered,
    nothing learned and no meter read is a house where the honest
    weekly report is silence.
    """
    found = state.get("findings") or {}
    if found.get("still_open") or found.get("settled"):
        return True
    if (state.get("learned") or {}).get("total"):
        return True
    if state.get("limit") or state.get("own_work"):
        return True
    power = state.get("energy") or {}
    return bool(power.get("available") and power.get("energy"))


def _energy_lines(power: dict) -> list[str]:
    if not power.get("available"):
        return []
    lines = []
    for name, key in (("Electricity", "energy"), ("Cost", "cost")):
        half = power.get(key)
        if not half:
            continue
        unit = half.get("unit") or ""
        text = f"{name} over the last 7 days: {half['this']}{unit}"
        if half.get("comparable"):
            pct = half.get("change_pct")
            if pct is None:
                text += f" (the week before used {half['last']}{unit})"
            elif not energy.worth_mentioning(pct):
                # A meter drifts and a warm week is a warm week. "1.2%
                # more than last week" every week is a line people learn
                # to skip, and the line beside it goes with it.
                text += (f", about the same as the {half['last']}{unit} "
                         + "of the week before")
            else:
                way = "more" if pct >= 0 else "less"
                text += (f", {abs(pct)}% {way} than the {half['last']}{unit} "
                         + "of the week before")
        else:
            text += (f" — but only {half['days']} of 7 days have complete "
                     "statistics, so there is no comparison to make")
        lines.append(text)
    return lines


def week_lines(state: dict) -> list[str]:
    """The week in a few lines, for a run that is choosing rather than writing.

    `synthesis` reads the same numbers the message is written from, in the
    same words, so the two runs cannot disagree about what the week was.
    """
    out = list(_energy_lines(state.get("energy") or {}))
    out += list(state.get("metered") or [])
    out += list(state.get("share") or [])
    out += list(state.get("humidity") or [])
    out += list(state.get("limit") or [])
    found = state.get("findings") or {}
    out.append(f"{found.get('settled', 0)} problem(s) answered this week, "
               f"{found.get('open_now', 0)} open in total")
    lore = state.get("learned") or {}
    if lore.get("available") and lore.get("total"):
        out.append(f"{lore['total']} new thing(s) filed into memory")
    if state.get("own_work"):
        out.append(f"{len(state['own_work'])} change(s) made on its own "
                   "overnight, listed at the end of this note")
    return out


def frame(state: dict) -> str:
    """The prompt. The week's numbers, and the one thing already chosen."""
    lines = ["Write this week's message for the home.", "",
             "The week's numbers, already gathered:"]

    power = state.get("energy") or {}
    body = _energy_lines(power)
    if body:
        lines += [f"- {b}" for b in body]
        # Where it went (#1324): said as given, and what was kept apart is
        # never called one of the rooms.
        share = state.get("share") or []
        lines += [f"- {b}" for b in share]
        if share:
            lines.append("  - Say where the energy mostly went, with its "
                         "share, as given. What was kept apart is never "
                         "called one of the rooms or ranked with them.")
    elif state.get("metered"):
        # No whole-house meter, but devices that meter themselves: said
        # device by device, and never added up into a house total.
        lines += [f"- {b}" for b in state["metered"]]
        lines.append("  - Say only what these devices used, by name. Never "
                     "add them up or call any of it the house's total.")
        lines += [f"- {b}" for b in state.get("share") or []]
    elif power.get("reason"):
        lines.append(f"- No energy figures this week: {power['reason']}. "
                     "Do not mention energy at all.")

    # What Claude's usage limit cost this week (refused runs, what did not
    # run, and a lighter setting only past a tenth refused).
    limit = state.get("limit") or []
    if limit:
        lines += [f"- {b}" for b in limit]
        lines.append("  - Say the refused runs and what did not run, as "
                     "given; mention the lighter setting only if it is "
                     "given above.")

    for line in state.get("humidity") or []:
        lines.append(f"- {line}")

    found = state.get("findings") or {}
    lines.append(
        f"- {found.get('settled', 0)} problem(s) were answered this week "
        f"({found.get('confirmed', 0)} confirmed as real, "
        f"{found.get('wrong', 0)} marked as a misread of the house); "
        f"{found.get('still_open', 0)} raised this week are still open, "
        f"and {found.get('open_now', 0)} are open in total.")
    for title, count in found.get("by_source") or []:
        lines.append(f"  - {count} of those came from {title}")

    lore = state.get("learned") or {}
    if not lore.get("available"):
        lines.append("- Nothing can be said about what was learned: the "
                     "memory log could not be read. Do not mention it.")
    elif lore.get("total"):
        lines.append(f"- {lore['total']} new thing(s) were filed into "
                     "memory this week, including:")
        lines += [f"  - {line}" for line in lore.get("added") or []]
        if lore.get("removed"):
            lines.append(f"  - and {lore['removed']} line(s) were corrected "
                         "or removed")
    else:
        lines.append("- Nothing new was filed into memory this week.")

    pick = state.get("one_thing")
    if pick:
        lines += ["",
                  "The one thing to do this week — write about THIS one "
                  + "and no other:",
                  f"- [{pick.get('severity', 'warning')}] "
                  + f"{pick.get('text', '')}"]
        # Why it is this one, when the pick was made across the week rather
        # than by rank (`synthesis`): the reason is what lets the message say
        # something the severity alone could not.
        if str(state.get("one_thing_why") or "").strip():
            lines.append("  Chosen because: "
                         + str(state["one_thing_why"]).strip()[:240])
        if pick.get("detail"):
            lines.append(f"  {str(pick['detail'])[:300]}")
        if pick.get("fix"):
            lines.append(f"  Suggested: {str(pick['fix'])[:300]}")
    else:
        lines += ["",
                  "There is nothing open to end on. Say so in a few "
                  + "words rather than finding something."]

    # The measurements and the memory document, exactly as the brief gets
    # them and for the same reason: the numbers above are what happened,
    # and these are what this house is like. A report that says the
    # kitchen was cold without knowing the kitchen is always cold is the
    # one people stop reading.
    if str(state.get("house") or "").strip():
        lines += ["", str(state["house"]).strip()]
    if str(state.get("memory") or "").strip():
        lines += ["", str(state["memory"]).strip()]

    lines += ["",
              "Use your read-only tools at most once or twice, to make "
              + "one of the above specific. Then write the message and "
              + "nothing else."]
    return "\n".join(lines)


def tidy(text: str) -> str:
    """Capped, and empty when there is nothing usable.

    Paragraph breaks survive because this one is allowed up to three of
    them; everything else collapses, so a model that reached for a bullet
    list does not deliver one.
    """
    paras = [" ".join(p.split()) for p in str(text or "").split("\n\n")]
    body = "\n\n".join(p for p in paras if p)
    # Measured on its words, not its characters: a reply that is only
    # markup, punctuation or a heading skeleton has nothing to send, and a
    # message that went out empty is still a message somebody opened.
    words = re.sub(r"[^\w%]+", " ", body).split()
    if len(" ".join(words)) < MIN_CHARS or len(words) < MIN_WORDS:
        return ""
    words = body.split(" ")
    if len(words) > MAX_WORDS:
        body = " ".join(words[:MAX_WORDS]).rstrip(",;:") + "…"
    return body


def due(now: float, weekday: int, minute_now: int, wake_minute: float | None,
        fallback_hour: int, last_checked: float, want_day: int) -> bool:
    """Whether this is the week's moment.

    The day is the gate; the hour only ever opens the window. A weekly
    report delivered on Sunday afternoon is still that week's, and
    skipping a week to protect an hour is the wrong trade — which is
    exactly the trade the brief makes, for the opposite reason.
    """
    if now - last_checked < MIN_GAP_S:
        return False
    if weekday != want_day:
        return False
    target = wake_minute if wake_minute is not None else fallback_hour * 60
    return minute_now >= target


__all__ = [
    "DAYS", "DEFAULT_DAY", "MAX_LEARNED", "MAX_TURNS", "MAX_WORDS",
    "MEMORY_LOG", "MIN_CHARS", "MIN_GAP_S", "SYSTEM", "TIMEOUT_S", "WEEK_S",
    "day_index", "due", "frame", "gather", "learned", "one_thing", "tidy",
    "week_findings", "week_lines", "worth_reporting",
]
