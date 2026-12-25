"""What earlier releases wrote into words a house still holds, for reading them.

A finding, a chore and an answer keep the words they were stored with,
because a repeat of the report, a fold, a clear and an Undo are matched by
them. Until 5.9.8 some of those words were brAIn's own, and nobody reading a
card should meet them (#2958):

* the title of what filed the report, in front of a chore that named no
  device ("Zigbee devices gone quiet: It has not reported since 3 Sep.");
* that a reading was checked by rule while the closer looks were paused: in
  its detail, as the reason it was shown, as the rule's own name, and in the
  notice about the pause.

They are taken off when the words are read. A chore's stored words are never
changed; a finding's detail and its reason, which nothing is matched by, are
kept as they were read at the store's next write. **By structure, never by a list of words**: a title the row itself
holds, whole, at the very start and before a colon; and the exact sentences
those releases wrote, on the rows of the producer that wrote them. A sentence
that only starts with the same words comes back as it is.
"""
from __future__ import annotations

import re

import budget_lane
import textclip
import triage

# The longest a title was put in front of a chore's words.
TITLE_IN_FRONT_MAX = 40

# What a producer was called before. Stored rows and answers still carry it,
# and are read under the name it has now (`findings_store._titled`,
# `rule_title`), so a scorecard row does not split in two.
_OLD_TITLES = {"resident": ("The Resident",),
               budget_lane.TRIP_SOURCE: ("Checked by rule while looks were paused",)}
# What its detail ended with, and the reason its card gave before that.
_BY_RULE_RE = re.compile(
    r"\s*(?:Checked by rule while brAIn's closer looks were paused\."
    r"|brAIn's closer look was skipped because .+?, so this was checked by "
    r"rule against what the house usually reads instead\.)")
_NOTICES = (budget_lane.NOTICE_SOURCE, budget_lane.OLD_NOTICE_SOURCE)


def titles_of(source: str) -> tuple[str, ...]:
    """The names a producer had in earlier releases."""
    return _OLD_TITLES.get(source, ())


def rule_title(source: str, said: str) -> str:
    """What the budget lane's rule is called now, for a row that has its old
    name; every other title as it is."""
    old = source == budget_lane.TRIP_SOURCE and said in titles_of(source)
    return budget_lane.TRIP_TITLE if old else said


def _title_in_front(text: str, titles) -> str:
    """The start of ``text`` that is one of ``titles`` as those releases put
    it there ("Zigbee devices gone quiet: "): whole or clipped, a capital
    first, with words after it. "" when none is."""
    for said in titles:
        said = " ".join(str(said or "").split())
        for front in (said, textclip.clip(said, TITLE_IN_FRONT_MAX)):
            front = front.lstrip(" -—:;,")
            front = front[:1].upper() + front[1:] + ": "
            if len(front) > 2 and text.startswith(front) and text[len(front):].strip():
                return front
    return ""


def detail(source: str, text: str) -> str:
    """A stored detail without what it said about a rule or a pause."""
    if source == budget_lane.TRIP_SOURCE:
        return _BY_RULE_RE.sub("", text).strip()
    if source in _NOTICES:
        return text.replace(" by rule against what the house usually reads",
                            " against what the house usually reads")
    return text


def reason(text: str) -> str:
    """Why a row was shown, as stored: one that only says a rule read it is
    what `triage.UNJUDGED` says, that nothing looked."""
    text = str(text or "").strip()
    return triage.UNJUDGED if _BY_RULE_RE.fullmatch(text) else text


def _untitled(row: dict) -> str:
    """The stored text of a chore, or of a report folded into one, without
    the title of what filed it in front: the title it holds, else the one on
    its answer (a folded report keeps none), or one its producer had before.
    Where a device of the house is called that, it is the thing itself."""
    import findings_store  # noqa: PLC0415 — it reads this module

    text = str(row.get("text") or "")
    if ": " not in text:
        return text
    source, said = str(row.get("source") or ""), str(row.get("source_title") or "")
    if not said and row.get("finding_key") and not row.get("entity_id"):
        by = next((e for e in findings_store.settled_listing()
                   if e.get("key") == row["finding_key"]), {})
        source, said = str(by.get("source") or ""), str(by.get("source_title") or "")
    front = _title_in_front(text, (
        said, findings_store._rule_titled(source, said), *titles_of(source)))
    things = {str(r.get("device_name") or r.get("name") or "").casefold()
              for r in findings_store._names_now().values()
              if isinstance(r, dict) and r.get("device")} if front else ()
    return text if front[:-2].casefold() in things else text[len(front):]


def todo(item: dict) -> dict:
    """A chore with its stored words, and those of the reports folded into
    it, as they are read now. A person's item is as they typed it, and the
    stored item, which a report, a fold and an Undo are matched by, is never
    changed."""
    if item.get("origin") == "hand":
        return item
    return {**item, "text": _untitled(item),
            "detail": detail(str(item.get("source") or ""), str(item.get("detail") or "")),
            **({"also": [{**row, "text": _untitled(row)} for row in item["also"]]}
               if item.get("also") else {})}


__all__ = ["detail", "reason", "rule_title", "titles_of", "todo"]
