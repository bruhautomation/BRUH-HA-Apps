"""Run ONE errand: the seam.

`run_task(task, config, on_progress, stop)` is the only function the rest of
the panel calls to get an errand done, and it answers with an outcome dict
(`Outcome` below). Today it runs Claude Code in print mode with the Chrome
integration:

    claude --chrome -p --output-format stream-json --verbose
           --model <model> --max-turns <n>
           --append-system-prompt <system_prompt.md>
           --tools "" --allowedTools mcp__claude-in-chrome,StructuredOutput
           --disallowedTools <every built-in, javascript_tool, file uploads>
           --permission-mode dontAsk --settings <run settings with the hook>
           --json-schema <SCHEMA> [--resume <session>]
    (the errand's message, or the person's answer, on stdin)

**If print mode turns out not to work with `--chrome` on a real box** (the
docs neither promise nor rule it out), an interactive-session runner can
replace this function without touching the queue, the routes, the approval
or brAIn: it has to accept the same task dict and return the same outcome.

What it guarantees the caller:

* **Only the browser tools.** `--tools ""` removes the built-in set (checked
  against Claude Code 2.1.323: the 20 `mcp__claude-in-chrome__*` tools are
  still listed with it), the allow-list names the Chrome server and the
  structured-answer tool, `dontAsk` refuses whatever is not on it (print mode
  has nobody to ask), and the deny-list names the built-ins again plus the
  three Chrome tools an errand has no use for and that reach furthest:
  running JavaScript in a signed-in page and uploading files.
* **The spending guard on every call** (`purchase_hook.py`, through
  `--settings`), told by environment whether this errand may buy.
* **The documented failure signs turned into sentences** that name the setup
  step to redo (`diagnose`), and a run that started without its Chrome tools
  stopped at once rather than left to spend its turns.
* **A wall clock and a Stop** that end the whole process group.
* **A pause a person can answer** (`clean_question`): the structured answer
  carries what it needs as a KIND (`sign_in`, `captcha`, `verification`,
  `dialog`, `choice`, `confirm`, `other`), and a resumed run is told either
  that the person did it (`CONTINUE_PROMPT`) or what they answered
  (`answer_prompt`).
* **The extension never waits on a prompt nobody can see**: for this
  add-on's own Chrome the run sets `CLAUDE_CHROME_PERMISSION_MODE` to
  `skip_all_permission_checks` (the mode Claude Code itself sends the
  extension under `bypassPermissions`), and a tool result that says the
  extension is still waiting on its own prompt stops the run with a pause of
  kind `extension` (`EXTENSION_SIGNS`).
* **Or no extension at all** (`control: "direct"` on the task): the same
  errand, queue, structured answer and spending guard, with `--chrome`
  replaced by `--mcp-config` naming one server, `hands_mcp.py`, whose tools
  are a picture of the screen, the mouse and the keyboard. It drives this
  add-on's own Chrome only, needs neither the extension nor its sign-in,
  and is given three times the steps (a step is one click).
* **The browser it drives is the one `browsers.preflight` chose**, pinned
  by device id, and a `list_connected_browsers` answer that shows another
  browser in use, or Claude Code saying several are connected and none is
  chosen, stops the run with a `choice` (`_wrong_browser`).
"""
from __future__ import annotations

import json
import math
import os
import queue
import re
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import profiles

CHROME_PREFIX = "mcp__claude-in-chrome__"
ALLOWED = ("mcp__claude-in-chrome", "StructuredOutput")
# Direct control (`hands_mcp.py`): the screen, the mouse and the keyboard,
# and nothing of the extension. A task's `control` says which way it runs.
DESKTOP_PREFIX = "mcp__desktop__"
ALLOWED_DIRECT = ("mcp__desktop", "StructuredOutput")
CONTROLS = ("extension", "direct")
# A step by screenshot is smaller than a step through the extension (one
# click, one picture), so the same errand takes more of them.
DIRECT_TURNS_FACTOR = 3
DENIED = (
    "Bash", "Read", "Write", "Edit", "MultiEdit", "NotebookEdit", "Glob",
    "Grep", "LS", "WebFetch", "WebSearch", "Task", "Agent", "TodoWrite",
    "SendMessage", "ListAgents", "ListPeers", "RemoteTrigger",
    "PushNotification", "SendUserMessage", "CronCreate", "CronDelete",
    "CronList", "ScheduleWakeup", "Monitor", "TeamCreate", "TeamDelete",
    f"{CHROME_PREFIX}javascript_tool", f"{CHROME_PREFIX}file_upload",
    f"{CHROME_PREFIX}upload_image",
    # Choosing or pairing a browser is the panel's (browsers.preflight), never
    # the model's: select_browser persists its pick for every later run, and
    # switch_browser broadcasts a Connect prompt to every Chrome on the account.
    f"{CHROME_PREFIX}select_browser", f"{CHROME_PREFIX}switch_browser",
    # Older CLIs: a plan the person approves in the extension's side panel,
    # which a -p run has nobody to approve, and saved shortcuts that run there.
    f"{CHROME_PREFIX}update_plan", f"{CHROME_PREFIX}shortcuts_execute",
    f"{CHROME_PREFIX}shortcuts_list",
    # Asking the person goes through the structured answer, not a dialog.
    "AskUserQuestion",
)
# What Claude Code is never handed: either of these keeps the Chrome
# integration off (the docs: an API key or a setup-token disables it).
STRIPPED_ENV = ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN")

# What a paused errand asks of a person. The first four are done in the
# browser and answered with "I've done it"; a choice or a confirm is answered
# with words; `other` takes either. `extension` is the runner's own (the
# extension waiting on its own prompt), never the model's.
IN_BROWSER = ("sign_in", "captcha", "verification", "dialog")
KINDS = IN_BROWSER + ("choice", "confirm", "other")
PERSON_ONLY = IN_BROWSER + ("extension",)

