"""The printers somebody added, with their access codes kept apart.

`/data/printers.json` holds what a printer IS (name, address, serial,
model) and `/data/secrets/printers.json` holds the one thing that lets
anybody drive it — the access code. Two files because config.yaml's
`backup_exclude` drops `secrets/**`: a Home Assistant backup is unencrypted
unless somebody opts in, then copied to cloud storage and support tickets,
and an access code in it is a printer with a hot end that anybody holding
the backup can start. Restoring a backup brings the printers back and asks
for their codes again, which is the right trade.
"""
from __future__ import annotations

import ipaddress
import os
import re
import threading
from pathlib import Path

import bambu_atomic

DATA = Path(os.environ.get("BAMBU_DATA", "/data"))
PRINTERS = DATA / "printers.json"
SECRETS = DATA / "secrets" / "printers.json"
# When each printer's last print ended, {printer id: {at, job}}: a printer
# says that a print is over, never when it was.
ENDS = DATA / "print_ends.json"
# When each printer's camera last sent a picture, {printer id: time}.
PICTURES = DATA / "last_pictures.json"
# Each printer's camera that is sending nothing, {printer id: {since, restarts,
# off}}: kept until a picture comes, so a restart does not forget it.
OUTAGES = DATA / "camera_outages.json"
# Each printer's connection and camera write their own from their own threads.
_KEEP_LOCK = threading.Lock()

SERIAL = re.compile(r"^[A-Z0-9]{8,20}$")
CODE = re.compile(r"^[A-Za-z0-9]{6,12}$")
HOSTNAME = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9-]{0,62}\.)*[A-Za-z0-9-]{1,63}$")
MODELS = ("X1C", "X1E", "X1", "P1S", "P1P", "P2S", "A1", "A1 mini", "H2D", "H2C", "H2S", "")


def _valid_host(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return bool(HOSTNAME.match(host))


def clean(entry: dict) -> dict:
    """A printer as stored, or ValueError naming the field that is wrong."""
    name = str(entry.get("name") or "").strip()[:60]
    host = str(entry.get("host") or "").strip()
    serial = str(entry.get("serial") or "").strip().upper()
    model = str(entry.get("model") or "").strip()
    if not _valid_host(host):
        raise ValueError("Give the printer's IP address (its screen shows it under Network).")
    if not SERIAL.match(serial):
        raise ValueError("The serial number is letters and digits, as the printer's "
                         "screen shows it under Settings → Device.")
    if model not in MODELS:
        model = ""
    return {"id": serial.lower(), "name": name or f"Bambu {model or serial[-4:]}",
            "host": host, "serial": serial, "model": model}


def load() -> list[dict]:
    rows = bambu_atomic.read_json(PRINTERS, [])
    return [r for r in rows if isinstance(r, dict) and r.get("id")] if isinstance(rows, list) else []


def codes() -> dict:
    data = bambu_atomic.read_json(SECRETS, {})
    return data if isinstance(data, dict) else {}


def save(entry: dict, access_code: str | None) -> dict:
    printer = clean(entry)
    rows = load()
    secrets = codes()
    if access_code is not None and str(access_code).strip():
        code = str(access_code).strip()
        if not CODE.match(code):
            raise ValueError("The access code is the 8 characters the printer shows "
                             "under Settings → LAN Only (or WLAN).")
        secrets[printer["id"]] = code
    if printer["id"] not in secrets:
        raise ValueError("The access code is required.")
    # One that is saved already keeps its place in the list.
    at = next((i for i, r in enumerate(rows) if r["id"] == printer["id"]), len(rows))
    rows[at:at + 1] = [printer]
    SECRETS.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(SECRETS.parent, 0o700)
    bambu_atomic.write_json(SECRETS, secrets, mode=0o600)
    bambu_atomic.write_json(PRINTERS, rows)
    return printer


def remove(printer_id: str) -> bool:
    rows = load()
    kept = [r for r in rows if r["id"] != printer_id]
    secrets = codes()
    secrets.pop(printer_id, None)
    bambu_atomic.write_json(PRINTERS, kept)
    if SECRETS.exists():
        bambu_atomic.write_json(SECRETS, secrets, mode=0o600)
    save_print_end(printer_id, None)
    save_last_picture(printer_id, None)
    save_camera_outage(printer_id, None)
    return len(kept) != len(rows)


def _kept(path: Path) -> dict:
    data = bambu_atomic.read_json(path, {})
    return data if isinstance(data, dict) else {}


def _keep(path: Path, printer_id: str, value) -> None:
    """Keep what is known of a printer, or forget it (None). A printer that
    was removed gets nothing back: its connection and its camera may still be
    ending when it goes."""
    with _KEEP_LOCK:
        data = _kept(path)
        if data.get(printer_id) == value:
            return
        if value is None:
            data.pop(printer_id)
        elif any(row["id"] == printer_id for row in load()):
            data[printer_id] = value
        else:
            return
        bambu_atomic.write_json(path, data)


def print_end(printer_id: str) -> dict | None:
    end = _kept(ENDS).get(printer_id)
    return end if isinstance(end, dict) else None


def save_print_end(printer_id: str, end: dict | None) -> None:
    _keep(ENDS, printer_id, end)


def last_picture(printer_id: str) -> float | None:
    at = _kept(PICTURES).get(printer_id)
    return at if isinstance(at, (int, float)) and at > 0 else None


def save_last_picture(printer_id: str, at: float | None) -> None:
    _keep(PICTURES, printer_id, at)


def camera_outage(printer_id: str) -> dict | None:
    out = _kept(OUTAGES).get(printer_id)
    return out if isinstance(out, dict) and out.get("since") else None


def camera_outages() -> list[str]:
    return [pid for pid in _kept(OUTAGES) if camera_outage(pid)]


def save_camera_outage(printer_id: str, outage: dict | None) -> None:
    _keep(OUTAGES, printer_id, outage)


def _called(rows: list[dict]) -> str:
    """Their names for a sentence, with the serial where two share one."""
    names = [r["name"].lower() for r in rows]
    return ", ".join(r["name"] + (f" ({r['serial']})" if names.count(r["name"].lower()) > 1 else "")
                     for r in rows)


def resolve(rows: list[dict], wanted: str | None) -> dict:
    """The printer a request means, by id, serial or name — or why not.

    Left out, it is the only printer there is. Two printers and no name is
    a question, not a guess: a print started on the wrong machine is
    filament and an hour gone.
    """
    if not rows:
        raise LookupError("No printer has been added yet. Add one in the panel, under Settings, Printers.")
    text = str(wanted or "").strip().lower()
    if not text:
        if len(rows) == 1:
            return rows[0]
        raise LookupError("Which printer? " + _called(rows) + ".")
    for row in rows:
        if text in (row["id"], row["serial"].lower()):
            return row
    exact = [r for r in rows if text == r["name"].lower()]
    if len(exact) == 1:
        return exact[0]
    if exact:
        raise LookupError(f"{len(exact)} printers are called {exact[0]['name']}. Use the serial "
                          f"number ({' or '.join(r['serial'] for r in exact)}), or give one "
                          "another name under Settings, Printers.")
    partial = [r for r in rows if text in r["name"].lower()]
    if len(partial) == 1:
        return partial[0]
    raise LookupError(f"No printer called {wanted!r}. Printers: {_called(rows)}.")
