"""Cards on a Home Assistant dashboard: the /local mirror."""
from __future__ import annotations

import asyncio
import html as html_lib
import logging
import os
import re
import secrets
import time
from pathlib import Path

from aiohttp import web

import atomic_write
import card_tags
import card_verdict
from categories import sealed

import areas.cards as cards_area
import areas.schedule as schedule_area
from areas.options import CARD_TOKEN_FILE
from areas.jobs import _SAFE_ID, _under

log = logging.getLogger("brain")

# -- dashboard cards ----------------------------------------------------------
# Cards are served by Home Assistant itself via the /local mirror below. The
# per-install random token is embedded in the mirror file names, keeping the
# unauthenticated /local URLs unguessable.

def get_card_token() -> str:
    try:
        token = CARD_TOKEN_FILE.read_text(encoding="utf-8").strip()
        if len(token) >= 16:
            return token
    except OSError:
        # No token file yet: one is minted below.
        pass
    token = secrets.token_hex(16)
    CARD_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    CARD_TOKEN_FILE.write_text(token, encoding="utf-8")
    try:
        CARD_TOKEN_FILE.chmod(0o600)
    except OSError:
        # A token file whose mode will not set is still only reachable from
        # inside the container.
        pass
    return token


# reload periodically so a dashboard card tracks regenerated insights
_CARD_RELOAD_SNIPPET = (
    '\n<script>setTimeout(function(){location.reload();},900000);</script>'
)


# -- /local card mirror -------------------------------------------------------
# The mirror writes each stored insight's HTML into /config/www/brain/,
# where Home Assistant ITSELF serves it at /local/… — same origin as every
# dashboard, so the card works over HTTP, HTTPS, and Nabu Casa alike. Opt-in
# by first use: the folder is only created the first time the ▦ dialog is
# opened; from then on save/delete keep it in sync. File names embed the
# per-install card token (HA serves /local without auth).

WWW_CARD_DIR = Path(os.environ.get(
    "BRAIN_WWW_DIR", "/config/www/brain"))


def _card_file_name(insight_id: str, whole: bool = False) -> str:
    """The chart-only mirror, or (`whole`) the card with its numbers.

    Two files rather than a query string on one: the chart-only name is
    what every dashboard card made before 2.8 points at, so it keeps
    serving the chart alone.
    """
    return f"{insight_id}-{get_card_token()}{'.card' if whole else ''}.html"


def _card_mirror_path(insight_id: str, whole: bool = False) -> Path | None:
    """Where one card's mirrored HTML lives, or None if the id isn't one.

    The mirror directory is under `/config/www`, which Home Assistant
    serves — so unlike the rest of the insight store, a name that escaped
    the directory would land somewhere the world can fetch. Both callers
    are best-effort and neither wants an exception, hence None rather
    than the `HTTPBadRequest` `_under` raises for a request handler.
    """
    if not _SAFE_ID.match(insight_id):
        return None
    try:
        return _under(WWW_CARD_DIR, _card_file_name(insight_id, whole))
    except web.HTTPBadRequest:
        return None


def _card_eyebrow(insight: dict) -> str:
    """The line over the title, for a page that has no category list."""
    if str(insight.get("id") or "").startswith("custom-"):
        return card_tags.eyebrow(insight)
    return str(insight.get("category_title") or "")


