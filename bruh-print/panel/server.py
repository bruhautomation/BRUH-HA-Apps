#!/usr/bin/env python3
"""BRUH Print — the ingress panel.

    GET  /api/health                 liveness, polled by the Supervisor watchdog
    GET  /api/state                  everything the UI opens with, in one call
    GET  /api/printers               what is on the USB bus right now
    POST /api/printer/select         remember which one is the default
    GET  /api/printer/status         ask the printer how it is
    POST /api/printer/calibrate      print the two calibration labels
    POST /api/printer/check          print the frame that proves the answer
    POST /api/printer/feed           feed the last label out to the tear bar
    GET  /api/stocks                 the label catalog
    POST /api/stock                  add or correct a stock
    POST /api/stock/{id}/swap        the two dimensions, exchanged
    POST /api/stock/{id}/calibration four coordinates -> what this roll does
    DEL  /api/stock/{id}/calibration forget them and print as shipped
    DEL  /api/stock/{id}             delete a custom stock / hide a built-in
    POST /api/roll/{side}            say what is in a bay
    DEL  /api/roll/{side}            say a bay is empty
    POST /api/preview                a label document -> a PNG of the label
    POST /api/print                  a label document -> a printed label
    POST /api/quick                  a word -> a label, fitted, previewed or printed
    GET  /api/templates              saved labels with holes in them
    POST /api/template               save one
    DEL  /api/template/{id}          delete one
    POST /api/template/{id}/preview  fill it in and draw it
    POST /api/template/{id}/print    fill it in and print it
    GET  /api/history                what was printed
    POST /api/history/{id}/reprint   print exactly that again
    GET  /api/font/{key}/sample.png  what that font looks like, drawn by the renderer

Two rules shape the whole file.

**A print is refused when it cannot be right, and never when it merely might
not be.** The one refusal is a stock/roll mismatch — sending a 2.25"-wide
raster to a 0.56" roll prints across the liner, and a run of fifty does it
fifty times. Everything else that could be wrong (a barcode that will not
fit, a fixed font size that clips, an element type a release retired) comes
back as a *note* beside a label that still prints, because a label with one
element missing is usually still the label somebody wanted and a refusal is
always a person unable to work.

**Rendering never runs on the event loop.** Pillow is CPU-bound and a 4"
label supersampled 4× is tens of milliseconds; on a Pi with the Lovelace card
polling, doing that inline is a panel that stutters. Every render and every
USB write goes through `asyncio.to_thread`.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import os
import re
import sys
import time
from pathlib import Path

from aiohttp import web
from aiohttp.abc import AbstractAccessLogger

PANEL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PANEL_DIR))

import atomic_write  # noqa: E402
import calibration  # noqa: E402
import history_rows  # noqa: E402
from dymo import printers as dymo_printers  # noqa: E402
from dymo import protocol, usb_link  # noqa: E402
from ingress_guard import ingress_guard  # noqa: E402
from render import fonts, image as render_image, quick  # noqa: E402
from render import label as label_doc  # noqa: E402
from stores import history, loaded, settings, stock as stock_store  # noqa: E402
from stores import templates as template_store  # noqa: E402

# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------
DATA = Path(os.environ.get("BRUH_PRINT_DATA", "/data"))
SHARED = Path(os.environ.get("BRUH_PRINT_SHARED", "/config/.bruh_print"))

BIND_HOST = "0.0.0.0"  # noqa: S104 - the apps' network, not the LAN; see `GUARD`
DEFAULT_PORT = 8097

# The largest body the panel will read. Everything it accepts is now a JSON
# label document — a few hundred boxes of millimetres and words — so this is
# generous rather than tight, and it is a named number rather than aiohttp's
# 1 MB default because a limit nobody chose is a limit nobody can explain the
# day a template with sixty fields is refused. It was 9 MB while an image
# upload rode the same route; nothing uploads a file any more.
MAX_BODY_BYTES = 2 * 1024 * 1024

# When a roll's count says it is running low: a tenth of a full roll, and
# never fewer than twenty labels (a stock with no roll size has only this).
LOW_SHARE = 0.1
LOW_FLOOR = 20

log = logging.getLogger("bruh_print.panel")

# A typed key rather than the string "panel": aiohttp warns about bare
# string keys because two components can collide on one, and the app here
# is shared with whatever middleware gets added later.
PANEL_KEY: web.AppKey["Panel"] = web.AppKey("panel")


class PrintRefused(web.HTTPConflict):
    """A job we will not send, with the sentence saying why.

    409 rather than 400: the request is well-formed and would be accepted on
    a different day — the roll is what is wrong, not the label. The bridge
    reads the body's `error` and hands it to the automation trace, so the
    status code is only ever the envelope.
    """

    def __init__(self, message: str, **extra):
        super().__init__(
            text=json.dumps({"ok": False, "error": message, **extra}),
            content_type="application/json")


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------
class Panel:
    """Everything the panel owns, constructed once."""

    def __init__(self, data: Path = DATA):
        self.data = data
        self.stocks = stock_store.StockStore(data / "stocks.json")
        self.rolls = loaded.LoadedStore(data / "rolls.json")
        self.templates = template_store.TemplateStore(data / "templates.json")
        self.history = history.HistoryStore(data / "history.json")
        self.settings = settings.SettingsStore(data / "settings.json")
        self.started = time.time()
        # Discovery is a USB bus walk and the UI asks for state on every tab
        # change, so it is cached for a couple of seconds. Long enough that a
        # click storm costs one walk; short enough that plugging a printer in
        # and looking at the panel shows it.
        self._printers: list[dymo_printers.Discovered] = []
        self._printers_at = 0.0
        self._mirrored: dict | None = None
        self._printers_error = ""
        # Where each bay's paper is sitting: at the tear bar, or still
        # inside the printer. See `at_tear_off`.
        self._at_tear: dict[str, bool] = {}

    # -- what the paper did last -------------------------------------------
    def _tear_key(self, side: str) -> str:
        printer = self.chosen()
        return f"{printer.key if printer else ''}|{side}"

    def at_tear_off(self, side: str) -> bool:
        """Is this bay's paper parked at the tear bar?

        The manual: an `ESC E` "places the next label beyond the starting
        print position. Therefore, a reverse-feed will be automatically
        invoked when printing on the next label." On a printer that does not
        make that reverse feed, the first label of the next job starts late
        by a fixed amount and every label after it does not
        (`Calibration.after_tear_mm`) — so whether the paper is there is a
        fact the print path has to hold, and there is nothing on a
        LabelWriter to ask.

        It is in memory rather than on disk because it is a fact about paper,
        and paper is what somebody changes while the add-on is stopped.
        Unknown reads as **true**: a printer nobody is using has almost
        always just had a label torn off it, and the two ways of being wrong
        are not the same size — charging a band that is not there leaves a
        few blank millimetres at the top of one label, while not charging one
        that is loses ink off it.
        """
        return self._at_tear.get(self._tear_key(side), True)

    def record_ending(self, side: str, ending: str) -> None:
        """What the job that just went out left the paper doing."""
        self._at_tear[self._tear_key(side)] = ending == "tear"

    # -- printers ----------------------------------------------------------
    def discover(self, *, force: bool = False) -> list[dymo_printers.Discovered]:
        if not force and time.time() - self._printers_at < 2.0:
            return self._printers
        try:
            self._printers = usb_link.discover()
            self._printers_error = ""
        except usb_link.UsbUnavailable as exc:
            self._printers = []
            self._printers_error = str(exc)
        except OSError as exc:
            self._printers = []
            # An OSError from the bus walk is the one place a message this
            # codebase did not write is shown, and it earns it: the errno
            # text ("Permission denied", "No such device") IS the diagnostic,
            # and there is nothing else to say. Clamped, because the panel
            # renders it on a card.
            self._printers_error = (
                f"The USB bus could not be read: {exc}"[:200])
        self._printers_at = time.time()
        return self._printers

    def chosen(self) -> dymo_printers.Discovered | None:
        """The printer a job will go to, which is not always the saved one.

        A saved default that is not plugged in falls through to whatever IS,
        rather than failing — one printer in the house is the overwhelming
        case, and refusing to print because the USB address changed after a
        reboot would be the panel enforcing bookkeeping. The *print* path
        still passes the saved key down to usb_link when there is more than
        one candidate, which is where being specific actually matters.
        """
        found = self.discover()
        if not found:
            return None
        wanted = self.settings.get("printer", "")
        if wanted:
            match = next((p for p in found if p.key == wanted), None)
            if match is not None:
                return match
            if len(found) > 1:
                return None
        return found[0]

    def printer_key(self) -> str | None:
        """The key to hand usb_link, or None for "the only one there".

        None when a single printer is attached, even if a different one is
        saved: pinning a key that is not present turns "print" into "the
        saved printer is not plugged in", and the person can see there is
        one printer and one panel.
        """
        found = self.discover()
        if len(found) <= 1:
            return None
        return self.settings.get("printer", "") or None

    # -- rolls -------------------------------------------------------------
    def bays(self) -> list[loaded.Roll]:
        """The rolls the printer in use has.

        A one-roll printer is its left bay. What was said about a right one,
        before that printer was plugged in or on the Twin Turbo it replaced,
        is kept for the day there is a second roll again and decides nothing
        until then: the panel does not show that bay, so nobody could clear
        it, and a label for it went onto whatever the one roll holds.
        """
        rolls = self.rolls.all()
        printer = self.chosen()
        return rolls if printer is None or printer.model.twin else rolls[:1]

    def side_for(self, stock_id: str) -> str | None:
        """Which bay of the printer in use holds this stock, if any.

        Left wins a tie. Somebody who has loaded the same stock in both bays
        does not care which one prints, and picking deterministically is
        what makes a second copy land on the same roll as the first.
        """
        return next((r.side for r in self.bays() if r.stock == stock_id), None)

    def quick_stock(self) -> str:
        """The stock a print with no stock named lands on.

        The configured default, unless the printer says otherwise: when the
        rolls hold exactly one stock and it is not the default, that is the
        label in the printer, and a "just print Chili" that refused because
        a setting named a roll nobody loaded was a refusal about the
        setting, not about the label. The default still wins whenever it IS
        loaded, and when nothing is recorded nothing has changed.
        """
        default = str(self.settings.get("default_stock") or "")
        held = sorted({r.stock for r in self.bays() if r.stock})
        if default in held or len(held) != 1:
            return default
        return held[0]

    def on_paper(self, label: dict) -> dict:
        """A template's label with the stock it prints on.

        One that names no stock (`templates.food_template`) prints where
        typed text does, and its text fills that label the way a typed word
        does, so one template fits every roll. When the label chosen for text
        is in neither roll that is the left roll's, as the Quick tab and the
        card show it.
        """
        if label.get("stock"):
            return label
        stock_id = self.quick_stock()
        held = [r.stock for r in self.bays() if r.stock]
        if held and stock_id not in held:
            stock_id = held[0]
        entry = self.stocks.get(stock_id)
        if entry is None:
            return {**label, "stock": stock_id}
        across, feed = self._stock_row(entry)["drawable_mm"]
        rotate = entry.natural_turn
        width, height = (feed, across) if rotate in (90, 270) else (across, feed)
        return label_doc.Label.from_dict({
            **label, "stock": stock_id, "rotate": rotate, "elements": [
                {**e, "x_mm": 0, "y_mm": 0, "w_mm": width, "h_mm": height,
                 "props": {"font": self.settings.get("default_font"),
                           **(e.get("props") or {})}}
                for e in label.get("elements") or []]}).as_dict()

    def stock_to_test(self, side: str) -> str:
        """The stock a check or calibration print is about when none is
        named: what that side holds, or else what a text print would use."""
        held = next((r.stock for r in self.bays() if r.side == side), "")
        return held or self.quick_stock()

    def resolve_side(self, stock_id: str, requested: str = "") -> tuple[str, list[str]]:
        """Which bay this label prints on, and anything worth saying about it.

        The rules, in order, and each one is here because the alternative
        prints on the wrong roll:

        1. An explicit side is honoured — but checked. Somebody asking for
           the right roll while the left one holds this stock has almost
           certainly just swapped them.
        2. Otherwise the bay holding this stock wins.
        3. Otherwise the left bay, which on a single-roll printer is the
           only bay and on a Twin Turbo is the one the panel calls first.
        """
        notes: list[str] = []
        holding = self.side_for(stock_id)
        enforce = bool(self.settings.get("enforce_stock", True))
        # An automation written for a Twin Turbo keeps working on a printer
        # with one roll, and is checked against that roll.
        if requested == loaded.SIDES[1] and len(self.bays()) == 1:
            requested = loaded.SIDES[0]

        if requested:
            if requested not in loaded.SIDES:
                raise PrintRefused(
                    f"There is no {requested!r} roll — a LabelWriter has a "
                    f"left and a right.")
            roll = self.rolls.get(requested)
            if roll.stock and roll.stock != stock_id:
                have = self.stocks.get(roll.stock)
                want = self.stocks.get(stock_id)
                message = (
                    f"The {requested} roll holds "
                    f"{have.name if have else roll.stock} "
                    f"({have.as_dict()['label'] if have else '?'}) and this "
                    f"label is for {want.name if want else stock_id} "
                    f"({want.as_dict()['label'] if want else '?'}).")
                if enforce:
                    raise PrintRefused(
                        message + " Change the roll, or tell BRUH Print what "
                        "is in it on the Printer tab — printing this as-is "
                        "would run across the liner.",
                        mismatch={"side": requested, "loaded": roll.stock,
                                  "wanted": stock_id})
                notes.append(message + " Printing anyway (stock checking is "
                                       "off in Settings).")
            elif not roll.stock:
                notes.append(
                    f"BRUH Print does not know what is in the {requested} "
                    f"roll. Set it on the Printer tab and it can stop you "
                    f"printing the wrong label on it.")
            return requested, notes

        if holding:
            return holding, notes

        occupied = [r for r in self.bays() if r.stock]
        if occupied and enforce:
            want = self.stocks.get(stock_id)
            have = ", ".join(
                f"{r.side}: {self.stocks.get(r.stock).name} (stock id {r.stock})"
                if self.stocks.get(r.stock) else f"{r.side}: {r.stock}"
                for r in occupied)
            # The ids are in the sentence because whoever reads it next may
            # be brAIn, which can retry on a stock that is loaded only if it
            # is told what to ask for.
            raise PrintRefused(
                f"{'Neither roll holds' if len(self.bays()) > 1 else 'The roll in the printer is not'} "
                f"{want.name if want else stock_id} "
                f"(stock id {stock_id}). Loaded: {have}. Print on a loaded "
                f"stock instead, or load this one and say so on the Printer "
                f"tab.",
                mismatch={"wanted": stock_id})

        if not occupied:
            notes.append(
                "BRUH Print does not know what is loaded, so it cannot check "
                "this label against the roll. Set it on the Printer tab.")
        return loaded.SIDES[0], notes

    def consume(self, side: str, count: int) -> None:
        """Take printed labels off the roll's estimate, if it is kept.

        One place to ask, because five call sites asking is five chances for
        a new print path to keep counting a number the panel has stopped
        showing — and a hidden count that goes on moving is worse than no
        count, since turning tracking back on reveals a number that has been
        quietly wrong for a month.
        """
        if not self.settings.get("track_remaining", True):
            return
        self.rolls.consume(side, count)

    def roll_row(self, roll) -> dict:
        """A bay, plus whether its count says it is running low.

        One answer for the panel's bar, the Printer tab and the Lovelace
        card (through the mirror), so the three cannot disagree about which
        roll to replace. Low is a tenth of a full roll, and never fewer than
        `LOW_FLOOR`, down to and including 0; a roll nobody has counted is
        not low, it is uncounted.
        """
        row = roll.as_dict()
        stock = self.stocks.get(roll.stock) if roll.stock else None
        full = stock.per_roll if stock else 0
        row["low"] = bool(
            stock and self.settings.get("track_remaining", True)
            and roll.counted
            and roll.remaining <= max(LOW_FLOOR, round(full * LOW_SHARE)))
        return row

    def _stock_row(self, entry) -> dict:
        """A stock, plus which bay holds it and how much of it can be drawn on.

        `drawable_mm` is the printable box's size and the designer lays every
        element out in it — so it has to be the box the RENDERER built, and
        that one carries the head's own shortfall. A `Stock` cannot know
        which printer it is on, so `as_dict` answers without it and every
        row on a 2.25" stock over a 2.24" head came back a quarter of a
        millimetre too wide. Small, and exactly the class of error 0.12.0's
        one-rectangle change exists to remove: the overlay's millimetres and
        the picture under them have to be the same measurement.

        Recomputed here rather than in the store because this is the layer
        that knows what is plugged in. With no printer found the geometry is
        the 450's, which is what the renderer falls back to as well.
        """
        row = entry.as_dict()
        printer = self.chosen()
        model = printer.model if printer else dymo_printers.UNKNOWN
        head_mm = model.dots / model.dpi * 25.4
        width, height = entry.printable_box(head_mm=head_mm)[2:]
        row["drawable_mm"] = [round(width, 2), round(height, 2)]
        row["printable_across_mm"] = row["drawable_mm"][0]
        row["printable_feed_mm"] = row["drawable_mm"][1]
        side = self.side_for(entry.id)
        row["loaded"] = side is not None
        row["loaded_side"] = side or ""
        return row

    # -- mirror ------------------------------------------------------------
    def state_payload(self) -> dict:
        printer = self.chosen()
        found = self.discover()
        return {
            "ok": True,
            "version": os.environ.get("ADDON_VERSION", "dev"),
            "uptime_s": round(time.time() - self.started),
            "usb_available": usb_link.available(),
            "printers": [p.as_dict() for p in found],
            "printer": printer.as_dict() if printer else None,
            "printer_error": self._printers_error,
            "ambiguous": bool(len(found) > 1 and not self.settings.get("printer")),
            "rolls": [self.roll_row(r) for r in self.rolls.all()],
            # `loaded` rides on the stock rather than being worked out in the
            # panel from the roll list, because every picker outside the
            # Printer tab offers exactly the loaded ones and three copies of
            # that join is three chances to disagree about what is in the
            # printer.
            "stocks": [self._stock_row(s) for s in self.stocks.all()],
            "hidden_stocks": [{"id": s.id, "name": s.name,
                               "label": s.as_dict()["label"]}
                              for s in self.stocks.hidden()],
            "templates": self.template_rows(),
            "settings": self.settings.all(),
            # The stock a text print with none named lands on — one answer,
            # read by the Quick tab's route and by brAIn's status alike.
            "quick_stock": self.quick_stock(),
            "fonts": list(fonts.catalog().values()),
            "catalog": label_doc.catalog_payload(),
            "history": [e.as_dict() for e in self.history.all(30)],
        }

    def template_rows(self) -> list[dict]:
        """The templates as the panel shows them, each with where its
        numbered run last ended and, for one that fits any label, the label
        it prints on now."""
        rows = []
        for template in self.templates.all():
            row = template.as_dict()
            row["last_number"] = self.last_number(template)
            row["any_label"] = not template.label.get("stock")
            row["label"] = self.on_paper(template.label)
            row["stock"] = row["label"]["stock"]
            rows.append(row)
        return rows

    def last_number(self, template) -> str:
        """The last number a numbered template printed, or "".

        History answers first, because every print lands there however it
        was started: the template's own Print, Print again, or Edit and
        Print from the designer (#2269: a run of 33-57 printed from the
        designer left the form at 29, because only the template's Print
        moved the number on, and the number it kept outranked History).
        The newest print of this template that is not a reprint says where
        the run ended. A reprint is a copy of an earlier print, so it says
        something only when History holds no first print of its number
        (the run itself has gone, or was older than History): then it moves
        the answer on, never back. Printing lesson 12 or the whole of 33-57
        again after 57 opens at 58, and printing 57 again after a run
        started over at 1-5 opens at 6. The number the template keeps is
        the answer once History no longer holds any of its prints.
        """
        ended, again, first = "", [], set()
        for entry in self.history.all(history.MAX_ENTRIES):
            number = self._number_for(entry, template)
            if not re.fullmatch(r"[0-9]+", number):
                continue
            if entry.source == "reprint":
                if not ended:
                    again.append(number)
                continue
            first.add(int(number))
            ended = ended or number
        if not ended:
            ended = template.last_number
        candidates = [n for n in [ended, *again]
                      if re.fullmatch(r"[0-9]+", n or "")
                      and (n == ended or int(n) not in first)]
        return max(candidates, key=int, default="")

    @staticmethod
    def _number_for(entry, template) -> str:
        """The number `entry` printed as `template`, or "".

        A print that names its template reads its own number (or the one
        in its label, for an entry from before entries kept it); a print
        that names none (the designer, a text print) is this template's
        when its label is the template's label with a number in the hole,
        and the template has words of its own around that hole: a template
        that is only a number would claim every label that is only a number.
        """
        if entry.template:
            if entry.template.casefold() != template.name.casefold():
                return ""
            return entry.number or template.number_in(entry.label)
        if not template.has_own_words():
            return ""
        return template.number_in(entry.label)

    def record(self, **print_) -> history.Entry:
        """Put a print in History, and move on every numbered template it
        was a print of. The one place a print is recorded, so no way of
        printing can leave a run's end behind."""
        entry = self.history.add(**print_)
        for template in self.templates.all():
            if self._number_for(entry, template):
                self.templates.keep_number(template.id,
                                           self.last_number(template))
        return entry

    def mirror_state(self) -> None:
        """Publish the bits Home Assistant can act on into /config.

        /data is invisible to Core, so the integration reads this file. It is
        derived and never read back, and it is written on every state change —
        a sensor that lags the panel by a poll interval is a sensor that
        disagrees with the screen somebody is looking at. `keep_mirrored`
        calls it on a timer as well, for what changes with nobody pressing
        anything: a printer unplugged, midnight, and this app stopping.
        The integration tells the second from the file's own age, so an
        unchanged picture is touched rather than written again.

        The publish is skipped when /config does not exist so a dev checkout
        does not grow a stray one, and an OSError is a warning and never a
        lost print: the label is already out of the printer by the time this
        runs.
        """
        if not SHARED.parent.exists():
            return
        printer = self.chosen()
        payload = {
            "version": os.environ.get("ADDON_VERSION", "dev"),
            "printer": printer.as_dict() if printer else None,
            "printer_count": len(self.discover()),
            "printer_error": self._printers_error,
            # A count nobody keeps, or nobody gave, is not published: a
            # sensor reading 0 there reads as an empty roll.
            "rolls": {r.side: {k: v for k, v in self.roll_row(r).items()
                               if k != "remaining" or (
                                   r.counted
                                   and self.settings.get("track_remaining", True))}
                      for r in self.rolls.all()},
            "stocks": {s.id: {"name": s.name, "label": s.as_dict()["label"]}
                       for s in self.stocks.all()},
            "templates": [
                {k: row[k] for k in ("id", "name", "icon", "fields", "stock",
                                     "copies", "last_number", "any_label")}
                for row in self.template_rows()],
            # Which label a text print with none named lands on, so the card
            # and the Quick tab start from the same roll (#1174).
            "quick_stock": self.quick_stock(),
            "last_print": (self.history.all(1)[0].as_dict()
                           if self.history.all(1) else None),
            # When, not only how many: the sensor counts from midnight in
            # Home Assistant's time zone, which may not be this container's.
            "printed_lately": self.history.printed_lately(),
            "printed_today": self.history.printed_today(),
        }
        path = SHARED / "state.json"
        try:
            if payload == self._mirrored and path.exists():
                os.utime(path)
                return
            SHARED.mkdir(parents=True, exist_ok=True)
            # The one file here another process reads: Home Assistant Core,
            # for the integration's sensors. It takes the umask's default
            # like every other store rather than naming a mode — the same
            # arrangement brAIn's mirrors use, and the reason a literal is
            # wrong is that it would override a umask an operator set on
            # purpose. It carries no credential (printer names, roll counts,
            # template names), so the default being readable is fine; a
            # deployment that narrows the umask far enough to hide it from
            # Core would see the integration's entities go to "add-on
            # stopped", which the binary sensor's `reason` then says.
            atomic_write.write_json(path, payload)
            self._mirrored = payload
        except OSError as exc:
            log.warning("Could not mirror state to %s: %s", SHARED, exc)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def ok(payload: dict | None = None, **extra) -> web.Response:
    body = {"ok": True}
    body.update(payload or {})
    body.update(extra)
    return web.json_response(body)