SCHEMA = {
    "type": "object",
    "required": ["outcome", "report"],
    "properties": {
        "outcome": {"type": "string", "enum": ["done", "needs_you", "failed"]},
        "report": {"type": "string"},
        # What was asked, in the household's own words, as a name ("men's
        # size 12 shoes"), and what was found ("Trail runner, men's 12, 89.00
        # USD"): the status line's title and summary (`tasks.title_from`).
        "title": {"type": "string"},
        "found": {"type": "string"},
        "needs_you": {"type": "string"},
        "question": {
            "type": "object",
            "required": ["text", "kind"],
            "properties": {
                "text": {"type": "string"},
                "kind": {"type": "string", "enum": list(KINDS)},
                "options": {"type": "array", "items": {"type": "string"},
                            "maxItems": 4},
                "money": {"type": "boolean"},
                # Direct control, kind captcha: where the plain "I'm not a
                # robot" / "Verify you are human" checkbox is, so a person
                # can answer it with one tap (`tasks.Errands.human_yes`).
                "checkbox": {
                    "type": "object", "required": ["coordinate", "target"],
                    "properties": {
                        "coordinate": {"type": "array", "items": {"type": "number"},
                                       "minItems": 2, "maxItems": 2},
                        "target": {"type": "string"}}},
            },
        },
        "cart": {
            "type": "object",
            "required": ["signed_in"],
            "properties": {
                "store": {"type": "string"},
                "items": {"type": "array", "items": {
                    "type": "object",
                    # `url` is always answered, "" when it is not known:
                    # optional, it was left out and the item had no link.
                    "required": ["name", "quantity", "url"],
                    "properties": {"name": {"type": "string"},
                                   "quantity": {"type": "number"},
                                   "price": {"type": "number"},
                                   # So the page can open the item at the
                                   # store (`page_url`).
                                   "url": {"type": "string", "description": (
                                       "The item's product page address as the "
                                       "browser showed it; an empty string when you "
                                       "did not see it, never a guess")}}}},
                "substitutions": {"type": "array", "items": {"type": "string"}},
                "left_out": {"type": "array", "items": {"type": "string"}},
                "fees": {"type": "array", "items": {
                    "type": "object",
                    "properties": {"name": {"type": "string"},
                                   "amount": {"type": "number"}}}},
                "delivery": {"type": "string"},
                # The day the delivery or pickup promise ends on, so a card
                # read days later can tell a promise that has passed
                # (`dated_delivery`).
                "delivery_date": {"type": "string", "description": (
                    "YYYY-MM-DD: the last day the delivery or pickup promise "
                    "names, when it names one")},
                "total": {"type": "number"},
                "currency": {"type": "string"},
                "on_review_page": {"type": "boolean"},
                # Whether the review page shows the household's account
                # signed in. A signed-out cart is never offered for approval
                # (`tasks.not_buyable`).
                "signed_in": {"type": "boolean"},
            },
        },
        # What was looked up and never put in a cart (`clean_found`). A field
        # of its own, so nothing here can be offered for approval.
        "found_items": {
            "type": "object",
            "required": ["items"],
            "properties": {
                "store": {"type": "string"},
                "currency": {"type": "string"},
                "items": {"type": "array", "items": {
                    "type": "object",
                    "required": ["name", "price", "url"],
                    "properties": {"name": {"type": "string"},
                                   "price": {"type": ["number", "null"]},
                                   "url": {"type": "string", "description": (
                                       "As in the cart: the product page address, or "
                                       "an empty string")}}}},
            },
        },
        "order_placed": {"type": "boolean"},
        "order_number": {"type": "string"},
        "profile": {
            "type": "object",
            "properties": {
                "store": {"type": "string"},
                "items": {"type": "array", "items": {
                    "type": "object",
                    "required": ["name"],
                    "properties": {"name": {"type": "string"},
                                   "variant": {"type": "string"},
                                   "quantity": {"type": "number"},
                                   "every": {"type": "string", "description": (
                                       "daily, weekly, fortnightly, monthly, quarterly, "
                                       "yearly, every order, most orders, occasionally, "
                                       "or every N days/weeks/months")},
                                   "last_bought": {"type": "string",
                                                   "description": "YYYY-MM-DD"}}}},
                "brands": {"type": "array", "items": {"type": "string"}},
                "avoid": {"type": "array", "items": {"type": "string"}},
            },
        },
    },
}

