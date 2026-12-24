#!/usr/bin/env python3
"""Saved sign-ins: the household's usernames and passwords for sites, typed
into a sign-in page by an errand driven like a person.

Owner: "a credential manager. A place I can enter those in BRUH Browser, you
have access to them, and can enter them into websites as necessary to log in."

**A password goes in and never comes out as text.** The panel's page saves
one (`save`) and lists sign-ins without it (`public`); no route, no tool
answer, no progress line, no report carries it. The model asks for a sign-in
by its id and a field (`mcp__desktop__sign_in`); `hands_mcp` types it into the
page key by key and tells the model only that it did. So a password is never
in the model's context, its transcript or the errand log, and a page cannot
talk the model into reading one out.

**A sign-in is typed only on its own site.** Before typing, `hands_mcp`
reads the address Chrome shows (`current_host`: ctrl+l, ctrl+c, Escape: the
address bar's own copy, refused when a page could have made it) and `for_host`
answers only sign-ins whose site is that host or a parent of it (`amazon.com` serves
`www.amazon.com`, never `amazon.com.evil.example` or `amaz0n.com`), and only
over https. A page that asks for the Amazon password on another site gets
nothing, whatever it says.

**Stored as a file only this add-on's user can read** (`/data/secrets`, 0700,
the file 0600, written atomically), and kept out of Home Assistant's backups
(`backup_exclude: secrets/**`), which are unencrypted unless somebody opts in:
after a restore they are entered again. It is not encrypted on disk: a key
would sit on the same disk. The panel is for administrators only
(`panel_admin`), and no token route reaches these (brAIn cannot list them).

**A file that is there and cannot be read is never "none saved"**
(`Unreadable`): written over, every sign-in in it would be gone. A damaged one
is moved aside whole when a new sign-in is saved (`_start_again`, a rename
in the same folder, so its owner, its mode and its place outside backups stay),
and one that would not open is left alone and nothing is written.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import browser_atomic

log = logging.getLogger("bruh_browser.vault")

PATH = Path(os.environ.get("BROWSER_CREDENTIALS", "/data/secrets/credentials.json"))
MAX_ENTRIES = 100
MAX_SITE = 253
MAX_USER = 200
MAX_PASSWORD = 200
MAX_LABEL = 60
FIELDS = ("username", "password")
HOST = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}$")


def site_of(text: str) -> str:
    """`https://www.Amazon.com/ap/signin` or `amazon.com` → `amazon.com`;
    "" when it names no site."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    try:
        host = (urlsplit(raw).hostname or "").strip(".").lower()
        host = host.encode("idna").decode("ascii")
    except (ValueError, UnicodeError):
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host if HOST.match(host) else ""


def host_of_url(url: str) -> tuple[str, str]:
    """(scheme, host) of the address Chrome shows; ("", "") for none."""
    raw = str(url or "").strip()
    try:
        parts = urlsplit(raw)
        host = (parts.hostname or "").strip(".").lower().encode("idna").decode("ascii")
    except (ValueError, UnicodeError):
        return "", ""
    return (parts.scheme or "").lower(), host


def serves(site: str, host: str) -> bool:
    """The saved site is this host, or a parent domain of it."""
    return bool(site) and (host == site or host.endswith("." + site))


def _clean(text, limit: int) -> str:
    """One line, no control characters, at most `limit`."""
    out = "".join(ch for ch in str(text or "") if ch.isprintable())
    return out.strip()[:limit]


class Unreadable(Exception):
    """The sign-ins file is there and could not be read. Its text is for the
    person, and carries nothing from the file."""

    def __init__(self, damaged: bool):
        self.damaged = damaged
        super().__init__(
            "The saved sign-ins could not be read: their file is damaged. Adding one "
            "starts a new list and keeps the damaged file." if damaged else
            "The saved sign-ins could not be opened. Restart BRUH Browser and try again.")


