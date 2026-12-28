"""The other BRUH add-ons, watched from outside and filed through this loop.

brAIn's own faults reach the development loop because brAIn measures
itself. The other BRUH add-ons (`CATALOG`, below: the one list of them
every other place reads) do not, and until this the only route from one of
them breaking to a fix was the owner noticing, opening a cloud session and describing it. Yet
brAIn already holds what a description would carry: it is the Supervisor's
admin, so it can read each add-on's state and its log, and Home Assistant's
own error log says what each add-on's integration raised.

So this stream needs nothing from the add-ons it watches. Every pass it
reads, per BRUH add-on that is installed:

- its Supervisor state, and files "stopped although set to start at boot";
- its log, and files each distinct error written since the last pass (a
  traceback's last line, a line logged at ERROR), with the lines around it as
  evidence;
- Home Assistant's error log filtered to that add-on's integration;
- an optional outbox the add-on writes itself, in the row shape Morph
  already publishes (``/config/.bruh/devloop/<key>.json``), for faults only
  the add-on can see (a card that failed to draw).

Every row's ``where`` begins with the add-on's own name, carries the add-on
and its version, and is labelled ``devloop:<key>`` when filed: that is how
the cloud routine knows which directory of the repository the fix belongs
in, and how the house knows which release a "Fixed in BRUH Garden 0.1.1" is
waiting for.

The module is in two halves: `collect` reads (the Supervisor, the outboxes)
and never raises, and `rows` is pure over what it is handed, so a test hands
it a house. Nothing here redacts: `upstream.compose` does, over the whole
issue, the way it does for every stream.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

import atomic_write
from textclip import clip, said

log = logging.getLogger("brain.devloop.siblings")

# The BRUH add-ons this repository ships beside brAIn. ``key`` is the slug
# in the add-on's own config.yaml (the Supervisor puts the repository's
# hash in front of it); ``dir`` is where its code is in the repository,
# which the cloud routine reads off the label; ``domain`` is its
# integration's.
CATALOG: tuple[dict, ...] = (
    # Its slug kept the old name when the app was renamed: a new slug is a
    # new add-on to the Supervisor, with an empty /data.
    {"key": "gardenrx", "name": "BRUH Garden", "dir": "bruh-garden/",
     "domain": "bruh_garden"},
    {"key": "bruh-bambu-studio", "name": "BRUH Bambu Studio",
     "dir": "bruh-bambu-studio/", "domain": "bruh_bambu"},
    {"key": "bruh-print", "name": "BRUH Print", "dir": "bruh-print/",
     "domain": "bruh_print"},
    {"key": "bright", "name": "BRight", "dir": "bright/", "domain": "bright"},
    {"key": "bruh_minecraft_server", "name": "BRUH Minecraft",
     "dir": "bruh-minecraft-server/", "domain": "bruh_minecraft"},
    {"key": "bruh-cooking", "name": "BRUH Cooking", "dir": "bruh-cooking/",
     "domain": "bruh_cooking"},
    {"key": "bruh-task-manager", "name": "BRUH Task Manager",
     "dir": "bruh-task-manager/", "domain": "bruh_task_manager"},
    {"key": "bruh-twinkly", "name": "BRUH Twinkly", "dir": "bruh-twinkly/",
     "domain": "bruh_twinkly"},
    {"key": "bruh-cast", "name": "BRUH Cast", "dir": "bruh-cast/",
     "domain": "bruh_cast"},
    {"key": "boxes", "name": "Boxes", "dir": "boxes/", "domain": "boxes"},
    # No integration: its faults are its Supervisor state and its own log.
    {"key": "bruh-browser", "name": "BRUH Browser", "dir": "bruh-browser/",
     "domain": ""},
    {"key": "bruh-books", "name": "BRUH Books", "dir": "bruh-books/",
     "domain": ""},
)
PRODUCTS = tuple(s["name"] for s in CATALOG)
# An add-on's earlier name, still on reports filed before it changed.
RENAMED = {"GardenRX": "BRUH Garden"}

SUPERVISOR_URL = os.environ.get("BRAIN_SUPERVISOR_URL", "http://supervisor")
OUTBOX_DIR = Path(os.environ.get("BRAIN_SIBLING_OUTBOX", "/config/.bruh/devloop"))
FETCH_TIMEOUT_S = 15
# How much of a log is read (the Supervisor sends 100 lines unless asked for
# more, which a busy add-on writes in minutes), and how many distinct errors
# one add-on may file per pass: a log full of one repeating traceback is one
# issue, and a log full of twenty different ones is a release to read, not
# twenty issues.
LOG_LINES = 1000
LOG_BYTES = 400_000
# How a pass knows where the one before it stopped: a digest of each of the
# last lines it read. One line would do in a log with a clock; several lines
# tell a place in a log without one.
MARK_LINES = 40
MAX_LOG_ROWS = 3
MAX_INTEGRATION_ROWS = 3
MAX_OUTBOX_ROWS = 20
CONTEXT_BEFORE = 12
CONTEXT_AFTER = 3
SIGNATURE_CHARS = 150

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# A line's own clock and level, which make every occurrence look new.
_STAMP = re.compile(
    r"^\s*\[?(?:\d{4}-\d\d-\d\d[T ][\d:.,]+(?:Z|[+-]\d\d:?\d\d)?"
    r"|\d\d:\d\d:\d\d(?:[.,]\d+)?)\]?\s*")
# Upper case only: "Error fetching data" is the message, "ERROR" is the level.
_LEVEL = re.compile(r"^\s*\[?(?:ERROR|CRITICAL|FATAL|ERR)\]?\s*[:\-]?\s*")
_HEX = re.compile(r"\b(?:0x)?[0-9a-f]{8,}\b", re.I)
_UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
# What counts as an error, in Python's logging, Node's and the s6 runner's
# words. WARNING is left out on purpose: warnings are what a healthy
# add-on says about a slow network, and a loop that filed them would be
# closed as noise until it was switched off.
_ERROR_LINE = re.compile(
    r"(?:^|\s|\[)(?:ERROR|CRITICAL|FATAL)(?:\]|:|\s)"
    r"|^\s*(?:Uncaught|Unhandled)\b"
    r"|^\s*\w+(?:\.\w+)*(?:Error|Exception)(?::|$)"
    r"|\bexited with code [1-9]"
    r"|\bsegmentation fault\b", re.I)
_TRACEBACK = re.compile(r"^\s*Traceback \(most recent call last\)")
_EXC_LINE = re.compile(r"^\s*[A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt|Warning)\b")


def plain(name: str) -> str:
    """A name as it is compared: BRUH Boxes in the store is Boxes in the
    sidebar, in its own reports and here, so the BRUH never decides."""
    return str(name or "").strip().lower().removeprefix("bruh ")


def spec_for(slug: str, name: str = "") -> dict | None:
    """The catalog row an installed add-on is, by its slug (with the
    repository's hash in front, or ``local_``) and its name; None for an
    add-on that is not one of ours."""
    slug = str(slug or "")
    for spec in CATALOG:
        if slug == spec["key"] or slug.endswith("_" + spec["key"]):
            if not name or plain(name) == plain(spec["name"]):
                return spec
    return None


def spec_by_name(product: str) -> dict | None:
    return next((s for s in CATALOG if plain(s["name"]) == plain(product)), None)


# ---------------------------------------------------------------- reading

def _get(path: str, *, text: bool = False):
    token = os.environ.get("SUPERVISOR_TOKEN", "")
    if not token:
        raise OSError("no Supervisor token in this process")
    headers = {"Authorization": f"Bearer {token}"}
    if text:
        headers["Accept"] = "text/plain"
        headers["Range"] = f"entries=:-{LOG_LINES}:"
    req = urllib.request.Request(f"{SUPERVISOR_URL}{path}", headers=headers)
    with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT_S) as resp:  # noqa: S310 — fixed host
        if text:
            # The newest lines come last, so it is the end that is kept.
            raw = b""
            while part := resp.read(65_536):
                raw = (raw + part)[-LOG_BYTES:]
            return raw.decode("utf-8", "replace")
        raw = resp.read(2_000_000)
    body = json.loads(raw.decode("utf-8", "replace"))
    return body.get("data", body) if isinstance(body, dict) else body


def read_outbox(spec: dict, root: Path | None = None) -> list[dict] | None:
    """The rows an add-on published about itself, or None for no outbox.
    Only rows whose ``where`` names the add-on are kept: the cloud routes
    a fix by that name."""
    path = Path(root or OUTBOX_DIR) / f"{spec['key']}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("rows"), list):
        return None
    out = []
    for row in data["rows"]:
        if not isinstance(row, dict):
            continue
        where, what = str(row.get("where") or ""), str(row.get("what") or "")
        if not plain(where).startswith(plain(spec["name"])) or not what:
            continue
        item = {"where": where[:80], "what": clip(what, 200),
                "detail": clip(str(row.get("detail") or ""), 600),
                "body": str(row.get("body") or "")[:6000]}
        # When the add-on last saw it. Morph's row shape, which an outbox is
        # documented to be in, says `last`; a row read without it was "seen
        # now" on every pass, and said "Still happening" about an old one.
        seen = row.get("seen_at") if row.get("seen_at") is not None else row.get("last")
        if seen is not None:
            item["seen_at"] = seen
        out.append(item)
        if len(out) >= MAX_OUTBOX_ROWS:
            break
    return out


def collect(system_log: list | None = None, outbox_root: Path | None = None,
            get=None) -> dict:
    """What every installed BRUH add-on looks like right now.

    ``{"addons": [observation…], "unread": [add-on name…], "error": str}``.
    An observation is ``{spec, slug, info, log, log_error, system_log,
    outbox}``. ``unread`` names every catalog add-on this pass could not
    look at — not installed, or its info could not be read — because
    "could not look" must never let one of its issues be told it has not
    been seen since. ``system_log`` is the caller's (it is a WebSocket
    read). Never raises."""
    get = get or _get
    try:
        listing = get("/addons")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"addons": [], "unread": list(PRODUCTS),
                "error": f"could not list the add-ons: {said(exc)}"}
    addons = (listing or {}).get("addons") if isinstance(listing, dict) else listing
    seen: dict[str, dict] = {}
    for row in addons or []:
        if not isinstance(row, dict):
            continue
        spec = spec_for(row.get("slug"), row.get("name"))
        if spec and spec["name"] not in seen:
            seen[spec["name"]] = {"spec": spec, "slug": str(row["slug"]), "row": row}
    out, unread = [], [s["name"] for s in CATALOG if s["name"] not in seen]
    for name, found in seen.items():
        slug = found["slug"]
        try:
            info = get(f"/addons/{slug}/info")
        except (urllib.error.URLError, OSError, ValueError) as exc:
            log.info("devloop: could not read %s's info: %s", name, exc)
            unread.append(name)
            continue
        if not isinstance(info, dict):
            unread.append(name)
            continue
        text, log_error = "", ""
        try:
            text = get(f"/addons/{slug}/logs", text=True)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            log_error = f"could not read the log: {said(exc)}"
        out.append({"spec": found["spec"], "slug": slug, "info": info,
                    "log": text if isinstance(text, str) else "",
                    "log_error": log_error,
                    "system_log": system_log,
                    "outbox": read_outbox(found["spec"], outbox_root)})
    return {"addons": out, "unread": unread, "error": ""}


# ------------------------------------------------- where the last pass stopped

def _marks_file() -> Path:
    from . import data_dir  # noqa: PLC0415 — the package reads CATALOG first
    return data_dir() / "sibling-logs.json"


def load_marks() -> dict[str, list[str]]:
    """Per add-on key, the end of its log as the last pass read it."""
    try:
        data = json.loads(_marks_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, list)} \
        if isinstance(data, dict) else {}


def save_marks(collected: dict, marks: dict) -> None:
    """Remember where this pass stopped. Called once its rows are filed, so
    a pass that failed is read again. A log that could not be read keeps the
    mark it had."""
    out = dict(marks)
    for obs in (collected or {}).get("addons") or []:
        lines = _lines(obs.get("log"))
        if lines:
            out[obs["spec"]["key"]] = _digests(lines[-MARK_LINES:])
    atomic_write.write_json(_marks_file(), out, mode=0o600)


def _lines(text) -> list[str]:
    return [_ANSI.sub("", ln).rstrip() for ln in str(text or "").splitlines()]


def _digests(lines: list[str]) -> list[str]:
    return [hashlib.sha256(ln.encode("utf-8", "replace")).hexdigest()[:12] for ln in lines]


def _read_before(lines: list[str], mark: list[str]) -> int:
    """How many of these lines an earlier pass read: up to where its end
    (``mark``) stands. 0 when it is not there, which is a log that has moved
    on by more than one read.

    The first place it stands, because a log with no clock can repeat the
    same lines: reading one twice is what a pass always did, and passing over
    a new one would say an error had stopped."""
    have, size = _digests(lines), len(mark)
    return next((i + size for i in range(len(have) - size + 1)
                 if have[i:i + size] == mark), 0) if mark else 0


# ---------------------------------------------------------------- the rows

def signature(line: str) -> str:
    """One error line without what changes between occurrences: its clock,
    its level marker, long hex runs and uuids. Digits are left for the
    fingerprint, which folds them."""
    line = _ANSI.sub("", str(line or ""))
    line = _STAMP.sub("", line)
    for _ in range(2):
        line = _LEVEL.sub("", line)
    line = _UUID.sub("<id>", line)
    line = _HEX.sub("<hex>", line)
    return " ".join(line.split())[:SIGNATURE_CHARS]


def log_errors(text: str, mark: list[str] | None = None) -> list[dict]:
    """The distinct errors in a log, most frequent first:
    ``[{signature, count, context, last}]``. A traceback counts once, as
    its exception line; the context is the lines around its LAST
    occurrence, which is the one worth reading. With ``mark``, only the
    errors written after it."""
    lines = _lines(text)
    old = _read_before(lines, mark or [])
    found: dict[str, dict] = {}
    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        hit, at = "", i
        if _TRACEBACK.search(line):
            # The exception line closes the block: the first unindented
            # line after the frames that names an exception.
            j = i + 1
            while j < n and j - i < 200:
                if _EXC_LINE.match(lines[j]) and not lines[j].startswith((" ", "\t")):
                    hit, at = lines[j], j
                    break
                j += 1
            i = (at if hit else i) + 1
            if not hit:
                continue
        elif _ERROR_LINE.search(line):
            hit = line
            i += 1
        else:
            i += 1
            continue
        sig = signature(hit)
        if not sig or at < old:
            continue
        rec = found.setdefault(sig, {"signature": sig, "count": 0, "last": 0})
        rec["count"] += 1
        rec["last"] = at
        lo = max(0, at - CONTEXT_BEFORE)
        rec["context"] = "\n".join(lines[lo:at + 1 + CONTEXT_AFTER])
    return sorted(found.values(), key=lambda r: (-r["count"], -r["last"]))


def _integration_errors(entries, domain: str) -> list[dict]:
    """Home Assistant's own error log, for one integration: ERROR and
    above only, the way the add-on log is read. An add-on with no
    integration (`domain` empty) has none: an empty domain would otherwise
    match every custom integration's errors."""
    out = []
    if not domain:
        return out
    needles = (f"custom_components.{domain}", f"homeassistant.components.{domain}")
    path = f"custom_components/{domain}/"
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("level") or "").upper() not in ("ERROR", "CRITICAL"):
            continue
        name = str(entry.get("name") or "")
        source = " ".join(str(s) for s in entry.get("source") or [])
        if not (name.startswith(needles) or path in source):
            continue
        message = entry.get("message")
        first = message[0] if isinstance(message, list) and message else message
        sig = signature(str(first or ""))
        if not sig:
            continue
        out.append({"signature": sig, "count": int(entry.get("count") or 1),
                    "name": name, "source": source[:200],
                    "exception": str(entry.get("exception") or "")[:4000]})
    out.sort(key=lambda r: -r["count"])
    return out


