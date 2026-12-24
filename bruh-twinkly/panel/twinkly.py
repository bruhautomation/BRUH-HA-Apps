"""Talking to one Twinkly over the local network.

Twinkly devices answer an HTTP API at http://<ip>/xled/v1/ (newer models
also at /xled/v2/, with a few endpoints renamed). It is not published by
Twinkly; it was worked out by the community (the `xled` and `ttls` projects;
`ttls` is what Home Assistant's own Twinkly integration uses), and this file
follows what those two do.

* `gestalt` answers without signing in: the model, how many bulbs, whether
  they have a white chip (`led_profile` RGB or RGBW).
* Everything else needs a token: POST `login` with a random challenge, then
  POST `verify`, then send `X-Auth-Token`. A token lasts about four hours,
  and **a device keeps one token at a time**: when Home Assistant's Twinkly
  integration signs in, ours stops working and the next call answers 401.
  So every call here signs in again once on a 401, and the live preview
  checks its token every few seconds (a UDP frame sent with a dead token is
  silently dropped; there is no answer to notice).
* Effects are *movies*: frames of raw bulb colours, uploaded once and then
  played by the device on its own. Firmware from about 2.5.6 keeps several
  (`movies/new` then `movies/full`, chosen with `movies/current`); older
  firmware keeps one (`led/movie/full` then `led/movie/config`).
* The live preview is *real-time* mode: set mode `rt`, then send frames by
  UDP to port 7777. The packet layout depends on the firmware (`rt_version`).
"""
from __future__ import annotations

import asyncio
import base64
import logging
import os
import socket
import time
import unicodedata

import aiohttp

_LOG = logging.getLogger("twinkly.device")

OK = 1000
RT_PORT = 7777
RT_CHUNK = 900  # bytes per real-time packet, v3: 300 RGB or 225 RGBW bulbs
# Lights that are there take a connection at once, even on weak Wi-Fi; an
# address nothing answers at would hold up the page and Home Assistant.
TIMEOUT = aiohttp.ClientTimeout(total=10, sock_connect=4)
UPLOAD_TIMEOUT = aiohttp.ClientTimeout(total=90)

CODES = {
    1001: "the tree reported an error",
    1101: "the tree refused a value",
    1102: "the tree reported an error",
    1103: "a value was too long for the tree",
    1104: "the tree could not read the request",
    1105: "the tree did not recognise a setting",
    1205: "the tree is busy updating its firmware",
}


class TwinklyError(Exception):
    """Something the tree said or did not say, as a sentence.

    `reply` is the start of what it answered, for the add-on's log. Only
    `request` sets it, never signing in: that answer holds the token."""

    def __init__(self, message: str = "", reply: str = ""):
        super().__init__(message)
        self.reply = "".join(ch if ch.isprintable() else " " for ch in reply)[:200].strip()

    def for_log(self) -> str:
        return f"{self} The lights answered: {self.reply}" if self.reply else str(self)


def _version_tuple(text: str) -> tuple[int, ...]:
    parts = []
    for piece in str(text or "").split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


NAME_MAX = 9


