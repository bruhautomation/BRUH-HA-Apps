"""What the Resident may spend: its jobs by name, the ledger of what each
local day has used, and the tier a run gets while that lasts.

A leaf: `resident` hands these names on, so a caller asks it for them.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
from pathlib import Path

import atomic_write
import model_plan

# ---------------------------------------------------------------------------
# The jobs, by name
# ---------------------------------------------------------------------------
#
# A job name and never a model: `model_plan` owns which tier a job runs at
# and how hard it thinks, and a second answer to that written here is the
# release where the attention loop quietly reaches Opus. The names are the
# ones already in `model_plan.JOBS`; a test pins that, because a job this
# module invents would fall through to the table's `sonnet` default and
# spend the middle tier on a look.
JOB_FIRST_LOOK = "first_look"
JOB_INVESTIGATE = "investigate"
JOB_PLAN = "fix_plan"
JOB_APPLY = "fix_apply"
JOBS = (JOB_FIRST_LOOK, JOB_INVESTIGATE, JOB_PLAN, JOB_APPLY)
# Which of them changed a house. A plan is a read-only run that says what
# it WOULD change, so it is counted under neither "looked" nor "acted" —
# saying "changed" about a sentence is the one claim the feed's foot exists
# not to make.
ACT_JOBS = (JOB_APPLY,)


def tier_for(job: str) -> str:
    """The tier a job runs at, read off `model_plan` rather than restated."""
    return model_plan.JOBS.get(job, ("sonnet",))[0]


# ---------------------------------------------------------------------------
# The budget ledger
# ---------------------------------------------------------------------------

LEDGER_FILE = Path(os.environ.get("BRAIN_RESIDENT_LEDGER_FILE",
                                  "/data/resident-ledger.json"))

# What the thinking dial buys, per local day. The cheap tier is absent
# because it has no ceiling: the whole plan rests on looking being cheap
# enough to do freely, and a look that stops because a counter filled is a
# house nobody is watching for the rest of the day.
#
# Doubled in 2.16 when filed rows began to be looked into BEFORE they are
# shown: an investigation that sets a row aside is a card nobody has to
# read, so the allowance is the difference between brAIn answering what it
# can and handing it over. The usage budget still gates every run.
SONNET_PER_DAY = {"light": 6, "normal": 16, "generous": 32}
# And what may never be reached on a timer past. `fable` shares this
# ceiling and is additionally never allowed unattended at all, which is
# `model_plan.PRESS_ONLY` read from the budget's side.
OPUS_PER_DAY = {"light": 0, "normal": 2, "generous": 4}
# Days kept: what a look comes to is read over a fortnight
# (`Ledger.ordinary`), and today is not over.
LEDGER_DAYS = 15


def _day_key(now: float, tz) -> str:
    """The LOCAL day. A budget whose day turns at midnight UTC gives half
    the world two evenings' worth in one."""
    return dt.datetime.fromtimestamp(now, tz or dt.timezone.utc).date().isoformat()


