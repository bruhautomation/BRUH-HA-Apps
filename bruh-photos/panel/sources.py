"""Reading a shared album from its link, with nobody signed in.

Neither Google nor Apple has an API for this, so each reader asks for what
the album's own public page asks for:

* Google Photos: the album's page carries its first 300 items as data
  (`AF_initDataCallback`), and the rest come from the call the page makes as
  it is scrolled (`snAcKc`). The page also says how many items there are,
  which is how a short read is told from a whole one.
* iCloud shared albums (`icloud.com/sharedalbum/#…`): the `sharedstreams`
  service, which answers the whole album at once. Albums made in iOS 27 and
  later live elsewhere, under `photos.icloud.com/shared/album/…`, and are
  refused with a sentence that says so.

Every address asked, and every one an answer sends us on to, must be Google's
or Apple's (`ALLOWED`): a link is typed by a person, and this app sits on the
apps' internal network.
"""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

import aiohttp

ALLOWED = {
    "google": ("photos.app.goo.gl", "photos.google.com", ".googleusercontent.com"),
    "icloud": (".icloud.com", ".icloud-content.com"),
}
SIGN_IN = ("accounts.google.com", "consent.google.com")
# Google's page is a different one, without the data, for a browser it does
# not know.
BROWSER = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/131.0 Safari/537.36", "Accept-Language": "en"}
ASK = aiohttp.ClientTimeout(total=60, sock_connect=15, sock_read=45)
FETCH = aiohttp.ClientTimeout(total=3600, sock_connect=15, sock_read=60)
MAX_PAGE = 40 * 1024 * 1024     # an album's page is about 1 MB; this is only a stop
MAX_PAGES = 400                 # 300 items each, and an album holds 20,000
MAX_HOPS = 6
# The longest side asked for; 0 is the picture as it was shared.
SIZES = {"original": 0, "large": 3840, "medium": 1920}
# Google's own numbers for the parts of an item that say what it is.
G_VIDEO = "76647426"
G_COUNT = 21


class SourceError(Exception):
    """The album could not be read; the message is for the person."""


class Busy(SourceError):
    """Asked too often. Everything else would be refused too, so stop."""


@dataclass
class Item:
    key: str                # the photo's own id in its album; never changes
    taken: int              # ms since 1970
    offset: int = 0         # ms to add for the clock where it was taken
    video: bool = False
    rev: str = ""           # changes when the picture itself did
    ref: str = ""           # what `addresses` needs to find it


@dataclass
class Album:
    title: str
    items: list[Item] = field(default_factory=list)
    whole: bool = True      # everything the album says it has was read


