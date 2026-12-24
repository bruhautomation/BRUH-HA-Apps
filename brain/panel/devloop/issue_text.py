"""An issue's text: the one place a report's title and body are written.

`compose` is what the preview shows and what the sender sends, so the two
cannot differ. Part of the queue (`upstream`)."""
from __future__ import annotations

import re
import time

import reports
from textclip import clip

from . import blocks, github, upstream
from .aliases import Aliases
from .siblings import spec_by_name


def _date(epoch) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(float(epoch or 0)))


def health_line(diagnostics: dict) -> str:
    """How brAIn was when the report was made: its state and the worst thing
    wrong, then a restart Home Assistant still owes. That one files no issue
    of its own, and lost behind something worse nobody would know that the
    code running was older than the version the issue names."""
    health = (diagnostics or {}).get("health") or {}
    said = [health.get("reason")] + [
        p.get("what") for p in health.get("problems") or []
        if isinstance(p, dict) and p.get("id") in reports.NOT_INCIDENTS]
    words = "; ".join(dict.fromkeys(str(s) for s in said if s))
    return str(health.get("state") or "?") + (f" — {words}" if words else "")


def _clean_gallery(rows: list) -> list[dict]:
    from . import screens  # noqa: PLC0415 — screens imports scrub from here
    out = []
    for r in rows[:60]:
        if not isinstance(r, dict) or not screens.SHOT_RE.match(str(r.get("name") or "")):
            continue
        out.append({"name": r["name"], "screen": str(r.get("screen") or "")[:60],
                    "width": int(r.get("width") or 0),
                    "scheme": "dark" if r.get("scheme") == "dark" else "light",
                    "sha": str(r.get("sha") or "")[:64]})
    return out


def _gallery_lines(entry: dict) -> list[str]:
    """The pictures, one row per screen and a column per view. Built from
    the catalog's own labels and the links GitHub gave back, and never
    through the aliases: a link renamed by them leads nowhere."""
    gallery = entry.get("gallery") or []
    if not gallery:
        return []
    uploaded = entry.get("uploaded") or {}
    views: list[tuple[int, str]] = []
    screens_seen: list[str] = []
    cells: dict[tuple[str, int, str], str] = {}
    for g in gallery:
        view = (int(g.get("width") or 0), str(g.get("scheme") or "light"))
        if view not in views:
            views.append(view)
        if g["screen"] not in screens_seen:
            screens_seen.append(g["screen"])
        up = uploaded.get(g["name"]) or {}
        url = up.get("url") if up.get("sha") == g.get("sha") else ""
        cells[(g["screen"],) + view] = (
            f"![{g['screen']}, {view[0]}px {view[1]}]({url})" if url
            else "not sent: the picture is no longer on this box" if g.get("lost")
            else f"`{g['name']}` (sent with the issue)")
    head = "| Screen | " + " | ".join(f"{w}px {sch}" for w, sch in views) + " |"
    lines = ["## Screens", "", head, "|---" * (len(views) + 1) + "|"]
    for name in screens_seen:
        lines.append(f"| {name} | " + " | ".join(
            cells.get((name, w, sch), "—") for w, sch in views) + " |")
    return lines + [""]


_DONE_RE = re.compile(r"\*\*Done when:\*\*[ \t]*(.+?)(?:\n\s*\n|\Z)", re.S)
_OWNER_RE = re.compile(r"The owner said:\n\n((?:>[^\n]*(?:\n|\Z))+)")
_LOG_RE = re.compile(r"<summary>Add-on log[^<]*</summary>\s*```\n(.*?)\n```", re.S)


def product_slug(entry: dict) -> str:
    """``brain`` for brAIn's own reports (Morph's included), else the
    sibling add-on's slug as its config.yaml names it."""
    spec = spec_by_name(upstream.product_of(entry))
    return str(spec["key"]) if spec else "brain"


def _field(entry: dict, key: str, pattern: re.Pattern) -> str:
    """A field a stream stored apart, else read out of its body."""
    value = str(entry.get(key) or "").strip()
    if value:
        return value
    m = pattern.search(str(entry.get("body") or ""))
    if not m:
        return ""
    text = m.group(1)
    if key == "owner_words":
        text = "\n".join(re.sub(r"^> ?", "", ln) for ln in text.rstrip("\n").split("\n"))
    return text.strip()