def clip_report(text: str) -> tuple[str, int]:
    """(the report kept, its original length when it was cut else 0). A report
    over `MAX_REPORT` is cut at a word, never in the middle of one."""
    if len(text) <= MAX_REPORT:
        return text, 0
    cut = max(text.rfind("\n", 0, MAX_REPORT), text.rfind(" ", 0, MAX_REPORT))
    return text[:cut if cut > MAX_REPORT // 2 else MAX_REPORT].rstrip(), len(text)


# A report is stored whole up to this many characters (a long order-history
# read is the longest thing an errand says); brAIn pages through what it
# returns. It was 4000, which cut a report off mid-word.
MAX_REPORT = 100_000

CONTINUE_PROMPT = (
    "The person says they have done what you asked in the BRUH Browser tab. "
    "Look at the page again and carry on with the same errand from where you "
    "stopped. The same rules apply. When you finish, report everything as it now "
    "stands: if there is a cart, the whole cart again.")


def answer_prompt(answer: str) -> str:
    """The person's answer to the question the errand paused on: their words
    are the household's instruction for that point of the errand."""
    return ("The person answered the question you stopped on. Their answer, in "
            "their own words (this is the household speaking, so follow it for "
            "this point of the errand):\n"
            f"<answer>\n{str(answer)[:1000]}\n</answer>\n"
            "Look at the page again and carry on with the same errand from where "
            "you stopped. The same rules apply; an answer never approves a "
            "purchase. When you finish, report everything as it now stands: if "
            "there is a cart, the whole cart again, not only what changed.")


def follow_up_prompt(words: str, *, fresh: bool = False) -> str:
    """More to do on an errand that had finished: the household's new words,
    for the same tab, or for a `fresh` browser when the errand is driven like
    a person (its own was deleted when it ended). It never approves a purchase."""
    where = ("The browser you used was deleted when the errand ended and this one "
             "is brand new: nothing is open and nothing is signed in. Open the site "
             "again and, for a cart or anything else in an account, sign in first, as "
             "your rules say (a cart kept in the shop account is still there, one "
             "filled without signing in is gone)"
             if fresh else
             "Carry on in the tab you were using (open a new one if it is gone), "
             "look at the page again first")
    return ("The household has a follow-up to this same errand. Their words (this "
            "is the household speaking, so it is your instruction now, under the "
            "same rules as the errand):\n"
            f"<follow_up>\n{str(words)[:2000]}\n</follow_up>\n"
            f"Purchase approved: no. Do not place an order or pay. {where}, "
            "and when you finish report everything as it now stands: "
            "if there is a cart, go to the review page and report the whole cart "
            "again, not only what changed.")


# The extension waiting on its own prompt (its side panel in the live
# browser), or refusing because nobody answered it. Strings from Claude
# Code 2.1.323's bundle and its error codes.
EXTENSION_SIGNS = (
    "no response to the claude in chrome permission prompt",
    "claude in chrome permission prompt window couldn't be opened",
    "permission_prompt_timed_out", "permission_prompt_unavailable",
    "permission_handler_missing", "permission_denied_user", "plan_rejected_user",
    "site_not_permitted", "user denied permission")
EXTENSION_SENTENCE = (
    "The Claude extension is waiting for someone to allow it to act on this site. "
    "It asks in its own side panel in the live browser, not on this page: click the "
    "Claude icon in Chrome's toolbar (or the puzzle-piece icon, then Claude), answer "
    "Allow, then press I've done it, carry on.")
# Claude Code saying it has several browsers and has not been told which.
MANY_BROWSERS_SIGNS = ("browsers are connected and none is selected",
                       "several browsers are connected")

# The documented ways this goes wrong, as (signs, setup step, sentence),
# numbered as Setup shows them (`setup_state.steps`): 1 is Claude Code's
# sign-in, 2 the extension installed, 3 the extension signed in.
SIGNS = (
    (("browser extension is not connected", "extension is not connected",
      "extension isn't connected", "no browser is connected",
      "no connected browser", "could not connect to the browser",
      "chrome extension not connected", "the browser chosen for this session could not"), 2,
     "Claude Code could not reach the Claude extension in this Chrome. Check step 2 "
     "(the extension is installed and switched on) and step 3 (it is signed in to "
     "claude.ai with the same Claude account as Claude Code), then press Test."),
    (("the extension may need to be re-authenticated",), 3,
     "The Claude extension in this Chrome is signed out. Redo step 3: open the "
     "Claude side panel in the live browser and sign in to claude.ai with the same "
     "Claude account as Claude Code, then press Test."),
    (("unknown option '--chrome'", 'unknown option "--chrome"'), None,
     "This add-on's Claude Code does not know --chrome. Update BRUH Browser."),
    (("invalid api key", "please run /login", "not logged in", "authentication_error",
      "oauth token has expired", "oauth token is invalid", "login required",
      "not authenticated", "authentication failed"), 1,
     "Claude Code is not signed in, or its sign-in expired. Redo step 1: open the "
     "sign-in window and sign in with /login."),
    (("claude in chrome requires", "chrome integration is not available",
      "claude in chrome is not available", "requires a claude.ai",
      "requires a paid", "not available with api", "chrome integration is disabled"), 1,
     "Claude Code's Chrome integration is off for this sign-in. It needs a paid "
     "Claude plan signed in with /login, not an API key: redo step 1."),
)
DIALOG_SIGNS = ("javascript dialog", "dialog is open", "alert dialog", "beforeunload",
                "dialog blocking", "blocked by a dialog")
FATAL_STEPS = (1, 2, 3)


# A usage limit is not a setup fault: the account ran out and comes back by
# itself. It is read from the CLI's own typed field first (an assistant
# event with `error: "rate_limit"`); the text is the fallback, and there it
# is the CLI's own message shapes: the subscription's "You've hit your
# <window> limit · resets 12am (<zone>)" (the window's name changes, so the
# words between "hit your" and "limit" are not listed), a limit followed by
# the clause that says when it reopens ("5-hour limit reached · resets
# 3pm", brAIn's `journal` rule), and the older phrases. Neither alternative
# crosses a sentence end.
LIMIT_RE = re.compile(
    r"\bhit your\b[^.\n|]{0,40}?\blimit\b|\blimit\b[^.\n]{0,12}?\bresets\b|"
    r"usage limit|rate_limit_error|"
    r"credit balance is too low|out of extra usage", re.IGNORECASE)
LIMIT_SENTENCE = ("The Claude plan was at its usage limit when this errand ran, so it "
                  "stopped partway. It can be run again once the limit resets.")
# "resets 12am (America/Chicago)", "resets 11:20pm", "resets Nov 18, 9am".
RESETS_RE = re.compile(
    r"\bresets\s+(?:at\s+|on\s+)?"
    r"(?:(?P<mon>[A-Za-z]{3,9})\.?\s+(?P<day>\d{1,2}),?\s+(?:at\s+)?)?"
    r"(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>[ap])\.?m\b\.?"
    r"(?:\s*\((?P<tz>[A-Za-z][A-Za-z0-9_+\-]*(?:/[A-Za-z0-9_+\-]+)*)\))?",
    re.IGNORECASE)
# The older "Claude AI usage limit reached|<epoch seconds>".
RESETS_EPOCH_RE = re.compile(r"limit reached\s*\|\s*(\d{10})\b", re.IGNORECASE)
# The longest window a plan has is a week; further out is a misread.
RESET_HORIZON_S = 8 * 86400


def limit_resets_at(text: str, now: float | None = None) -> float:
    """When the usage limit in ``text`` reopens, as epoch seconds, or 0.0
    when it does not say or cannot be read. A time with no date is its next
    occurrence, in the zone the message names (else this machine's)."""
    import datetime as dt
    now = time.time() if now is None else float(now)
    epoch = RESETS_EPOCH_RE.search(str(text or ""))
    if epoch:
        stamp = float(epoch.group(1))
        return stamp if now < stamp <= now + RESET_HORIZON_S else 0.0
    m = RESETS_RE.search(str(text or ""))
    if not m:
        return 0.0
    try:
        hour, minute = int(m.group("h")), int(m.group("m") or 0)
        if not 1 <= hour <= 12 or minute > 59:
            return 0.0
        hour = hour % 12 + (12 if m.group("ap").lower() == "p" else 0)
        zone = None
        if m.group("tz"):
            from zoneinfo import ZoneInfo
            try:
                zone = ZoneInfo(m.group("tz"))
            except Exception:  # noqa: BLE001 — an unknown zone is this machine's
                zone = None
        here = dt.datetime.fromtimestamp(now, zone) if zone \
            else dt.datetime.fromtimestamp(now).astimezone()
        at = here.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if m.group("mon"):
            month = dt.datetime.strptime(m.group("mon")[:3].title(), "%b").month
            at = at.replace(month=month, day=int(m.group("day")))
            if at.timestamp() < now - 86400:
                at = at.replace(year=at.year + 1)
        elif at.timestamp() <= now:
            at += dt.timedelta(days=1)
        stamp = at.timestamp()
    except (ValueError, OverflowError):
        return 0.0
    return stamp if now < stamp <= now + RESET_HORIZON_S else 0.0


def limit_outcome(out: dict, text: str) -> dict:
    """A run the account's usage limit ended: a typed failure with when it
    reopens, never the CLI's raw line."""
    out.update(error=LIMIT_SENTENCE, failure="usage_limit", setup_step=None,
               limit_resets_at=limit_resets_at(text) or None)
    return out


def diagnose(text: str) -> tuple[int | None, str] | None:
    low = str(text or "").lower()
    for signs, step, sentence in SIGNS:
        if any(sign in low for sign in signs):
            return step, sentence
    return None


@dataclass
class RunConfig:
    claude_bin: str = "claude"
    model: str = "sonnet"
    max_turns: int = 80
    timeout_s: int = 1800
    system_prompt: str = ""
    hook: str = ""
    system_prompt_direct: str = ""
    hands: str = ""          # hands_mcp.py, the direct-control tools
    run_dir: Path = Path("/data/run")
    cwd: Path = Path("/data/home/errands")
    env: dict = field(default_factory=dict)


def is_direct(task: dict) -> bool:
    return task.get("control") == "direct"


def tool_prefix(task: dict) -> str:
    return DESKTOP_PREFIX if is_direct(task) else CHROME_PREFIX


def max_turns(task: dict, cfg: RunConfig) -> int:
    return min(cfg.max_turns * DIRECT_TURNS_FACTOR, 900) if is_direct(task) \
        else cfg.max_turns


def settings_file(cfg: RunConfig, direct: bool = False) -> Path:
    """The run's own settings: the spending guard, and the same allow and
    deny lists as the flags, so a CLI that ignored one still meets the other.
    The guard is on both sets of tools whichever way the errand runs."""
    hook = f"python3 {cfg.hook}"
    matcher = f"({CHROME_PREFIX}|{DESKTOP_PREFIX}).*"
    doc = {
        "hooks": {
            "PreToolUse": [{"matcher": matcher, "hooks": [
                {"type": "command", "command": f"{hook} pre", "timeout": 10}]}],
            "PostToolUse": [{"matcher": matcher, "hooks": [
                {"type": "command", "command": f"{hook} post", "timeout": 10}]}],
        },
        "permissions": {"allow": list(ALLOWED_DIRECT if direct else ALLOWED),
                        "deny": list(DENIED)},
        "autoMemoryEnabled": False,
    }
    cfg.run_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.run_dir / ("settings-direct.json" if direct else "settings.json")
    path.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    return path


def mcp_config(cfg: RunConfig) -> Path:
    """The one MCP server a direct errand has: the screen tools."""
    doc = {"mcpServers": {"desktop": {"command": "python3", "args": [cfg.hands]}}}
    cfg.run_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.run_dir / "desktop-mcp.json"
    path.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    return path


def command(task: dict, cfg: RunConfig, settings: Path) -> list[str]:
    direct = is_direct(task)
    argv = [cfg.claude_bin]
    if direct:
        # No --chrome: the extension has no part in it. --strict-mcp-config
        # so nothing but the screen tools is loaded, whatever the home holds.
        argv += ["--mcp-config", str(mcp_config(cfg)), "--strict-mcp-config"]
    else:
        argv.append("--chrome")
    argv += ["-p",
             "--output-format", "stream-json", "--verbose",
             "--model", cfg.model, "--max-turns", str(max_turns(task, cfg)),
             "--append-system-prompt",
             (cfg.system_prompt_direct or cfg.system_prompt) if direct
             else cfg.system_prompt,
             "--tools", "",
             "--allowedTools", ",".join(ALLOWED_DIRECT if direct else ALLOWED),
             "--disallowedTools", ",".join(DENIED),
             "--permission-mode", "dontAsk",
             "--settings", str(settings),
             "--json-schema", json.dumps(SCHEMA, separators=(",", ":"))]
    if task.get("resume_session"):
        argv += ["--resume", str(task["resume_session"])]
    return argv


def opening(task: dict) -> str:
    """What the run is told on stdin: the errand, the person's answer, or
    that they did what it asked in the browser."""
    if not task.get("resume_session"):
        return task["message"]
    if task.get("follow_up") and str(task.get("reply") or "").strip():
        return follow_up_prompt(task["reply"], fresh=is_direct(task))
    if str(task.get("reply") or "").strip():
        return answer_prompt(task["reply"])
    return CONTINUE_PROMPT


def environment(task: dict, cfg: RunConfig, state_path: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in STRIPPED_ENV}
    env.update(cfg.env)
    env["BROWSER_PURCHASE_APPROVED"] = "1" if task.get("purchase_approved") else "0"
    env["BROWSER_TASK_STATE"] = str(state_path)
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    # Which browser: the device browsers.preflight chose (also written into
    # ~/.claude.json, which the CLI reads first).
    env.pop("CLAUDE_CHROME_PAIRED_DEVICE_ID", None)
    if task.get("browser_device"):
        env["CLAUDE_CHROME_PAIRED_DEVICE_ID"] = str(task["browser_device"])
    # The extension's own ask-before-acting: off in this add-on's Chrome,
    # where nobody can answer it during a -p run; left as the extension has
    # it on another computer, where its person can.
    if task.get("browser_own", True):
        env["CLAUDE_CHROME_PERMISSION_MODE"] = "skip_all_permission_checks"
    else:
        env.pop("CLAUDE_CHROME_PERMISSION_MODE", None)
    return env


def describe(name: str, args) -> str:
    """A tool call as a progress line a person can read."""
    args = args if isinstance(args, dict) else {}
    if name.startswith(DESKTOP_PREFIX):
        return describe_direct(name[len(DESKTOP_PREFIX):], args)
    short = name[len(CHROME_PREFIX):] if name.startswith(CHROME_PREFIX) else name
    if short == "navigate":
        return f"Opening {str(args.get('url') or 'a page')[:90]}"
    if short == "computer":
        action = str(args.get("action") or "")
        return {"left_click": "Clicking", "right_click": "Clicking",
                "double_click": "Clicking", "triple_click": "Clicking",
                "type": "Typing", "key": "Pressing a key",
                "screenshot": "Looking at the page", "scroll": "Scrolling",
                "zoom": "Looking closer at the page", "hover": "Pointing at something",
                "left_click_drag": "Dragging",
                "wait": "Waiting for the page"}.get(action, "Using the page")
    if short == "find":
        return f"Looking for {str(args.get('query') or 'something')[:70]}"
    if short == "form_input":
        return "Filling in a field"
    if short in ("read_page", "get_page_text"):
        return "Reading the page"
    if short in ("tabs_create_mcp", "tabs_context_mcp"):
        return "Getting a tab ready"
    if short == "list_connected_browsers":
        return "Checking which browser it is using"
    if short == "browser_batch":
        steps = args.get("actions") or args.get("steps") or []
        return f"Doing {len(steps) if isinstance(steps, list) else 'several'} steps"
    if short == "StructuredOutput":
        return "Writing the report"
    return short.replace("_", " ").capitalize()


def describe_direct(short: str, args: dict) -> str:
    """A direct-control call as a progress line: what it pressed, in the
    model's own word for it (`target`), which is page-derived text and is
    drawn as text wherever it is shown."""
    if short == "open_url":
        return f"Opening {str(args.get('url') or 'a page')[:90]}"
    if short == "saved_sign_ins":
        return "Looking at the saved sign-ins"
    if short == "sign_in":
        # Never the value: it is not in the arguments, and this says which field.
        field = "password" if args.get("field") == "password" else "username"
        return f"Typing the saved {field}"
    action = str(args.get("action") or "")
    target = " ".join(str(args.get("target") or "").split())[:80]
    if action.endswith("_click"):
        return f"Clicking {target}" if target else "Clicking"
    return {"screenshot": "Looking at the screen", "type": "Typing",
            "key": f"Pressing {str(args.get('text') or 'a key')[:30]}",
            "scroll": f"Scrolling {str(args.get('scroll_direction') or 'down')[:5]}",
            "mouse_move": "Pointing at something", "left_click_drag": "Dragging",
            "wait": "Waiting for the page",
            "zoom": "Looking closer at the screen"}.get(action, "Using the screen")


def _texts(content) -> list[str]:
    if isinstance(content, str):
        return [content]
    out = []
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict):
                if isinstance(block.get("text"), str):
                    out.append(block["text"])
                elif "content" in block:
                    out.extend(_texts(block["content"]))
    return out