def _fence(text: str) -> str:
    return "```\n" + str(text).replace("```", "'''") + "\n```"


def rows(collected: dict, marks: dict | None = None) -> list[dict]:
    """Every observation as issue rows. Pure.

    ``marks`` is where the last pass stopped in each log (`load_marks`): an
    error written before that was that pass's, and is not one seen again now.
    A log with no mark yet is read whole, and its rows are ``backlog``:
    nothing says when its lines were written, so they may file a report and
    never say one is back (`upstream._ingest`)."""
    out: list[dict] = []
    for obs in (collected or {}).get("addons") or []:
        spec, info = obs.get("spec") or {}, obs.get("info") or {}
        name = spec.get("name") or "?"
        version = str(info.get("version") or "")
        base = {"product": name, "product_version": version,
                "addon": spec.get("key", "")}
        head = (f"{name} {version or '(version unknown)'}, add-on slug "
                f"`{obs.get('slug')}`; its code is under `{spec.get('dir')}` "
                "in the BRUH-HA-Apps repository.")
        state, boot = str(info.get("state") or ""), str(info.get("boot") or "")
        mark = (marks or {}).get(spec.get("key"))
        errors = log_errors(obs.get("log") or "", mark)
        backlog = {"backlog": True} if marks is not None and not mark else {}
        if state and state != "started" and boot == "auto":
            tail = "\n".join((obs.get("log") or "").splitlines()[-30:])
            out.append({**base, "where": f"{name} · Add-on",
                        "what": "The add-on is not running although it is set to start at boot",
                        "detail": f"Supervisor state: {state}.",
                        "body": head + ("\n\nThe last lines of its log:\n\n" + _fence(tail)
                                        if tail.strip() else
                                        "\n\n" + (obs.get("log_error") or "Its log is empty."))})
        for err in errors[:MAX_LOG_ROWS]:
            out.append({**base, **backlog, "where": f"{name} · Log",
                        "what": f"Logged: {err['signature']}",
                        "detail": (f"{err['count']} time{'s' if err['count'] != 1 else ''} "
                                   + ("since brAIn last read the add-on's log." if mark
                                      else "in the add-on's current log.")),
                        "body": head + "\n\nThe lines around the last time:\n\n"
                                + _fence(err.get("context") or err["signature"])})
        if errors[MAX_LOG_ROWS:]:
            # The next pass reads on from here, so they are named now or never.
            out[-1]["body"] += "\n\nAlso logged:\n\n" + _fence("\n".join(
                e["signature"] for e in errors[MAX_LOG_ROWS:][:MAX_OUTBOX_ROWS]))
        for err in _integration_errors(obs.get("system_log"), spec.get("domain", ""))[
                :MAX_INTEGRATION_ROWS]:
            body = head + (f"\n\nHome Assistant's log, logger `{err['name']}`"
                           + (f", at {err['source']}" if err["source"] else "") + ".")
            if err["exception"]:
                body += "\n\n" + _fence(err["exception"])
            out.append({**base, "where": f"{name} · Integration",
                        "what": f"Home Assistant logged: {err['signature']}",
                        "detail": f"{err['count']} times since Home Assistant started.",
                        "body": body})
        for row in obs.get("outbox") or []:
            out.append({**base, **row,
                        "body": head + ("\n\n" + row["body"] if row.get("body") else "")})
    return out