def evidence_refs(entry: dict) -> list[str]:
    """What the issue carries beside its words, by name: each picture's
    path in the reports repository, and the sections a fix is aimed at."""
    from . import screens  # noqa: PLC0415 — screens imports scrub from here
    refs: list[str] = []
    uploaded = entry.get("uploaded") or {}
    for g in entry.get("gallery") or []:
        up = uploaded.get(g.get("name")) or {}
        if up.get("sha") == g.get("sha"):
            refs.append(up.get("path") or screens.repo_path(
                entry.get("version", "dev"), g["name"], upstream.product_of(entry)))
    body = str(entry.get("body") or "")
    if "from the run journal" in body:
        refs.append("body:journal")
    if entry.get("log_excerpt") or _LOG_RE.search(body):
        refs.append("body:log_excerpt")
    if entry.get("abridged"):
        refs.append("body:diagnostics")
    return refs


def _typed(entry: dict, key: str) -> bool:
    """Whether ``entry[key]`` is the owner's own words (a look filed as
    typed carries them as its `what`), which are cleaned strictly."""
    owner = " ".join(_field(entry, "owner_words", _OWNER_RE).split())
    text = " ".join(str(entry.get(key) or "").split()).rstrip("…").strip()
    return bool(owner and text and text in owner)


def block_object(entry: dict, clean, strict=None) -> dict:
    """The ``brain-devloop`` block's object (plan 3.2), every string already
    through ``clean`` — the scrub and the aliases the human half got.
    ``strict`` cleans the person's typed words and the log, where no name
    is ever read as an ordinary word (`Aliases.apply(strict=True)`)."""
    strict = strict or clean

    def opt(text: str, fn=clean):
        return fn(text) if text else None
    return {
        "v": 1,
        "fp": str(entry.get("fp") or ""),
        "stream": str(entry.get("stream") or "faults"),
        "product": product_slug(entry),
        "release": clean(str(entry.get("version") or "?")),
        "where": clean(str(entry.get("where") or "")),
        "what": (strict if _typed(entry, "what") else clean)(str(entry.get("what") or "")),
        # A string always (the cloud requires one); "" when nobody wrote
        # the line. Only the two quoted fields are null when absent.
        "done_when": opt(_field(entry, "done_when", _DONE_RE)) or "",
        "evidence_refs": evidence_refs(entry),
        "owner_words": opt(_field(entry, "owner_words", _OWNER_RE), strict),
        "log_excerpt": opt(_field(entry, "log_excerpt", _LOG_RE), strict),
    }


def _fit(human: list[str], block: str) -> str:
    """The body with its block whole: GitHub cuts a body at its limit, and
    a cut block is no block (`blocks.parse_block` refuses its digest), so
    the human half is what is shortened."""
    room = github.MAX_BODY - len(block) - 200
    text = "\n".join(human)
    if len(text) > room:
        text = text[:max(0, room)] + "\n\n…(cut to fit)"
        if text.count("```") % 2:
            text += "\n```"
    return text + "\n\n" + block if block else text


