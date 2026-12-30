"""What the household has closed, held against text brAIn is about to keep.

A check asks `House.should_report` before it files, and a card's own
findings are read against `findings_store.turned_down`. A sentence in a
card, the brief, the weekly note or a conversation's note had only the
prompt's word for it. This is the one reader for those: every live answer
that closes something (`Closed`), which sentences name such a thing
(`touching`), and whether one says the closed report again (`restates`).
`areas/closed_text.py` asks one short run which sentences raise a closed
matter and does the leaving out.

Closed is: a rule a Wrong or Stop watching wrote (a `*`, broken or retired
rule closes the whole thing, any other the one report), an answer in
History > Ignored, a row put off or muted until it changes, and what a muted
rule held back lately. Each ends where it always ended: nothing is stored
here, so Restore, a date or the hold's own end opens it again at once.

Never closed for a sentence: a lock, a leak, smoke or gas sensor, anything
protected, and whatever keeps food or water (`floored`). One exception: a
door sensor on a lock that disagrees or needs calibrating, once a person has
closed that (`_only_a_lock`).

A shared device is not a shared problem: `same_problem` keeps a sentence
about a thing's work where what was closed is its connection or battery.
"""
from __future__ import annotations

import html as htmllib
import re

import corrections
import decision_trail
import facts_store
import findings_store
import mutes
import numfmt
import textclip
from checks._util import SET_ASIDE_RULES

WHOLE = frozenset({"*", *SET_ASIDE_RULES})
MIN_WORDS = 3

# The kinds of trouble a text can name outright. Two texts about one device
# are about different problems only where each names one and they share none:
# anything these do not know is the model's to judge.
_KINDS = {
    "link": re.compile(
        r"wi-?fi|\bnetwork|\boffline\b|\bdrop\w*\s+(?:off|out)\b"
        r"|\bdropouts?\b|\b(?:dis|re)connect\w*|\bunavailable\b|\bunreachable\b"
        r"|\bsignal\b|\b(?:gone|went|going|go|been|is|are)\s+(?:silent|quiet)\b"
        r"|\b(?:not|stopped|stops|n't|never|no longer)\s+(?:\w+\s+)?"
        r"(?:report|answer|respond)\w*|\brouter\b|\baccess point\b", re.I),
    "battery": re.compile(
        r"\bbatter(?:y|ies)\b|\b(?:re)?charg(?:e|ing)\b|\bCR\d{4}\b", re.I),
    # What the thing does or measures.
    "work": re.compile(
        r"(?<!^)\b(?:ran|runs?|running)\b(?!\s+(?:flat|out|down|low|dry)\b)"
        r"|\bon\s+(?:for\s+)?[\d.]+\s*(?:h\b|hours?|min)|\bflicker\w*"
        r"|\b\d[\d.,]*\s*(?:k?Wh?\b|°)|\bhumidity\b|\btemperatures?\b"
        r"|\bfreezing\b|\bthough (?:it|the)\b.*\b(?:warm|cold|hot|damp)\b", re.I),
}
# Advice crosses the two: a device that dropped off may need a battery.
_REMEDY_RE = re.compile(
    r"\b(?:re-?pair|re-?start|re-?boot|reset|replace|unplug|power[- ]cycle)\w*\b", re.I)
# "did not drop off this week" is the fault not happening.
_ALL_WELL_RE = re.compile(
    r"\b(?:did|has|have|had)(?:n't| not)(?: once)?\s+"
    r"(?:dropp?(?:ed)? (?:off|out)|gone? offline|went offline|disconnect(?:ed)?)\b"
    r"(?!.*\b(?:but|until|only|except|since)\b)", re.I)
_LINK_CHECKS = ("net.", "dev.unavailable", "dev.zwave_dead", "dev.zha_unseen",
                "people.phone_silent", "people.tracker_stale")
_BATTERY_CHECKS = ("dev.battery_low",)