class Vault:
    def __init__(self, path: Path | str = PATH, now=time.time):
        self.path = Path(path)
        self.now = now
        self.lock = threading.Lock()

    def _read(self) -> list[dict]:
        """The rows; none when there is no file yet. Raises `Unreadable`."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except OSError as exc:
            log.warning("The saved sign-ins could not be opened: %s", exc)
            raise Unreadable(damaged=False) from None
        except (ValueError, RecursionError):
            raise Unreadable(damaged=True) from None
        rows = data.get("sign_ins") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise Unreadable(damaged=True)
        return [r for r in rows if isinstance(r, dict) and r.get("id")]

    def _start_again(self, rows: list[dict]) -> None:
        """A new list in place of a damaged file, which is kept whole beside it
        for somebody to recover, and put back when the new one cannot be written."""
        aside = self.path.with_name(f"{self.path.name}.unreadable-{int(self.now() * 1000)}")
        os.rename(self.path, aside)
        try:
            self._write(rows)
        except BaseException:
            os.rename(aside, self.path)
            raise
        log.warning("The saved sign-ins could not be read; the damaged file is kept as %s "
                    "and a new list was started.", aside)

    def _write(self, rows: list[dict]) -> None:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            os.chmod(self.path.parent, 0o700)
        except OSError:
            pass
        browser_atomic.write_json(self.path, {"sign_ins": rows}, mode=0o600)

    @staticmethod
    def _public(row: dict) -> dict:
        return {"id": row["id"], "site": row.get("site", ""), "label": row.get("label", ""),
                "username": row.get("username", ""),
                "has_password": bool(row.get("password")),
                "updated_at": row.get("updated_at")}

    def public(self) -> list[dict]:
        """Every sign-in, without its password. Raises `Unreadable`."""
        with self.lock:
            rows = self._read()
        return sorted((self._public(r) for r in rows), key=lambda r: (r["site"], r["username"]))

    def save(self, site: str, username: str, password: str = "", label: str = "",
             entry_id: str = "") -> tuple[dict | None, str]:
        """Add a sign-in, or change one (`entry_id`; an empty password keeps
        the one saved). (its public row, "") or (None, why not). With a
        damaged file, an added one starts a new list beside it and its row
        says so (`old_list_kept`); raises `Unreadable` otherwise."""
        host = site_of(site)
        if not host:
            return None, "Give the site as its address, for example amazon.com."
        user = _clean(username, MAX_USER)
        word = str(password or "")
        if len(word) > MAX_PASSWORD or any(ch in word for ch in "\r\n\t"):
            return None, f"A password is one line of at most {MAX_PASSWORD} characters."
        if not word.isprintable() and word:
            return None, "That password holds a character that cannot be typed."
        with self.lock:
            damaged = False
            try:
                rows = self._read()
            except Unreadable as exc:
                if entry_id or not exc.damaged:
                    raise
                rows, damaged = [], True
            if entry_id:
                row = next((r for r in rows if r["id"] == entry_id), None)
                if row is None:
                    return None, "That sign-in is no longer saved."
            else:
                if len(rows) >= MAX_ENTRIES:
                    return None, f"At most {MAX_ENTRIES} sign-ins are kept; remove one first."
                if not word:
                    return None, "Enter the password."
                row = {"id": secrets.token_hex(4)}
                rows.append(row)
            if not user:
                return None, "Enter the username or email for that site."
            row.update(site=host, username=user, label=_clean(label, MAX_LABEL),
                       updated_at=self.now())
            if word:
                row["password"] = word
            if damaged:
                self._start_again(rows)
            else:
                self._write(rows)
            return {**self._public(row), "old_list_kept": damaged}, ""

    def remove(self, entry_id: str) -> bool:
        with self.lock:
            rows = self._read()
            kept = [r for r in rows if r["id"] != entry_id]
            if len(kept) == len(rows):
                return False
            self._write(kept)
            return True

    def for_host(self, host: str) -> list[dict]:
        """The sign-ins for that host (its own site or a parent of it), with
        their passwords: for `hands_mcp` alone, never for a route."""
        host = str(host or "").lower()
        with self.lock:
            rows = self._read()
        return [r for r in rows if serves(r.get("site", ""), host)]