def bad(message: str, status: int = 400, **extra) -> web.Response:
    return web.json_response(
        {"ok": False, "error": message, **extra}, status=status)


async def body(request: web.Request) -> dict:
    """The request's JSON object, or a 400 that does not quote the parser.

    The decoder's message names a line and a column of the body it was
    handed, which is useful and is not ours to hand back: it is text from a
    library, about input, echoed to whoever sent it. It goes to the log,
    where the person debugging an automation can read it, and the caller
    gets the sentence that tells them what to change.
    """
    try:
        payload = await request.json()
    except (ValueError, TypeError) as exc:
        log.warning("Malformed JSON body on %s: %s",
                    _for_log(request.path), _for_log(exc, 200))
        raise web.HTTPBadRequest(
            text=json.dumps({
                "ok": False,
                "error": "That request body was not valid JSON. The add-on "
                         "log has the parser's own message, with the line it "
                         "stopped on.",
            }),
            content_type="application/json") from exc
    return payload if isinstance(payload, dict) else {}


def panel(request: web.Request) -> Panel:
    return request.app[PANEL_KEY]


def _refuse(message: str) -> web.HTTPBadRequest:
    """A 400 whose body is a sentence this codebase wrote."""
    return web.HTTPBadRequest(
        text=json.dumps({"ok": False, "error": message}),
        content_type="application/json")