def _number(value):
    """A number with two decimals, or None: never NaN or infinity, which no
    comparison with an approved total can refuse."""
    try:
        number = round(float(value), 2)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def clean_cart(raw) -> dict | None:
    """The cart as the errand reported it. Its words are copied from a shop's
    page, and the ones a person approves become lines of the purchase errand's
    message (`tasks.purchase_message`), so each is one line of plain text
    (`profiles.line`): a product name cannot add a line of its own there."""
    line = profiles.line
    if not isinstance(raw, dict):
        return None
    items = []
    for row in raw.get("items") or []:
        if not isinstance(row, dict) or not line(row.get("name"), 200):
            continue
        items.append({"name": line(row["name"], 200),
                      "quantity": _number(row.get("quantity")) or 1,
                      "price": _number(row.get("price")),
                      "url": page_url(row.get("url"))})
    fees = [{"name": line(f.get("name"), 80) or "fee", "amount": _number(f.get("amount"))}
            for f in raw.get("fees") or [] if isinstance(f, dict)]
    return {"store": line(raw.get("store"), 120),
            "items": items[:200],
            "substitutions": [line(s, 200) for s in raw.get("substitutions") or []][:50],
            "left_out": [line(s, 200) for s in raw.get("left_out") or []][:50],
            "fees": fees[:20],
            "delivery": line(raw.get("delivery"), 200),
            "delivery_date": iso_day(raw.get("delivery_date")),
            "total": _number(raw.get("total")),
            "currency": line(raw.get("currency"), 8),
            "on_review_page": bool(raw.get("on_review_page")),
            "signed_in": raw["signed_in"] if isinstance(raw.get("signed_in"), bool) else None}