def products(collected: dict) -> dict:
    """``{product name: installed version}`` for every add-on looked at."""
    return {o["spec"]["name"]: str((o.get("info") or {}).get("version") or "")
            for o in (collected or {}).get("addons") or []
            if isinstance(o.get("spec"), dict)}


def status(collected: dict) -> list[dict]:
    """One line per BRUH add-on for the chat's read tool: what is
    installed, its state, and how many distinct errors each source holds."""
    out = []
    for obs in (collected or {}).get("addons") or []:
        spec, info = obs["spec"], obs.get("info") or {}
        errors = log_errors(obs.get("log") or "")
        integ = _integration_errors(obs.get("system_log"), spec["domain"])
        out.append({
            "addon": spec["name"], "slug": obs.get("slug"),
            "version": info.get("version"), "state": info.get("state"),
            "boot": info.get("boot"),
            "update_available": info.get("update_available"),
            "version_latest": info.get("version_latest"),
            "log_errors": [{"error": e["signature"], "count": e["count"],
                            "context": e.get("context", "")[-2500:]}
                           for e in errors[:5]],
            "log_error": obs.get("log_error") or "",
            "integration_errors": [{"error": e["signature"], "count": e["count"],
                                    "exception": e["exception"][-2500:]}
                                   for e in integ[:5]],
            "self_reported": len(obs.get("outbox") or []),
        })
        setup = integration_setup(spec, collected.get("config_entries"),
                                  collected.get("flows"))
        if setup:
            out[-1]["integration"] = setup
    return out


