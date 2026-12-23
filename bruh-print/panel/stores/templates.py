#!/usr/bin/env python3
"""Saved labels with holes in them.

A template is an ordinary label document whose text carries `{{field}}`
placeholders, plus a declaration of what those fields are. That is the
difference between a designer and the thing people actually use: the
designer is opened once per label *kind*, and after that the job is "sample
the date, print two" — which is one form and one button.

Placeholders are substituted into `text` and `data` props and nowhere
else, and the substitution is plain string replacement with no expression
language. That is a deliberate ceiling: a template that can evaluate is a
template that can be made to evaluate something else by whoever sends the
automation payload, and the value of a label expression language is nearly
zero against that.

Two fields are always available without being declared: `{{date}}` and
`{{time}}`, in the machine's own locale-independent form, because "what was
in the freezer on the 3rd" is most of why anything gets a label at all.
"""
from __future__ import annotations

import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path

import atomic_write

PLACEHOLDER = re.compile(r"\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}")

# Props a placeholder may appear in. Anything else — a font key, a rotation,
# a stroke width — is structure, and a template that can rewrite its own
# structure from an automation payload is a different and much larger thing
# than a label with a name on it.
SUBSTITUTED = ("text", "data")


class UnknownTemplate(KeyError):
    """No template by that id or name. `detail` is what to show."""

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


@dataclass
class Field:
    """One hole in a template, as the form that fills it."""

    key: str
    label: str = ""
    default: str = ""
    hint: str = ""
    multiline: bool = False
    # May be left empty. A line of the label that holds nothing but empty
    # optional fields is left off it, words and all.
    optional: bool = False
    # Filled in with a number of days, and printed as the date that many days
    # from today.
    days: bool = False

    def as_dict(self) -> dict:
        data = asdict(self)
        data["label"] = self.label or self.key.replace("_", " ").title()
        return data


@dataclass
class Template:
    id: str
    name: str
    label: dict
    fields: list[Field] = field(default_factory=list)
    description: str = ""
    icon: str = "mdi:label"
    copies: int = 1
    pinned: bool = False
    created_at: float = 0.0
    updated_at: float = 0.0
    use_count: int = 0
    # The last `number` it printed, so a run of lesson numbers picks up
    # where the last one ended instead of at the number it was saved with.
    # History answers while it holds a print of the template
    # (`Panel.last_number`); this is the answer once it no longer does.
    last_number: str = ""

    def as_dict(self) -> dict:
        data = asdict(self)
        data["fields"] = [f.as_dict() for f in self.form()[1]]
        data["stock"] = self.label.get("stock", "")
        return data

    def form(self) -> tuple[dict, list[Field]]:
        """The label to fill and the fields that fill it.

        A template saved with no fields of its own whose text holds ONE
        number — `Lesson 16`, `Freezer drawer 2` — takes that number as a
        field called `number`, defaulting to the number it was saved with
        (#784). Without it the only way to print lesson 29 was to open the
        designer, and a caller asking for it got lesson 16 and no word. Read
        off the label every time and never written back: the saved template
        is somebody's, and this is how it is filled, not what it is.
        """
        numbered = number_hole(self.label)
        if numbered is None or self.fields:
            return self.label, self.fields
        label, value = numbered
        return label, [Field(key=NUMBER_FIELD, label="Number", default=value,
                             hint=f"Prints {value} unless you give another.")]

    def number_in(self, label: dict) -> str:
        """The number this template put into a label it filled, or "".

        Read back through the template's own form: every box where the form
        has a `{{number}}` hole is matched, box for box, against the same box
        of the filled label, and the number is what stands in the hole. A
        label of a different shape, or boxes that disagree, answer nothing.
        It is how a print made before History kept the number still says
        where a run ended (#2067).
        """
        form, _ = self.form()
        mine = form.get("elements") or []
        theirs = label.get("elements") or []
        if not mine or len(mine) != len(theirs):
            return ""
        found: set[str] = set()
        for ours, filled in zip(mine, theirs):
            for key in SUBSTITUTED:
                text = str((ours.get("props") or {}).get(key, "") or "")
                parts = PLACEHOLDER.split(text)
                if NUMBER_FIELD not in parts[1::2]:
                    continue
                pattern, seen = "", False
                for i, part in enumerate(parts):
                    if i % 2 == 0:
                        pattern += re.escape(part)
                    elif part != NUMBER_FIELD:
                        pattern += ".*?"
                    else:
                        pattern += "(?P=n)" if seen else r"(?P<n>\d+)"
                        seen = True
                got = re.fullmatch(pattern, str(
                    (filled.get("props") or {}).get(key, "") or ""), re.S)
                if got is None:
                    return ""
                found.add(got.group("n"))
        return found.pop() if len(found) == 1 else ""

    def has_own_words(self) -> bool:
        """Whether its label says anything besides what is filled in: a
        letter or digit in a text or code outside every `{{…}}` hole."""
        form, _ = self.form()
        return any(
            re.search(r"\w", PLACEHOLDER.sub(
                "", str((e.get("props") or {}).get(key, "") or "")))
            for e in form.get("elements") or [] for key in SUBSTITUTED)

    def unknown(self, values: dict) -> list[str]:
        """Fields a caller sent that this template has nowhere to put."""
        known = {f.key for f in self.form()[1]} | set(builtin_now())
        return [str(k) for k in values or {} if str(k) not in known]


