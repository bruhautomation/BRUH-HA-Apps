"""Who may reach this panel.

The port is on the apps' internal network, because that is where Home
Assistant's ingress proxy calls from. Every other app on the machine is on
that network too, so the network alone says nothing about who is asking:

* the ingress proxy (172.30.32.2, whose callers Home Assistant has signed in)
  and this container itself may do anything;
* another app may read a page and nothing else, which is what brAIn needs to
  photograph it. A POST that only draws something is a read (`reader_posts`),
  and a GET that hands over a control is not (`never_readers`);
* everybody else is refused.

BRUH Print, BRUH Bambu Studio and BRUH Task Manager each ship this file, the
same in all three: a panel is a self-contained image, so there is no package
to share it from.
"""
from __future__ import annotations

import ipaddress
import re

from aiohttp import web

INGRESS_PROXY = ipaddress.ip_address("172.30.32.2")
APPS_NETWORK = ipaddress.ip_network("172.30.32.0/23")
READ_METHODS = frozenset({"GET", "HEAD"})


def peer_of(request: web.Request):
    """The connection's own address, or None. Never X-Forwarded-For, which a
    caller writes itself."""
    try:
        peer = ipaddress.ip_address((request.remote or "").split("%")[0])
    except ValueError:
        return None
    return getattr(peer, "ipv4_mapped", None) or peer


def ingress_guard(name: str, *, reader_posts: tuple[str, ...] = (),
                  never_readers: tuple[str, ...] = ()):
    """The middleware for one panel. Both lists are patterns a whole path
    has to match."""
    posts = [re.compile(p) for p in reader_posts]
    never = [re.compile(p) for p in never_readers]

    def may_read(request: web.Request) -> bool:
        if any(p.fullmatch(request.path) for p in never):
            return False
        return (request.method in READ_METHODS
                or (request.method == "POST"
                    and any(p.fullmatch(request.path) for p in posts)))

    @web.middleware
    async def guard(request: web.Request, handler):
        peer = peer_of(request)
        if peer is not None:
            if peer == INGRESS_PROXY or peer.is_loopback:
                return await handler(request)
            if peer.version == 4 and peer in APPS_NETWORK and may_read(request):
                return await handler(request)
        # The Supervisor's watchdog asks this one, and it says only "alive".
        if request.path == "/api/health":
            return await handler(request)
        return web.json_response(
            {"ok": False, "error": f"Open {name} from Home Assistant's sidebar."},
            status=403)

    return guard