# Everything else a control character does to a log is cosmetic; CR and LF
# are the two that end a line, and a forged line in an add-on log is a
# forged line in whatever a person pastes into an issue. Paths, template
# names and a decoder's message quoting the body all arrive from the wire.
_LOG_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _for_log(value: object, limit: int = 120) -> str:
    """A value from the wire, safe to put in a log line.

    The two `replace` calls are not redundant against the regex below —
    they are the part that matters, written so it is unmistakable which
    characters are the hazard. The regex then takes the rest, which corrupt
    a line rather than forging one, and the slice keeps a long path from
    pushing everything else off the end of it.
    """
    text = str(value).replace("\r", "?").replace("\n", "?")
    return _LOG_CONTROL.sub("?", text)[:limit]


def _render(state: Panel, document: dict, *, dpi: int | None = None,
            head_dots: int | None = None, stock=None):
    """Parse and draw a label document. Raises with a readable sentence.

    `stock` overrides the catalog lookup, and exactly one thing uses it: the
    calibration label, which has to be drawn to the FULL sheet and so is
    rendered against a copy of the roll with no margin. It is a copy that is
    never saved — the point of the calibration label is to measure the roll
    a person actually has, not to change it.
    """
    try:
        parsed = label_doc.Label.from_dict(document)
    except label_doc.LabelError as exc:
        # LabelError, not ValueError: the message is one this codebase wrote
        # for a person, and catching the base class would put any ValueError
        # raised four frames down inside Pillow on the wire too.
        raise _refuse(exc.args[0] if exc.args else "That label cannot be read.")

    if stock is None:
        try:
            stock = state.stocks.require(parsed.stock)
        except stock_store.UnknownStock as exc:
            raise _refuse(exc.detail)
        parsed.stock = stock.id

    printer = state.chosen()
    model = printer.model if printer else dymo_printers.UNKNOWN
    return parsed, stock, render_image.render(
        parsed, stock,
        dpi=dpi or model.dpi,
        max_across_dots=head_dots or model.dots,
    )


def _label_geometry(stock, cal, model):
    """The three numbers the wire needs about the paper, in printer dots.

    Rounded here and nowhere else — the same `mm_to_dots` every millimetre in
    this add-on goes through, once, at the print resolution.

    The label length is the STOCK's, never the raster's, and the two differ
    exactly where it matters: a cropped sheet is shorter than the label it
    was cut from and continuous paper has a raster and no label at all.
    `ESC L` is a question about where the next sense hole is, and cropping
    artwork did not move it.

    The lead is signed on purpose and it is the whole of the print path's
    half of the calibration: positive is paper to feed before the first row
    (`ESC f`), negative is rows the printer will not lay and that are cut off
    the front of the sheet instead. One number, two mechanisms, chosen in
    `_send_copies` and nowhere else.
    """
    feed_dots = render_image.mm_to_dots(stock.measured_feed_mm, model.dpi)
    gap_dots = (None if cal.gap_mm is None
                else render_image.mm_to_dots(cal.gap_mm, model.dpi))
    lead_dots = render_image.mm_to_dots(-cal.start_mm, model.dpi)
    return feed_dots, gap_dots, lead_dots


async def _send_copies(state: Panel, sheets, *, stock, side: str,
                       cal=None) -> dict:
    """Pack a page per copy, send them as one job, and say why on a failure.

    A copy is a page rather than a repeat count because two of them can
    differ. The first label of a job is the one that follows a tear-off, and
    on a printer that does not make the reverse feed it owes, that label —
    and only that label — starts late; the calibration job prints two labels
    that carry different numbers. Both were unsayable while a job was a list
    of rows and a count.

    What each page gets is decided by one signed number. Ink asked for before
    the die cut is paper to feed first (`ESC f`); ink asked for inside a band
    the printer will not lay is rows to cut off the front of the sheet, so
    what is sent begins at the first row that can carry ink and ends at the
    die cut. The 0.6.0 offset could express neither: it slid artwork around
    inside a sheet whose own start is the thing in question.
    """
    printer = state.chosen()
    model = printer.model if printer else dymo_printers.UNKNOWN
    roll_code = protocol.ROLL_CODES.get(side) if model.twin else None
    cal = stock.calibration if cal is None else cal

    mode = str(state.settings.get("print_mode", "standard"))
    # `bare` is the one mode that sends neither darkness nor speed nor the
    # dot-tab reset nor the sync run, leaving the printer at its own
    # defaults — which is the whole point of it: it is what somebody tries
    # when a firmware will not take a command, and a mode that still sent
    # four of them would not answer that question. It also drops roll
    # select, which on a Twin Turbo means every label goes to whichever bay
    # the printer last used: a real cost, and the reason it is the last mode
    # to try rather than a safe default.
    bare = mode == "bare"
    quality = None if bare else str(state.settings.get("quality", "graphics"))
    feed_dots, gap_dots, lead_dots = _label_geometry(stock, cal, model)

    # Only the first copy is charged the after-tear band, and only when the
    # paper is actually sitting at the tear bar — which is what the previous
    # job's own ending decides. A run of fifty labels has one first label.
    charged = state.at_tear_off(side)
    pages: list[protocol.Page] = []
    # Copies of one label are usually the same object, and packing a 375-row
    # raster is the expensive half of building a job. Keyed on the sheet's
    # identity and its lead, because those two are what decide the bytes.
    built: dict[tuple[int, int], protocol.Page] = {}
    for index, sheet in enumerate(sheets):
        lead = lead_dots
        if index == 0 and charged and cal.after_tear_mm:
            lead = render_image.mm_to_dots(
                -cal.start_mm - cal.after_tear_mm, model.dpi)
        key = (id(sheet), lead)
        page = built.get(key)
        if page is None:
            # Where this roll's paper sits under the head and how much of the
            # leading edge it cannot print on, applied on the way to the
            # printer and nowhere else. Both are statements about the
            # machine rather than changes to the label, so the document, the
            # preview and the designer all stay exactly as they were — and
            # the notes, when a page costs ink, go onto the rendered label's
            # own list, which is what every caller already reads after this
            # returns.
            to_print, placement_notes = render_image.for_the_head(
                sheet, across_mm=cal.across_mm, crop_dots=max(0, -lead),
                head_dots=model.dots)
            for note in placement_notes:
                if note not in sheet.notes:
                    sheet.notes.append(note)
            page = protocol.Page(
                render_image.raster_lines(to_print, model.bytes_per_line),
                max(0, lead))
            built[key] = page
        pages.append(page)

    payload = protocol.job_pages(
        pages, bytes_per_line=model.bytes_per_line,
        roll=None if bare else roll_code,
        # Hole to hole is the label plus the gap after it, which is what
        # `ESC L` is defined in. `None` keeps the 25%-with-a-floor headroom
        # that shipped, so a roll nobody has calibrated is untouched.
        gap_dots=gap_dots,
        label_feed_dots=feed_dots,
        continuous=stock.continuous,
        dot_tab=not bare,
        density=None if bare else str(state.settings.get("density", "dark")),
        quality=quality,
        job_start=cal.job_start,
        ending=cal.ending,
        sync=not bare)

    try:
        result = await asyncio.to_thread(
            usb_link.send, payload, state.printer_key())
    except (usb_link.UsbUnavailable, usb_link.PrinterNotFound,
            usb_link.PrinterBusy) as exc:
        # These three are the only exceptions usb_link raises, and every one
        # of their messages is composed in `usb_link._explain` for somebody
        # standing at a printer. Echoing them is the point.
        raise PrintRefused(str(exc)) from exc
    # After the write, never before: a job the bus refused did not move any
    # paper, and recording that it did would charge the next job's first
    # label for a tear-off that never happened.
    state.record_ending(side, cal.ending)
    return result


async def _send(state: Panel, rendered, *, stock, side: str,
                copies: int, cal=None) -> dict:
    """`copies` prints of one rendered label — the ordinary case.

    Every copy shares the same `Rendered`, which is what lets `_send_copies`
    pack the raster once for the whole run.
    """
    return await _send_copies(state, [rendered] * max(1, int(copies)),
                              stock=stock, side=side, cal=cal)


def _title(document: dict, otherwise: str = "(untitled)") -> str:
    """A name for the history row, taken from the label's own first words.

    Falling back to the first text element rather than to "Label" because a
    history of twenty rows all called "Label" is a history nobody reads, and
    the label's own biggest words are what a person recognises it by.
    """
    name = str(document.get("name", "") or "").strip()
    if name:
        return name[:80]
    for element in document.get("elements") or []:
        if element.get("type") == "text":
            text = str((element.get("props") or {}).get("text", "") or "")
            text = " ".join(text.split())
            if text:
                return text[:80]
    return otherwise


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
async def h_health(request: web.Request) -> web.Response:
    """Liveness only. Deliberately does NOT touch USB.

    A health check that walks the bus is a health check that reports a
    printer being unplugged as the add-on being broken, and the watchdog
    would restart a perfectly good panel because somebody took the
    LabelWriter to another bench.
    """
    return ok(uptime_s=round(time.time() - panel(request).started))


async def h_state(request: web.Request) -> web.Response:
    return web.json_response(panel(request).state_payload())


async def h_printers(request: web.Request) -> web.Response:
    state = panel(request)
    found = await asyncio.to_thread(state.discover, force=True)
    return ok(printers=[p.as_dict() for p in found],
              error=state._printers_error,
              usb_available=usb_link.available())


async def h_printer_select(request: web.Request) -> web.Response:
    state = panel(request)
    payload = await body(request)
    key = str(payload.get("printer", "") or "")
    if key and not any(p.key == key for p in state.discover(force=True)):
        return bad(f"No printer with the id {key} is plugged in.", 404)
    state.settings.update({"printer": key})
    state.mirror_state()
    return ok(settings=state.settings.all(),
              printer=(state.chosen().as_dict() if state.chosen() else None))


async def h_printer_status(request: web.Request) -> web.Response:
    state = panel(request)
    try:
        result = await asyncio.to_thread(usb_link.probe, state.printer_key())
    except (usb_link.UsbUnavailable, usb_link.PrinterNotFound,
            usb_link.PrinterBusy) as exc:
        # Authored in usb_link._explain — see the note in `_send`.
        return bad(str(exc), 503)
    return ok(result)