class Ledger:
    """What the Resident has spent today, per tier, across restarts.

    Held on disk rather than in memory for `schedule_store`'s reason: a
    restart is the first thing anybody does after changing an option, so
    an in-memory count makes "twice a day" mean "twice per restart" — and
    the shape of the mistake is the same one the usage tracker's backoff
    made before `_resume_backoff`.

    **Every way of failing to read reads as nothing spent.** For the cheap
    tier that is exactly right and costs nothing. For the expensive ones
    it costs at most one day's allowance, once, where the other direction
    — an unreadable file read as *spent* — would stop the Resident
    investigating anything, for good, the first time a write was torn, and
    would look from every surface like a quiet house. `curiosity.load`
    makes the same trade for the same reason.
    """

    def __init__(self, path=None, tz=None):
        self.path = Path(path) if path else LEDGER_FILE
        # A zone, or a CALLABLE returning one. The server's ledger is built
        # at import, before anything has read the house's timezone cache —
        # and a zone frozen then is UTC for the life of the process, which
        # is the day this class's own docstring says it does not keep. So
        # the server hands over the reader and the day is asked each time.
        self.tz = tz or dt.timezone.utc

    def _zone(self):
        """The zone the day is kept in. A reader that fails is UTC — the
        same fallback `baselines.house_timezone` takes and says out loud."""
        if callable(self.tz):
            try:
                return self.tz() or dt.timezone.utc
            except Exception:  # noqa: BLE001 — a clock must not fail a run
                return dt.timezone.utc
        return self.tz

    # -- storage ---------------------------------------------------------
    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        days = data.get("days") if isinstance(data, dict) else None
        return {str(k): v for k, v in days.items()
                if isinstance(v, dict)} if isinstance(days, dict) else {}

    def _save(self, days: dict) -> None:
        if len(days) > LEDGER_DAYS:
            days = dict(sorted(days.items())[-LEDGER_DAYS:])
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write.write_json(self.path, {"days": days})

    # -- writing ---------------------------------------------------------
    def record(self, job: str, tokens: int = 0, now: float | None = None,
               tier: str = "", ordinary: bool = False) -> None:
        """Charge one run to today. Never raises: accounting must not be
        able to fail the run it is accounting for — `journal.record`'s
        rule, and this one is read by a budget rather than by a report.

        `tier` is the tier the run actually RAN on, which the server reads
        off the model the engine sent (`model_plan.tier_of`). The job's
        table tier is only the fallback: charging by it let a `generous`
        dial put investigations on Opus against the Sonnet allowance and
        a typed Opus put first looks on Opus against nothing at all.
        ``ordinary`` is a look that had nothing in it but ordinary changes
        (`server._ordinary`)."""
        now = time.time() if now is None else now
        try:
            tier = tier or tier_for(job)
            days = self._load()
            day = days.setdefault(_day_key(now, self._zone()),
                                  {"jobs": {}, "tiers": {}})
            jobs = day.setdefault("jobs", {})
            jobs[job] = int(jobs.get(job) or 0) + 1
            row = day.setdefault("tiers", {}).setdefault(
                tier, {"runs": 0, "tokens": 0})
            row["runs"] = int(row.get("runs") or 0) + 1
            row["tokens"] = int(row.get("tokens") or 0) + max(0, int(tokens))
            if ordinary:
                day["ordinary"] = int(day.get("ordinary") or 0) + 1
            self._save(days)
        except (OSError, TypeError, ValueError):
            # See the class docstring: a ledger that could not be written
            # is one day's allowance, and a ledger that took the run down
            # with it is the feature.
            pass

    def note_card(self, key: str, now: float | None = None) -> None:
        """A card a look at an ordinary change led to, on today's row, by
        the key its answer is settled under. Never raises."""
        try:
            days = self._load()
            day = days.setdefault(_day_key(
                time.time() if now is None else now, self._zone()),
                {"jobs": {}, "tiers": {}})
            day["cards"] = [*(day.get("cards") or ()), str(key)]
            self._save(days)
        except (OSError, TypeError, ValueError):
            pass

    # -- reading ---------------------------------------------------------
    def ordinary(self, right=frozenset(), now: float | None = None) -> dict:
        """What the looks at ordinary changes came to, over the days kept:
        ``{"days", "looks", "cards", "confirmed"}``. ``right`` is the keys
        the household has said were right."""
        today = _day_key(time.time() if now is None else now, self._zone())
        rows = [v for k, v in self._load().items()
                if "ordinary" in v and k <= today]
        cards = {str(key) for r in rows for key in r.get("cards") or ()}
        return {"days": len(rows),
                "looks": sum(int(r.get("ordinary") or 0) for r in rows),
                "cards": len(cards), "confirmed": len(cards & set(right))}

    def investigations_left(self, cap: int, now: float | None = None,
                            ahead: int = 0) -> int:
        """How many ordinary investigations may still start in this quarter
        of the day (`paced_share`)."""
        now = time.time() if now is None else now
        hour = dt.datetime.fromtimestamp(now, self._zone()).hour
        ran = int((self.today(now).get("jobs") or {})
                  .get(JOB_INVESTIGATE) or 0)
        return max(0, paced_share(cap, hour, ahead) - ran)

    def today(self, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        return self._load().get(_day_key(now, self._zone()),
                                {"jobs": {}, "tiers": {}})

    def spent(self, tier: str, now: float | None = None) -> int:
        return int((self.today(now).get("tiers") or {})
                   .get(tier, {}).get("runs") or 0)

    @staticmethod
    def cap(tier: str, thinking: str = model_plan.DEFAULT_THINKING) -> int | None:
        """Runs a tier may make in a day on this dial, or None for no
        ceiling (the cheap tier, which is never counted out)."""
        if thinking not in model_plan.THINKING:
            thinking = model_plan.DEFAULT_THINKING
        if tier == "sonnet":
            return SONNET_PER_DAY[thinking]
        if tier in ("opus", "fable"):
            return OPUS_PER_DAY[thinking]
        return None

    def allows(self, tier: str, thinking: str = model_plan.DEFAULT_THINKING,
               blocked: bool = False, *, pressed: bool = False,
               now: float | None = None,
               reserve: int = 0) -> tuple[bool, str]:
        """`(may it run, why not)` — a sentence rather than a bare bool,
        because both halves of this are read on the diagnostics screen and
        "the budget is spent" and "the account is out" send somebody to
        two different places.

        `blocked` is the usage tracker's own answer about the account's
        real window, and it stops **everything**, the cheap tier included:
        a look that cannot be paid for is not a look. It is the one stop
        a press does not get past either, because a press cannot conjure
        a window that is spent.

        `reserve` is how many of the tier's runs this caller must leave for
        somebody else: a first look on the tier investigations are paid
        from may spend only what they do not need (`look_tier`).
        """
        if blocked:
            return False, ("the account's usage window is spent, so nothing "
                           + "is being run")
        if tier not in model_plan.TIERS:
            return False, f"there is no {tier} tier"
        if thinking not in model_plan.THINKING:
            thinking = model_plan.DEFAULT_THINKING
        if tier == "haiku":
            # Never stopped by the ledger. Looking is the cheap half and
            # the whole plan rests on spending it freely; a counter that
            # can switch it off is a house nobody is watching.
            return True, ""
        if pressed:
            # "Automatic runs pause; asking by hand always runs" — one
            # promise with two halves, and this is the second.
            return True, ""
        if tier == "fable":
            return False, ("the deep review is only ever run by a person's "
                           + "press")
        cap = self.cap(tier, thinking) or 0
        reserve = max(0, min(int(reserve or 0), cap))
        used = self.spent(tier, now)
        if used >= cap - reserve:
            if reserve:
                return False, (f"the {tier} allowance left for looks today is "
                               + f"spent ({used} of {cap - reserve}; the other "
                               + f"{reserve} are kept for investigations)")
            return False, (f"the {tier} allowance for today is spent "
                           + f"({used} of {cap} on the {thinking} thinking "
                           + "setting)")
        return True, ""

    def summary(self, now: float | None = None) -> dict:
        """What the feed's foot says, and what `/api/diagnostics` carries.

        "Looked 96 times, investigated 3, changed nothing" is the line, and
        the third number is deliberately about CHANGES: a plan is a
        read-only run that says what it would do, so counting one as an
        act would make the sentence claim something about somebody's house
        that never happened.
        """
        now = time.time() if now is None else now
        day = self.today(now)
        jobs = day.get("jobs") or {}
        tiers = day.get("tiers") or {}
        return {
            "day": _day_key(now, self._zone()),
            "looked": int(jobs.get(JOB_FIRST_LOOK) or 0),
            "investigated": int(jobs.get(JOB_INVESTIGATE) or 0),
            "acted": sum(int(jobs.get(job) or 0) for job in ACT_JOBS),
            "tokens": {tier: int((row or {}).get("tokens") or 0)
                       for tier, row in tiers.items()},
        }


def paced_share(cap: int, hour: int, ahead: int = 0) -> int:
    """How many of a day's ``cap`` investigations may have run by this hour
    before an ordinary one waits: a quarter of the day at a time, so a noisy
    night cannot spend the afternoon's, and never the last eighth, which is
    kept for what is not paced (`server._pressing`). ``ahead`` lets a kind
    of work run that many quarters early."""
    part = min(4, int(hour) // 6 + 1 + ahead)
    return max(1, min(cap * part // 4, cap - max(1, cap // 8)))


def _or_planned(ledger: "Ledger", job: str, tier: str, thinking: str, *,
                reserve: int = 0, now: float | None = None) -> tuple[str, str]:
    """`(tier, "")` while that tier's allowance lasts, `(the job's planned
    tier, why)` once it is spent, `("", why)` when neither may run.

    The dial and a typed model put a job above its planned tier, and the
    dearer tier's allowance is small on purpose. Spent, it says which model
    does the next run and never that the run is not made: held there, a
    house on the strongest settings got the fewest."""
    ok, why = ledger.allows(tier, thinking, now=now, reserve=reserve)
    if ok:
        return tier, ""
    planned = tier_for(job)
    if tier != planned and ledger.allows(planned, thinking, now=now)[0]:
        return planned, why
    return "", why


def _looks_share(tier: str, thinking: str, investigate_tier: str) -> int:
    """How much of ``tier``'s day a look must leave: half of it, when the
    tier is above the looks' own and investigations may be paid from it (the
    one they start on, or the one they go on at)."""
    if tier == tier_for(JOB_FIRST_LOOK) or tier not in (
            investigate_tier, tier_for(JOB_INVESTIGATE)):
        return 0
    return (Ledger.cap(tier, thinking) or 0) // 2


def look_tier(ledger: "Ledger", tier: str, thinking: str, *,
              investigate_tier: str = "",
              now: float | None = None) -> tuple[str, str]:
    """`(tier the first look runs on, why it is not the one planned)`, or
    `("", why)` when no look may run.

    `tier` is what the dial and a typed model put the look on
    (`model_plan.run_tier`). The look's own tier in the table is the cheap
    one, which the ledger never stops, and the whole plan rests on that:
    a house nobody looks at is not watched. `generous` steps the look up
    to Sonnet, and a look every ten minutes is 144 a day against an
    allowance of 32 — so from early morning the stepped-up look was HELD,
    and nothing looked at the house until midnight. A typed model
    the ledger bounds did the same. Now the stepped-up tier is used while
    its allowance lasts and the look then runs on its planned tier.

    And a look on a tier investigations are paid from spends at most half
    of it (`_looks_share`): a typed Sonnet put both on one allowance, and
    looks every ten minutes spent every investigation's share by breakfast.
    """
    return _or_planned(ledger, JOB_FIRST_LOOK, tier, thinking, now=now,
                       reserve=_looks_share(tier, thinking, investigate_tier))


def investigation_tier(ledger: "Ledger", tier: str, thinking: str, *,
                       now: float | None = None) -> tuple[str, str]:
    """`look_tier` for an investigation: the tier the dial or a typed model
    chose while its allowance lasts, then the planned one. `("", why)` when
    both are spent, and what is left waits for tomorrow (parked)."""
    return _or_planned(ledger, JOB_INVESTIGATE, tier, thinking, now=now)


def investigations_a_day(tier: str, thinking: str, *,
                         looks_on: str = "") -> list[dict]:
    """`[{"tier", "runs"}]`: how many investigations a day holds, by the
    model they run on and in the order they are spent, for ⚙'s model
    picker. `runs` None is no daily limit. ``looks_on`` is the tier looks
    are charged to: the half they may spend is left out."""
    out = []
    for name in dict.fromkeys((tier, tier_for(JOB_INVESTIGATE))):
        runs = Ledger.cap(name, thinking)
        if runs is None:
            return [{"tier": name, "runs": None}]
        if name == looks_on:
            runs = _looks_share(name, thinking, tier) or runs
        if runs:
            out.append({"tier": name, "runs": runs})
    return out