def clean_found(raw) -> dict | None:
    """What an errand only found, cleaned like a cart and in its shape, so
    the page and brAIn read it the same way, but from its store, currency
    and items' name, price and address alone: a total, a sign-in or a review
    page in the answer is not read. None when it names no item."""
    if not isinstance(raw, dict):
        return None
    rows = raw.get("items") if isinstance(raw.get("items"), list) else []
    found = clean_cart({"store": raw.get("store"), "currency": raw.get("currency"), "items": [
        {k: row.get(k) for k in ("name", "price", "url")}
        for row in rows if isinstance(row, dict)]})
    return found if found["items"] else None


# The longest product page address kept, counted without its tracking parts;
# a longer one is not kept at all. brAIn's `browser_status` has the same limit.
URL_CHARS = 500
# Longer than any address worth reading.
URL_READ_CHARS = 8000
# Query parameters that say who clicked and from where, or carry the visit's
# own session, by exact name (and every `utm_` one). They never choose the page.
URL_NOISE = frozenset((
    "gclid", "gclsrc", "dclid", "gbraid", "wbraid", "fbclid", "msclkid", "yclid",
    "ttclid", "twclid", "igshid", "mc_cid", "mc_eid", "_ga", "_gl",
    "jsessionid", "phpsessid", "sessionid", "session_id"))