async def h_printer_usb(request: web.Request) -> web.Response:
    """What the USB device looks like — descriptors, not guesses."""
    state = panel(request)
    try:
        report = await asyncio.to_thread(usb_link.describe, state.printer_key())
    except (usb_link.UsbUnavailable, usb_link.PrinterNotFound,
            usb_link.PrinterBusy) as exc:
        return bad(str(exc), 503)
    return ok(**report)


# **The calibration grid is ONE sheet and it is longer than the label.**
#
# 0.9.x printed two copies, each exactly one label long, and asked six
# numbers about them. Two copies were the entire evidence for two hypotheses
# — a first label of a job that starts later than the rest, and a printer not
# re-syncing on the sense hole at all — and one label long was what made the
# leading edge unreadable whenever the printing started after it, because a
# sheet that begins at the die cut has nothing above the die cut on it.
#
# Both of those go away by making the sheet longer than the label. The grid
# then runs past the trailing die cut and on into the next label, so the
# edges of a label are marks ON a scale rather than quantities inferred from
# which end of one got cut — which is the whole of `calibration.py`'s rewrite
# and the reason four coordinates replaced six signed readings.
#
# It still feeds NOTHING before row 0, and the 5mm pre-skip that was here
# once is the mistake this file has now made and unmade twice. Nothing can
# print before where the printer begins, so a skip only pushes the scale's
# own zero further down a band that is blank either way: a millimetre added
# to every reading and no new information in any of them.
CAL_OVERRUN_MM = 18.0

# The feed scale, in millimetres. It owns the sheet from row 0 to the end.
#
# **The first version of this label put a copy number and an across ruler in
# the first 14mm and started the feed numbers at 15.** That is precisely the
# band the top reading is taken in — the roll this was built for lands its
# first row 9.7mm down — so the first number a person could read was 15, and
# the across ruler's own "0 5 10" sat exactly where they would look for a
# feed number. An instrument that is unreadable in the one place it is read
# is worse than no instrument, because a wrong reading is stored and printed
# against for ever.
#
# So the layout is one rule: **the feed scale owns the sheet**, from row 0 to
# the end, numbered every 5mm including 0, and the across scale lives in the
# gaps BETWEEN those numbers.
CAL_TICK_MM = 0.2           # a feed tick
CAL_BAR_MM = 0.5            # the tick AT raster line 0, heavy so it is the datum
CAL_DIGIT_MM = 2.0          # a feed number: the floor for reading one is 2mm
CAL_NUMBER_STEP_MM = 5      # ...and one every 5mm, starting at 0

# How the feed scale repeats across the head, and why these two numbers are
# what they are. The label may sit anywhere under a 672-dot head and the
# scale has to be readable on whatever part of it the paper covers — so a
# number column is repeated, and a window as wide as the paper must always
# contain a WHOLE one. An interval of length `period` always contains a
# multiple of `period`, so the guarantee is `period <= width - column`.
#
# Both numbers are pinned by something measured. The column is 4.5 because
# "100" at 2mm is 4.23mm of ink plus the renderer's own inset, and a 4"
# shipping label's scale counts past a hundred — at 4.0 every one of those
# numbers came back as a note saying it had been clipped, which is the label
# telling you it cannot be read. The period is then 6.5 because the narrowest
# stock in the catalog is the 0.4375" jewellery label at 11.1mm, and
# `period <= 11.1 - column` is what puts a whole column on it wherever it
# sits. A period of 10 with a column wide enough for two digits satisfies
# neither, and the windows it fails are the ones that look fine on the roll
# you tested with.
CAL_COLUMN_MM = 4.5
CAL_COLUMN_PERIOD_MM = 6.5

# The across scale, which measures a different axis and must never be read as
# the feed scale. It is drawn INVERTED — white marks on a solid black band —
# so the difference is visible before anything is read, and it is short
# enough to sit whole in the gap between two feed numbers.
CAL_ACROSS_BAND_MM = 2.5
CAL_ACROSS_TICK_MM = 0.7      # the notched bar: white gaps in black
CAL_ACROSS_DIGIT_MM = 1.8     # what is left, and 21 dots is legible
CAL_ACROSS_NOTCH_MM = 0.3     # one millimetre
CAL_ACROSS_NOTCH5_MM = 0.6    # every fifth, so a numbered one stands out

# Where those bands go, and the number that changed when the readings became
# coordinates. **An across reading is taken at a vertical edge**, so the band
# has to be near one wherever the label happens to sit — 0.9.x put two of
# them on a sheet one label long and then repeated at 30mm, which on a 4"
# shipping label leaves the whole middle of the label with no across scale on
# it at all. Every 15mm is close enough that one is always beside an edge,
# and 15 is a multiple of the feed numbering step, so every band lands in the
# same gap between two feed numbers rather than walking into one.
CAL_ACROSS_FIRST_MM = 11.4
CAL_ACROSS_REPEAT_MM = 15.0


async def h_printer_calibrate(request: web.Request) -> web.Response:
    """Print the grid: one sheet, the whole print head, past the label's end.

    It replaces the ruler, which was a label of millimetre ticks drawn
    INSIDE the stock's own margin — so on a roll somebody had given a 5mm
    border there was nothing within 5mm of the die cut to hold anything
    against — and then the two-copy ladder, which could draw a scale but
    could not put the label's leading edge on it. This one answers "where is
    the printable area", which is the question, by covering the printable
    area: the FULL PRINT HEAD across, with no margin, and `CAL_OVERRUN_MM`
    further down the roll than one label.

    **None of the roll's own calibration is applied to it**, which is the
    opposite of what every other print here does and is the point. A scale
    that moved with the numbers it measures reads the same thing however
    wrong they are: print it twice and it says the same thing twice. Left
    alone it is an absolute instrument, and printing it again after saving an
    answer is a check rather than a ritual.

    It deliberately prints outside the media, and the control that offers it
    says so before anybody presses it: where there is no thermal paper the
    heat goes into the liner and, past the web, into the platen roller. Three
    things make it acceptable — it is line work rather than fill, so the dots
    fired off the paper are a small fraction of a pass; it is one sheet
    rather than a habit; and the firmware treats it as entirely ordinary, the
    manual being explicit that "the printer does not check for inter-label
    gap when printing. It is the responsibility of the host computer to avoid
    overrunning the label area", which is the machine saying this is the
    host's call to make — and here the overrun IS the instrument, because the
    trailing die cut is only a coordinate if the scale reaches past it.
    """
    state = panel(request)
    payload = await body(request)
    side = str(payload.get("side", "") or "")
    stock_id = str(payload.get("stock") or state.stock_to_test(side))

    try:
        entry = state.stocks.require(stock_id)
    except stock_store.UnknownStock as exc:
        return bad(exc.detail, 404)
    if not entry.feed_in:
        return bad(
            "Continuous paper has no die cuts, so there is no top of form to "
            "line up to and nothing for the grid's coordinates to be read "
            "against.")

    side, notes = state.resolve_side(entry.id, side)
    printer = state.chosen()
    model = printer.model if printer else dymo_printers.UNKNOWN
    # A copy of the roll drawn to the head with no margin and run on past the
    # label's end, and never saved: the point of the grid is to measure the
    # roll a person actually has, not to change it.
    sheet_mm = entry.feed_mm + CAL_OVERRUN_MM
    head = stock_store.replace(
        entry, across_in=model.dots / model.dpi, feed_in=sheet_mm / 25.4,
        margin_mm=0.0, calibration=stock_store.Calibration(), builtin=False)

    _, _, rendered = await asyncio.to_thread(
        _render, state, _calibration_label(head), stock=head)

    if not across_band_tops(sheet_mm):
        # The across scale lives in a gap between two feed numbers, and a
        # sheet shorter than the first of those gaps has none. Said here
        # rather than left to be noticed: the wizard asks for a left and a
        # right coordinate, and "there is no scale across my label" is a
        # person stuck at a question with no answer on the paper.
        notes.append(
            f"This sheet is {sheet_mm:.0f}mm along the roll, which is too "
            f"short to carry the across scale as well as the feed one — so "
            f"it has the feed scale only, and X1 and X2 cannot be read from "
            f"it. Everything about where the printing starts still can.")

    # A zeroed calibration, so the job that goes out is this printer's own
    # behaviour and nothing else's: the coordinates have to be of the
    # machine, not of a correction somebody saved an hour ago.
    fresh = stock_store.Calibration(job_start="plain", ending="tear")
    result = await _send_copies(state, [rendered], stock=entry, side=side,
                                cal=fresh)
    # One sheet, but it is longer than a label and the form feed after it
    # takes another: two labels of roll for one press, which is what the
    # count has always said and is still what it costs.
    state.consume(side, 2)
    state.mirror_state()

    return ok(printed=1, copies=1, side=side, stock=entry.id,
              sheet_mm=round(sheet_mm, 2),
              notes=notes + list(rendered.notes),
              **result)


def _calibration_label(stock) -> dict:
    """A numbered grid over the whole printable area, in two scales.

    `stock` is a head-wide, zero-margin, over-long copy, so (0, 0) in this
    document is head dot 0 and the first row the printer lays. Every mark on
    it is a coordinate away from one of those two, which is what makes the
    readings unarguable: the scale and the thing it measures are printed side
    by side, on the same pass, at the same resolution.

    **The feed scale runs from row 0 to the end and is numbered every 5mm
    from 0.** Each number is centred on its own tick (the first is clamped to
    the sheet, because half of it would be off the top), which is what makes
    "the last number you can see, plus one for each tick past it" true rather
    than approximately true.

    **The across scale repeats every `CAL_ACROSS_REPEAT_MM` down the sheet**,
    because an across coordinate is read at a vertical edge and a scale
    fifteen millimetres away is one somebody has to hold a straight edge
    against. It measures the other axis entirely, so it is drawn as white
    marks on a solid black band: a person looking for a feed number cannot
    mistake it, which the first version's ordinary black ticks and digits
    could not promise.

    Both repeat across the head, because paper narrower than the head sits
    somewhere nobody here knows and a mark it does not cover is not there.
    """
    across_mm, feed_mm = stock.drawable_mm
    columns = _frange(0.0, across_mm - CAL_COLUMN_MM, CAL_COLUMN_PERIOD_MM)
    # Where a tick may be drawn: the part of each period the number column
    # does not own. Numbers and ticks never share a stretch of head, so a
    # digit is never drawn over a line it is meant to name.
    ticks = [(x + CAL_COLUMN_MM + 0.2,
              min(across_mm, x + CAL_COLUMN_PERIOD_MM)) for x in columns]

    elements: list[dict] = []
    for millimetre in range(0, int(feed_mm) + 1):
        numbered = millimetre % CAL_NUMBER_STEP_MM == 0
        # Row 0 gets the heavy one: it is the origin every feed coordinate is
        # read from, and a tick like all the others is an origin somebody
        # counts past.
        weight = CAL_BAR_MM if millimetre == 0 else CAL_TICK_MM
        for first, last in ticks:
            width = (last - first) if numbered else (last - first) / 2
            elements.append({"type": "line", "x_mm": first,
                             "y_mm": millimetre, "w_mm": width,
                             "h_mm": weight,
                             "props": {"stroke_mm": min(width, weight)}})
        if not numbered:
            continue
        top = max(0.0, millimetre - CAL_DIGIT_MM / 2)
        if top + CAL_DIGIT_MM > feed_mm:
            # The tick stays and the digit goes: half a number at the end of
            # the sheet is a number that can be read as another one.
            continue
        for x in columns:
            elements.append(_cal_text(x, top, CAL_COLUMN_MM, CAL_DIGIT_MM,
                                      millimetre, CAL_DIGIT_MM, align="left"))

    for top in across_band_tops(feed_mm):
        elements.extend(_across_band(top, across_mm))

    return {"stock": stock.id, "rotate": 0, "name": "Calibration grid",
            "elements": elements}


