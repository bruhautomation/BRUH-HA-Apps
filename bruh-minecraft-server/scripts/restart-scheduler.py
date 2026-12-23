#!/usr/bin/env python3
"""Restart the Minecraft server on the `auto_restart_schedule` option.

The schedule is a five-field cron expression (minute hour day-of-month month
day-of-week, e.g. "0 4 * * *" for 4 AM every day), read in the add-on's
local time. "HH:MM" is accepted as a daily time too. Blank means no
scheduled restart, and run.sh does not start this script at all.

A restart is the panel's Restart: players are warned in chat a minute and
ten seconds before, then the world is saved and the server is stopped over
RCON, with the `restart_requested` flag written first so run.sh's loop
relaunches it even when `auto_restart_on_crash` is off.

    restart-scheduler.py            run forever
    restart-scheduler.py --next ["0 4 * * *"]
                                    print the next five restart times and exit
"""
from __future__ import annotations

import datetime as dt
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rcon_client import Rcon, save_and_stop  # noqa: E402

PANEL_STATE = Path(os.environ.get("MC_PANEL_STATE", "/data/panel"))
RCON_HOST = "127.0.0.1"
RCON_PORT = int(os.environ.get("RCON_PORT", "25575"))

# (seconds before the restart, what players read)
WARNINGS = ((60, "Server restarting in 1 minute (scheduled restart)."),
            (10, "Server restarting in 10 seconds."))

_FIELDS = (("minute", 0, 59), ("hour", 0, 23), ("day of month", 1, 31),
           ("month", 1, 12), ("day of week", 0, 7))


def log(msg: str) -> None:
    print(f"[restart-scheduler] {msg}", flush=True)


def _parse_field(text: str, name: str, lo: int, hi: int) -> set[int]:
    values: set[int] = set()
    for part in text.split(","):
        step = 1
        if "/" in part:
            part, step_text = part.split("/", 1)
            if not step_text.isdigit() or int(step_text) < 1:
                raise ValueError(f"bad step in the {name} field: '{text}'")
            step = int(step_text)
        if part == "*":
            start, end = lo, hi
        elif "-" in part:
            a, b = part.split("-", 1)
            if not (a.isdigit() and b.isdigit()):
                raise ValueError(f"bad range in the {name} field: '{text}'")
            start, end = int(a), int(b)
        elif part.isdigit():
            start = int(part)
            end = hi if step > 1 else start
        else:
            raise ValueError(f"'{text}' is not a valid {name} field")
        if start < lo or end > hi or start > end:
            raise ValueError(f"the {name} field '{text}' is outside {lo}-{hi}")
        values.update(range(start, end + 1, step))
    return values


class Schedule:
    def __init__(self, text: str) -> None:
        text = " ".join(text.split())
        parts = text.split(" ")
        if len(parts) == 1 and ":" in text:
            hh, _, mm = text.partition(":")
            if not (hh.isdigit() and mm.isdigit()):
                raise ValueError(f"'{text}' is not a time (HH:MM) or a cron expression")
            parts = [str(int(mm)), str(int(hh)), "*", "*", "*"]
        if len(parts) != 5:
            raise ValueError(
                f"'{text}' is not a cron expression: it needs five fields "
                "(minute hour day-of-month month day-of-week), e.g. '0 4 * * *'")
        sets = [_parse_field(p, n, lo, hi) for p, (n, lo, hi) in zip(parts, _FIELDS)]
        self.minutes, self.hours, self.doms, self.months, dows = sets
        self.dows = {d % 7 for d in dows}  # 7 is Sunday too
        # Cron's rule: when both day fields are restricted, either may match.
        self.dom_any = parts[2] == "*"
        self.dow_any = parts[4] == "*"

    def matches(self, t: dt.datetime) -> bool:
        if t.minute not in self.minutes or t.hour not in self.hours or t.month not in self.months:
            return False
        dom_ok = t.day in self.doms
        dow_ok = (t.isoweekday() % 7) in self.dows
        if self.dom_any or self.dow_any:
            return dom_ok and dow_ok
        return dom_ok or dow_ok

    def next_after(self, now: dt.datetime) -> dt.datetime | None:
        t = now.replace(second=0, microsecond=0) + dt.timedelta(minutes=1)
        for _ in range(366 * 24 * 60 * 4):  # four years covers Feb 29
            if self.matches(t):
                return t
            t += dt.timedelta(minutes=1)
        return None


def _password() -> str:
    secret = PANEL_STATE / "rcon.secret"
    if secret.is_file():
        return secret.read_text().strip()
    return os.environ.get("RCON_PASSWORD", "")


def rcon(command: str) -> str:
    with Rcon(RCON_HOST, _password(), port=RCON_PORT, timeout=10) as conn:
        return conn.command(command)


def sleep_until(when: dt.datetime) -> None:
    while True:
        left = (when - dt.datetime.now()).total_seconds()
        if left <= 0:
            return
        time.sleep(min(left, 300))


def restart() -> None:
    flag = PANEL_STATE / "restart_requested"
    flag.write_text("scheduled")
    try:
        save_and_stop(RCON_HOST, _password(), RCON_PORT)
    except Exception as exc:  # noqa: BLE001
        flag.unlink(missing_ok=True)
        log(f"scheduled restart skipped: the server did not answer ({exc})")
        return
    log("scheduled restart: server saved and stopped; run.sh relaunches it")


def main() -> int:
    show_next = sys.argv[1:2] == ["--next"]
    text = os.environ.get("AUTO_RESTART_SCHEDULE", "").strip()
    if show_next and len(sys.argv) > 2:
        text = sys.argv[2].strip()
    if not text:
        log("no schedule set")
        return 0
    try:
        schedule = Schedule(text)
    except ValueError as exc:
        log(f"auto_restart_schedule ignored: {exc}")
        return 1

    if show_next:
        t = dt.datetime.now()
        for _ in range(5):
            t = schedule.next_after(t)
            if t is None:
                break
            print(t.strftime("%Y-%m-%d %H:%M %a"))
        return 0

    zone = time.strftime("%Z") or "local time"
    while True:
        when = schedule.next_after(dt.datetime.now())
        if when is None:
            log(f"'{text}' never comes round; no scheduled restarts")
            return 1
        log(f"next scheduled restart {when:%Y-%m-%d %H:%M} ({zone})")
        for before, message in WARNINGS:
            at = when - dt.timedelta(seconds=before)
            if at <= dt.datetime.now():
                continue
            sleep_until(at)
            try:
                rcon(f"say {message}")
            except Exception:  # noqa: BLE001 — the server may be down; restart() says so
                pass
        sleep_until(when)
        restart()
        # Never fire twice for one minute, and let the server come back first.
        time.sleep(90)


if __name__ == "__main__":
    sys.exit(main())