def days_from_today(value) -> str | None:
    """The date `value` days from today, written the way `{{date}}` is, or
    None when `value` is not a whole number of days."""
    found = re.fullmatch(r"([0-9]{1,4})(?:\.0*)?", str(value).strip())
    if found is None:
        return None
    return (date.today() + timedelta(days=int(found.group(1)))).isoformat()


def food_template() -> Template:
    """The template BRUH Print comes with: what it is, its weight, today's
    date and a use-by date.

    Its label names no stock, so it prints on whichever label typed text
    prints on, filling it (`Panel.on_paper`).
    """
    return Template(
        id="", name="Food", icon="mdi:food",
        description="Name, weight, today's date and a use-by date",
        label={"stock": "", "elements": [{"type": "text", "props": {
            "text": "{{name}}\n{{weight}}\n{{date}}\n"
                    "Use by {{use_by_days}}"}}]},
        fields=[
            Field(key="name", label="Name"),
            Field(key="weight", label="Weight (optional)", optional=True),
            Field(key="use_by_days", label="Days until use by (optional)",
                  optional=True, days=True),
        ])


def builtin_now() -> dict[str, str]:
    """The fields every template gets for free."""
    return {
        "date": time.strftime("%Y-%m-%d"),
        "time": time.strftime("%H:%M"),
        "datetime": time.strftime("%Y-%m-%d %H:%M"),
    }


NUMBER = re.compile(r"\d+")
NUMBER_FIELD = "number"


def number_hole(label: dict) -> tuple[dict, str] | None:
    """The label with its one number made a `{{number}}` hole, and the number.

    None unless every run of digits in its `text` and `data` is the same
    number — `Lesson 16`, or `Drawer 2` beside a QR code of `2` — and it has
    no placeholders of its own. Two different numbers (`Box 3 of 12`) are
    not guessed between: which one somebody means is not on the label.
    """
    found: set[str] = set()
    for element in label.get("elements") or []:
        props = element.get("props") or {}
        for key in SUBSTITUTED:
            text = str(props.get(key, "") or "")
            if PLACEHOLDER.search(text):
                return None
            found.update(NUMBER.findall(text))
    if len(found) != 1:
        return None
    (value,) = found
    hole = "{{" + NUMBER_FIELD + "}}"
    filled = {**label, "elements": []}
    for element in label.get("elements") or []:
        copy = {**element, "props": dict(element.get("props") or {})}
        for key in SUBSTITUTED:
            if key in copy["props"]:
                copy["props"][key] = NUMBER.sub(hole, str(copy["props"][key] or ""))
        filled["elements"].append(copy)
    return filled, value


def placeholders(label: dict) -> list[str]:
    """Every field a label document asks for, in the order it asks.

    Order matters because it is the order of the form, and a form whose
    boxes are in a different order from the label is a form people fill in
    wrong. Sorting alphabetically was the first cut and it put "date" above
    "contents" on every template.
    """
    seen: list[str] = []
    for element in label.get("elements") or []:
        props = element.get("props") or {}
        for key in SUBSTITUTED:
            for match in PLACEHOLDER.finditer(str(props.get(key, "") or "")):
                name = match.group(1)
                if name not in seen:
                    seen.append(name)
    return seen