def allowed(kind: str, url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and parts.port in (None, 443) and any(
        host == name or (name.startswith(".") and host.endswith(name)) for name in ALLOWED[kind])


def parse_link(text: str) -> tuple[str, str]:
    """(kind, tidy link), or a SourceError that says what is wrong with it."""
    link = str(text or "").strip().strip("<>\"'")
    if not link:
        raise SourceError("Paste the album's link first.")
    if "://" not in link:
        link = f"https://{link}"
    try:
        parts = urlsplit(link)
        host = (parts.hostname or "").lower()
    except ValueError:
        raise SourceError("That is not a link.") from None
    path = parts.path.rstrip("/")
    if host == "photos.app.goo.gl" and re.fullmatch(r"/[A-Za-z0-9_-]{6,64}", path):
        return "google", f"https://{host}{path}"
    if host == "photos.google.com":
        share = re.fullmatch(r"(?:/u/\d+)?/share/([A-Za-z0-9_-]{10,200})(?:/.*)?", path)
        key = parse_qs(parts.query).get("key", [""])[0]
        if share and re.fullmatch(r"[A-Za-z0-9_-]{6,200}", key):
            return "google", f"https://{host}/share/{share[1]}?key={key}"
        raise SourceError("That address only works for you. In Google Photos open the album, select Share, "
                          "then Create link, and paste that link here.")
    if host in ("www.icloud.com", "icloud.com", "share.icloud.com") and "sharedalbum" in path:
        token = parts.fragment.split(";")[0]
        if re.fullmatch(r"[A-Za-z0-9]{8,40}", token):
            return "icloud", f"https://www.icloud.com/sharedalbum/#{token}"
        raise SourceError("The end of that iCloud link is missing: the part after the #.")
    if host == "photos.icloud.com" or (host.endswith("icloud.com") and "/photos" in path):
        raise SourceError("This is Apple's newer kind of album link, from iOS 27 and later, and BRUH Photos cannot "
                          "read it yet. It reads links that start with icloud.com/sharedalbum.")
    raise SourceError("BRUH Photos reads links from Google Photos (photos.app.goo.gl) and iCloud shared albums "
                      "(icloud.com/sharedalbum).")


async def _open(session, kind: str, method: str, url: str, timeout=ASK, **kw):
    """The answer at the end of any redirects, each hop checked first."""
    for _ in range(MAX_HOPS):
        if not allowed(kind, url):
            host = urlsplit(url).hostname or ""
            if host in SIGN_IN:
                raise SourceError("Google asks for a sign-in at this link. In Google Photos, turn on link sharing "
                                  "for the album and use the link it gives.")
            raise SourceError(f"The link led somewhere else ({host[:80]}), so it was not followed.")
        try:
            resp = await session.request(method, url, headers={**BROWSER, **kw.get("headers", {})},
                                         data=kw.get("data"), timeout=timeout, allow_redirects=False)
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise SourceError(f"{_who(kind)} did not answer. Check Home Assistant's internet connection.") from err
        if resp.status in (301, 302, 303, 307, 308) and resp.headers.get("Location"):
            url = urljoin(url, resp.headers["Location"])
            resp.release()
            if resp.status == 303:
                method, kw = "GET", {}
            continue
        if resp.status == 429:
            resp.release()
            raise Busy(f"{_who(kind)} says it was asked too often. It is tried again at the next sync.")
        return resp
    raise SourceError("The link goes round in circles.")


def _who(kind: str) -> str:
    return "Google Photos" if kind == "google" else "iCloud"


async def _text(resp, kind: str) -> str:
    """The body, up to a limit."""
    body = bytearray()
    try:
        async for chunk in resp.content.iter_chunked(1 << 16):
            body += chunk
            if len(body) > MAX_PAGE:
                raise SourceError(f"{_who(kind)} sent far more than an album's page.")
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
        raise SourceError(f"{_who(kind)} stopped answering half way.") from err
    finally:
        resp.release()
    return body.decode("utf-8", "replace")


# -- Google Photos -------------------------------------------------------------

def _at(data, *path):
    for step in path:
        try:
            data = data[step]
        except (IndexError, KeyError, TypeError):
            return None
    return data


def google_page(html: str):
    """The album's data out of its page: [_, items, next page, about, …]."""
    for match in re.finditer(r"AF_initDataCallback\(\{.*?data:(.*?), sideChannel: \{\}\}\);</script>", html, re.S):
        try:
            data = json.loads(match[1])
        except ValueError:
            continue
        if str(_at(data, 3, 0) or "").startswith("AF1Qip") and isinstance(_at(data, 1) or [], list):
            return data
    return None


def google_items(rows) -> list[Item]:
    out = []
    for row in rows or []:
        key, url, taken = _at(row, 0), _at(row, 1, 0), _at(row, 2)
        if not (isinstance(key, str) and isinstance(url, str) and allowed("google", url)):
            continue
        about = row[-1] if isinstance(row[-1], dict) else {}
        offset = _at(row, 4)
        out.append(Item(
            key=key, ref=url, video=G_VIDEO in about,
            taken=int(taken) if isinstance(taken, (int, float)) else 0,
            offset=int(offset) if isinstance(offset, (int, float)) and abs(offset) <= 15 * 3600_000 else 0,
            # A crop or a turn made in Google Photos changes the shape.
            rev=f"{_at(row, 1, 1)}x{_at(row, 1, 2)}"))
    return out


async def _google(session, link: str) -> Album:
    resp = await _open(session, "google", "GET", link)
    where = str(resp.url)
    if resp.status == 404:
        resp.release()
        raise SourceError("Google Photos has no album at this link. Its sharing was turned off, "
                          "or part of the link is missing.")
    if resp.status != 200:
        resp.release()
        raise SourceError(f"Google Photos answered with an error ({resp.status}).")
    data = google_page(await _text(resp, "google"))
    if data is None:
        raise SourceError("Google Photos answered, but not with an album BRUH Photos can read. "
                          "If the link opens in a private browser window, Google has changed its page.")
    album = data[3][0]
    key = (parse_qs(urlsplit(where).query).get("key") or [""])[0]
    items = google_items(data[1])
    token, pages = _at(data, 2), 1
    while token:
        if pages >= MAX_PAGES:
            break
        ask = json.dumps([[["snAcKc", json.dumps([album, token, None, key]), None, "generic"]]])
        resp = await _open(session, "google", "POST",
                           "https://photos.google.com/_/PhotosUi/data/batchexecute?rpcids=snAcKc",
                           data=urlencode({"f.req": ask}),
                           headers={"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"})
        status, text = resp.status, await _text(resp, "google")
        more = _batch(text) if status == 200 else None
        if more is None:
            raise SourceError(f"Google Photos stopped after {len(items)} of the album's items.")
        items += google_items(_at(more, 1))
        after = _at(more, 2)
        token, pages = (after if after != token else None), pages + 1
    items = list({i.key: i for i in items}.values())
    count = _at(data, 3, G_COUNT)
    title = _at(data, 3, 1)
    return Album(title=title.strip() if isinstance(title, str) else "", items=items,
                 whole=not token and (not isinstance(count, int) or len(items) >= count))


def _batch(text: str):
    for line in text.split("\n"):
        if '"wrb.fr"' not in line:
            continue
        try:
            body = json.loads(line)[0][2]
            return json.loads(body)
        except (ValueError, IndexError, TypeError):
            return None
    return None


# -- iCloud --------------------------------------------------------------------

STREAMS = re.compile(r"p\d{1,4}-sharedstreams\.icloud\.com")
ICLOUD_BATCH = 25


def _icloud_ms(text) -> int:
    try:
        return int(datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return 0


async def _icloud_ask(session, host: str, token: str, what: str, body: dict):
    """(host that answered, its answer). Apple names the album's own server."""
    for _ in range(3):
        resp = await _open(session, "icloud", "POST", f"https://{host}/{token}/sharedstreams/{what}",
                           data=json.dumps(body), headers={"Content-Type": "text/plain"})
        status, text = resp.status, await _text(resp, "icloud")
        try:
            answer = json.loads(text) if text else {}
        except ValueError:
            answer = {}
        if status == 330:
            host = str(answer.get("X-Apple-MMe-Host") or "")
            if not STREAMS.fullmatch(host):
                raise SourceError("iCloud named a server BRUH Photos does not know.")
            continue
        if status == 200 and isinstance(answer, dict):
            return host, answer
        if status in (400, 404):
            raise SourceError("iCloud has no album at this link. Its Public Website was turned off, "
                              "or part of the link is missing.")
        raise SourceError(f"iCloud answered with an error ({status}).")
    raise SourceError("iCloud kept sending BRUH Photos to another server.")


def _icloud_pick(photo: dict, longest: int) -> str:
    """The checksum of the copy to fetch: the smallest that is big enough."""
    copies = []
    for name, copy in (photo.get("derivatives") or {}).items():
        if name == "PosterFrame" or not isinstance(copy, dict) or not copy.get("checksum"):
            continue
        try:
            copies.append((max(int(copy.get("width") or 0), int(copy.get("height") or 0)),
                           int(copy.get("fileSize") or 0), str(copy["checksum"])))
        except ValueError:
            continue
    if not copies:
        return ""
    copies.sort()
    if longest and photo.get("mediaAssetType") != "video":
        for side, _size, checksum in copies:
            if side >= longest:
                return checksum
    return copies[-1][2]


async def _icloud(session, link: str) -> Album:
    token = link.split("#", 1)[1]
    _host, answer = await _icloud_ask(session, "p01-sharedstreams.icloud.com", token, "webstream",
                                      {"streamCtag": None})
    photos = answer.get("photos")
    if not isinstance(photos, list):
        raise SourceError("iCloud answered, but not with an album BRUH Photos can read.")
    items = []
    for photo in photos:
        if not isinstance(photo, dict) or not photo.get("photoGuid"):
            continue
        best = _icloud_pick(photo, 0)
        if best:
            items.append(Item(key=str(photo["photoGuid"]), ref=str(photo["photoGuid"]), rev=best,
                              taken=_icloud_ms(photo.get("dateCreated") or photo.get("batchDateCreated")),
                              video=photo.get("mediaAssetType") == "video"))
    return Album(title=str(answer.get("streamName") or "").strip(), items=items,
                 whole=len(items) == len(photos))


async def _icloud_addresses(session, link: str, items: list[Item], size: str) -> dict[str, str]:
    """Apple's download addresses last minutes, so they are asked for per batch."""
    token = link.split("#", 1)[1]
    host, answer = await _icloud_ask(session, "p01-sharedstreams.icloud.com", token, "webstream",
                                     {"streamCtag": None})
    photos = {str(p.get("photoGuid")): p for p in answer.get("photos") or [] if isinstance(p, dict)}
    host, urls = await _icloud_ask(session, host, token, "webasseturls", {"photoGuids": [i.ref for i in items]})
    out = {}
    for item in items:
        where = (urls.get("items") or {}).get(_icloud_pick(photos.get(item.ref) or {}, SIZES[size]))
        if isinstance(where, dict) and where.get("url_location") and where.get("url_path"):
            out[item.key] = f"https://{where['url_location']}{where['url_path']}"
    return out


# -- what the rest of the app uses ----------------------------------------------

BATCH = ICLOUD_BATCH


async def read(session, link: str) -> Album:
    kind, link = parse_link(link)
    return await (_google if kind == "google" else _icloud)(session, link)


async def addresses(session, link: str, items: list[Item], size: str) -> dict[str, str]:
    """Where to download each of these from, by key; one missing is missing."""
    kind, link = parse_link(link)
    if kind == "icloud":
        return await _icloud_addresses(session, link, items, size)
    side = SIZES[size]
    return {i.key: i.ref + ("=dv" if i.video else f"=w{side}-h{side}" if side else "=d") for i in items}


async def fetch(session, link: str, url: str):
    """An open answer carrying one picture or video. The caller releases it."""
    kind, _link = parse_link(link)
    resp = await _open(session, kind, "GET", url, timeout=FETCH)
    if resp.status != 200:
        resp.release()
        raise SourceError(f"{_who(kind)} answered {resp.status} for it.")
    return resp
