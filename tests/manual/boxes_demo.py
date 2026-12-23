#!/usr/bin/env python3
"""Boxes with a made-up house in it, for looking at and for the site's screenshots.

    python3 tests/manual/boxes_demo.py [port]     (8111 unless you say)

Nothing here is anybody's real list. The database is a new temporary one
every time.
"""
import datetime
import os
import sys
import tempfile

PANEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "boxes", "panel")
sys.path.insert(0, PANEL)
os.environ["PANEL_PORT"] = sys.argv[1] if len(sys.argv) > 1 else "8111"

from aiohttp import web  # noqa: E402

import dates  # noqa: E402
import server  # noqa: E402
from store import Store  # noqa: E402

TODAY = dates.today()


def on(days):
    return (TODAY + datetime.timedelta(days=days)).isoformat()


OPEN = [
    dict(text="Build the garden shed", label="Build", date=on(40), hours=40, cost=1850, progress=45, area="Garden",
         notes="Doors open toward the path."),
    dict(text="Refinish the dining table", label="Home", hours=9, cost=85, progress=70, area="Dining room"),
    dict(text="Plan the summer camping trip", label="Plan", hours=3, cost=640, progress=20),
    dict(text="Replace the furnace filter", label="Home", date=on(0), hours=0.25, cost=18, area="Basement",
         repeat={"every": 3, "unit": "month"}),
    dict(text="Fix the dripping outdoor tap", label="Yard", date=on(-4), hours=1, cost=12, area="Garden"),
    dict(text="Order LED strips for the stairs", label="Buy", date=on(3), cost=64, area="Hallway"),
    dict(text="Paint the spare room", label="Home", date=on(9), hours=12, cost=140, area="Spare room",
         steps=["Move the furniture", "Fill the holes", "First coat", "Second coat"]),
    dict(text="Mount the workshop shelves", label="Build", date=on(16), hours=4, cost=95, area="Garage"),
    dict(text="Prune the apple trees", label="Yard", date=on(24), hours=3, area="Garden",
         repeat={"every": 1, "unit": "year"}),
    dict(text="Sort the garage", label="Other", hours=6, area="Garage", person="Sam"),
    dict(text="New bike for the commute", label="Buy", cost=900),
    dict(text="Raised beds along the fence", label="Yard", hours=14, cost=320, area="Garden"),
    dict(text="Wire the shed for power", label="Build", hours=8, cost=260, area="Garden", person="Alex"),
]
DONE = [
    ("Clean the gutters", "Yard", 8, 3, 0), ("Hang the hallway mirror", "Home", 12, 1, 45),
    ("Build the porch bench", "Build", 35, 16, 210), ("Buy a dehumidifier", "Buy", 41, 0, 189),
    ("Reseal the driveway", "Yard", 95, 9, 130), ("Install the attic fan", "Home", 130, 6, 240),
    ("Plan the kitchen lighting", "Plan", 150, 4, 0), ("Kitchen lights", "Home", 162, 11, 420),
    ("Patch the back fence", "Yard", 200, 5, 60), ("Workbench", "Build", 228, 18, 175),
    ("New hose reel", "Buy", 233, 0, 79), ("Paint the front door", "Home", 268, 4, 38),
    ("Lay the patio", "Yard", 300, 32, 960), ("Smoke alarm batteries", "Home", 330, 1, 24),
]


def seed(store):
    for text, label, ago, hours, cost in DONE:
        store.act("add", dict(text=text, label=label, date=on(-ago), hours=hours, cost=cost, progress=100,
                              start_date=on(-ago - 6), completed_date=on(-ago),
                              cost_spent=round(cost * 1.08) if cost else None), "Alex")
    for box in OPEN:
        store.act("add", box, "Alex")
    store.act("step", {"box": "Paint the spare room", "step": "Move the furniture"}, "Sam")
    store.act("pin", {"box": "Paint the spare room", "pinned": False}, "Sam")
    store.act("add", dict(text="Water the new lawn", label="Yard", date=on(1), hours=0.5, area="Garden"), "brAIn")


if __name__ == "__main__":
    folder = tempfile.mkdtemp(prefix="boxes-demo-")
    demo = Store(os.path.join(folder, "boxes.db"))
    seed(demo)
    app = server.make_app(demo)
    app[server.HOUSE]["areas"] = ["Basement", "Dining room", "Garage", "Garden", "Hallway", "Kitchen", "Spare room"]
    app[server.HOUSE]["persons"] = ["Alex", "Sam"]
    print(f"http://127.0.0.1:{server.PORT}/")
    web.run_app(app, host="127.0.0.1", port=server.PORT, print=None, access_log=None)