# A door sensor's own fault on a lock, which a person may close. A sentence is
# about that alone when these words, the names of the things and figures are
# all it holds. Any other word may be about the lock, and that is never left
# out, so what is not known here stays.
_SENSOR_CHECK = "dev.door_disagree"
_SENSOR_TOPIC_RE = re.compile(r"\b(?:re)?calibrat\w*|\bdisagree\w*", re.I)
_SENSOR_WORDS = frozenset(
    "a about again and at be by do door for in is it its need needs "
    "of on once other please position same sensor sensors still the their them "
    "these this those time times today to twice week with yesterday "
    "calibrate calibrated calibrating calibration recalibrate recalibrated "
    "recalibrating recalibration disagree disagreed disagrees disagreeing "
    "disagreement s".split())

# Words of an ask that say nothing about which problem it is.
_ASK_RE = re.compile(
    r"^\W*(?:please\s+)?(?:check|clean|wipe|replace|fix|look|recalibrate"
    r"|calibrate|charge|reset|restart|re-?pair|move|tighten|open|close|turn"
    r"|set|test|swap|unplug|update|add|remove|try|make sure|see)\b", re.I)
_PLAIN = frozenset("check look fix home house still week time times today "
                   "day days hour hours sensor device camera light".split())


def faults(text: str) -> set[str]:
    """Which kinds of trouble (`_KINDS`) a text names outright."""
    return {kind for kind, seen in _KINDS.items() if seen.search(text)}


def _only_sensor(text: str, report: str = "") -> bool:
    """Whether a text, its things' names taken out, holds nothing but the door
    sensor's calibration or disagreement. ``report`` is the closed one, whose
    words name the other sensor. "The lock" is the thing, "lock the door" and
    "won't lock" are not."""
    said = re.sub(r"\b(the|this|that|its|door|same) lock\b(?! the\b)", r"\1", text.lower())
    known = _SENSOR_WORDS | set(re.findall(r"[^\W\d_]+", report.lower())) - {"lock"}
    return all(w in known for w in re.findall(r"[^\W\d_]+", said))


def _matter(report, *, entities=(), area="", check="", said="", ends="",
            whole=False, more="", at=0) -> dict:
    """``more`` is what else was said of the problem (its headline, its
    fault), ``at`` when the household closed it."""
    return {"more": " ".join(str(more or "").split()), "at": float(at or 0),
            "report": " ".join(str(report or "").split()),
            "entities": [str(e) for e in entities if e], "area": area,
            "check": check, "said": " ".join(str(said or "").split()),
            "ends": ends, "whole": whole}