def movie_name(name: str, taken: set[str]) -> str:
    """The name a movie is stored under: `name` in plain letters and digits,
    nine at most ("Candy cane roll" is "Candycane"), numbered when a movie in
    the memory has it already. Some lights refuse a movie with a longer name
    (HTTP 400); the look's own name is kept here (`Tree.names`)."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    plain = "".join(ch for ch in plain if ch.isalnum()) or "Look"
    short, number = plain[:NAME_MAX], 2
    while short in taken:
        short = plain[:NAME_MAX - len(str(number))] + str(number)
        number += 1
    return short


class Twinkly:
    def __init__(self, host: str, session: aiohttp.ClientSession):
        self.host = host
        self._session = session
        self.api = None            # 1 or 2, found by gestalt()
        self.details: dict = {}
        self.firmware = ""
        self._token = ""
        self._token_bytes = b""
        self._expires = 0.0
        self.lock = asyncio.Lock()  # one multi-step operation at a time
        self._sock: socket.socket | None = None

    # -- basics -------------------------------------------------------------

    @property
    def base(self) -> str:
        return f"http://{self.host}/xled/v{self.api or 1}"

    @property
    def leds(self) -> int:
        return int(self.details.get("number_of_led") or 0)

    @property
    def profile(self) -> str:
        return "RGBW" if str(self.details.get("led_profile", "RGB")).upper() == "RGBW" else "RGB"

    def _check(self, body, what: str):
        result = body.get("result") if isinstance(body, dict) and isinstance(body.get("result"), dict) else body
        code = result.get("code") if isinstance(result, dict) else None
        if code == OK:
            return body
        reason = CODES.get(code, f"the tree answered code {code}" if code else "the tree's answer made no sense")
        raise TwinklyError(f"{what}: {reason}.", str(body))

    async def gestalt(self) -> dict:
        """Who this is. Finds the API version on the way."""
        last = None
        for api in ((self.api,) if self.api else (1, 2)):
            try:
                async with self._session.get(f"http://{self.host}/xled/v{api}/gestalt",
                                             timeout=TIMEOUT) as resp:
                    if resp.status != 200:
                        last = TwinklyError(f"{self.host} answered HTTP {resp.status}")
                        continue
                    body = await resp.json(content_type=None)
            except ValueError as err:
                last = err
                continue
            except (aiohttp.ClientError, asyncio.TimeoutError) as err:
                last = err
                break  # nothing there, so the other version is not there either
            if isinstance(body, dict) and body.get("number_of_led"):
                self.api = api
                self.details = body
                return body
            last = TwinklyError(f"{self.host} is not a Twinkly")
        if isinstance(last, TwinklyError):
            raise last
        raise TwinklyError(f"No Twinkly answered at {self.host}.")

    async def _login(self) -> None:
        if not self.api:
            await self.gestalt()
        challenge = base64.b64encode(os.urandom(32)).decode()
        try:
            async with self._session.post(f"{self.base}/login", json={"challenge": challenge},
                                          timeout=TIMEOUT) as resp:
                resp.raise_for_status()
                body = await resp.json(content_type=None)
            token = body["authentication_token"]
            lifetime = float(body.get("authentication_token_expires_in") or 14400)
            async with self._session.post(
                    f"{self.base}/verify",
                    json={"challenge-response": body.get("challenge-response", "")},
                    headers={"X-Auth-Token": token}, timeout=TIMEOUT) as resp:
                resp.raise_for_status()
        except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, ValueError, TypeError) as err:
            raise TwinklyError(f"Could not sign in to the tree at {self.host} ({err}).") from err
        self._token = token
        self._token_bytes = base64.b64decode(token)
        self._expires = time.monotonic() + max(60.0, lifetime - 120)

    async def request(self, method: str, path: str, *, json=None, data: bytes | None = None,
                      what: str = "", timeout=TIMEOUT, _again: bool = True):
        if not self._token or time.monotonic() >= self._expires:
            await self._login()
        headers = {"X-Auth-Token": self._token}
        if data is not None:
            headers["Content-Type"] = "application/octet-stream"
        try:
            async with self._session.request(method, f"{self.base}/{path}", json=json, data=data,
                                             headers=headers, timeout=timeout) as resp:
                if resp.status == 401 and _again:
                    self._token = ""
                    return await self.request(method, path, json=json, data=data, what=what,
                                              timeout=timeout, _again=False)
                if resp.status == 404:
                    raise NotSupported(path)
                if resp.status >= 400:
                    raise TwinklyError(f"{what or path}: the tree answered HTTP {resp.status}.",
                                       (await resp.read()).decode("utf-8", "replace"))
                body = await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise TwinklyError(f"The tree at {self.host} did not answer ({type(err).__name__}).") from err
        except ValueError as err:
            raise TwinklyError(f"{what or path}: the tree's answer made no sense.") from err
        return self._check(body, what or path)

    async def token_ok(self) -> bool:
        """Whether the token still works, signing in again if it does not."""
        try:
            await self.request("GET", self._mode_path)
            return True
        except TwinklyError:
            return False

    # -- state --------------------------------------------------------------

    @property
    def _mode_path(self) -> str:
        return "led/mode" if self.api != 2 else "application/mode"

    async def firmware_version(self) -> str:
        path = "fw/version" if self.api != 2 else "fw/ct1/version"
        try:
            body = await self.request("GET", path, what="Reading the firmware")
            self.firmware = str(body.get("version") or "")
        except (TwinklyError, NotSupported):
            self.firmware = self.firmware or ""
        return self.firmware

    async def mode(self) -> dict:
        body = await self.request("GET", self._mode_path, what="Reading the mode")
        return {"mode": body.get("mode", ""), "movie_id": body.get("movie", {}).get("id")
                if isinstance(body.get("movie"), dict) else body.get("id")}

    async def set_mode(self, mode: str) -> None:
        await self.request("POST", self._mode_path, json={"mode": mode}, what=f"Switching to {mode}")

    async def brightness(self) -> int | None:
        body = await self.request("GET", "led/out/brightness", what="Reading the brightness")
        if body.get("mode") == "disabled":
            return 100
        try:
            return int(body.get("value"))
        except (TypeError, ValueError):
            return None

    async def set_brightness(self, percent: int) -> None:
        value = max(0, min(100, int(percent)))
        await self.request("POST", "led/out/brightness",
                           json={"mode": "enabled", "type": "A", "value": value},
                           what="Setting the brightness")

    async def layout(self) -> dict:
        try:
            body = await self.request("GET", "led/layout/full", what="Reading the bulb map")
        except (TwinklyError, NotSupported):
            return {}
        source = str(body.get("source") or "")
        if body.get("synthesized"):
            source = "synthesized"
        return {"source": source, "coordinates": body.get("coordinates") or []}

    # -- movies -------------------------------------------------------------

    async def movies(self) -> dict | None:
        """The movies in memory and the room left, or None on older firmware."""
        try:
            body = await self.request("GET", "movies", what="Reading the tree's memory")
        except NotSupported:
            return None
        return {
            "movies": [m for m in (body.get("movies") or []) if isinstance(m, dict)],
            "available_frames": body.get("available_frames"),
            "max_capacity": body.get("max_capacity"),
        }

    async def current_movie(self) -> int | None:
        try:
            body = await self.request("GET", "movies/current", what="Reading the playing movie")
        except (NotSupported, TwinklyError):
            return None
        value = body.get("id")
        return int(value) if isinstance(value, int) else None

    async def upload(self, *, name: str, uid: str, data: bytes, frames: int, fps: int) -> int | None:
        """Write one movie into memory and return its id (None on old firmware)."""
        leds, profile = self.leds, self.profile
        listing = await self.movies()
        if listing is None:
            # Older firmware: one movie, replaced whole.
            await self.set_mode("off")
            await self.request("POST", "led/movie/full", data=data, timeout=UPLOAD_TIMEOUT,
                               what="Writing the look")
            await self.request("POST", "led/movie/config", what="Setting up the look",
                               json={"frame_delay": max(1, round(1000 / max(1, fps))),
                                     "leds_number": leds, "frames_number": frames})
            return None
        header = {
            "name": movie_name(name, {str(m.get("name")) for m in listing["movies"]}), "unique_id": uid,
            "descriptor_type": "rgbw_raw" if profile == "RGBW" else "rgb_raw",
            "leds_per_frame": leds, "frames_number": frames, "fps": fps,
        }
        # Tried while the tree keeps playing, so writing a second look does
        # not blank the first; some firmware wants the lights off to take a
        # new movie, so a refusal is tried once more that way.
        refused = None
        for attempt in (1, 2):
            try:
                await self.request("POST", "movies/new", json=header, what="Making room for the look")
                await self.request("POST", "movies/full", data=data, timeout=UPLOAD_TIMEOUT,
                                   what="Writing the look")
                break
            except NotSupported:
                raise
            except TwinklyError as err:
                if attempt == 2:
                    raise
                refused = err
                await self.set_mode("off")
        if refused:
            _LOG.info("The lights at %s took the look only when switched off. While playing: %s",
                      self.host, refused.for_log())
        after = await self.movies() or {"movies": []}
        for movie in after["movies"]:
            if str(movie.get("unique_id", "")).upper() == uid.upper():
                return movie.get("id")
        raise TwinklyError("The tree took the look but does not list it. Try again.")

    async def play_movie(self, movie_id: int | None) -> None:
        if movie_id is not None:
            await self.request("POST", "movies/current", json={"id": int(movie_id)},
                               what="Choosing the look")
        await self.set_mode("movie")

    async def delete_movies(self) -> None:
        await self.set_mode("off")
        await self.request("DELETE", "movies", what="Clearing the tree's memory")

    # -- real time ----------------------------------------------------------

    @property
    def udp_host(self) -> str:
        """The address alone: a host typed with a port (a test device) keeps 7777 for UDP."""
        host = self.host
        if host.count(":") == 1:
            host = host.split(":", 1)[0]
        return host.strip("[]")

    @property
    def rt_version(self) -> int:
        family = _version_tuple(self.firmware)
        if family >= (2, 4, 14):
            return 3
        if family >= (2, 0):
            return 2
        return 1 if family > (0,) else 3

    def send_frame(self, frame: bytes) -> None:
        """One real-time frame by UDP. Nothing answers; see token_ok()."""
        if not self._token_bytes:
            return
        if self._sock is None:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._sock.setblocking(False)
        token = self._token_bytes
        packets = []
        version = self.rt_version
        if version == 1:
            packets.append(b"\x01" + token + bytes([min(255, self.leds)]) + frame)
        elif version == 2:
            packets.append(b"\x02" + token + b"\x00" + frame)
        else:
            for index, start in enumerate(range(0, len(frame), RT_CHUNK)):
                packets.append(b"\x03" + token + b"\x00\x00" + bytes([index & 0xFF])
                               + frame[start:start + RT_CHUNK])
        for packet in packets:
            try:
                self._sock.sendto(packet, (self.udp_host, RT_PORT))
            except (BlockingIOError, OSError) as err:
                _LOG.debug("real-time frame to %s not sent: %s", self.host, err)

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None


class NotSupported(TwinklyError):
    """This firmware has no such endpoint."""
