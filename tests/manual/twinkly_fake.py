#!/usr/bin/env python3
"""A pretend Twinkly, for working on BRUH Twinkly without a tree.

    python3 tests/manual/twinkly_fake.py [--port 8780] [--leds 400] [--rgbw] [--legacy]

Answers the local API the way the community documents it (xled, ttls):
gestalt, login/verify with a token that a second login replaces, mode,
brightness, the movie list with a frame budget, the bulb map (a mapped
cone), and real-time frames on UDP. It checks what it is sent (frame counts,
byte lengths, the token) and prints one line per thing that happened, so a
flow can be read off its output. A hand tool, not a gate.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import math
import os

from aiohttp import web

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=8780)
ap.add_argument("--udp", type=int, default=7777)
ap.add_argument("--leds", type=int, default=400)
ap.add_argument("--rgbw", action="store_true")
ap.add_argument("--legacy", action="store_true", help="firmware without the movie list")
ap.add_argument("--capacity", type=int, default=1200)
args = ap.parse_args()

BPL = 4 if args.rgbw else 3
S = {"token": "", "mode": "movie", "brightness": 100, "movies": [], "current": None,
     "pending": None, "next_id": 0, "rt_frames": 0, "legacy_movie": None}


def ok(**extra):
    return web.json_response({"code": 1000, **extra})


def authed(request):
    return request.headers.get("X-Auth-Token") == S["token"] and S["token"]


def free():
    return args.capacity - sum(m["frames_number"] for m in S["movies"])


async def gestalt(request):
    return web.json_response({
        "product_name": "Twinkly", "hardware_version": "100", "bytes_per_led": BPL,
        "hw_id": "fake01", "flash_size": 64, "led_type": 14, "product_code": "TG70P3D93P02",
        "fw_family": "G", "device_name": "Living Room Tree", "uptime": "1000",
        "mac": "98:cd:ac:12:34:56", "uuid": "00000000-0000-0000-0000-000000000001",
        "max_supported_led": 1020, "number_of_led": args.leds,
        "led_profile": "RGBW" if args.rgbw else "RGB", "frame_rate": 23.77,
        "movie_capacity": args.capacity, "code": 1000})


async def login(request):
    body = await request.json()
    assert "challenge" in body
    S["token"] = base64.b64encode(os.urandom(8)).decode()
    print("login (any earlier token is now dead)")
    return ok(authentication_token=S["token"], authentication_token_expires_in=14400,
              **{"challenge-response": "abc"})


async def verify(request):
    return ok() if authed(request) else web.Response(status=401)


def need_auth(handler):
    async def wrapped(request):
        if not authed(request):
            print("401 for", request.path)
            return web.Response(status=401)
        return await handler(request)
    return wrapped


async def fw(request):
    return ok(version="2.4.13" if args.legacy else "2.8.18")


async def mode(request):
    if request.method == "POST":
        S["mode"] = (await request.json())["mode"]
        print("mode ->", S["mode"])
        return ok()
    current = next((m for m in S["movies"] if m["id"] == S["current"]), None)
    extra = {"movie": {"id": current["id"], "name": current["name"],
                       "unique_id": current["unique_id"]}} if current else {}
    return ok(mode=S["mode"], **extra)


async def brightness(request):
    if request.method == "POST":
        body = await request.json()
        S["brightness"] = body["value"]
        print("brightness ->", S["brightness"])
        return ok()
    return ok(mode="enabled", value=S["brightness"])


async def movies(request):
    if args.legacy:
        return web.Response(status=404)
    if request.method == "DELETE":
        S["movies"].clear()
        S["current"] = None
        print("movies cleared")
        return ok()
    return ok(movies=S["movies"], available_frames=free(), max_capacity=args.capacity)


async def movies_new(request):
    body = await request.json()
    assert body["leds_per_frame"] == args.leds, body
    assert body["descriptor_type"] == ("rgbw_raw" if args.rgbw else "rgb_raw"), body
    if body["frames_number"] > free() or len(S["movies"]) >= 15:
        print("movies/new refused: no room")
        return web.json_response({"code": 1104})
    S["pending"] = body
    return ok()


async def movies_full(request):
    data = await request.read()
    p = S.pop("pending", None)
    assert p, "movies/full without movies/new"
    want = p["frames_number"] * p["leds_per_frame"] * BPL
    assert len(data) == want, (len(data), want)
    movie = {"id": S["next_id"], "name": p["name"], "unique_id": p["unique_id"],
             "descriptor_type": p["descriptor_type"], "leds_per_frame": p["leds_per_frame"],
             "frames_number": p["frames_number"], "fps": p["fps"]}
    S["next_id"] += 1
    S["movies"].append(movie)
    print(f"movie stored: {p['name']!r} {p['frames_number']} frames at {p['fps']} fps, {free()} frames free")
    return ok(frames_number=p["frames_number"])


async def movies_current(request):
    if request.method == "POST":
        S["current"] = (await request.json())["id"]
        print("current movie ->", S["current"])
        return ok()
    return ok(id=S["current"] if S["current"] is not None else -1)


async def legacy_full(request):
    data = await request.read()
    S["legacy_movie"] = len(data)
    print("legacy movie bytes", len(data))
    return ok()


async def legacy_config(request):
    body = await request.json()
    assert body["frames_number"] * body["leds_number"] * BPL == S["legacy_movie"], body
    print("legacy movie config", body)
    return ok()


async def layout(request):
    coords = []
    n = args.leds
    for i in range(n):
        h = i / (n - 1)
        a = 2 * math.pi * 11 * h
        r = 0.9 * (1 - h) + 0.05
        # Twinkly's 3D map: z up here, to check the trunk is found.
        coords.append({"x": round(r * math.cos(a), 4), "y": round(r * math.sin(a), 4),
                       "z": round(h * 2 - 1, 4)})
    return ok(source="3d", synthesized=False, coordinates=coords)


class RT(asyncio.DatagramProtocol):
    def datagram_received(self, data, addr):
        token = base64.b64decode(S["token"]) if S["token"] else b""
        if data[1:1 + len(token)] != token:
            return  # dead token: dropped without a word, as the real ones do
        S["rt_frames"] += 1
        if S["rt_frames"] % 100 == 1:
            print(f"rt packet v{data[0]} {len(data)} bytes (total {S['rt_frames']})")


async def main():
    app = web.Application(client_max_size=64 * 1024 * 1024)
    r = app.router
    r.add_get("/xled/v1/gestalt", gestalt)
    r.add_post("/xled/v1/login", login)
    r.add_post("/xled/v1/verify", verify)
    r.add_get("/xled/v1/fw/version", need_auth(fw))
    r.add_route("*", "/xled/v1/led/mode", need_auth(mode))
    r.add_route("*", "/xled/v1/led/out/brightness", need_auth(brightness))
    r.add_route("*", "/xled/v1/movies", need_auth(movies))
    r.add_post("/xled/v1/movies/new", need_auth(movies_new))
    r.add_post("/xled/v1/movies/full", need_auth(movies_full))
    r.add_route("*", "/xled/v1/movies/current", need_auth(movies_current))
    r.add_post("/xled/v1/led/movie/full", need_auth(legacy_full))
    r.add_post("/xled/v1/led/movie/config", need_auth(legacy_config))
    r.add_get("/xled/v1/led/layout/full", need_auth(layout))
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", args.port).start()
    loop = asyncio.get_running_loop()
    await loop.create_datagram_endpoint(RT, local_addr=("127.0.0.1", args.udp))
    print(f"fake Twinkly on 127.0.0.1:{args.port}, {args.leds} {'RGBW' if args.rgbw else 'RGB'} bulbs")
    await asyncio.Event().wait()


asyncio.run(main())