def across_band_tops(sheet_mm: float) -> list[float]:
    """Which gaps between feed numbers carry an across scale.

    One implementation, because the route has to say when a sheet is too
    short for even the first one — and a label that draws a band the route
    does not know about, or a note about a band the label drew, is two
    answers to where the across coordinates come from.
    """
    tops: list[float] = []
    top = CAL_ACROSS_FIRST_MM
    while top + CAL_ACROSS_BAND_MM <= sheet_mm:
        tops.append(round(top, 3))
        top += CAL_ACROSS_REPEAT_MM
    return tops


def _across_band(top: float, across_mm: float) -> list[dict]:
    """A millimetre scale from head dot 0, white on black.

    Inverted because it is the one thing on this label that measures the
    other axis, and the reading it would be confused with — the feed number
    a person takes a Y coordinate from — is the reading the whole label
    exists for. Black ticks and digits are what the first version had, and
    they sat in the gap where somebody looks for a number.

    Two rows make the band, and neither needs anything the renderer does not
    already do. The ticks are **notches**: a black bar with a white gap at
    every millimetre, which is a white tick drawn out of filled boxes. The
    digits are ordinary inverted text, whose own black grounds abut to make
    the rest of the band — `_draw_text` pastes an inverted plate by its ink,
    so the glyphs leave the paper showing through and come out white.

    Every number owns the 5mm its own tick sits in the middle of, so
    consecutive boxes meet and never overlap; the two at the ends are cut off
    by the sheet, so those digits are pushed against their own tick instead
    of being centred in half a box — a "0" floating a millimetre from the
    head's first dot is a scale reading a millimetre wrong to anybody who
    trusts the digit over the tick.
    """
    out: list[dict] = []
    cut = 0.0
    for millimetre in range(0, int(across_mm) + 1):
        wide = (CAL_ACROSS_NOTCH5_MM if millimetre % 5 == 0
                else CAL_ACROSS_NOTCH_MM)
        start = max(0.0, millimetre - wide / 2)
        if start > cut:
            out.append({"type": "box", "x_mm": cut, "y_mm": top,
                        "w_mm": start - cut, "h_mm": CAL_ACROSS_TICK_MM,
                        "props": {"fill": True, "stroke_mm": 0}})
        cut = max(cut, min(across_mm, millimetre + wide / 2))
    if cut < across_mm:
        out.append({"type": "box", "x_mm": cut, "y_mm": top,
                    "w_mm": across_mm - cut, "h_mm": CAL_ACROSS_TICK_MM,
                    "props": {"fill": True, "stroke_mm": 0}})

    room = 5.0
    digits_top = top + CAL_ACROSS_TICK_MM
    for millimetre in range(0, int(across_mm) + 1, 5):
        left = max(0.0, millimetre - room / 2)
        right = min(across_mm, millimetre + room / 2)
        align = "center"
        if left <= 0.0:
            align = "left"
        elif right >= across_mm:
            align = "right"
        out.append(_cal_text(left, digits_top, max(1.0, right - left),
                             CAL_ACROSS_DIGIT_MM, millimetre,
                             CAL_ACROSS_DIGIT_MM, align=align, invert=True))
    return out


def _cal_text(x: float, y: float, width: float, height: float, value,
              size: float, *, align: str = "center",
              invert: bool = False) -> dict:
    """One number on the calibration grid, at a stated size.

    `size_mm` is set rather than fitted on purpose: an autofitted digit is
    whatever size its box allows, and two scales whose numbers came out at
    different sizes are two scales somebody has to work out the scale of.
    """
    return {"type": "text", "x_mm": x, "y_mm": y, "w_mm": width,
            "h_mm": height,
            "props": {"text": str(value), "font": "sans-bold",
                      "size_mm": size, "align": align, "valign": "top",
                      "wrap": False, "invert": invert}}


def _frange(start: float, stop: float, step: float) -> list[float]:
    """`range` for millimetres, inclusive of anything that fits."""
    out, value = [], start
    while value <= stop + 1e-9:
        out.append(round(value, 3))
        value += step
    return out


async def h_printer_check(request: web.Request) -> web.Response:
    """Print the frame that proves the calibration, through the ordinary path.

    The calibration label is an instrument and is deliberately immune to
    every number it measures; this is the opposite, and it has to be. It goes
    out exactly as a real label does — the same crop, the same feed before
    the first row, the same lateral placement — and it draws a one-millimetre frame around the
    whole of what the calibration says is printable. If the answer is right
    the frame reaches all four edges of the label and is complete. If it is
    wrong it is missing a side, and which side says which way.

    That is why there are two prints and not one: a measurement nobody can
    check is a measurement nobody can correct, and the failure being visible
    on the label itself is worth more than any sentence in the panel.
    """
    state = panel(request)
    payload = await body(request)
    side = str(payload.get("side", "") or "")
    stock_id = str(payload.get("stock") or state.stock_to_test(side))

    try:
        entry = state.stocks.require(stock_id)
    except stock_store.UnknownStock as exc:
        return bad(exc.detail, 404)

    side, notes = state.resolve_side(entry.id, side)
    # Drawn to the full sheet, because the frame's whole job is to touch the
    # edges of what this roll can print: a margin here would put a
    # millimetre of white where the question is. What it must NOT drop is
    # the four held bands — those are the area being checked.
    full = stock_store.replace(entry, margin_mm=0.0)
    document = _check_label(full, state.at_tear_off(side))
    _, _, rendered = await asyncio.to_thread(
        _render, state, document, stock=full)
    result = await _send(state, rendered, stock=entry, side=side, copies=1)
    state.consume(side, 1)
    state.mirror_state()
    return ok(printed=1, side=side, stock=entry.id,
              notes=notes + rendered.notes, **result)


CHECK_FRAME_MM = 1.0
CHECK_WORDS = "Should reach every edge"


def _check_label(stock, first_after_tear: bool = False) -> dict:
    """A frame around everything this roll can print on, and a line of words.

    It is drawn at the canvas's own 0,0 and to the canvas's own size, which
    is the whole of what changed: the canvas IS the printable box now, so a
    frame the full size of it is a frame around exactly the area this roll
    gives you. It used to have to add the dead band back in by hand — the
    crop takes those rows off the front of the sheet, so a frame drawn from
    row 0 of a full-label canvas lost its top edge and the check failed on a
    calibration that was right — and then subtract the held band again at
    the other end. Both are inside the box now, along with the margin, the
    head's shortfall and the two held edges the across axis grew.

    Which is the point: the frame does not distinguish a band the printer
    refuses from one a person chose, deliberately. What it draws is the area
    artwork gets, and that is the question a check label answers.
    """
    across_mm, feed_mm = stock.printable_box(first_after_tear=first_after_tear)[2:]
    return {"stock": stock.id, "rotate": 0, "name": "Check", "elements": [
        {"type": "box", "x_mm": 0, "y_mm": 0,
         "w_mm": across_mm, "h_mm": max(2.0, feed_mm),
         "props": {"stroke_mm": CHECK_FRAME_MM, "fill": False,
                   "radius_mm": 0}},
        {"type": "text", "x_mm": CHECK_FRAME_MM * 3,
         "y_mm": CHECK_FRAME_MM * 3,
         "w_mm": max(1.0, across_mm - CHECK_FRAME_MM * 6),
         "h_mm": max(1.0, feed_mm - CHECK_FRAME_MM * 6),
         "props": {"text": CHECK_WORDS, "font": "sans-bold", "size_mm": 0,
                   "align": "center", "valign": "middle", "wrap": True}},
    ]}


async def h_printer_feed(request: web.Request) -> web.Response:
    """Feed the last label out to where it can be torn off.

    The button `ending: "hold"` needs. A roll whose first label of every job
    is wrong can end its jobs with the short feed instead — which leaves the
    last label inside the printer, "partially inside… and cannot be torn
    off", in the manual's words — and then this is what ends a run. It is the
    one route here that prints nothing and moves paper, so it says so by
    being its own verb rather than a flag on a print.
    """
    state = panel(request)
    payload = await body(request)
    side = str(payload.get("side", "") or loaded.SIDES[0])
    if side not in loaded.SIDES:
        return bad(f"There is no {side!r} roll — a LabelWriter has a left "
                   f"and a right.")
    try:
        result = await asyncio.to_thread(
            usb_link.send, protocol.form_feed(), state.printer_key())
    except (usb_link.UsbUnavailable, usb_link.PrinterNotFound,
            usb_link.PrinterBusy) as exc:
        return bad(str(exc), 503)
    # The paper is at the tear bar now, whatever it was doing before, so the
    # next job's first label is charged the band a missing reverse feed
    # costs — the same bookkeeping a job ending in `ESC E` does.
    state.record_ending(side, "tear")
    return ok(side=side, **result)


# -- stocks -----------------------------------------------------------------
async def h_stocks(request: web.Request) -> web.Response:
    return ok(stocks=[s.as_dict() for s in panel(request).stocks.all()])


# Wider and longer than any LabelWriter takes. What they stop is a slipped
# decimal point or millimetres typed as inches: 57 across is a raster of
# seventeen thousand dots, drawn before anybody sees it is wrong.
MAX_ACROSS_IN = 6.0
MAX_FEED_IN = 20.0


