"""A row whose premise a look disproved: nothing of the rule's own advice
stays on it.

A rule writes its detail and its step on what it can see: this sensor is in
this room, so look at that room's fan. A look that finds the sensor is
somewhere else has not refined that advice, it has ended it, and a card that
went on showing both argued with itself. The look says so in a field
(`premise`), never in prose that code would have to read, and then either
its own correction replaces every word the rule wrote (`replace`), or there
is no correction to offer and the row is set aside (`resident_cases`),
unless `same_look.floor` says it stays shown.
"""
from __future__ import annotations

WRONG = "wrong"
# What a rule writes on a row to advise somebody, less its key (`text`).
_ADVICE = ("headline", "shown_detail", "todo_text", "todo_line", "step_edit",
           "fix_label", "fix_choices", "touches")


def found(case) -> bool:
    return isinstance(case, dict) and case.get("premise") == WRONG


def replace(entry: dict, case: dict) -> None:
    """Take the rule's advice off a row the case is about to rewrite. The
    case has a claim and a step, or the row would have been set aside."""
    if not found(case) or keeps_its_words(entry):
        return
    for key in _ADVICE:
        entry.pop(key, None)
    entry["detail"] = str(case.get("detail") or case.get("claim") or "")
    entry["evidence"] = []
    entry["fixable"] = bool(case.get("fixable"))
    entry["premise"] = WRONG


def set_aside(entry: dict) -> None:
    """A row held because its premise is wrong keeps what it reported and the
    look's reason, and none of the rule's advice."""
    for key in (*_ADVICE, "fix"):
        entry.pop(key, None)
    entry["fixable"] = False
    entry["premise"] = WRONG


def keeps_its_words(entry: dict) -> bool:
    """A serious row, and one about food, water or the home being safe, keeps
    the rule's words and its updates whatever a look says of its premise."""
    import same_look  # noqa: PLC0415 - it imports this module
    return bool(same_look.floor(entry))


def stands(row: dict, report: dict) -> bool:
    """Whether a rule's re-report leaves a corrected row alone. The rule still
    sees what it saw, so its words would come straight back; a worse severity
    or a report that grew is news, as is a person putting the row back, and
    then the rule speaks for it again."""
    if row.get("premise") != WRONG:
        return False
    import findings_store  # noqa: PLC0415 - it imports this module
    import same_look  # noqa: PLC0415 - it imports this module
    rank = findings_store._severity_rank
    if (rank(report.get("severity")) <= rank(row.get("severity"))
            and not (row.get("triage") or {}).get("elevated_by_person")
            and not same_look.grew(row, report)):
        return True
    row.pop("premise", None)
    row["fix_by"] = ""
    return False


def strip_held(rows) -> None:
    """`set_aside` for each of these rows that a look has just held."""
    import findings_store  # noqa: PLC0415 - it imports this module
    wanted = {int(ts) for ts in rows}

    @findings_store._mutates
    def strip() -> None:
        items = findings_store._load()
        for entry in items:
            if (int(entry.get("ts") or 0) in wanted
                    and entry.get("status") == "held"):
                set_aside(entry)
        findings_store._write(items)
    strip()