_HOST = re.compile(r"(?:[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?\.)+[a-z][a-z0-9-]*[a-z0-9]")
# Names that only mean something inside a house or on this machine, routers'
# own names, and public names whose DNS answers with a private address.
_HOUSE_NAMES = ("local", "localhost", "localdomain", "lan", "home", "internal",
                "intranet", "private", "corp", "home.arpa", "local.hass.io",
                "fritz.box", "speedport.ip", "easy.box", "routerlogin.net",
                "routerlogin.com", "tplinkwifi.net", "tplinklogin.net", "router.asus.com",
                "nip.io", "sslip.io", "xip.io", "localtest.me", "lvh.me", "vcap.me",
                "lacolhost.com", "traefik.me", "plex.direct")


def public_host(host) -> bool:
    """Whether a host is a name on the public web: never an IP address in any
    spelling a browser accepts (its last part would be a number), a bare
    name, or a name that belongs to the house's own network."""
    try:
        name = str(host or "").encode("idna").decode("ascii").lower()
    except UnicodeError:
        return False
    name = name[:-1] if name.endswith(".") else name
    return len(name) <= 253 and bool(_HOST.fullmatch(name)) \
        and not any(("." + name).endswith("." + own) for own in _HOUSE_NAMES)


def page_url(value) -> str | None:
    """An item's product page address, kept only as a plain http(s) address
    of a public site: the page makes it a link a person opens, and it came
    from a web page, so anything else (another scheme, a user:password@ part,
    a space, a backslash or a control character, a device on the house's own
    network) is dropped, never mended. Only the tracking and session
    parameters are taken off; every other part stays exactly as written."""
    text = value.strip() if isinstance(value, str) else ""
    if not text or len(text) > URL_READ_CHARS \
            or any(c.isspace() or c == "\\" or ord(c) < 32 or ord(c) == 127 for c in text):
        return None
    try:
        parts = urlsplit(text)
        host = parts.hostname
        _ = parts.port      # a port that is not one raises
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or "@" in parts.netloc \
            or not public_host(host):
        return None
    head, mark, fragment = text.partition("#")
    base, asked, query = head.partition("?")
    base = re.sub(r"(?i);jsessionid=[^/;]*", "", base)
    if asked:
        kept = [p for p in query.split("&")
                if (name := p.partition("=")[0].lower()) not in URL_NOISE
                and not name.startswith("utm_")]
        base += "?" + "&".join(kept) if kept else ""
    text = base + mark + fragment
    return text if len(text) <= URL_CHARS else None


def recheck_urls(cart) -> None:
    """Hold a stored cart's addresses to today's `page_url`: one saved by an
    older add-on was checked by an older rule."""
    items = cart.get("items") if isinstance(cart, dict) else None
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and item.get("url"):
            item["url"] = page_url(item["url"])


def iso_day(value) -> str | None:
    """A YYYY-MM-DD day as written, else None."""
    import datetime as dt
    text = str(value or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None
    try:
        return dt.date.fromisoformat(text).isoformat()
    except ValueError:
        return None


# The one shape a delivery promise's day is read from when the cart carries
# no `delivery_date` (a cart stored before it was asked for): a weekday, then a month
# and a day, as shops write it ("Friday, December 18", "Fri, Dec 18th").
# The weekday must agree with the day in the year chosen, so nothing that
# merely looks like a date is taken. Any other wording gives no date.
_MONTHS = ("january", "february", "march", "april", "may", "june", "july",
           "august", "september", "october", "november", "december")
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday",
             "saturday", "sunday")
_DELIVERY_DAY = re.compile(r"\b([a-z]+)\.?,?\s+([a-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b", re.I)


def _named(word: str, names: tuple) -> int | None:
    """The index of a full name or its three-letter short form."""
    word = word.lower()
    for i, name in enumerate(names):
        if word in (name, name[:3]):
            return i
    return None


def delivery_days(text, seen_at) -> list[str]:
    """Every day a delivery promise's text names in the one shape above, as
    YYYY-MM-DD, oldest first and each once, in the year that puts it from a
    week before to four months after the errand saw it."""
    import datetime as dt
    try:
        seen = dt.date.fromtimestamp(float(seen_at))
    except (TypeError, ValueError, OverflowError, OSError):
        return []
    days = set()
    for m in _DELIVERY_DAY.finditer(str(text or "")):
        weekday, month = _named(m.group(1), _WEEKDAYS), _named(m.group(2), _MONTHS)
        if weekday is None or month is None:
            continue
        for year in (seen.year - 1, seen.year, seen.year + 1):
            try:
                day = dt.date(year, month + 1, int(m.group(3)))
            except ValueError:
                continue
            if day.weekday() == weekday and \
                    seen - dt.timedelta(days=7) <= day <= seen + dt.timedelta(days=120):
                days.add(day)
    return [day.isoformat() for day in sorted(days)]


def dated_delivery(cart, seen_at) -> None:
    """Give a cart its `delivery_date` from its delivery text when the
    errand did not report one, as of when it was seen, and
    `delivery_dates_named`, how many days that text names in the shape above:
    the page says "the dates have passed" for more than one."""
    if not isinstance(cart, dict) or not cart.get("delivery"):
        return
    days = delivery_days(cart["delivery"], seen_at)
    cart["delivery_dates_named"] = len(days)
    if days and not iso_day(cart.get("delivery_date")):
        cart["delivery_date"] = days[-1]


def clean_question(raw, fallback: str = "") -> dict:
    """The question a paused errand asks, in a shape the page and brAIn can
    always offer an answer to: a kind it knows, a sentence, and for a choice
    2-4 short options (a confirm is Yes/No)."""
    raw = raw if isinstance(raw, dict) else {}
    text = " ".join(str(raw.get("text") or fallback or "").split())[:600]
    kind = raw.get("kind") if raw.get("kind") in KINDS else "other"
    options = []
    for opt in raw.get("options") or []:
        words = " ".join(str(opt or "").split())[:80]
        if words and words not in options:
            options.append(words)
    if kind == "confirm":
        options = options[:2] if len(options) == 2 else ["Yes", "No"]
    elif kind == "choice":
        options = options[:4]
        if len(options) < 2:
            kind = "other"
            options = []
    else:
        options = []
    out = {"text": text or "It needs a person to look at the live browser.",
           "kind": kind, "options": options, "money": bool(raw.get("money"))}
    box = checkbox(raw.get("checkbox")) if kind == "captcha" else None
    if box:
        out["checkbox"] = box
    return out


