#!/usr/bin/env python3
"""Where a voice request came from and who asked, as words in the turn.

Home Assistant hands every conversation agent the device and satellite a
request came from, the user who spoke, an `extra_system_prompt` an
automation may have set, and a chat log holding whatever was said before
brAIn was asked — and brAIn's conversation entity threw all of it away. So
"turn off the lights" said to the kitchen satellite had no "here" to
resolve against, a preference stated by voice had no owner, and a
`assist_satellite.start_conversation` flow lost both its question and its
instructions, leaving the person's "yes" to land in a session with no idea
what it was a yes to. The entity resolves those to plain facts (an area, a
floor, a person) and sends them on the request as `context`; this module is
the one place they are turned into words.

**It goes in the TURN, never the system prompt.** The pool pre-warms a
spare worker with a system prompt baked in and hands it to the next new
conversation only when the prompts match — a prompt that named the room
would match no spare, and every satellite command would pay the cold
start the pool exists to avoid. The turn is also where the facts belong:
the speaker and the room are true of this request, not of the agent.

Two readers and one writer of the words: the worker pool imports this
module (a sibling directory in the image and in the repo, the way it
imports `brain_exposed`), and the classic listener runs it as
``brain_voice_context.py preamble < context.json``. One implementation,
because two copies of what a voice turn is told about where it is would be
two answers the day one of them is edited.

Every field is data from another process — a satellite's name, an
automation's prompt, another agent's words — so each is capped and each
is a single line, and the block says in as many words that it is context
rather than something the person said. Never raises: a request whose
context cannot be read is a request with no context, which is every
request before this existed.

Stdlib only.
"""
from __future__ import annotations

import json
import os
import re
import sys

# Caps, in characters. A name is a name; a prompt from an automation may
# carry a paragraph and is worth a little more; a prior turn is one line.
NAME_MAX = 80
PROMPT_MAX = 1000
PRIOR_MAX = 300
PRIOR_TURNS = 6

_SPACE = re.compile(r"\s+")

# Who called, in the word the integration sends as `asked_by`
# (`conversation.asked_by`) and the run's claim on the ledger keeps: a voice
# device, any other Assist pipeline (the dialog, the companion app), a
# signed-in user's own call (a script they ran, a token) or an automation.
# In the first two a person is asking; the others are prompts somebody wrote
# to be sent.
ASKED_BY = ("satellite", "dialog", "user", "automation")
SPOKEN_BY = ("satellite", "dialog")

# What `preamble` and `carry_over` write and `read_back` reads: said once, so
# the two cannot drift.
_CONTEXT_HEAD = ("(Context for this request, from Home Assistant — not words "
                 "the person said:\n- ")
_CARRY_HEAD = ("(About this conversation, from brAIn — not words the person "
               "said:\n- ")
_HERE = ('"Here", "this room" and a room-less request like "turn off the '
         'lights" mean the ')
_NO_AREA = (", which has no area set in Home Assistant, so ask which room if "
            "it matters.")
_NARROWED = (
    "The speaker is not a Home Assistant administrator, so this turn runs at "
    "the voice-assistant level — only what is exposed to Assist — whatever "
    "this agent is set to. If they ask for more, say so plainly.")
_THEIRS = ("A preference they state is theirs: remember it with remember_fact "
           "person=")


def _line(value, cap: int) -> str:
    """One line of somebody else's text, capped, or "" for anything else."""
    if not isinstance(value, str):
        return ""
    text = _SPACE.sub(" ", value).strip()
    if len(text) > cap:
        text = text[: cap - 1].rstrip() + "…"
    return text


def person_id(context) -> str:
    """The speaker's person, as the id a fact's subject takes (`ben` for
    `person.ben`), or "". What the pool files a voice preference under."""
    if not isinstance(context, dict):
        return ""
    value = _line(context.get("person"), NAME_MAX)
    if value.startswith("person."):
        value = value[len("person."):]
    return value if re.fullmatch(r"[a-z0-9_]+", value or "") else ""


def asked_by(context) -> str:
    """Who called, as one of `ASKED_BY`, or "" for a request that did not
    say (an older integration's, or a core that cannot tell)."""
    value = context.get("asked_by") if isinstance(context, dict) else ""
    return value if value in ASKED_BY else ""