# The page every fix below is finished on.
_DEVICES = "Settings › Devices & services"


def integration_setup(spec: dict, entries, flows) -> dict | None:
    """Whether an add-on's Home Assistant integration is set up, as
    ``{"state", "fix"}``; None for an add-on with no integration or when
    the config entries could not be read.

    Every BRUH add-on announces its integration through the Supervisor's
    discovery, and Home Assistant waits for a person to confirm it: one
    never confirmed sits under Discovered while the add-on runs healthy,
    and the house has none of its entities, services or brAIn's tools for
    it. Decided from Core's own config entries and flows in progress
    (``config_entries/get``, ``config_entries/flow/progress``)."""
    domain = (spec or {}).get("domain") or ""
    if not domain or not isinstance(entries, list):
        return None
    name = spec["name"]
    mine = [e for e in entries if isinstance(e, dict) and e.get("domain") == domain]
    kept = [e for e in mine if e.get("source") != "ignore"]
    if any(e.get("state") == "loaded" for e in kept):
        return {"state": "set up", "fix": ""}
    if kept:
        entry = kept[0]
        if entry.get("disabled_by"):
            return {"state": "disabled",
                    "fix": (f"{name}'s integration is switched off in Home Assistant, so "
                            f"it has none of its entities or services. Turn it back on in "
                            f"{_DEVICES}.")}
        why = str(entry.get("reason") or entry.get("state") or "").strip()
        return {"state": "not loaded",
                "fix": (f"Home Assistant could not load {name}'s integration"
                        + (f" ({clip(why, 120)})" if why else "")
                        + ", so it has none of its entities or services. "
                          "Home Assistant's log says why.")}
    waiting = [f for f in flows or [] if isinstance(f, dict) and f.get("handler") == domain]
    if waiting:
        return {"state": "waiting to be confirmed",
                "fix": (f"Home Assistant found {name}'s integration but nobody confirmed "
                        f"it, so it has none of its entities or services yet. Finish it in "
                        f"{_DEVICES}: under Discovered, press Add on {name} and "
                        f"confirm.")}
    if mine:
        return {"state": "ignored",
                "fix": (f"Home Assistant was told to ignore {name}'s integration, so it "
                        f"has none of its entities or services. In {_DEVICES}, open "
                        f"the ⋮ menu, Show ignored integrations, and re-enable it.")}
    return {"state": "not set up",
            "fix": (f"{name}'s integration is not set up in Home Assistant, so it has "
                    f"none of its entities or services. If {name} was installed or "
                    f"updated since Home Assistant last started, restart Home "
                    f"Assistant; it then appears under Discovered in {_DEVICES}, "
                    f"to be added there.")}