def _amount(value, what: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = math.nan
    if not math.isfinite(number):
        raise _refuse(f"{what} has to be a number.")
    return number


def _new_stock_id(state: Panel, name: str) -> str:
    """An id for a stock being added, never one another stock already has.

    The id is made from the name, and two names can make one id. Adding the
    second used to overwrite the first, measurements and all.
    """
    taken = {s.id for s in state.stocks.all()} | {s.id for s in state.stocks.hidden()}
    if any(s.name.casefold() == name.casefold() for s in state.stocks.all()):
        raise _refuse(
            f"There is already a label called {name}. Give this one another "
            f"name, or change that one with Rename or resize.")
    stem = "".join(c if c.isalnum() else "-"
                   for c in name.lower()).strip("-")[:40] or "label"
    identifier, count = stem, 2
    while identifier in taken:
        identifier, count = f"{stem}-{count}", count + 1
    return identifier


async def h_stock_put(request: web.Request) -> web.Response:
    state = panel(request)
    payload = await body(request)
    identifier = str(payload.get("id", "") or "").strip().lower()
    name = str(payload.get("name", "") or "").strip()
    if not name:
        return bad("A label stock needs a name.")
    if not identifier:
        identifier = _new_stock_id(state, name)
    across = _amount(payload.get("across_in"),
                     "The width across the print head, in inches,")
    feed = _amount(payload.get("feed_in"),
                   "The length along the roll, in inches,")
    if across <= 0:
        return bad("The across-the-head measurement has to be more than zero "
                   "— that is the dimension the print head covers.")
    if feed < 0:
        return bad("The feed measurement cannot be negative. Use 0 for "
                   "continuous stock with no die-cut length.")
    if across > MAX_ACROSS_IN or feed > MAX_FEED_IN:
        return bad(f"{across:g} by {feed:g} inches is larger than any "
                   f"LabelWriter prints. These two are in inches: a label "
                   f"57 mm wide is 2.25.")

    # Editing an existing row keeps everything the caller did not name. The
    # Edit dialog shows the measurements, the margin and the count; it does
    # not show the text direction or the roll's own notes, and a Save that
    # blanked them would undo a correction somebody made one control away —
    # the same partial-update rule the registry services follow.
    existing = state.stocks.get(identifier)
    margin = payload.get("margin_mm")
    if margin in (None, ""):
        margin = existing.margin_mm if existing else stock_store.DEFAULT_MARGIN_MM
    margin = max(0.0, _amount(margin, "The blank border, in millimetres,"))
    room = min(across, feed or across) * 25.4 - 2 * margin
    if room < 1.0:
        return bad(f"A {margin:g} mm border on every edge leaves nothing of "
                   f"this label to print on.")
    per_roll = payload.get("per_roll")
    if per_roll in (None, ""):
        per_roll = existing.per_roll if existing else 0
    entry = stock_store.Stock(
        id=identifier, name=name, across_in=across, feed_in=feed,
        sku=str(payload.get("sku", existing.sku if existing else "") or ""),
        per_roll=max(0, int(_amount(per_roll, "Labels per roll"))),
        margin_mm=margin,
        notes=str(payload.get("notes", existing.notes if existing else "")
                  or ""),
        turn=existing.turn if existing else None,
        # Same partial-update rule as `turn`: the Edit dialog has no control
        # for the calibration — that is a wizard, because it is two prints
        # and six readings rather than a field — and a Save here that
        # blanked it would undo a measurement made one button away.
        calibration=(existing.calibration if existing
                     else stock_store.Calibration()),
    )
    state.stocks.put(entry)
    state.mirror_state()
    return ok(stock=entry.as_dict(),
              stocks=[state._stock_row(s) for s in state.stocks.all()])


async def h_stock_swap(request: web.Request) -> web.Response:
    state = panel(request)
    try:
        entry = state.stocks.require(request.match_info["stock_id"])
    except stock_store.UnknownStock as exc:
        return bad(exc.detail, 404)
    if entry.continuous:
        return bad("Continuous tape has one measurement, the width across "
                   "the print head, so there is nothing to swap it with.")
    swapped = state.stocks.put(entry.swapped())
    state.mirror_state()
    return ok(stock=swapped.as_dict(),
              stocks=[state._stock_row(s) for s in state.stocks.all()])


async def h_stock_turn(request: web.Request) -> web.Response:
    """Set (or clear) which way artwork sits on this stock.

    `turn: null` puts it back to being derived from the shape, which is a
    different state from `turn: 0` — one is "nobody has said", the other is
    "somebody said across", and they diverge the moment the stock is
    swapped or its measurements corrected.
    """
    state = panel(request)
    try:
        entry = state.stocks.require(request.match_info["stock_id"])
    except stock_store.UnknownStock as exc:
        return bad(exc.detail, 404)
    payload = await body(request)
    raw = payload.get("turn", None)
    if raw in (None, "", "auto"):
        turn = None
    else:
        try:
            turn = int(raw)
        except (TypeError, ValueError):
            return bad("A turn is a number of degrees.")
        if turn not in label_doc.ROTATIONS:
            allowed = ", ".join(f"{r}°" for r in label_doc.ROTATIONS)
            return bad(f"A label can be turned {allowed} — not {turn}°.")
    updated = state.stocks.put(
        stock_store.replace(entry, turn=turn, builtin=False))
    state.mirror_state()
    return ok(stock=state._stock_row(updated),
              stocks=[state._stock_row(s) for s in state.stocks.all()])


def _reading(payload: dict, key: str, *, optional: bool = False):
    """One millimetre off the wire, refused rather than guessed at.

    Every one of these is a distance somebody read off a printed ladder, and
    the derivation branches on differences of less than a millimetre — so a
    field that silently became zero because it arrived as an empty string
    would not be a slightly wrong calibration, it would be a different
    hypothesis. `right` is the one that may legitimately be absent: a label
    wider than the print head runs off it and there is nothing to read.
    """
    raw = payload.get(key, None)
    if raw in (None, ""):
        if optional:
            return None
        raise _refuse(
            f"The calibration needs {key.upper()} — it is one of the four "
            f"coordinates of the label on the printed grid, in millimetres.")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise _refuse(
            f"{key.upper()} has to be a number of millimetres — read it off "
            f"the scale printed on the calibration grid.")
    if math.isnan(value) or math.isinf(value):
        raise _refuse(f"{key.upper()} is not a measurement.")
    if abs(value) > MAX_READING_MM:
        raise _refuse(
            f"{value}mm is further than this printer can reach, so "
            f"{key.upper()} is a scale read on the wrong axis or a decimal "
            f"point in the wrong place.")
    if value < 0:
        # Every one of these is a COORDINATE on a scale that starts at zero
        # — the head's first dot across, the first row the printer lays down
        # — so none of them can be negative, and a minus sign here is
        # somebody carrying over the old offset's convention, where it meant
        # "the other way". There is no other way now: the rectangle decides
        # the sign, from which side of the grid's own zero its top edge fell.
        raise _refuse(
            f"{key.upper()} is a coordinate on a scale that starts at 0, so "
            f"it cannot be negative. Read it off the printed grid and type "
            f"what it says — and if the label's top edge is above the grid "
            f"altogether, Y1 is 0.")
    return value


# The longest reading that can be a reading. The 4XL head is 4.16" and the
# longest stock in the catalog is 4"; anything past a foot of paper is not a
# measurement of a label, it is a typo with a unit on it.
MAX_READING_MM = 305.0


async def h_stock_calibration(request: web.Request) -> web.Response:
    """Four coordinates in; what this roll does, in the roll's own words.

    The panel does no arithmetic on the way in and none on the way out: the
    numbers a person read go straight to `calibration.derive`, which is pure.
    That split is the whole reason this can be tested with the coordinates
    the owner actually read — a derivation spread across a request handler is
    one that can only be checked by printing.

    One answer stores nothing, and it is the honest kind of nothing: a
    rectangle whose own arithmetic does not close is a misread grid. 0.9.x
    had a second — the first half of a two-print hypothesis — and it is gone
    with the second print. There is one job, one grid and one answer.
    """
    state = panel(request)
    try:
        entry = state.stocks.require(request.match_info["stock_id"])
    except stock_store.UnknownStock as exc:
        return bad(exc.detail, 404)

    payload = await body(request)
    readings = payload.get("readings")
    # 0.11.0 sent one trailing band as `hold`; a panel served before this
    # update still does. One number, two spellings, and the newer one wins
    # where both arrive — the same carry-over the stock row makes.
    holds = payload.get("holds")
    if not isinstance(holds, dict):
        holds = {"trailing": payload.get("hold")}
    if not isinstance(readings, dict):
        return bad(
            "A calibration is the four coordinates of the label on the "
            "printed grid — post `readings` with `x1`, `y1` and `y2`, and "
            "`x2` unless the scale stops before the label's right-hand "
            "edge. `holds` rides beside them and is optional: how much of "
            "each edge to leave blank on purpose, keyed `leading`, "
            "`trailing`, `left` and `right`.")

    outcome = calibration.derive(
        calibration.Readings(
            x1=_reading(readings, "x1"),
            y1=_reading(readings, "y1"),
            y2=_reading(readings, "y2"),
            x2=_reading(readings, "x2", optional=True),
        ),
        entry,
        # Beside the readings rather than among them, because they are not
        # readings: the four coordinates say where the PAPER is and these
        # say where to print on it. They come off the same wire and through
        # the same bounds check, and an empty box is 0.0 — which here is a
        # real answer meaning "hold nothing back" rather than a missing one.
        holds={side: _reading(holds, side, optional=True) or 0.0
               for side in calibration.HOLD_SIDES},
        now=time.time())

    updated = entry
    if outcome.calibration is not None:
        updated = state.stocks.put(stock_store.replace(
            entry, calibration=outcome.calibration, builtin=False))
        state.mirror_state()
    return ok(outcome.as_dict(), stock=state._stock_row(updated),
              stocks=[state._stock_row(s) for s in state.stocks.all()])


async def h_stock_calibration_clear(request: web.Request) -> web.Response:
    """Forget what was measured and print exactly what shipped.

    Not a reset to a guessed default — to nothing. An uncalibrated roll gets
    byte-for-byte the job this add-on has always sent, which is the promise
    every measurement here is added under and the only thing that makes a
    calibration safe to try.
    """
    state = panel(request)
    try:
        entry = state.stocks.require(request.match_info["stock_id"])
    except stock_store.UnknownStock as exc:
        return bad(exc.detail, 404)
    updated = state.stocks.put(stock_store.replace(
        entry, calibration=stock_store.Calibration(), builtin=False))
    state.mirror_state()
    return ok(stock=state._stock_row(updated),
              stocks=[state._stock_row(s) for s in state.stocks.all()])


async def h_stock_delete(request: web.Request) -> web.Response:
    state = panel(request)
    stock_id = request.match_info["stock_id"]
    in_use = [r.side for r in state.bays() if r.stock == stock_id]
    if in_use:
        return bad(
            f"That stock is loaded in the {' and '.join(in_use)} roll. "
            f"Unload it first, or the panel would be checking labels against "
            f"a stock it no longer has.", 409)
    # A bay this printer does not have may still name it (`Panel.bays`).
    for roll in state.rolls.all():
        if roll.stock == stock_id:
            state.rolls.unload(roll.side)
    state.stocks.remove(stock_id)
    state.mirror_state()
    return ok(stocks=[state._stock_row(s) for s in state.stocks.all()])


async def h_stock_restore(request: web.Request) -> web.Response:
    state = panel(request)
    state.stocks.restore(request.match_info["stock_id"])
    state.mirror_state()
    return ok(stocks=[state._stock_row(s) for s in state.stocks.all()])


# -- rolls ------------------------------------------------------------------
async def h_roll_set(request: web.Request) -> web.Response:
    state = panel(request)
    side = request.match_info["side"]
    payload = await body(request)
    stock_id = str(payload.get("stock", "") or "")
    try:
        entry = state.stocks.require(stock_id)
    except stock_store.UnknownStock as exc:
        return bad(exc.detail, 404)
    count = payload.get("remaining")
    if count in (None, ""):
        count = entry.per_roll
    try:
        roll = state.rolls.load_roll(
            side, entry.id, count=int(_amount(count, "The count")),
            note=str(payload.get("note", "") or ""))
    except loaded.UnknownSide as exc:
        return bad(exc.detail, 404)
    state.mirror_state()
    return ok(roll=roll.as_dict(),
              rolls=[r.as_dict() for r in state.rolls.all()])


async def h_roll_clear(request: web.Request) -> web.Response:
    state = panel(request)
    try:
        state.rolls.unload(request.match_info["side"])
    except loaded.UnknownSide as exc:
        return bad(exc.detail, 404)
    state.mirror_state()
    return ok(rolls=[r.as_dict() for r in state.rolls.all()])


# -- rendering and printing -------------------------------------------------
async def h_preview(request: web.Request) -> web.Response:
    """A PNG of the label exactly as it will print.

    Exactly as it will print: same renderer, same threshold, same head width,
    same clipping. The scale is nearest-neighbour so a dot stays a dot — a
    smoothed preview shows soft edges the printer cannot make, and the
    preview's whole value is being believed.
    """
    state = panel(request)
    payload = await body(request)
    scale = max(1, min(8, int(_amount(
        payload.get("scale", state.settings.get("preview_scale", 2)), "Scale"))))
    document = payload.get("label") or payload
    parsed, entry, rendered = await asyncio.to_thread(_render, state, document)
    # `view: "canvas"` is the designer asking for the label the way it is
    # DRAWN rather than the way it prints: the same sheet turned back by the
    # label's own rotate, so a 90° tube wrap arrives as the long strip the
    # overlay's coordinates describe. Everything else — the Quick tab, the
    # Templates tab, the card — wants the sheet, because that is what comes
    # out of the printer and a preview is for being believed.
    view = str(payload.get("view", "") or "sheet")
    turn = parsed.rotate if view == "canvas" else 0
    # And cropped to the printable box, which is the rest of "the way it is
    # drawn": the sheet carries the stock's margin, the band this roll's
    # printer cannot reach and any edge held clear as blank paper around the
    # artwork, and a designer that showed them would be asking somebody to
    # lay a label out and then move it off the parts that were never
    # available. Cropped, the picture is exactly the canvas the overlay's
    # millimetres describe.
    # Taken off the render rather than re-derived here: `render` is what
    # decided where the canvas went, and on continuous stock the sheet's
    # length is the artwork's rather than the stock row's — a second
    # computation would agree on every die-cut label and quietly disagree on
    # those.
    box = rendered.box_dots if view == "canvas" else None
    png = await asyncio.to_thread(rendered.png, scale, turn=turn, box=box)
    return web.Response(
        body=png, content_type="image/png",
        headers={
            "Cache-Control": "no-store",
            "X-Label-View": "canvas" if view == "canvas" else "sheet",
            "X-Label-Dots": f"{rendered.across_dots}x{rendered.feed_dots}",
            "X-Label-Notes": json.dumps(rendered.notes),
            # The same messages with the element each belongs to, so the
            # designer can outline the box that is wrong instead of printing
            # a sentence under a canvas with six boxes on it. `notes` is
            # unchanged, because five other things read it.
            "X-Label-Problems": json.dumps(rendered.problems),
        })


async def h_print(request: web.Request) -> web.Response:
    state = panel(request)
    payload = await body(request)
    document = payload.get("label") or {}
    copies = max(1, min(500, int(_amount(payload.get("copies", 1) or 1, "Copies"))))
    side_wanted = str(payload.get("side", "") or "")

    parsed, entry, rendered = await asyncio.to_thread(_render, state, document)
    side, notes = state.resolve_side(entry.id, side_wanted)
    result = await _send(state, rendered, stock=entry, side=side,
                         copies=copies)

    state.consume(side, copies)
    record = state.record(
        stock=entry.id, side=side, copies=copies, title=_title(document),
        label=parsed.as_dict(), source=str(payload.get("source", "panel")),
        template=str(payload.get("template", "") or ""),
        printer=(state.chosen().key if state.chosen() else ""))
    state.mirror_state()
    return ok(printed=copies, side=side, entry=record.as_dict(),
              notes=notes + rendered.notes, **result)


async def h_quick(request: web.Request) -> web.Response:
    """A word in, a label out — previewed or printed in one call.

    One route for both because the quick path is one thought: you type, you
    look, you print. Splitting it into a preview endpoint and a print
    endpoint would make the panel fit the text twice and risk the two
    disagreeing, which on this path is the label coming out at a size other
    than the one on screen.
    """
    state = panel(request)
    payload = await body(request)
    text = str(payload.get("text", "") or "")
    stock_id = str(payload.get("stock") or state.quick_stock())

    try:
        entry = state.stocks.require(stock_id)
    except stock_store.UnknownStock as exc:
        return bad(exc.detail, 404)

    rotate = payload.get("rotate")
    if rotate is None:
        # The stock's own answer, not a global switch. Which way text sits
        # on a label is a property of the label — a cryo wrap reads along
        # the roll and an address label reads across it, always — so it is
        # remembered per stock and corrected once, rather than being a
        # question on every print or one setting covering stocks that
        # disagree with each other.
        rotate = entry.natural_turn

    try:
        fitted = await asyncio.to_thread(
            quick.fit, text, entry,
            font=str(payload.get("font") or state.settings.get("default_font")),
            rotate=int(_amount(rotate, "Rotate")),
            uppercase=bool(payload.get("uppercase",
                                       state.settings.get("quick_uppercase"))),
            max_mm=(_amount(payload["max_mm"], "The largest size")
                    if payload.get("max_mm") else None),
        )
    except ValueError as exc:
        # quick.fit raises exactly one, and its text is written for a person
        # ("There is nothing to print — type a word first.").
        return bad(str(exc))

    document = fitted.label.as_dict()
    parsed, entry, rendered = await asyncio.to_thread(_render, state, document)

    if not payload.get("print"):
        scale = max(1, min(8, int(_amount(payload.get("scale", 2), "Scale"))))
        png = await asyncio.to_thread(rendered.png, scale)
        import base64  # noqa: PLC0415
        return ok(label=document, fit=fitted.as_dict(),
                  notes=rendered.notes,
                  png="data:image/png;base64,"
                      + base64.b64encode(png).decode())

    copies = max(1, min(500, int(_amount(payload.get("copies", 1) or 1, "Copies"))))
    side, notes = state.resolve_side(entry.id, str(payload.get("side", "") or ""))
    result = await _send(state, rendered, stock=entry, side=side,
                         copies=copies)
    state.consume(side, copies)
    record = state.record(
        stock=entry.id, side=side, copies=copies,
        title=" ".join(filter(None, fitted.lines)),
        label=document, source=str(payload.get("source", "quick")),
        printer=(state.chosen().key if state.chosen() else ""))
    state.mirror_state()
    return ok(printed=copies, side=side, label=document, fit=fitted.as_dict(),
              entry=record.as_dict(), notes=notes + rendered.notes, **result)


async def h_quick_stock(request: web.Request) -> web.Response:
    """Choose the label a text print lands on, for every surface at once.

    The Quick tab and the Lovelace card each kept their own answer — one in
    the browser, one taken off whichever roll the card listed first — and on
    a Twin Turbo they named different rolls for the same word (#1174). The
    default stock is the one answer; this is how either of them changes it,
    and the state mirror is how the other one hears.
    """
    state = panel(request)
    payload = await body(request)
    stock_id = str(payload.get("stock") or "")
    try:
        entry = state.stocks.require(stock_id)
    except stock_store.UnknownStock as exc:
        return bad(exc.detail, 404)
    state.settings.update({"default_stock": entry.id})
    state.mirror_state()
    return ok(quick_stock=state.quick_stock())


# -- templates --------------------------------------------------------------
async def h_templates(request: web.Request) -> web.Response:
    return ok(templates=panel(request).template_rows())


async def h_template_put(request: web.Request) -> web.Response:
    state = panel(request)
    payload = await body(request)
    name = str(payload.get("name", "") or "").strip()
    if not name:
        return bad("A template needs a name — it is what you pick it by, and "
                   "what an automation calls it.")
    document = payload.get("label") or {}
    try:
        parsed = label_doc.Label.from_dict(document)
    except label_doc.LabelError as exc:
        return bad(exc.args[0] if exc.args else "That label cannot be read.")

    declared = {f.get("key"): f for f in (payload.get("fields") or [])
                if isinstance(f, dict) and f.get("key")}
    # The fields are taken from the LABEL, not from what the client sent:
    # the placeholders in the document are the truth about what this template
    # needs, and a declared field that no longer appears is a box on the form
    # that fills nothing.
    found = template_store.placeholders(parsed.as_dict())
    builtin = set(template_store.builtin_now())
    fields = [
        template_store.Field(
            key=key,
            label=str(declared.get(key, {}).get("label", "") or ""),
            default=str(declared.get(key, {}).get("default", "") or ""),
            hint=str(declared.get(key, {}).get("hint", "") or ""),
            multiline=bool(declared.get(key, {}).get("multiline", False)),
            optional=bool(declared.get(key, {}).get("optional", False)),
            days=bool(declared.get(key, {}).get("days", False)),
        )
        for key in found if key not in builtin
    ]

    entry = template_store.Template(
        id=str(payload.get("id", "") or ""),
        name=name,
        label=parsed.as_dict(),
        fields=fields,
        description=str(payload.get("description", "") or ""),
        icon=str(payload.get("icon", "") or "mdi:label"),
        copies=max(1, int(_amount(payload.get("copies", 1) or 1, "Copies"))),
        pinned=bool(payload.get("pinned", False)),
    )
    saved = state.templates.put(entry)
    state.mirror_state()
    return ok(template=saved.as_dict(),
              templates=state.template_rows())


async def h_template_delete(request: web.Request) -> web.Response:
    state = panel(request)
    if not state.templates.remove(request.match_info["template_id"]):
        return bad("That template is already gone.", 404)
    state.mirror_state()
    return ok(templates=state.template_rows())


def _values(payload: dict) -> dict:
    values = payload.get("fields") or {}
    return values if isinstance(values, dict) else {}


def _fill(state: Panel, template, payload: dict) -> tuple[dict, list[str]]:
    values = _values(payload)
    label, fields = template.form()
    defaults = {f.key: f.default for f in fields if f.default}
    merged = {**defaults, **{k: v for k, v in values.items() if v not in (None, "")}}
    for field in fields:
        if field.days and field.key in merged:
            day = template_store.days_from_today(merged[field.key])
            if day is None:
                raise _refuse(f"{template.name} works out a date from a whole "
                              f"number of days, like 5.")
            merged[field.key] = day
    return template_store.apply_fields(
        state.on_paper(label), merged,
        optional=frozenset(f.key for f in fields if f.optional))


async def h_template_preview(request: web.Request) -> web.Response:
    state = panel(request)
    payload = await body(request)
    try:
        template = state.templates.resolve(request.match_info["template_id"])
    except template_store.UnknownTemplate as exc:
        return bad(exc.detail, 404)
    document, missing = _fill(state, template, payload)
    parsed, entry, rendered = await asyncio.to_thread(_render, state, document)
    scale = max(1, min(8, int(_amount(payload.get("scale", 2), "Scale"))))
    png = await asyncio.to_thread(rendered.png, scale)
    import base64  # noqa: PLC0415
    return ok(label=document, missing=missing, notes=rendered.notes,
              png="data:image/png;base64," + base64.b64encode(png).decode())


async def h_template_print(request: web.Request) -> web.Response:
    state = panel(request)
    payload = await body(request)
    try:
        template = state.templates.resolve(request.match_info["template_id"])
    except template_store.UnknownTemplate as exc:
        return bad(exc.detail, 404)

    document, missing = _fill(state, template, payload)
    if missing and payload.get("require_fields", True):
        # A blank field is a refusal here and a warning in the designer, and
        # that difference is the point: the designer has a person looking at
        # the preview, and this call is usually an automation that will
        # otherwise print fifty labels with a hole in them.
        return bad(
            f"{template.name} still needs: {', '.join(missing)}.",
            422, missing=missing)
    # A field the template has nowhere to put is SAID, never refused: it
    # used to vanish without a word (#784, `lesson: 29` dropped and lesson
    # 16 printed), but an automation or a card still sending a field the
    # template has since lost must not start failing after an update.
    unknown = template.unknown(_values(payload))
    taken = ", ".join(f.key for f in template.form()[1]) or "no fields"
    said = (f"{template.name} has no field called "
            f"{', '.join(unknown)} — it takes: {taken}.") if unknown else ""

    copies = max(1, min(500, int(_amount(
        payload.get("copies", template.copies) or 1, "Copies"))))
    parsed, entry, rendered = await asyncio.to_thread(_render, state, document)
    side, notes = state.resolve_side(entry.id, str(payload.get("side", "") or ""))
    result = await _send(state, rendered, stock=entry, side=side,
                         copies=copies)

    state.consume(side, copies)
    # The number this label carries: the one sent, or the template's own
    # when none was, because that is the one on the label.
    number = (str(_values(payload).get(template_store.NUMBER_FIELD, "") or "").strip()
              or next((f.default for f in template.form()[1]
                       if f.key == template_store.NUMBER_FIELD), ""))
    state.templates.used(template.id)
    record = state.record(
        number=number,
        stock=entry.id, side=side, copies=copies,
        title=_title(document, template.name), label=parsed.as_dict(),
        source=str(payload.get("source", "template")), template=template.name,
        printer=(state.chosen().key if state.chosen() else ""))
    state.mirror_state()
    return ok(printed=copies, side=side, entry=record.as_dict(),
              missing=missing, notes=([said] if said else []) + notes
              + rendered.notes, **result)


# -- history ----------------------------------------------------------------
async def h_history(request: web.Request) -> web.Response:
    limit = int(_amount(request.query.get("limit", 50) or 50, "Limit"))
    entries = panel(request).history.all(limit)
    return ok(history=await asyncio.to_thread(history_rows.rows, entries))


async def h_reprint(request: web.Request) -> web.Response:
    state = panel(request)
    payload = await body(request)
    wanted = request.match_info["entry_id"]
    if wanted == "latest":
        entry = next(iter(state.history.all(1)), None)
        if entry is None:
            return bad("Nothing has been printed yet.", 404)
    else:
        entry = state.history.get(wanted)
        if entry is None:
            return bad("That print is no longer in the history.", 404)

    copies = max(1, min(500, int(_amount(
        payload.get("copies", entry.copies) or 1, "Copies"))))
    # `today`: the same label with today's date where it has its print date.
    label, dated = entry.label, None
    if payload.get("today"):
        redated = history_rows.redated(entry)
        if redated is None:
            return bad("That label does not carry only the day it was printed. "
                       "Use Edit to change it.")
        label, _, dated = redated
    parsed, stock_entry, rendered = await asyncio.to_thread(_render, state, label)
    # The bay is found from the stock, as for any other print: the roll may
    # have been moved to the other side since. The side it came out of last
    # time only decides when neither bay is said to hold this stock.
    side_wanted = str(payload.get("side", "") or "")
    if not side_wanted and not state.side_for(stock_entry.id):
        side_wanted = entry.side
    side, notes = state.resolve_side(stock_entry.id, side_wanted)
    result = await _send(state, rendered, stock=stock_entry, side=side,
                         copies=copies)

    state.consume(side, copies)
    record = state.record(
        stock=stock_entry.id, side=side, copies=copies,
        title=_title(label, entry.title) if dated else entry.title,
        label=label, dated=bool(dated), source="reprint", template=entry.template,
        number=entry.number,
        printer=(state.chosen().key if state.chosen() else ""))
    state.mirror_state()
    return ok(printed=copies, side=side, entry=record.as_dict(), dated=dated,
              notes=notes + rendered.notes, **result)


async def h_history_clear(request: web.Request) -> web.Response:
    state = panel(request)
    state.history.clear()
    state.mirror_state()
    return ok(history=[])


# -- fonts ------------------------------------------------------------------
# A day: the sample for a given family and text never changes, and the picker
# asks for one image per font every time it opens.
FONT_SAMPLE_CACHE = "max-age=86400"


async def h_font_sample(request: web.Request) -> web.Response:
    """This font, drawn by the renderer that prints labels.

    A picker whose preview is a CSS font-family shows the browser's idea of
    "Monospace" beside a label that will print in DejaVu Sans Mono — which is
    the exact failure a font preview exists to prevent. So the sample comes
    off `render.image`, and what you pick is what comes out of the printer.
    """
    key = request.match_info["font_key"]
    if key not in fonts.catalog():
        # The key is echoed by NAME only — `_for_log`-clean and quoted by the
        # JSON encoder — because it arrives off the wire and this is a
        # message that goes back over it. The list is what makes the answer
        # useful; the typo is what makes it findable.
        return bad(f"There is no font called {key!r} on this machine. "
                   f"Known: {', '.join(sorted(fonts.catalog()))}.", 404)
    text = str(request.query.get("text", "") or "")[
        :render_image.SAMPLE_MAX_CHARS] or render_image.SAMPLE_TEXT
    png = await asyncio.to_thread(render_image.sample_png, text, key)
    return web.Response(body=png, content_type="image/png",
                        headers={"Cache-Control": FONT_SAMPLE_CACHE})


# -- settings ---------------------------------------------------------------
async def h_settings_get(request: web.Request) -> web.Response:
    return ok(settings=panel(request).settings.all())


async def h_settings_put(request: web.Request) -> web.Response:
    state = panel(request)
    payload = await body(request)
    updated = state.settings.update(payload.get("settings") or payload)
    state.mirror_state()
    return ok(settings=updated)


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
def _reason(response) -> str:
    """The sentence a refusal answers with, for its line in the log."""
    if getattr(response, "content_type", "") != "application/json":
        return ""
    try:
        said = json.loads(response.body)["error"]
    except (KeyError, TypeError, ValueError):
        return ""
    return _for_log(said, 300)


class QuietAccessLogger(AbstractAccessLogger):
    """Successful polls are not news.

    The Lovelace card and the panel both poll `/api/state`, so at the default
    level a working install writes a line every couple of seconds and the
    add-on log becomes useless for the one thing it is for. Failures always
    log, on one line with the reason the caller was given, and
    `log_level: debug` turns everything back on.

    It subclasses `AbstractAccessLogger` because `run_app` type-checks the
    class it is handed, and the version that shipped did not — it was a
    plain class with a duck-typed `log`, which every test instantiated
    directly and therefore never type-checked. The add-on started, wrote
    "listening on 0.0.0.0:8097", and died on the next line with

        TypeError: access_log_class must be subclass of
        aiohttp.abc.AbstractAccessLogger

    The base class also owns `__init__`, taking (logger, log_format) — which
    is what `run_app` passes and what a test has to pass too.
    """

    QUIET = ("/api/state", "/api/health", "/api/printers")

    def log(self, request, response, time_taken):  # noqa: D102
        status = getattr(response, "status", 0)
        path = getattr(request, "path", "")
        # The prefix test is on the REAL path and the log line carries the
        # cleaned one: sanitising first would let a crafted path match a
        # quiet prefix it does not have, which is a request that goes
        # unlogged rather than a forged line — quieter, and worse.
        quiet = status < 400 and any(path.startswith(p) for p in self.QUIET)
        method = _for_log(getattr(request, "method", "?"), 8)
        if quiet:
            self.logger.debug("%s %s %s", method, _for_log(path), status)
            return
        failed = status >= 400
        reason = _reason(response) if failed else ""
        self.logger.log(logging.WARNING if failed else logging.INFO,
                        "%s %s %s (%.0fms)%s", method, _for_log(path), status,
                        time_taken * 1000, f": {reason}" if reason else "")


def _asset(name: str, content_type: str):
    """One of the panel's own files, by name.

    The name is a literal at every call site — never anything off the wire —
    which is what makes this safe where serving a directory was not.
    """
    path = PANEL_DIR / name

    async def handler(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(path, headers={"Content-Type": content_type})

    return handler


@web.middleware
async def json_errors(request: web.Request, handler):
    """Every failure leaves as JSON with a sentence in it.

    An aiohttp HTTPException renders as an HTML page by default, and an HTML
    page reaching the bridge is an automation trace saying `<!DOCTYPE html>`.
    A raised `PrintRefused` already carries its JSON body, which is why the
    content type is checked rather than the class.
    """
    try:
        return await handler(request)
    except web.HTTPException as exc:
        if exc.content_type == "application/json":
            raise
        return web.json_response(
            {"ok": False, "error": exc.reason or "request failed"},
            status=exc.status)
    except Exception:  # noqa: BLE001 - the panel must not 500 silently
        # The traceback goes to the log and the exception's text does not go
        # to the caller: an unexpected error is by definition one whose
        # message nobody here wrote, so it may name a path, a library
        # internal or a value from somewhere else entirely.
        log.exception("Unhandled error on %s", _for_log(request.path))
        return web.json_response(
            {"ok": False,
             "error": "BRUH Print hit an unexpected error. The add-on log "
                      "has the traceback — it is the one thing worth "
                      "attaching to a bug report."},
            status=500)


# Another app may read; the two previews are POSTs that only draw a PNG.
GUARD = ingress_guard("BRUH Print", reader_posts=(
    r"/api/preview", r"/api/template/[^/]+/preview"))


# How often the mirror is brought up to date with nobody pressing anything.
# The integration calls the app stopped after three of these
# (STALE_SECONDS in its const.py).
MIRROR_EVERY_S = 60


async def keep_mirrored(app: web.Application):
    async def _loop() -> None:
        while True:
            await asyncio.sleep(MIRROR_EVERY_S)
            try:
                # The bus walk opens the printer to read its name, and one
                # that does not answer takes seconds to give up on. Done in
                # a thread; the mirror then reads the list this leaves.
                await asyncio.to_thread(app[PANEL_KEY].discover)
                app[PANEL_KEY].mirror_state()
            except Exception:  # noqa: BLE001 - one bad pass must not end it
                log.exception("Could not refresh the state mirror")

    task = asyncio.create_task(_loop())
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


def build_app(state: Panel | None = None) -> web.Application:
    app = web.Application(middlewares=[GUARD, json_errors],
                          client_max_size=MAX_BODY_BYTES)
    app[PANEL_KEY] = state or Panel()
    app.cleanup_ctx.append(keep_mirrored)

    add = app.router.add_route
    app.router.add_get("/api/health", h_health)
    app.router.add_get("/api/state", h_state)

    app.router.add_get("/api/printers", h_printers)
    app.router.add_post("/api/printer/select", h_printer_select)
    app.router.add_get("/api/printer/status", h_printer_status)
    app.router.add_post("/api/printer/calibrate", h_printer_calibrate)
    app.router.add_post("/api/printer/check", h_printer_check)
    app.router.add_post("/api/printer/feed", h_printer_feed)
    app.router.add_get("/api/printer/usb", h_printer_usb)

    app.router.add_get("/api/stocks", h_stocks)
    app.router.add_post("/api/stock", h_stock_put)
    app.router.add_post("/api/stock/{stock_id}/swap", h_stock_swap)
    app.router.add_post("/api/stock/{stock_id}/turn", h_stock_turn)
    app.router.add_post("/api/stock/{stock_id}/calibration",
                        h_stock_calibration)
    add("DELETE", "/api/stock/{stock_id}/calibration",
        h_stock_calibration_clear)
    app.router.add_post("/api/stock/{stock_id}/restore", h_stock_restore)
    add("DELETE", "/api/stock/{stock_id}", h_stock_delete)

    app.router.add_post("/api/roll/{side}", h_roll_set)
    add("DELETE", "/api/roll/{side}", h_roll_clear)

    app.router.add_post("/api/preview", h_preview)
    app.router.add_post("/api/print", h_print)
    app.router.add_post("/api/quick", h_quick)

    app.router.add_get("/api/templates", h_templates)
    app.router.add_post("/api/template", h_template_put)
    add("DELETE", "/api/template/{template_id}", h_template_delete)
    app.router.add_post("/api/template/{template_id}/preview",
                        h_template_preview)
    app.router.add_post("/api/template/{template_id}/print", h_template_print)

    app.router.add_get("/api/history", h_history)
    add("DELETE", "/api/history", h_history_clear)
    app.router.add_post("/api/history/{entry_id}/reprint", h_reprint)

    app.router.add_get("/api/font/{font_key}/sample.png", h_font_sample)

    app.router.add_get("/api/settings", h_settings_get)
    app.router.add_post("/api/settings", h_settings_put)
    app.router.add_post("/api/quick/stock", h_quick_stock)

    # The UI last, so a static file can never shadow an API route.
    #
    # Four named routes rather than `add_static(PANEL_DIR)`, which served the
    # whole panel directory: `GET /static/server.py` answered 200 with this
    # file, and so did every module under `stores/` and `dymo/`. Nothing in
    # there is a secret — this add-on holds no credential — but an add-on
    # serving its own source tree is a mistake waiting to become one, and
    # naming the four files that ARE assets costs three lines.
    app.router.add_get("/", _asset("index.html", "text/html"))
    app.router.add_get("/index.html", _asset("index.html", "text/html"))
    app.router.add_get("/style.css", _asset("style.css", "text/css"))
    app.router.add_get("/app.js", _asset("app.js", "application/javascript"))
    app.router.add_get("/history.js", _asset("history.js", "application/javascript"))
    app.router.add_get("/changelog.js", _asset("changelog.js", "application/javascript"))
    app.router.add_get("/CHANGELOG.md", _asset("../CHANGELOG.md", "text/markdown; charset=utf-8"))
    app.router.add_get("/favicon.svg", _asset("favicon.svg", "image/svg+xml"))
    return app


def main() -> None:
    level = os.environ.get("BRUH_PRINT_LOG_LEVEL", "info").upper()
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="[panel %(asctime)s] %(levelname)s %(message)s",
        datefmt="%H:%M:%S")

    port = int(os.environ.get("BRUH_PRINT_PANEL_PORT", DEFAULT_PORT))
    state = Panel()
    try:
        state.templates.add_food()
    except OSError as exc:
        log.warning("Could not add the Food template: %s", exc)
    state.mirror_state()

    # "Listening" is said by the callback `run_app` invokes once every site
    # is actually up, not by a line above the call that runs whether it works
    # or not. v0.1.0 logged "listening on 0.0.0.0:8097" immediately above the
    # traceback proving it was not — which is BRight's `panel_port` lesson
    # word for word, repeated in a new add-on: a log that claims a thing
    # before doing it is a log that sends whoever reads it past the failure.
    log.info("Starting the BRUH Print panel on %s:%s", BIND_HOST, port)
    web.run_app(build_app(state), host=BIND_HOST, port=port,
                access_log_class=QuietAccessLogger,
                access_log=logging.getLogger("bruh_print.access"),
                print=lambda *_args: log.info(
                    "BRUH Print panel listening on %s:%s", BIND_HOST, port))


if __name__ == "__main__":
    main()