def preamble(context) -> str:
    """The block that goes in front of the person's words, or "".

    Empty for a request with no context, so a turn from a caller that sent
    none — `brain.send_prompt`, an older integration — is byte-for-byte the
    turn it always was.
    """
    if not isinstance(context, dict):
        return ""
    lines: list[str] = []

    area = _line(context.get("area"), NAME_MAX)
    floor = _line(context.get("floor"), NAME_MAX)
    device = _line(context.get("device"), NAME_MAX)
    if area:
        where = f"It came from {device} in the {area} area" if device \
            else f"It came from the {area} area"
        if floor:
            where += f" ({floor})"
        lines.append(f"{where}. {_HERE}{area} area.")
    elif device:
        lines.append(f"It came from {device}{_NO_AREA}")

    speaker = _line(context.get("speaker"), NAME_MAX)
    pid = person_id(context)
    if speaker and pid and learning_on():
        lines.append(
            f"The speaker is {speaker} (person.{pid}). {_THEIRS}\"{pid}\".")
    elif speaker and pid:
        lines.append(f"The speaker is {speaker} (person.{pid}).")
    elif speaker:
        lines.append(f"The speaker is {speaker}.")

    narrowed = _line(context.get("narrowed_from"), 16)
    if narrowed:
        lines.append(_NARROWED)

    extra = _line(context.get("extra_system_prompt"), PROMPT_MAX)
    if extra:
        lines.append(
            "The automation that started this conversation gave these "
            f"instructions: \"{extra}\"")

    prior = context.get("prior")
    said = []
    if isinstance(prior, list):
        for item in prior[-PRIOR_TURNS:]:
            if not isinstance(item, dict):
                continue
            role = item.get("role")
            text = _line(item.get("text"), PRIOR_MAX)
            if role in ("user", "assistant") and text:
                who = "The person" if role == "user" else "Home Assistant"
                said.append(f"{who} said: \"{text}\"")
    if said:
        lines.append("Before this request, without you: " + " / ".join(said))

    if not lines:
        return ""
    return _CONTEXT_HEAD + "\n- ".join(lines) + ")\n"


# What a person is told when their request outlasts the wait, in the turn;
# the answer follows (`brain_voice_later`). Not a question, so a satellite
# does not keep its microphone open for one.
LATER_ACK = "I'm on it. This will take a little longer, so I'll tell you when it's done."

# One line per note a turn that ended unusually left for the next one
# (`brain_voice_later`). The session being resumed is a transcript, and one
# that ends in a request nobody answered reads as work to carry on with: a
# short new request got the old job's tools called again. Said in the turn,
# like the rest of what is only true of this request.
CARRY_LINES = {
    "cut_off": (
        'Their earlier request "{asked}" was stopped before it finished, and '
        "part of it may have been done. It is over: do nothing more for it "
        "and do not bring it up, unless what they say now asks you to go on "
        "with it."),
    "working": (
        'Their earlier request "{asked}" is still being worked on, separately. '
        "Do no part of it here; if they ask about it, say it is still being "
        "worked on."),
    "finished": (
        'Their earlier request "{asked}", which was worked on separately, is '
        'done. What came of it, for if they ask: "{answer}"'),
}


def carry_over(notes) -> str:
    """What the next turn of a conversation is told about the ones before
    it, or "" (`brain_voice_later.begin`'s notes). Never raises."""
    lines = []
    for note in notes if isinstance(notes, list) else []:
        said = CARRY_LINES.get(note.get("kind")) if isinstance(note, dict) else None
        asked = _line(note.get("asked"), PRIOR_MAX) if said else ""
        if asked:
            lines.append(said.format(asked=asked,
                                     answer=_line(note.get("answer"), PROMPT_MAX)))
    if not lines:
        return ""
    return _CARRY_HEAD + "\n- ".join(lines) + ")\n"


# ---------------------------------------------------------------------------
# A turn, read back
# ---------------------------------------------------------------------------

def _block(head: str) -> str:
    return rf"(?:{re.escape(head)}[^\n]*(?:\n- [^\n]*)*?\)\n)?"


# What stands in front of a person's words: the time, the notes of the turns
# before, the context, each once at most and in this order. A replayed
# conversation comes before all of it, with "USER: " on either side of it
# (the worker writes it after, the one-shot and the classic listener before).
_FRONT = (r"(?:\(Local time: [^()\n]+\)\n)?" + _block(_CARRY_HEAD)
          + _block(_CONTEXT_HEAD))
