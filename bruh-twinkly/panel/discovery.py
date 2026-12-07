"""Finding the Twinklys on the network.

Twinkly's own discovery is a UDP broadcast to port 5555, which never leaves
an add-on's container (it sits behind Docker's network, and a broadcast is
not routed). So instead the add-on asks the Supervisor which network Home
Assistant is on and asks every address on it, at once, for the one page a
Twinkly answers without signing in (`/xled/v1/gestalt`). Ordinary traffic
to an address does leave the container, so this works without host
networking. A /24 (254 addresses) takes about two seconds.
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import os

import aiohttp

_LOG = logging.getLogger("twinkly.discovery")

PROBE_TIMEOUT = aiohttp.ClientTimeout(total=2.0, connect=1.2)
CONCURRENCY = 64
MAX_HOSTS = 1024


async def supervisor_networks(session: aiohttp.ClientSession) -> list[ipaddress.IPv4Network]:
    token = os.environ.get("SUPERVISOR_TOKEN", "")
    if not token:
        return []
    try:
        async with session.get("http://supervisor/network/info",
                               headers={"Authorization": f"Bearer {token}"},
                               timeout=aiohttp.ClientTimeout(total=10)) as resp:
            body = await resp.json(content_type=None)
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
        _LOG.warning("Could not ask the Supervisor for the network: %s", err)
        return []
    networks = []
    for iface in ((body or {}).get("data") or {}).get("interfaces") or []:
        if not isinstance(iface, dict) or not iface.get("connected", True):
            continue
        for address in ((iface.get("ipv4") or {}).get("address") or []):
            try:
                net = ipaddress.ip_interface(address).network
            except ValueError:
                continue
            if not net.is_private or net.version != 4:
                continue
            if net.prefixlen < 24:  # a big network: the /24 Home Assistant is in
                net = ipaddress.ip_interface(f"{ipaddress.ip_interface(address).ip}/24").network
            if net not in networks:
                networks.append(net)
    return networks


async def _probe(session: aiohttp.ClientSession, host: str) -> dict | None:
    try:
        async with session.get(f"http://{host}/xled/v1/gestalt", timeout=PROBE_TIMEOUT) as resp:
            if resp.status != 200:
                return None
            body = await resp.json(content_type=None)
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, OSError):
        return None
    if isinstance(body, dict) and body.get("number_of_led") and body.get("mac"):
        return {"host": host, **body}
    return None


async def sweep(session: aiohttp.ClientSession, networks=None) -> list[dict]:
    """Every Twinkly that answers, on Home Assistant's network(s)."""
    if networks is None:
        networks = await supervisor_networks(session)
    hosts = []
    for net in networks:
        for addr in net.hosts():
            hosts.append(str(addr))
            if len(hosts) >= MAX_HOSTS:
                break
    if not hosts:
        return []
    gate = asyncio.Semaphore(CONCURRENCY)

    async def one(host):
        async with gate:
            return await _probe(session, host)

    found = await asyncio.gather(*(one(h) for h in hosts))
    return [f for f in found if f]