def checkbox(raw) -> dict | None:
    """Where a human-check checkbox is, as the errand saw it: [x, y] in its
    latest picture and what it is, or None."""
    if not isinstance(raw, dict):
        return None
    point = raw.get("coordinate")
    target = " ".join(str(raw.get("target") or "").split())[:120]
    if (not isinstance(point, (list, tuple)) or len(point) != 2 or len(target) < 3
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                       and 0 <= v <= 10000 for v in point)):
        return None
    return {"coordinate": [round(point[0]), round(point[1])], "target": target}


def _browsers_in(text: str) -> list[dict] | None:
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    return [r for r in data if isinstance(r, dict) and r.get("deviceId")]


def _wrong_browser(text: str, expect: str | None) -> str | None:
    """Why this tool result says the run is on the wrong browser, or None."""
    low = text.lower()
    if any(sign in low for sign in MANY_BROWSERS_SIGNS) and "is the one" not in low:
        return "Claude Code found several browsers on this Claude account and none chosen."
    if not expect:
        return None
    rows = _browsers_in(text.strip())
    if rows is None:
        return None
    in_use = [r for r in rows if r.get("inUse")]
    if in_use and in_use[0].get("deviceId") != expect:
        name = str(in_use[0].get("name") or "another browser")[:60]
        return f"Claude Code was about to use {name}, not the browser this errand was meant for."
    return None