def apply_fields(label: dict, values: dict,
                 optional: frozenset[str] = frozenset()) -> tuple[dict, list[str]]:
    """Fill a template in. Returns the label and any field left empty.

    An empty field named in `optional` is not one of them, and a line made of
    nothing but those is left off the label: `Use by {{use_by_days}}` with no
    days given is no line at all.

    An unfilled placeholder becomes an empty string rather than staying as
    `{{sample_id}}` on the label — a label that prints its own template
    syntax is worse than one with a gap, because the gap is obvious and the
    braces look deliberate. The names are returned so the caller can say
    which ones were blank; whether that is a refusal or a note is the
    caller's call, and it differs (the panel warns, an automation refuses).

    A value may ask for the date itself. Home Assistant renders no templates
    in a card's own settings, so `date: "{{date}}"` on a card button arrives
    here as those words, and they used to be printed.
    """
    now = builtin_now()

    def dated(value) -> str:
        return PLACEHOLDER.sub(
            lambda match: now.get(match.group(1), match.group(0)), str(value))

    merged = {**now, **{str(k): dated(v) for k, v in (values or {}).items()}}
    missing: list[str] = []
    left_out = {name for name in optional if not merged.get(name, "").strip()}

    def printed(line: str) -> bool:
        holes = PLACEHOLDER.findall(line)
        return not holes or not left_out.issuperset(holes)

    def substitute(text: str) -> str:
        def replace(match: re.Match) -> str:
            name = match.group(1)
            if name in left_out:
                return ""
            if name not in merged or merged[name] == "":
                if name not in missing:
                    missing.append(name)
                return ""
            return merged[name]
        if left_out:
            text = "\n".join(filter(printed, text.split("\n")))
        return PLACEHOLDER.sub(replace, text)

    filled = {**label, "elements": []}
    for element in label.get("elements") or []:
        copy = {**element, "props": dict(element.get("props") or {})}
        for key in SUBSTITUTED:
            if key in copy["props"]:
                copy["props"][key] = substitute(str(copy["props"][key] or ""))
        filled["elements"].append(copy)
    return filled, missing


@dataclass
class TemplateStore:
    path: Path
    _items: dict[str, Template] = field(default_factory=dict)
    # Whether the template BRUH Print comes with has been put in.
    _food_added: bool = False

    def __post_init__(self) -> None:
        self.load()

    def load(self) -> None:
        raw = atomic_write.read_json(self.path, {}) or {}
        self._items = {}
        self._food_added = bool(raw.get("food_added", False))
        for item in raw.get("templates", []):
            try:
                fields = [Field(**f) for f in item.get("fields", [])]
            except TypeError:
                fields = []
            known = {k: v for k, v in item.items()
                     if k in Template.__dataclass_fields__ and k != "fields"}
            try:
                template = Template(fields=fields, **known)
            except TypeError:
                continue
            self._items[template.id] = template

    def save(self) -> None:
        # The fields as saved, never `form()`'s: a number read off the label
        # is how it is filled, and writing it back would make it the
        # template's own field the next time it loads.
        atomic_write.write_json(self.path, {
            "templates": [
                {**t.as_dict(), "fields": [asdict(f) for f in t.fields]}
                for t in self._items.values()],
            "food_added": self._food_added})

    def add_food(self) -> None:
        """Put in the Food template, once.

        The file remembers that it was, so one somebody deletes stays
        deleted, and a template already called Food is theirs and is left
        alone. A file that is there and cannot be read is not written over.
        """
        if self._food_added or (
                self.path.exists() and atomic_write.read_json(self.path) is None):
            return
        self._food_added = True
        food = food_template()
        if self.by_name(food.name) is None:
            self.put(food)
        else:
            self.save()

    def all(self) -> list[Template]:
        """Pinned first, then most-used, then newest.

        Most-used rather than most-recent because a label people print
        fifty times a week should not be pushed down the list by one they
        made yesterday and will never open again.
        """
        return sorted(
            self._items.values(),
            key=lambda t: (not t.pinned, -t.use_count, -t.updated_at))

    def get(self, template_id: str) -> Template | None:
        return self._items.get(template_id)

    def by_name(self, name: str) -> Template | None:
        """Case-insensitive lookup — the name is what an automation types."""
        wanted = (name or "").strip().casefold()
        return next((t for t in self._items.values()
                     if t.name.casefold() == wanted), None)

    def resolve(self, ref: str) -> Template:
        found = self.get(ref) or self.by_name(ref)
        if found is None:
            names = ", ".join(f'"{t.name}"' for t in self.all()[:8])
            raise UnknownTemplate(
                f"No template called {ref!r}. Saved templates: "
                f"{names or 'none yet'}.")
        return found

    def put(self, template: Template) -> Template:
        now = time.time()
        if not template.id:
            template.id = uuid.uuid4().hex[:12]
        existing = self._items.get(template.id)
        template.created_at = existing.created_at if existing else now
        template.use_count = existing.use_count if existing else 0
        template.last_number = existing.last_number if existing else ""
        template.updated_at = now
        self._items[template.id] = template
        self.save()
        return template

    def used(self, template_id: str) -> None:
        """Count a print of this template."""
        template = self._items.get(template_id)
        if template is None:
            return
        template.use_count += 1
        self.save()

    def keep_number(self, template_id: str, number: str) -> None:
        """Keep where this template's numbered run ended, for when History
        no longer holds its prints. Written by `Panel.record` alone."""
        template = self._items.get(template_id)
        number = str(number or "").strip()
        if (template is None or not re.fullmatch(r"[0-9]+", number)
                or template.last_number == number):
            return
        template.last_number = number
        self.save()

    def remove(self, template_id: str) -> bool:
        if self._items.pop(template_id, None) is None:
            return False
        self.save()
        return True