# The whole card as a page of its own, for a dashboard. It is the card's
# face and nothing else — no menu, no history, no token count — with the
# visualization in a sandboxed frame of its own exactly as the panel shows
# it, because the visualization is model-authored script and must not run
# with this page's origin (which is Home Assistant's).
_WHOLE_CARD_CSS = """
:root{color-scheme:light dark;--ink:#0a1622;--ink2:#33506a;--ink3:#5b7185;--tile:#eef4f9}
@media (prefers-color-scheme: dark){:root{--ink:#ffffff;--ink2:#b9ccdd;--ink3:#8ea5b8;--tile:#15293f}}
html,body{margin:0;height:100%;overflow:hidden;background:transparent;
color:var(--ink);font-family:system-ui,-apple-system,"Segoe UI",sans-serif}
.c{box-sizing:border-box;height:100%;padding:14px 16px 12px;display:flex;
flex-direction:column;gap:10px}
.c>*{flex:none}
.top{display:flex;align-items:baseline;gap:8px;min-width:0}
.eb{flex:1 1 auto;min-width:0;font-size:12px;font-weight:600;color:var(--ink3);
white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.upd{flex:none;font-size:12px;font-weight:600;color:var(--ink2);white-space:nowrap}
h1{margin:2px 0 0;font-size:17px;line-height:1.25}
.s{margin:0;font-size:14px;line-height:1.5;color:var(--ink2);display:-webkit-box;
-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.s b{color:var(--ink)}
.h{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px}
.t{background:var(--tile);border-radius:10px;padding:8px 11px;min-width:0;overflow-wrap:anywhere}
.t .l{font-size:11.5px;color:var(--ink3)}
.t .v{font-size:16px;font-weight:700;margin-top:2px}
.t .d{font-size:11.5px;color:var(--ink2);margin-top:1px}
iframe{display:block;width:100%;flex:1 1 auto!important;min-height:0;
border:0;background:transparent}
.age{margin:0;padding:7px 10px;border-radius:8px;font-size:13px;font-weight:600;
background:#fff3d6;color:#5a3d00}
@media (prefers-color-scheme: dark){.age{background:#3a2c08;color:#ffe2a3}}
.age[hidden]{display:none}
.vd{display:inline-block;margin-top:6px;padding:2px 9px;border-radius:999px;
font-size:12px;font-weight:700;background:#e3f2e6;color:#1d5a2c}
.vd.look{background:#fff3d6;color:#5a3d00}.vd.act{background:#fde2dc;color:#7a1d0c}
@media (prefers-color-scheme: dark){.vd{background:#173a22;color:#bfe8c9}
.vd.look{background:#3a2c08;color:#ffe2a3}.vd.act{background:#4a1a10;color:#ffc9bd}}
@media (max-width:420px){.c{padding:10px 12px 10px;gap:8px}
.h{grid-template-columns:repeat(auto-fit,minmax(104px,1fr));gap:6px}
.t{padding:6px 9px}.t .v{font-size:15px}h1{font-size:16px}.s{font-size:13.5px}}
"""

# How old a mirrored card may be before it says so in words. The mirror
# is a snapshot written when the card was made, and a dashboard shows it
# for as long as nobody regenerates it — a battery card footed "analysed
# 2026-09-24" in 11px was being read as this morning's on October 4th.
# Worked out in the page itself, against the viewer's clock, because the
# file is written once and read for weeks: an age baked in at write time
# would always say "today".
CARD_STALE_DAYS = 2
# Two halves, both against the viewer's clock and both re-worked every
# minute: "Updated 7 h ago" beside the eyebrow on every card, always \u2014 the
# design's one line of age, prominent rather than an 11px foot \u2014 and, past
# `CARD_STALE_DAYS`, the warning line above the card in words.
_WHOLE_CARD_AGE = (
    '<script>(function(){function ago(s){if(s<60)return"just now";'
    'if(s<3600)return Math.floor(s/60)+" min ago";'
    'if(s<86400)return Math.floor(s/3600)+" h ago";'
    'var d=Math.floor(s/86400);return d+(d==1?" day ago":" days ago");}'
    'function tick(){var u=document.getElementById("upd"),'
    'e=document.getElementById("age");if(!u||!e)return;'
    'var t=Date.parse(e.getAttribute("data-made")||"");'
    'if(isNaN(t))return;var s=Math.max(0,(Date.now()-t)/1000);'
    'u.textContent="Updated "+ago(s);if(s>=3600){'
    'var n=document.querySelectorAll("[data-now]");'
    'for(var i=0;i<n.length;i++)n[i].textContent=ago(s);}'
    'var d=Math.floor(s/86400);'
    'if(d<' + str(CARD_STALE_DAYS) + '){e.hidden=true;return;}'
    'e.textContent="This card is "+d+" days old \u2014 it shows the house '
    'as it was then, not now.";e.hidden=false;}'
    'tick();setInterval(tick,60000);})();</script>'
)

# What a dashboard column is assumed to be, for sizing the card's frame.
# Home Assistant's Webpage card has a fixed aspect ratio and no way to be
# told how tall its page is, so a ratio taken from the panel's own (much
# wider) card left a 246px window over 886px of card, scrolling inside
# itself. A sections-view column is 300-500px; sizing for the narrow end
# leaves a little space under the card on a wide one, which is the
# cheaper mistake.
DASH_COLUMN_PX = 320