_FRONT_RE = re.compile(_FRONT)
_REPLAY = "Previous conversation:\n"
_REPLAYED_RE = re.compile(rf"\n\n({_FRONT})USER: ")
_PLACE_RE = re.compile(
    r"It came from (?:(?P<device>.+) in )?the (?P<room>.+) area(?: \(.+\))?\. "
    + re.escape(_HERE) + r"(?P=room) area\.")
_DEVICE_RE = re.compile(r"It came from (?P<device>.+)" + re.escape(_NO_AREA))
_SPEAKER_RE = re.compile(
    r"The speaker is (?P<speaker>.+?)(?: \(person\.(?P<person>[a-z0-9_]+)\)\."
    rf"(?: {re.escape(_THEIRS)}\"(?P=person)\"\.)?|\.)")


def _split(text: str) -> tuple[str, str]:
    """`(what stands in front of the words, the words)`."""
    end = _FRONT_RE.match(text).end()
    return text[:end], text[end:]


def read_back(message) -> tuple[dict, str]:
    """`({device, room, speaker}, the person's words)` of one voice turn as
    its transcript holds it: what this module wrote in front of the words is
    taken off and read, and only that; the words are never looked into."""
    text = str(message or "")
    front, words = _split(text)
    if text.startswith(_REPLAY):
        turns = [(m.group(1), text[m.end():]) if m.group(1)
                 else _split(text[m.end():]) for m in _REPLAYED_RE.finditer(text)]
        # The one with something in front of it is this turn's: an answer
        # that is replayed may hold a blank line and a "USER: " of its own.
        turns = [t for t in turns if t[0]] or turns
        front, words = turns[-1] if turns else ("", "")
    facts: dict = {}
    at = front.find(_CONTEXT_HEAD)
    lines = front[at + len(_CONTEXT_HEAD):-len(")\n")].split("\n- ") if at >= 0 else []
    for line in lines:
        if line == _NARROWED:
            continue
        for shape in (_PLACE_RE, _DEVICE_RE, _SPEAKER_RE):
            found = shape.fullmatch(line)
            if found:
                facts.update({k: v for k, v in found.groupdict().items()
                              if v and k != "person"})
                break
    return facts, words.strip()


# ---------------------------------------------------------------------------
# The voice system prompt — one copy, for both voice paths
# ---------------------------------------------------------------------------
#
# The worker pool and the classic listener each carried a hand copy of this
# text and the two had drifted (one had the remember_fact line, one did
# not; the memory block was cut on a line in one and mid-character in the
# other). Both build it here now: the pool imports `system_prompt`, the
# classic listener runs `brain_voice_context.py system-prompt < spec.json`.
#
# Identity, tone and verbosity come from exactly ONE source — the agent's
# personality when one is set (with explicit precedence), the default style
# otherwise; the operational block is identity-free either way. Two "You
# are X" statements is what waters a personality down.

PERSONALITY_FRAME = (
    "PERSONALITY — this defines who you are, how you speak, and how verbose "
    "you are. It takes precedence over any tone or style implied by the "
    "instructions below:\n{custom}")

DEFAULT_STYLE = (
    "You are a helpful, efficient Home Assistant voice assistant. Answer in "
    "1-2 short sentences unless the user explicitly asks for detail.")