def _less(text: str, names) -> str:
    """``text`` without these names: "Shed temperature" is what a thing is
    called, not what is wrong with it."""
    for name in sorted(names, key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", " ", text, flags=re.I)
    return text


def _outside(row: dict, eid: str, reading) -> bool:
    """Whether the thing reads outside the range the answer explained: the
    rule does not stand then (`House._explains_now`)."""
    explained = row.get("explained")
    if not isinstance(explained, (list, tuple)) or len(explained) != 2:
        return False
    try:
        low, high, value = (float(v) for v in (*explained, reading(eid)))
    except (TypeError, ValueError):
        return False
    return not low <= value <= high


def _from_rules(now: float, reading) -> list[dict]:
    out = []
    for row in facts_store.export_rows():
        predicate = str(row.get("predicate") or "")
        if not predicate.startswith(facts_store.EXCEPTION_PREFIX) \
                or facts_store._expired(row, now):  # noqa: SLF001 — the store's own rule
            continue
        check = predicate[len(facts_store.EXCEPTION_PREFIX):].strip()
        whole = check in WHOLE
        if not whole and not row.get("about"):
            continue
        subjects = row.get("subjects") or [row.get("subject") or ""]
        kinds = {s: facts_store.subject_kind(str(s)) for s in subjects}
        entities = [s for s in subjects if kinds[s] == "entity" and "." in s]
        if any(_outside(row, eid, reading) for eid in entities):
            continue
        area = next((str(s).split(":", 1)[1] for s in subjects
                     if kinds[s] == "area"), "")
        if not entities and not area and "check" not in kinds.values():
            continue
        out.append(_matter(
            row.get("about"), entities=entities, area=area, check=check,
            said=row.get("text"), whole=whole and bool(entities),
            more=row.get("cause"), at=row.get("ts"),
            ends=f"after {row['expires']}" if row.get("expires")
            else "when they open it again"))
    return out


def _from_findings(now: float) -> list[dict]:
    out = [_matter(e.get("text"),
                   entities=[e.get("entity_id"), *(e.get("items") or [])],
                   check=str(e.get("source") or ""), said=e.get("note"),
                   more=e.get("headline"), at=e.get("ts"),
                   ends="when they open it again")
           for e in findings_store.settled_listing()
           if e.get("kind") == "ignored"]
    for row in findings_store.list_all("snoozed"):
        hold = row.get("hold") or {}
        out.append(_matter(
            row.get("text"), entities=[row.get("entity_id"),
                                       *(row.get("items") or [])],
            check=str(row.get("source") or ""), said=hold.get("said"),
            more=row.get("headline"), at=hold.get("at"),
            ends="when something about it changes" if hold
            else f"on {numfmt.day(row.get('snoozed_until'), now=now)}"))
    return [m for m in out if m["entities"] and m["report"]]


def _from_mutes(now: float, muted) -> list[dict]:
    muted = set(muted or ())
    if not muted:
        return []
    rows, _readable = decision_trail.read()
    return [_matter(r.get("text"),
                    entities=r.get("entities") or [r.get("subject")],
                    check=str(r.get("check") or ""),
                    said="you asked brAIn to stop raising these",
                    ends="when they open it again")
            for r in rows if r.get("kind") == "mute" and r.get("text")
            and {str(r.get("check") or ""), f"check:{r.get('check')}"} & muted
            and now - float(r.get("last_seen") or r.get("ts") or 0)
            <= mutes.STILL_HOLDING_S and (r.get("entities") or r.get("subject"))]


class Closed:
    """Everything closed now, and what a sentence says about it.

    ``names`` is the last checks pass's (`common._NAMES`), ``named_in`` the
    panel's reader of the entities a sentence names. A store that cannot be
    read closes nothing."""

    def __init__(self, now: float, *, names: dict, named_in,
                 entity_areas: dict | None = None, muted=(), protected=(),
                 reading=lambda eid: None):
        self.names, self.named_in = names, named_in
        self.areas, self.protected = entity_areas or {}, protected
        self._devices: dict[str, list[str]] = {}
        for eid, row in names.items():
            if row.get("device"):
                self._devices.setdefault(str(row["device"]), []).append(eid)
        self.matters: list[dict] = []
        seen = set()
        for load in (lambda: _from_rules(now, reading),
                     lambda: _from_findings(now),
                     lambda: _from_mutes(now, muted)):
            try:
                found = load()
            except Exception:  # noqa: BLE001 — "could not read" leaves the text be
                continue
            for m in found:
                key = (findings_store.normalize(m["report"]),
                       tuple(sorted(m["entities"])), m["area"], m["whole"])
                if key not in seen and self._closable(m):
                    seen.add(key)
                    self.matters.append(m)
        self.matters.sort(key=lambda m: not m["whole"])
        self._reopened()

    def _reopened(self) -> None:
        """Out with whatever is on the list again: brAIn raised it past the
        answer (it got worse, it is news), and one text may say so."""
        try:
            live = findings_store.list_all("live")
        except Exception:  # noqa: BLE001 — nothing to compare with
            return
        self.matters = [m for m in self.matters if not any(
            m["entities"] and row.get("entity_id") in m["things"]
            and self.restates(f"{row.get('text')} {row.get('claim') or ''}", m)
            for row in live)]

    def _family(self, eid: str) -> list[str]:
        """This entity and every other of its device."""
        device = str((self.names.get(eid) or {}).get("device") or "")
        return self._devices.get(device) or [eid]

    def _said_names(self, eids) -> set[str]:
        return {" ".join(str((self.names.get(e) or {}).get(k) or "").split()
                         ).lower()
                for e in eids for k in ("name", "device_name")} - {""}

    def floored(self, eid: str, check: str = "") -> bool:
        """Whether what brAIn says about this thing is never left out."""
        family = [(e, self.names.get(e) or {}) for e in self._family(eid)]
        row = self.names.get(eid) or {}
        if corrections.never_covered(
                eid, check, device_class=str(row.get("class") or ""),
                device_classes={str(r.get("class") or "") for _e, r in family},
                protected=self.protected):
            return True
        return any(corrections.food_floor(
            e, device_class=str(r.get("class") or ""),
            name=f"{r.get('name') or ''} {r.get('device_name') or ''}")
            for e, r in family)

    def _only_a_lock(self, eid: str, check: str) -> bool:
        """Whether being a lock is all that keeps this thing's news said: no
        leak, smoke or gas reading on it, and nothing protected."""
        family = [(e, self.names.get(e) or {}) for e in self._family(eid)]
        domain = eid.split(".", 1)[0]
        guarded = {str(p).lower() for p in self.protected or ()}
        if check in corrections.NEVER_CHECKS \
                or guarded & {eid.lower(), f"{domain}.*", "*"} \
                or any(e.startswith("alarm_control_panel.") for e, _r in family):
            return False
        return any(e.startswith("lock.") for e, _r in family) and not any(
            str(r.get("class") or "") in corrections.NEVER_CLASSES
            for _e, r in family)

    def _closable(self, m: dict) -> bool:
        check = m["check"].removeprefix("check:")
        if not m["entities"]:
            return check not in corrections.NEVER_CHECKS
        # The matter's own names alone: a jam or a battery is an entity of the
        # same lock, and its name says what is wrong.
        report = _less(m["report"], self._said_names(m["entities"]))
        own = self._said_names(f for e in m["entities"] for f in self._family(e))
        m["sensor"] = check == _SENSOR_CHECK or (
            bool(_SENSOR_TOPIC_RE.search(report)) and _only_sensor(report))
        m["entities"] = [e for e in m["entities"]
                         if not self.floored(e, check)
                         or m["sensor"] and self._only_a_lock(e, check)]
        m["faults"] = (
            {"link"} if check.startswith(_LINK_CHECKS) else
            {"battery"} if check.startswith(_BATTERY_CHECKS) else
            faults(_less(f"{m['report']} {m['more']}", own))
            or faults(_less(m["said"], own)))
        m["things"] = {f for e in m["entities"] for f in self._family(e)}
        m["names"] = self._said_names(m["entities"])
        return bool(m["entities"])

    def _named(self, m: dict, sentence: str, named: set[str]) -> bool:
        """Whether a sentence names a matter's own thing: an entity of its
        device, or the device by a name of two words or more."""
        low = " ".join(sentence.lower().split())
        return bool(named & m["things"]) or any(
            len(n.split()) > 1 and re.search(
                rf"(?<!\w){re.escape(n)}(?!\w)", low) for n in m["names"])

    def restates(self, sentence: str, m: dict, named=()) -> bool:
        """Whether a sentence about the thing carries the closed report
        again: half of what that report says beyond the thing's own name
        and figures (`findings_store.turned_down`'s share). A whole thing
        closed is raised by being named."""
        if m["whole"]:
            return True
        words = findings_store._settled_words  # noqa: SLF001 — one word reader
        own = set()
        for name in m.get("names") or self._said_names(named):
            own |= words(name)
        theirs = {w for w in words(m["report"]) - own if not w.isdigit()}
        both = theirs & words(sentence)
        return bool(theirs) and (len(both) / len(theirs)
                                 >= findings_store.TURNED_DOWN_SHARE)

    def _faults(self, sentence: str, m: dict) -> set[str]:
        """The kinds of trouble a sentence names, its things' names aside; a
        battery's name is all "the lamp's battery is at 4%" has to say it."""
        return faults(_less(sentence, m["names"] | self._said_names(
            self.named_in(sentence)))) or faults(sentence) - {"work"}

    def same_problem(self, sentence: str, m: dict) -> bool:
        """Whether a sentence about the thing can be the closed problem. Not
        only where it names another kind of trouble outright: a thing whose
        Wi-Fi was closed can also stop doing its job. Whatever this does not
        know goes to the model."""
        if m["whole"]:
            return True
        if "link" in m["faults"] and _ALL_WELL_RE.search(sentence):
            return False
        said = self._faults(sentence, m)
        return (not said or not m["faults"] or bool(said & m["faults"])
                or "work" not in said | m["faults"] and self._asks(sentence)
                or self.restates(sentence, m))

    @staticmethod
    def _asks(sentence: str) -> bool:
        return bool(_ASK_RE.search(sentence) or _REMEDY_RE.search(sentence))

    def says_more(self, sentence: str, m: dict) -> bool:
        """Whether a sentence names another trouble beside the closed one, so
        it may be reworded and never left out or struck through whole."""
        if m["whole"] or not m["entities"] or not m["faults"]:
            return False
        more = self._faults(sentence, m) - m["faults"]
        return bool(more) and ("work" in more or not self._asks(sentence))

    def follows(self, sentence: str, matters: list[dict]) -> bool:
        """Whether a sentence that names nothing may go with the one before
        it, left out for ``matters``: after a door sensor on a lock, only one
        that says nothing else."""
        return not any(m.get("sensor") for m in matters) or _only_sensor(sentence)

    def settled(self, sentence: str, since: float) -> dict | None:
        """The matter closed after ``since`` that a sentence already written
        is about, for an old note to say so. Code alone decides, so it takes
        the closed report said again, or an ask about the thing that shares a
        word with what was reported or answered."""
        low = sentence.lower()
        late = [m for m in self.matters if m["entities"] and m["at"] > since
                and any(n in low for n in m["names"])]
        if not late:
            return None
        words = findings_store._settled_words  # noqa: SLF001 — one word reader
        for m in self.touching(sentence):
            if m not in late or self.says_more(sentence, m):
                continue
            if self.restates(sentence, m):
                return m
            own = set().union(*(words(n) for n in m["names"])) | _PLAIN
            if _ASK_RE.search(sentence) and words(sentence) & (
                    words(f"{m['report']} {m['more']} {m['said']}") - own):
                return m
        return None

    def touching(self, sentence: str) -> list[dict]:
        """The closed matters a sentence may raise: about something it
        names, unless it names another kind of problem. None when it also
        names a thing whose news is never left out, but for a sentence that
        says nothing beyond a door sensor's own fault closed on that very lock
        (`_only_sensor`). A rule for a room or for the whole house names no
        thing of its own, so it touches a sentence only where the sentence
        restates its report."""
        named = set(self.named_in(sentence))
        out = [m for m in self.matters
               if (self._named(m, sentence, named)
                   and self.same_problem(sentence, m) if m["entities"] else
                   any((not m["area"] or self.areas.get(e) == m["area"])
                       and self.restates(sentence, m, [e]) for e in named))]
        if not out:
            return []
        kept = {e for e in named if self.floored(e)}
        if not kept:
            return out
        return [m for m in out if m.get("sensor") and kept <= m["things"]
                and _SENSOR_TOPIC_RE.search(sentence)
                and _only_sensor(_less(sentence, m["names"]), m["report"])]

    def honest(self, rewrite: str, sentence: str) -> str:
        """A rewrite that may stand: no longer than the sentence, no figure
        or thing the sentence did not have, nothing closed in it. Else ""."""
        said = " ".join(str(rewrite or "").split())
        figures = re.compile(r"\d+(?:[.,:]\d+)*")
        if (not said or len(said) > len(sentence) + 20
                or set(figures.findall(said)) - set(figures.findall(sentence))
                or set(self.named_in(said)) - set(self.named_in(sentence))
                or any(self.restates(said, m) for m in self.touching(said))):
            return ""
        return said


# ---------------------------------------------------------------------------
# The sentences of a text, and the text without some of them
# ---------------------------------------------------------------------------

_LEAD_RE = re.compile(r"\s*(?:(?:[-*+]|\d+[.)]|#{1,6}|>)\s+)*")
_HEADING_RE = re.compile(r"#{1,6}\s")
_INLINE = "a|abbr|b|code|em|i|mark|small|span|strong|sub|sup|time|u"
_BLOCK_RE = re.compile(
    r"(<script\b.*?</script\s*>|<style\b.*?</style\s*>|<!--.*?-->"
    rf"|<(?!/?(?:{_INLINE})\b)[^>]*>)", re.S | re.I)


def sentences(text: str) -> list[tuple[int, int, int]]:
    """``[(start, end, paragraph)]`` of each sentence, less a list or
    heading mark in front of it. A fenced block is no prose. Where a sentence
    ends is `textclip.sentence_ends`' to say: half of one is read, and may be
    left out, as if it stood alone."""
    out, at, fenced = [], 0, False
    for n, line in enumerate(text.split("\n")):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced:
            start = _LEAD_RE.match(line).end()
            for _end, after in textclip.sentence_ends(line, start):
                out.append((at + start, at + after, n))
                start = after
            if line[start:].strip():
                out.append((at + start, at + len(line), n))
        at += len(line) + 1
    return out


def without(text: str, changes: dict[tuple[int, int], str]) -> str:
    """``text`` with each ``(start, end)`` said as its new words, or gone
    for "". A line left with nothing but its mark goes with it, and so does
    a heading left with nothing under it."""
    out = text
    for (a, z), new in sorted(changes.items(), reverse=True):
        gap = out[a:z][len(out[a:z].rstrip()):]
        out = out[:a] + (new.strip() + gap if new.strip() else "") + out[z:]
    # A change stays on its own line, so the lines still pair up.
    before, lines = text.split("\n"), []
    for was, now in zip(before, out.split("\n")):
        if now != was:
            now = now.rstrip()
            if not _LEAD_RE.sub("", now + " ", count=1).strip():
                now = None
        lines.append(now)
    for i in range(len(before) - 1, -1, -1):
        if lines[i] is None or not _HEADING_RE.match(before[i]):
            continue
        depth = len(before[i]) - len(before[i].lstrip("#"))
        end = next((j for j in range(i + 1, len(before))
                    if _HEADING_RE.match(before[j])
                    and len(before[j]) - len(before[j].lstrip("#")) <= depth),
                   len(before))
        if any(line.strip() for line in before[i + 1:end]) and not any(
                line and line.strip() for line in lines[i + 1:end]):
            lines[i] = None
    return re.sub(r"\n{3,}", "\n\n", "\n".join(
        line for line in lines if line is not None)).strip("\n")


def prose(markup: str) -> tuple[list[str], list[tuple[int, str]]]:
    """A card's markup in its pieces, and which pieces are prose: ``(piece,
    its words)``. Script, style and tags are left alone."""
    pieces = _BLOCK_RE.split(markup or "")
    out = []
    for i in range(0, len(pieces), 2):
        words = " ".join(htmllib.unescape(
            re.sub(r"<[^>]*>", "", pieces[i])).split())
        if len(words.split()) >= MIN_WORDS:
            out.append((i, words))
    return pieces, out


__all__ = ["Closed", "faults", "prose", "sentences", "without"]