def compose(entry: dict, aliases: Aliases | None = None) -> dict:
    """``{"title", "body"}`` exactly as they would be sent."""
    aliases = aliases or Aliases.load()

    def clean(text: str) -> str:
        return aliases.apply(upstream.scrub(text))

    def strict(text: str) -> str:
        return aliases.apply(upstream.scrub(text), strict=True)

    if entry.get("add_to"):
        return _compose_addition(entry, strict)
    where = clean(entry.get("where", ""))
    what = (strict if _typed(entry, "what") else clean)(entry.get("what", ""))
    title = clip(f"[{where}] {what}" if where else what, 120)
    if entry.get("stream") == "canary":
        return _compose_canary(entry, title, clean)
    lines = [
        github.MARKER.format(fp=entry.get("fp", "")),
        ("Filed by brAIn's development loop from a house that switched it "
         + "on. Entity ids, names and rooms are replaced with stable aliases, "
         + "and what looks like a credential or an address is removed."),
        "",
        f"**Where:** {where}",
        f"**What:** {what}",
    ]
    if entry.get("detail"):
        lines.append(f"**Detail:** {clean(entry['detail'])}")
    if entry.get("previous_issue"):
        lines.append(
            f"**Filed again:** #{int(entry['previous_issue'])} was closed as "
            f"{str(entry.get('previous_verdict') or 'declined').replace('_', ' ')} "
            f"on {_date(entry.get('previous_at'))}. This came back after its "
            "stand-down ended, so it is filed again rather than kept silent.")
    # A rolling issue is rewritten when what it says changes, so it carries
    # no impact counts: they move every pass.
    if not entry.get("rolling"):
        lines += [""] + [clean(line) for line in upstream._impact_lines(entry)]
    if entry.get("body"):
        lines += ["", clean(entry["body"])]
    if entry.get("gallery"):
        lines += [""] + _gallery_lines(entry)
    lines += ["", "| | |", "|---|---|",
              f"| {upstream.product_of(entry)} | {clean(entry.get('version', '?'))} |",
              f"| First seen | {_date(entry.get('first_seen'))} |"]
    # A rolling issue is rewritten only when what it says changes, so it
    # carries no per-pass counter: one would make every pass a rewrite.
    if not entry.get("rolling"):
        lines += [f"| Last seen | {_date(entry.get('last_seen'))} |",
                  f"| Seen on | {int(entry.get('seen') or 0)} passes |"]
    lines += [f"| Health | {clean(entry.get('health', '?'))} |", ""]
    if entry.get("abridged"):
        lines += [
            "<details><summary>Diagnostics (abridged)</summary>",
            "",
            "```json",
            clean(entry["abridged"]),
            "```",
            "</details>",
        ]
    lines += ["", f"Stream: `{entry.get('stream') or 'faults'}`"]
    block = blocks.make_block("devloop", block_object(entry, clean, strict))
    if isinstance(entry.get("corpus_entry"), dict):
        from . import corpus  # noqa: PLC0415
        block += "\n\n" + corpus.block(entry["corpus_entry"], clean)
    return {"title": title, "body": _fit(lines, block)}


def _compose_addition(entry: dict, strict) -> dict:
    """More about a report already filed, as the one comment it is sent as.
    All of it is cleaned the way a person's typed words are."""
    lines = [github.MARKER.format(fp=entry.get("fp", "")),
             f"More from this house, on {upstream.product_of(entry)} "
             f"{strict(str(entry.get('version') or '?'))}:",
             "", strict(entry.get("body", ""))]
    return {"title": f"A comment on #{int(entry['add_to'])}", "body": _fit(lines, "")}


def _deep_clean(value, clean):
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, list):
        return [_deep_clean(v, clean) for v in value]
    if isinstance(value, dict):
        return {k: _deep_clean(v, clean) for k, v in value.items()}
    return value


def canary_object(entry: dict, clean) -> dict:
    """The ``brain-canary`` block's object, its words cleaned. Its
    ``product`` is the identity the cloud matches to the add-on a merged
    pull request bumped, so it is the product's slug and never passes
    through the aliases (`product_slug`)."""
    raw = dict(entry.get("canary") or {})
    raw.pop("digest", None)
    obj = _deep_clean(raw, clean)
    obj["v"] = 1
    obj["product"] = product_slug(entry)
    return obj


CANARY_LEAD = (
    "Filed by brAIn's development loop: how this house has run since "
    "it installed this release. Measured, not judged by a model; "
    "rewritten every hour of the window, with the verdict posted at "
    "its end, or at once on a regression.")


def _compose_canary(entry: dict, title: str, clean) -> dict:
    """A canary issue: the house's health on one release, as one sentence
    for a person and the ``brain-canary`` block the cloud reverts by."""
    obj = canary_object(entry, clean)
    # The title the cloud reads the product and release off, from the
    # block itself, so the two always agree.
    title = clip(f"[canary] {obj['product']} {obj.get('release') or '?'}", 120)
    lines = [github.MARKER.format(fp=entry.get("fp", "")),
             CANARY_LEAD, ""]
    if entry.get("body"):
        lines += [clean(entry["body"]), ""]
    lines += ["Stream: `canary`"]
    return {"title": title, "body": _fit(lines, blocks.make_block("canary", obj))}
