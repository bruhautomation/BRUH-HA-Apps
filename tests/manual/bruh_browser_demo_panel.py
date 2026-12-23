#!/usr/bin/env python3
"""BRUH Browser's real panel with a stand-in for Claude and for Chrome.

    python3 tests/manual/bruh_browser_demo_panel.py /tmp/browser-demo [port] [--setup]

Serves the panel's own routes, page and errand queue on `port` (default
18105). Nothing real is driven: an errand is played by a script that says a
step every half second and then ends the way its words ask for.

    "... ask ..."      stops with a choice (two options, about money)
    "... sign in ..."  stops for a sign-in done in the live browser
    "... fail ..."     fails with a sentence
    "... history ..."  finishes with a long report and no cart
    anything else      finishes with a cart of three items

A follow-up or an answer plays again and finishes with a cart. `--setup`
shows the setup steps as not done; without it all five are done. The live
browser is a placeholder page.
"""
import os
import sys
import time
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
WORKDIR = Path(sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--")
               else "/tmp/browser-demo")
WORKDIR.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("BROWSER_DATA", str(WORKDIR))
os.environ.setdefault("BROWSER_CREDENTIALS", str(WORKDIR / "secrets" / "credentials.json"))
os.environ.setdefault("BROWSER_TOKEN_FILE", str(WORKDIR / "api_token"))
os.environ.setdefault("HOME", str(WORKDIR / "home"))
os.environ.setdefault("BROWSER_INGRESS_PEERS", "127.0.0.1")   # opened directly here
sys.path.insert(0, os.path.join(ROOT, "bruh-browser", "panel"))

from aiohttp import web  # noqa: E402

import server  # noqa: E402
import setup_state  # noqa: E402
import tasks as errands  # noqa: E402

STEPS = (("Getting a tab ready", "step"), ("Checking which browser it is using", "step"),
         ("Opening https://www.walmart.com/", "step"),
         ("I'll start from the household's usual order, then add the oat milk.", "says"),
         ("Looking for oat milk", "step"), ("Reading the page", "step"),
         ("Clicking", "step"), ("Looking at the page", "step"),
         ("Opening https://www.walmart.com/cart", "step"), ("Reading the page", "step"),
         ("Writing the report", "step"))
CART = {"store": "Walmart", "currency": "USD", "delivery": "Pickup today, 5pm to 6pm",
        "items": [{"name": "Great Value Whole Milk, 1 gal", "quantity": 1, "price": 3.42},
                  {"name": "Oatly Oat Milk Barista Edition, 32 fl oz", "quantity": 2, "price": 4.98},
                  {"name": "Bananas, each", "quantity": 6, "price": 0.27}],
        "fees": [{"name": "Bag fee", "amount": 0.10}], "substitutions": [], "left_out": [],
        "total": 15.10, "on_review_page": True}


class FakeChrome:
    def state(self):
        return {"running": True, "restarts": 0, "terminal_open": False,
                "sandbox_note": "", "log_tail": []}

    def running(self):
        return True

    def tick(self):
        return None

    def close_terminal(self):
        return False

    def open_page(self, _name):
        return None

    def open_terminal(self):
        return None


def play(task, progress, stop):
    words = (task.get("reply") or task.get("prompt") or "").lower()
    again = bool(task.get("resume_session"))
    for index, (line, kind) in enumerate(STEPS):
        if stop.wait(0.5):
            return {"state": "stopped", "error": "Stopped.", "session_id": "demo",
                    "steps": index}
        progress(line, kind)
    out = {"state": "done", "session_id": "demo", "steps": len(STEPS), "turns": 9}
    if task.get("kind") == "test":
        return {**out, "answer": "The heading is “Example Domain”."}
    if not again and " ask" in f" {words}":
        return {**out, "state": "needs_you", "question": {
            "kind": "choice", "money": True,
            "text": "The 1 L Oatly Barista is out of stock. Which should it use?",
            "options": ["Use Oatly Original 64 fl oz ($5.48)", "Use Planet Oat 52 fl oz ($3.97)",
                        "Leave oat milk out"]},
                "needs_you": "The 1 L Oatly Barista is out of stock. Which should it use?"}
    if not again and "sign in" in words:
        text = "Sign in to Walmart in the live browser."
        return {**out, "state": "needs_you", "needs_you": text,
                "question": {"kind": "sign_in", "text": text, "options": [], "money": False}}
    if "fail" in words:
        return {**out, "state": "failed",
                "error": "The store's site would not load after three tries."}
    if "history" in words and not again:
        return {**out, "answer": "Read 12 orders from March to November.\n\n" + "\n".join(
            f"- Order {n}: milk, bananas, oat milk, bread" for n in range(1, 13))}
    return {**out, "cart": CART,
            "answer": "The cart is ready on Walmart's review page: 3 items, pickup today "
                      "5pm to 6pm, total $15.10. Nothing has been bought."}


def main():
    port = next((int(a) for a in sys.argv[2:] if a.isdigit()), 18105)
    if "--setup" not in sys.argv:
        titles = ("Install the Claude extension", "Sign the extension in to claude.ai",
                  "Sign Claude Code in", "Let it act without asking", "Test")
        setup_state.steps = lambda *_a: [
            {"n": n, "title": t, "status": "done", "detail": "Done."}
            for n, t in enumerate(titles, 1)]
    chrome = FakeChrome()
    errs = errands.Errands(WORKDIR / "tasks.json", play, server.options,
                           before_run=lambda *_: None, browsers=None, profiles=None)
    errs.start()
    app = server.build_app(chrome, errs, ticker=False)

    async def placeholder(_request):
        return web.Response(content_type="text/html", text=(
            "<body style='margin:0;display:grid;place-items:center;height:100vh;"
            "background:#202124;color:#9aa0a6;font:16px system-ui'>"
            f"The live Chrome would be here ({time.strftime('%H:%M')}).</body>"))

    app.router.add_get("/novnc/vnc.html", placeholder)
    web.run_app(app, host="127.0.0.1", port=port, print=lambda *_a: print(
        f"BRUH Browser demo on http://127.0.0.1:{port}/", flush=True))


if __name__ == "__main__":
    main()