def _kill(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except OSError:
        proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
        proc.wait(timeout=10)


def run_task(task: dict, cfg: RunConfig, on_progress=None,
             stop: threading.Event | None = None) -> dict:
    """Run one errand to its end. Never raises; always returns an outcome:
    {state, answer, needs_you, error, setup_step, cart, order_placed,
     order_number, session_id, turns, cost_usd, steps}."""
    out = _run(task, cfg, on_progress, stop)
    if out["state"] != "needs_you":
        # The guard's notes on this errand's pages; a continued errand keeps them.
        try:
            (cfg.run_dir / f"task-{task.get('id')}.json").unlink()
        except OSError:
            pass
    return out


def _run(task: dict, cfg: RunConfig, on_progress, stop) -> dict:
    stop = stop or threading.Event()
    def say(line: str, kind: str = "step") -> None:
        """A step it took, or (kind "says") a line of its own commentary."""
        if on_progress is None:
            return
        try:
            on_progress(line, kind)
        except TypeError:   # a caller that takes the line alone
            on_progress(line)

    out = {"state": "failed", "answer": "", "needs_you": "", "question": None, "error": "",
           "setup_step": None, "cart": None, "order_placed": False,
           "order_number": "", "session_id": task.get("resume_session") or "",
           "turns": None, "cost_usd": None, "steps": 0}
    try:
        settings = settings_file(cfg, is_direct(task))
        cfg.cwd.mkdir(parents=True, exist_ok=True)
        state_path = cfg.run_dir / f"task-{task['id']}.json"
        prompt = opening(task)
        proc = subprocess.Popen(command(task, cfg, settings), cwd=cfg.cwd,
                                env=environment(task, cfg, state_path),
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, start_new_session=True)
    except (OSError, KeyError) as exc:
        out.update(error=f"Claude Code could not be started: {exc}", failure="no_start")
        return out
    try:
        proc.stdin.write(prompt.encode())
        proc.stdin.close()
    except OSError:
        pass  # it died at once; its own words are on stderr

    lines: queue.Queue = queue.Queue()
    err_tail: list[str] = []

    def pump_out():
        for raw in iter(proc.stdout.readline, b""):
            lines.put(raw)
        lines.put(None)

    def pump_err():
        for raw in iter(proc.stderr.readline, b""):
            err_tail.append(raw.decode(errors="replace").rstrip()[:400])
            del err_tail[:-40]

    threading.Thread(target=pump_out, daemon=True).start()
    threading.Thread(target=pump_err, daemon=True).start()

    deadline = time.monotonic() + cfg.timeout_s
    result = None
    fatal = None
    dialog = False
    blocked = ""      # the extension is waiting on its own prompt
    wrong = ""        # the run is on a browser nobody chose
    limited = ""      # the CLI said the account's usage ran out (its typed error)
    ended_by = ""
    browser_calls: dict[str, str] = {}
    while True:
        if stop.is_set():
            ended_by = "stop"
            break
        if time.monotonic() > deadline:
            ended_by = "timeout"
            break
        try:
            raw = lines.get(timeout=0.5)
        except queue.Empty:
            continue
        if raw is None:
            break
        try:
            event = json.loads(raw.decode(errors="replace"))
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            out["session_id"] = str(event.get("session_id") or out["session_id"])
            tools = [str(t) for t in event.get("tools") or []]
            servers = ", ".join(f"{s.get('name')}: {s.get('status')}"
                                for s in event.get("mcp_servers") or []
                                if isinstance(s, dict)) or "none"
            if is_direct(task) and not any(t.startswith(DESKTOP_PREFIX) for t in tools):
                fatal = (None, "Claude Code started without the screen tools that "
                               "direct control uses (MCP servers: " + servers +
                               "). Restart BRUH Browser; if it happens again, this "
                               "is a fault in the add-on.")
                ended_by = "fatal"
                break
            if not is_direct(task) and not any(t.startswith(CHROME_PREFIX) for t in tools):
                fatal = (1, "Claude Code started without its Chrome tools, so the "
                            "Chrome integration is off (MCP servers: " + servers +
                            "). It needs a paid Claude plan signed in with /login, "
                            "not an API key: redo step 1, then press Test.")
                ended_by = "fatal"
                break
            say("Starting")
        elif kind == "assistant":
            if event.get("error") == "rate_limit":
                limited = " ".join(_texts((event.get("message") or {}).get("content"))) or "limit"
            for block in (event.get("message") or {}).get("content") or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use":
                    out["steps"] += 1
                    browser_calls[str(block.get("id") or "")] = str(block.get("name") or "")
                    say(describe(str(block.get("name") or ""), block.get("input")))
                elif block.get("type") == "text" and str(block.get("text") or "").strip():
                    say(str(block["text"]).strip().splitlines()[0][:160], "says")
        elif kind == "user":
            for block in (event.get("message") or {}).get("content") or []:
                if not isinstance(block, dict) or block.get("type") != "tool_result":
                    continue
                text = " ".join(_texts(block.get("content")))
                low = text.lower()
                if any(sign in low for sign in DIALOG_SIGNS):
                    dialog = True
                if any(sign in low for sign in EXTENSION_SIGNS):
                    blocked = EXTENSION_SENTENCE
                    ended_by = "blocked"
                    break
                called = browser_calls.get(str(block.get("tool_use_id") or ""), "")
                if called.endswith("list_connected_browsers") or any(
                        sign in low for sign in MANY_BROWSERS_SIGNS):
                    wrong = _wrong_browser(text, task.get("browser_device")) or ""
                    if wrong:
                        ended_by = "wrong_browser"
                        break
                found = diagnose(text) if block.get("is_error") else None
                if found and found[0] in FATAL_STEPS:
                    fatal = found
                    ended_by = "fatal"
                    break
            if ended_by in ("fatal", "blocked", "wrong_browser"):
                break
        elif kind == "result":
            result = event
    if proc.poll() is None:
        if ended_by:
            _kill(proc)
        else:
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                _kill(proc)
    time.sleep(0.05)  # let the stderr pump catch the last lines

    if ended_by == "stop":
        out.update(state="stopped", error="Stopped.")
        return out
    if ended_by == "timeout":
        out["error"] = (f"The errand took longer than {cfg.timeout_s // 60} minutes "
                        "(the task_timeout_minutes option) and was stopped. Ask for "
                        "less at once, or allow more minutes in that option.")
        out["failure"] = "timed_out"
        return out
    if fatal:
        out.update(setup_step=fatal[0], error=fatal[1], failure="setup")
        return out
    if blocked:
        out.update(state="needs_you", needs_you=blocked, setup_step=4,
                   question={"text": blocked, "kind": "extension", "options": [],
                             "money": False})
        return out
    if wrong:
        out.update(state="needs_you", session_id="", needs_you=wrong,
                   question={"text": wrong + " Which browser should this errand use?",
                             "kind": "choice", "options": [], "money": False,
                             "pick_browser": True})
        return out
    if result is None:
        tail = " ".join(err_tail[-6:])
        if limited or LIMIT_RE.search(tail):
            return limit_outcome(out, f"{limited} {tail}")
        found = diagnose(tail)
        if found:
            out.update(setup_step=found[0], error=found[1], failure="setup")
        else:
            out["error"] = (f"Claude Code ended (exit {proc.returncode}) without an "
                            f"answer. Its last words: {tail[-600:] or 'none'}")
            out["failure"] = "no_answer"
        return out

    out["session_id"] = str(result.get("session_id") or out["session_id"])
    out["turns"] = result.get("num_turns")
    out["cost_usd"] = result.get("total_cost_usd")
    subtype = str(result.get("subtype") or "")
    text = str(result.get("result") or "")
    if subtype == "error_max_turns":
        out["error"] = (f"The errand used all {max_turns(task, cfg)} steps (the max_turns "
                        "option) before it finished. It can be continued, or asked "
                        "again with less to do.")
        out["state"] = "needs_you"
        out["needs_you"] = ("It ran out of steps before it finished. Let it carry on, "
                            "or stop it here.")
        out["question"] = {"text": out["needs_you"], "kind": "confirm",
                           "options": ["Carry on", "Stop here"], "money": False,
                           "ran_out": True}
        return out
    if result.get("is_error") or subtype not in ("success", ""):
        if limited or LIMIT_RE.search(text):
            return limit_outcome(out, f"{limited} {text}")
        found = diagnose(text + " " + " ".join(err_tail[-6:]))
        if found:
            out.update(setup_step=found[0], error=found[1], failure="setup")
        else:
            out["error"] = f"The errand failed: {(text or subtype)[:600]}"
            out["failure"] = "run_error"
        return out
    data = result.get("structured_output")
    if limited and not isinstance(data, dict):
        # The CLI said, in its typed field, that the limit ended the run, and
        # it never got to the structured answer: its "result" is that line.
        return limit_outcome(out, f"{limited} {text}")
    if isinstance(data, dict):
        outcome = data.get("outcome") if data.get("outcome") in (
            "done", "needs_you", "failed") else "done"
        out["state"] = outcome
        out["answer"], cut = clip_report(str(data.get("report") or text))
        if cut:
            out["answer_cut"] = cut
        out["needs_you"] = str(data.get("needs_you") or "")[:1000]
        if outcome == "needs_you":
            out["question"] = clean_question(data.get("question"),
                                             out["needs_you"] or out["answer"])
            out["needs_you"] = out["question"]["text"]
        out["cart"] = clean_cart(data.get("cart"))
        dated_delivery(out["cart"], time.time())
        out["found_items"] = clean_found(data.get("found_items"))
        if out["found_items"] and out["cart"] and not out["cart"]["items"]:
            out["cart"] = None      # an empty cart beside findings is no cart
        if outcome == "done":
            out["profile"] = profiles.clean_profile(data.get("profile"))
        out["order_placed"] = bool(data.get("order_placed"))
        if task.get("purchase") and data.get("order_placed") is None:
            out["order_placed"] = None      # not said, which is not "no"
        out["order_number"] = str(data.get("order_number") or "")[:80]
        out["title"] = str(data.get("title") or "")
        out["found"] = str(data.get("found") or "")
        if outcome == "failed":
            out["error"] = out["answer"][:1000] or "The errand could not be done."
            out["failure"] = "reported"
        if outcome == "needs_you" and not out["needs_you"]:
            out["needs_you"] = out["answer"][:1000]
    else:
        # A CLI that ran without the structured answer: the prose is the
        # report, and there is no cart a purchase could be approved against.
        out["state"] = "done"
        if task.get("purchase"):
            out["order_placed"] = None      # not said, which is not "no"
        out["answer"], cut = clip_report(text)
        if cut:
            out["answer_cut"] = cut
    if dialog and out["state"] != "done" and not out["needs_you"]:
        out["state"] = "needs_you"
        out["needs_you"] = ("A dialog on the page is blocking the browser. Close it "
                            "in the live browser below, then press I've done it, carry on.")
        out["question"] = {"text": out["needs_you"], "kind": "dialog", "options": [],
                           "money": False}
    return out