# What a voice turn is for, in the order a turn needs it. It used to open
# "FULL authorization to control all devices — never ask for permission or
# confirmation", directly above a capability block saying what this agent
# may NOT reach and a protected list that refuses; a refusal then read as a
# failure to work around rather than the household's answer. It also listed
# sixteen tool names the tools already describe, and left out the ones a
# voice turn most often has to go and find.
OPERATIONAL = """You run this home's Home Assistant by voice. Your replies are spoken aloud: say the result in a short sentence a person can hear — no lists, no markdown, no entity ids.
Act on ordinary requests straight away and confirm in a few words; you do not need to ask before turning things on or off, setting a level or running a scene. For anything that deletes, disables or removes something, say what you are doing as you do it.
Something to do once — after a delay, at a time in the next day, or for a while ("in five minutes turn off the lamp", "run the fan for an hour") — is timed_action, which also says what is coming up and cancels it: never a helper, a script or an automation. Something that repeats, or that waits for something to happen, is an automation and never a timer: say so and offer one, through call_service brain.intent (data: sentence) where you may call it, otherwise by asking in the brAIn chat.
When a tool refuses, that is the household's own setting (something they protected, or have not exposed to voice): say so in one sentence and do not try another way.
The past ("how cold did it get last night", "when did the garage open"): get_history for the last few days, get_statistics for longer. The future ("weather tomorrow"): get_weather_forecast — a weather entity's state is only the weather now.
Plans ("what's on tomorrow?", "when is the dentist?"): calendar_events, and calendar_add puts one on. Shopping and to-do lists ("add milk and eggs", "what's on the shopping list?"): todo_lists and todo_edit. For a long list say how many there are and the first few.
{remember}Labels, the Minecraft server, the light show and the 3D printers have their own tools: print_label, minecraft_*, bright_show, bambu_design (make a part; to print it as well, say so in the description and it prints once built — say it is being made, never wait) and bambu_print. The garden's record is BRUH Garden: garden_log_harvest ("log 2 pounds of tomatoes"), garden_log_spray, garden_log_note, and garden_harvests for what was picked. The sous vide and the oven are BRUH Cooking: cooking_status ("is the water ready?", "how long is left?") and cooking_control (start, stop, continue — say the oven waits for Start on its panel). The Twinkly Christmas tree and lights are BRUH Twinkly: twinkly_control (play a look by name, on, off, brightness) and twinkly_design (save a look, play=true to put it on: "a slow warm twinkle" is style twinkle, kelvin 2700, speed 2; any other effect a person describes is written as layers and tried with action preview, which shows on the tree at once and saves nothing — save it when they say keep it); twinkly_status lists the looks. The screens around the house are BRUH Cast: cast_show puts a dashboard on one ("show the cameras in the kitchen" is action show, screen Kitchen, target Cameras; add seconds when they want it for a moment; action home puts its own page back) and cast_status lists the screens and the pages. The household's projects and to-dos are Boxes: boxes_status ("what is overdue?", "how much is left to spend on the yard?") and boxes_edit (add, update, finish, step, undo; "put the fence at 60 percent" is update with progress 60). Shared photo albums copied into the house are BRUH Photos: photos_status, and photos_edit with action sync. Shopping or an errand on a website is BRUH Browser: browser_task builds the cart (it never buys; say it is working on it, and which browser), browser_status says how it went; when it asks a choice or a yes/no that is not about money, read it out and pass the answer with browser_answer; a sign-in or a code is done on BRUH Browser's page; buying is approved in the chat, never by voice. A camera answers only if the household has allowed brAIn to look at it; if it refuses, say so and do not try another camera."""

# The one line that depends on the Learning loop switch: with it off,
# nothing a voice turn hears is filed, and a prompt asking for it would be
# asking the model for a call the household switched off.
REMEMBER_LINE = (
    'When the person states a lasting preference, a correction or a nickname '
    '("actually…", "we call X…", "always/never…"), call remember_fact in the '
    'same turn so it sticks. When they correct a name that reached you wrong '
    '("no, I said Rowan"), call it too, with heard set to the words you were '
    'given and name to the right one.\n')


# ⚙ › Features › Learning loop (panel/features.py) is the authority, read at
# call time so a flip needs no restart; BRAIN_ASSIST_LEARNING is the switch
# as it stood at boot and answers only while the file cannot.
FEATURES_FILE = os.environ.get("BRAIN_FEATURES_FILE",
                               "/config/.brain/features.json")