def _whole_card_aspect(insight: dict, width: int = DASH_COLUMN_PX) -> int:
    """The aspect ratio (height as a % of width) the whole card needs.

    An estimate from what is on it, with the page's own CSS numbers at a
    narrow column: padding, the eyebrow and title, the summary, the tile
    rows (the summary clamps at three lines), the chart and the age line.
    The chart takes what is left of the frame, so an estimate a little
    long or short is a chart a little taller or shorter, never a scrollbar.
    """
    inner = max(200, width - 24)
    per_line_title = max(1, inner // 9)
    per_line_text = max(1, inner // 7)
    title = str(insight.get("title") or "")
    summary = str(insight.get("summary") or "")
    tiles = [h for h in insight.get("highlights") or []
             if isinstance(h, dict) and h.get("label")]
    per_row = max(1, (inner + 6) // 110)
    height = 20                                   # padding
    height += 16                                  # eyebrow
    height += 21 * max(1, -(-len(title) // per_line_title))
    if card_verdict.legacy(insight).get("verdict"):
        height += 26                              # the verdict chip
    height += 20 * min(3, max(1, -(-len(summary) // per_line_text)))
    if tiles:
        height += 60 * -(-len(tiles) // per_row)
    height += 320                                 # the chart's frame
    height += 34                                  # the age warning
    height += 8 * 5                               # gaps
    return int(min(max(round(height / width * 100), 25), 300))


def _lead_split(summary: str) -> tuple[str, str]:
    """The summary's first sentence and the rest, when there is a rest."""
    match = re.match(r"^(.{3,160}?[.!?])\s+(\S.*)$", summary, re.DOTALL)
    return (match.group(1), match.group(2)) if match else ("", summary)


# The chip's colours on the dashboard page, one per verdict.
_VERDICT_CHIP = {card_verdict.FINE: "fine", card_verdict.LOOK: "look",
                 card_verdict.ACTION: "act"}


_TILE_NOW = re.compile(r"\b(?:right\s+|just\s+)?now\b", re.I)


def _whole_card_page(insight: dict) -> str:
    esc = html_lib.escape
    # One verdict, as the panel shows it: the chip, and a card stored
    # before the field existed read the same way.
    insight = {**insight, **card_verdict.legacy(insight)}
    verdict = insight.get("verdict") or ""
    chip = (f'<span class="vd {_VERDICT_CHIP[verdict]}">'
            f'{esc(verdict[:1].upper() + verdict[1:])}</span>'
            if verdict in _VERDICT_CHIP else "")
    lead, rest = _lead_split(str(insight.get("summary") or ""))
    summary = (f"<b>{esc(lead)}</b> {esc(rest)}" if lead else esc(rest))
    tiles = []

    def tile(text) -> str:
        # A tile's "now" was true when the card was written: the page's
        # clock says the reading's age in its place an hour on, as the
        # panel does (`tileNow`).
        return _TILE_NOW.sub(lambda m: f"<span data-now>{m.group(0)}</span>",
                             esc(str(text)))

    for h in insight.get("highlights") or []:
        if not isinstance(h, dict) or not h.get("label"):
            continue
        delta = (f'<div class="d">{tile(h["delta"])}</div>'
                 if h.get("delta") else "")
        tiles.append(
            f'<div class="t"><div class="l">{tile(h["label"])}</div>'
            f'<div class="v">{tile(h.get("value", "—"))}</div>{delta}</div>')
    when = str(insight.get("generated_at") or "").replace("T", " ")[:16]
    made = schedule_area._made_at(insight.get("generated_at"))
    made = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(made)) if made else ""
    # The chart takes whatever height the card's frame has left (`flex: 1`
    # on the iframe, the page itself exactly the frame's height with its
    # overflow hidden), so nothing on the dashboard scrolls inside itself:
    # a frame sized to the chart's own content, inside a Webpage card of a
    # fixed aspect ratio, was the inner scrollbar.
    # A card that is all fine has no chart (the contract asks for none).
    viz = str(insight.get("html") or "")
    chart = (f'<iframe id="v" sandbox="allow-scripts" title="Visualization" '
             f'srcdoc="{esc(sealed(viz), quote=True)}"></iframe>'
             if viz.strip() else "")
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        "<meta http-equiv=\"Content-Security-Policy\" content=\"frame-src 'self'\">"
        f"<title>{esc(str(insight.get('title') or 'Insight'))}</title>"
        f"<style>{_WHOLE_CARD_CSS}</style></head><body><div class=\"c\">"
        f'<p class="age" id="age" hidden '
        f'data-made="{made}">'
        f'</p>'
        f"<div><div class=\"top\"><div class=\"eb\">"
        f"{esc(_card_eyebrow(insight))}</div>"
        # The server's words until the script has the viewer's clock.
        f"<div class=\"upd\" id=\"upd\">Updated {esc(when)}</div></div>"
        f"<h1>{esc(str(insight.get('title') or ''))}</h1>{chip}</div>"
        f"<p class=\"s\">{summary}</p>"
        + (f'<div class="h">{"".join(tiles)}</div>' if tiles else "")
        + chart + "</div>" + _WHOLE_CARD_AGE
        + _CARD_RELOAD_SNIPPET + "</body></html>"
    )


def _chart_page(insight: dict) -> str:
    """The chart alone, for a dashboard card that shows nothing else: in a
    sandboxed frame of its own, as on the whole card, because this file is
    served from Home Assistant's origin and the chart is model-authored
    script. A run with no chart says so under its title: the dashboard
    would otherwise go on showing the chart of the run before it."""
    esc = html_lib.escape
    title = esc(str(insight.get("title") or "Insight"))
    viz = str(insight.get("html") or "")
    body = (f'<iframe sandbox="allow-scripts" title="{title}" '
            f'srcdoc="{esc(sealed(viz), quote=True)}"></iframe>' if viz.strip() else
            f"<div class=\"n\"><b>{title}</b><br>No chart this time.</div>")
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        "<meta http-equiv=\"Content-Security-Policy\" content=\"frame-src 'self'\">"
        f"<title>{title}</title><style>"
        ":root{color-scheme:light dark;--ink:#0a1622;--ink2:#33506a}"
        "@media (prefers-color-scheme: dark){:root{--ink:#ffffff;--ink2:#b9ccdd}}"
        "html,body{margin:0;height:100%;overflow:hidden;background:transparent}"
        "iframe{display:block;width:100%;height:100%;border:0;background:transparent}"
        ".n{padding:14px 16px;font:14px/1.5 system-ui,-apple-system,\"Segoe UI\","
        "sans-serif;color:var(--ink2)}.n b{font-size:16px;color:var(--ink)}"
        f"</style></head><body>{body}{_CARD_RELOAD_SNIPPET}</body></html>")


def _mirror_card(insight: dict) -> None:
    """Best-effort mirror of one insight; a no-op until the dir exists."""
    if not WWW_CARD_DIR.is_dir():
        return
    insight_id = str(insight.get("id") or "")
    path = _card_mirror_path(insight_id)
    whole = _card_mirror_path(insight_id, whole=True)
    if path is None or whole is None:
        return
    try:
        atomic_write.write_text(path, _chart_page(insight))
        atomic_write.write_text(whole, _whole_card_page(insight))
    except OSError as exc:
        log.debug("card mirror write failed: %s", exc)


def _rewrite_card_mirrors() -> None:
    """The dashboard files as this version writes them, for the cards
    already on a dashboard, once per start. Never makes the folder: that
    is a press on Share (`_sync_card_mirrors`)."""
    if not WWW_CARD_DIR.is_dir():
        return
    try:
        for card in cards_area.load_insights():
            if isinstance(card, dict):
                _mirror_card(card)
    except Exception as exc:  # noqa: BLE001 — a copy, never the cards
        log.warning("could not rewrite the dashboard cards: %s", exc)


def _unmirror_card(insight_id: str) -> None:
    if not WWW_CARD_DIR.is_dir():
        return
    for whole in (False, True):
        path = _card_mirror_path(insight_id, whole)
        if path is None:
            return
        try:
            path.unlink(missing_ok=True)
        except OSError:
            # Best effort: the mirror is a copy, and a card whose stale HTML
            # outlives it shows up as a 404 on a dashboard, not as lost data.
            pass


def _sync_card_mirrors() -> bool:
    """Create the mirror dir and bring it in line with the stored insights
    (runs when the ▦ dialog opens). False when /config/www isn't writable —
    the dialog then explains cards are unavailable."""
    try:
        WWW_CARD_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log.debug("cannot create card mirror dir: %s", exc)
        return False
    # Every stored card, a chart or not: an all-fine run has none, and a
    # card already on a dashboard has to say so rather than turn into a 404.
    insights = [i for i in cards_area.load_insights()
                if isinstance(i, dict) and i.get("id")]
    keep = ({_card_file_name(i["id"]) for i in insights}
            | {_card_file_name(i["id"], whole=True) for i in insights})
    try:
        for stale in WWW_CARD_DIR.glob("*.html"):
            if stale.name not in keep:
                stale.unlink()
    except OSError:
        # A mirror that will not delete is swept again on the next sync.
        pass
    for ins in insights:
        _mirror_card(ins)
    return True


async def h_card_info(request: web.Request) -> web.Response:
    www_ok = await asyncio.to_thread(_sync_card_mirrors)
    return web.json_response({
        "www_cards": www_ok,
        "local_dir": f"/local/{WWW_CARD_DIR.name}",
        "local_suffix": f"-{get_card_token()}.html",
    })


def routes(app: web.Application) -> None:
    app.router.add_get("/api/card_info", h_card_info)