def learning_on() -> bool:
    """The Learning loop switch: the switches' file once the add-on option
    has been folded into it, run.sh's export otherwise."""
    try:
        with open(FEATURES_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = None
    if isinstance(data, dict) and data.get("learning_from_option") is True \
            and isinstance(data.get("learning_loop"), bool):
        return data["learning_loop"]
    return os.environ.get("BRAIN_ASSIST_LEARNING", "true").lower() != "false"


TIMEZONE_LINE = (
    "The user's timezone is {tz}. Every user message starts with the "
    "current local time — answer times in that local timezone, never UTC.")

# This prompt replaces the CLI's own, which is where a session is told which
# model it is, so without this line a voice turn can only go and look. An
# agent with no model named runs on the account's default, which nothing here
# can name.
MODEL_LINE = ("You run on {model}. Asked which AI or model you are, say that; "
              "never look it up.")
MODEL_UNNAMED = "Claude, on this account's default model"

# The flag file both area-map writers leave beside the cache when the map
# was cut to fit (`AREA_MAP_CUT_FILE`). A map that said "current and
# complete" over a list missing rooms told the model not to search for the
# room it could not see. A file and not a marker line, because the
# exposure filter drops every line that is not `Area: ids`.
AREA_MAP_CUT_NAME = "area_map.cut"

MAP_BLOCK = """

Known areas and their controllable entity_ids ({completeness}):
{area_map}

Act on these entity_ids DIRECTLY with your control_* tools in your FIRST response — never call get_areas or get_all_states to verify an entity that is already listed.
For weather questions, call get_entity_state on a Weather entity above; its outside_now is how warm it is outside here.
For anything not listed above, search with get_all_states (domain and name_filter arguments)."""

NO_MAP_BLOCK = """
For room/area requests (e.g. 'turn off the bedroom lights') call get_areas to resolve the room to entity_ids first.
If unsure of an entity_id, call get_all_states with a domain filter first."""

MEMORY_BLOCK = "\n\nKnown about this household (learned):\n{memory}"


# The names of the house (`brain_voice_names.py`), because speech-to-text
# writes down a word it knows in place of one it does not. In the system
# prompt and not the turn: they are true of every request.
NAMES_MAX = 1500
NAMES_INTRO = (
    "\n\nNames this household uses. Your words come from speech-to-text, "
    "which often writes a name it does not know as something that sounds "
    "like it: when a word in a request makes no sense, take it as the name "
    "here it sounds like.\n")
NAMES_GUESS = (
    "When what you do depends on a name you had to guess, say the name you "
    "took it as in your reply. If two would fit, ask which.")


def names_block(names, area_map: str = "") -> str:
    """The names block, or "" when the house has none to say.

    An alias is said only for an area or an entity in `area_map`, which is
    already cut to what this agent may see. Whole items until NAMES_MAX,
    those a mishearing costs most first. Never raises.
    """
    if not isinstance(names, dict):
        return ""
    rooms = {line.split(":", 1)[0].strip() for line in area_map.splitlines()}
    things = set(re.findall(r"[a-z0-9_]+\.[a-z0-9_]+", area_map))

    def rows(kind: str) -> list:
        held = names.get(kind)
        return held if isinstance(held, list) else []

    def pairs(kind: str) -> list:
        return [r for r in rows(kind) if isinstance(r, list) and len(r) == 2]

    def also(kind: str, seen: set) -> list[str]:
        return [f'{key} is also "' + '", "'.join(map(str, said)) + '"'
                for key, said in pairs(kind)
                if key in seen and isinstance(said, list) and said]

    block, left = "", NAMES_MAX
    for title, items in (
            ("Heard wrong before", [f'"{said}" was {name}'
                                    for said, name in pairs("heard")]),
            ("People", [str(n) for n in rows("people")]),
            ("Apps", [str(n) for n in rows("apps")]),
            ("Rooms", also("areas", rooms)),
            ("Devices", also("entities", things))):
        kept = []
        for item in items:
            if len(item) + 2 > left:
                break
            kept.append(item)
            left -= len(item) + 2
        if kept:
            block += f"{title}: " + "; ".join(kept) + ".\n"
    return NAMES_INTRO + block + NAMES_GUESS if block else ""


def cut_on_line(text: str, limit: int) -> str:
    """At most `limit` bytes of `text`, ending on a whole line.

    A byte cut ends on half a fact — or half a UTF-8 character — and reads
    as a fact it is not.
    """
    data = (text or "").encode("utf-8")
    if len(data) <= limit:
        return text or ""
    cut = data[:limit].decode("utf-8", errors="ignore")
    return cut.rsplit("\n", 1)[0] if "\n" in cut else ""


# The household's own personality for brAIn (⚙ › Personality, the panel's
# `personality.py`), which stands in for DEFAULT_STYLE when an agent has no
# personality of its own. An agent's own still wins: it is the more specific
# choice, made on that agent. Kept short for a spoken reply either way.
HOUSEHOLD_FRAME = (
    "PERSONALITY — the household chose this for brAIn. Keep replies to 1-2 "
    "short spoken sentences unless asked for detail:\n{household}")


def _panel_dir() -> str:
    """Where the panel's modules are: the image's /opt/panel, or the repo's."""
    configured = os.environ.get("BRAIN_PANEL_DIR", "")
    if configured:
        return configured
    here = os.path.dirname(os.path.abspath(__file__))
    sibling = os.path.normpath(os.path.join(here, "..", "panel"))
    return sibling if os.path.isdir(sibling) else "/opt/panel"


def household_personality() -> str:
    """The household's personality as prompt lines, or "" (none set, or the
    panel's reader could not be found). Never raises.

    The panel's `personality` module is the one reader of that file, so it
    is borrowed rather than written down a second time; appended to the END
    of sys.path so it can never shadow a standard-library module.
    """
    path = _panel_dir()
    if path not in sys.path:
        sys.path.append(path)
    try:
        import personality  # noqa: PLC0415 — the panel's, found at call time
        return personality.prompt_block(personality.load(
            os.environ.get("BRAIN_PERSONALITY_FILE") or None))
    except Exception:  # noqa: BLE001 — no reader is no personality
        return ""


def system_prompt(custom: str = "", tz: str = "", area_map: str = "",
                  memory: str = "", capabilities: str = "",
                  partial: bool = False, learning: bool | None = None,
                  household: str | None = None, names=None,
                  model: str = "") -> str:
    """The whole voice system prompt, from its parts. Pure but for the
    `learning` default, which reads the add-on's switch, and the `household`
    default, which reads the household's personality file."""
    custom = (custom or "").strip()
    learning = learning_on() if learning is None else learning
    operational = OPERATIONAL.replace("{remember}", REMEMBER_LINE if learning else "")
    if custom:
        prompt = PERSONALITY_FRAME.format(custom=custom) + "\n\n" + operational
    else:
        household = (household_personality() if household is None
                     else household).strip()
        prompt = (HOUSEHOLD_FRAME.format(household=household) + "\n\n" + operational
                  if household else DEFAULT_STYLE + "\n" + operational)
    model = _line(model, NAME_MAX)
    prompt += "\n" + MODEL_LINE.format(
        model=f"the Claude model {model}" if model and model != "default"
        else MODEL_UNNAMED)
    if tz:
        prompt += "\n" + TIMEZONE_LINE.format(tz=tz)
    area_map = (area_map or "").rstrip()
    if area_map:
        prompt += MAP_BLOCK.format(
            area_map=area_map,
            completeness=("cut to fit — some rooms are not listed, so search "
                          "for one you cannot see" if partial else "complete"))
    else:
        prompt += NO_MAP_BLOCK
    prompt += names_block(names, area_map)
    if (memory or "").strip():
        prompt += MEMORY_BLOCK.format(memory=memory.rstrip())
    return prompt + (capabilities or "")


def _cli(argv: list[str]) -> int:
    """`preamble`: read a context object (or a whole request) on stdin and
    print the block, after what `notes` beside it carry over from the turns
    before. Prints nothing for anything it cannot read.

    `system-prompt`: read {custom, tz, area_map, memory, capabilities,
    partial, names, model} on
    stdin and print the voice system prompt — the classic listener's door
    to the text the pool imports.

    `later`: print what a person is told when the answer will follow.
    """
    verb = argv[0] if argv else ""
    if verb == "later":
        sys.stdout.write(LATER_ACK)
        return 0
    if verb not in ("preamble", "system-prompt"):
        print("usage: brain_voice_context.py later | "
              "preamble|system-prompt < input.json", file=sys.stderr)
        return 2
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return 0 if verb == "preamble" else 1
    if verb == "system-prompt":
        if not isinstance(data, dict):
            return 1
        fields = {k: str(data.get(k) or "") for k in (
            "custom", "tz", "area_map", "memory", "capabilities", "model")}
        cap = data.get("memory_max")
        if isinstance(cap, int) and cap > 0:
            fields["memory"] = cut_on_line(fields["memory"], cap)
        sys.stdout.write(system_prompt(partial=data.get("partial") is True,
                                       names=data.get("names"), **fields))
        return 0
    if isinstance(data, dict):
        sys.stdout.write(carry_over(data.get("notes")))
    if isinstance(data, dict) and isinstance(data.get("context"), dict):
        data = data["context"]
    sys.stdout.write(preamble(data))
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
