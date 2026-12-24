"""A design script written somewhere else, taken in as a version of a part.

Claude's make-a-thing skill designs a part in its own sandbox and ends with
the script that made it. The script is the design, and it is a few kilobytes
of text, so that is what is handed over: the app checks it (`guard`), builds
it here (`runner`) and keeps it like any version brAIn wrote, which gives it
the 3D view, the trays, Print and the next change in words.

`prepare` takes off what such a script carries for the sandbox it came from,
and nothing else: the line that finds cadkit there, the block that runs it by
hand, and cadkit's exporting functions, which the app calls itself.
"""
from __future__ import annotations

import ast
import logging
import threading

from design import designer, guard, parts

log = logging.getLogger("bruh_bambu.design")
# cadkit's own running half: the build calls these, a design does not.
RUNNING_HALF = {"validate", "print_report", "export_all"}


def _is_path_setup(node) -> bool:
    """`sys.path.insert(0, ...)` or `sys.path.append(...)`."""
    call = getattr(node, "value", None)
    return (isinstance(node, ast.Expr) and isinstance(call, ast.Call)
            and ast.unparse(call.func) in ("sys.path.insert", "sys.path.append"))


def _is_main_block(node) -> bool:
    return (isinstance(node, ast.If) and isinstance(node.test, ast.Compare)
            and isinstance(node.test.left, ast.Name) and node.test.left.id == "__name__")


def _without(node) -> str | None:
    """What a top-level statement becomes: a new line, "" to drop it, or None
    to leave it exactly as it was written."""
    if _is_path_setup(node) or _is_main_block(node):
        return ""
    if isinstance(node, ast.Import):
        kept = [a for a in node.names if a.name != "sys"]
    elif isinstance(node, ast.ImportFrom) and node.module == "cadkit" and not node.level:
        kept = [a for a in node.names if a.name not in RUNNING_HALF]
    else:
        return None
    if len(kept) == len(node.names):
        return None
    if not kept:
        return ""
    node.names = kept
    return ast.unparse(node)


def prepare(source: str) -> str:
    """The script as the app builds it. One that does not parse comes back
    as it is, for the guard to name the line."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return source
    lines = source.splitlines()
    spans = [(n.lineno, n.end_lineno) for n in tree.body]
    for i in range(len(tree.body) - 1, -1, -1):
        first, last = spans[i]
        if any(j != i and a <= last and b >= first for j, (a, b) in enumerate(spans)):
            continue  # shares its line with another statement: the guard decides
        new = _without(tree.body[i])
        if new is not None:
            lines[first - 1:last] = [new] if new else []
    return "\n".join(lines).strip() + "\n"


def refused(script: str) -> str:
    """Why a prepared script may not run, or "" when it may."""
    if not script.strip():
        return "Send the whole design script."
    problems = guard.check(script)
    return "The script was refused before it ran. " + " ".join(problems) if problems else ""


def start(part_id: str, script: str, summary: str) -> bool:
    """Build a prepared script on a thread; False while the part is busy."""
    if not designer.claim(part_id):
        return False
    try:
        part = parts.load(part_id)
        parts.say(part, "user", summary or "A design made with Claude.")
        part["state"], part["state_detail"], part["error"] = "building", "Building the design…", ""
        parts.save(part)
        threading.Thread(target=_build, args=(part_id, script, summary),
                         name=f"handed-{part_id}", daemon=True).start()
    except BaseException:
        designer.release(part_id)
        raise
    return True


def _build(part_id: str, script: str, summary: str) -> None:
    part = parts.load(part_id)
    try:
        row, report = designer.build_version(part, script, summary or "Made with Claude")
        if row["ok"]:
            part.setdefault("versions", []).append(row)
            part["current"] = row["n"]
            parts.settle_body_colours(part, row.get("colors"))
            material = designer.clean_settings({"material": report.get("material")})
            if material:
                part["print_settings"] = {**(part.get("print_settings") or {}), **material}
            parts.say(part, "system", row["report_summary"], version=row["n"])
            state, error = "idle", ""
        else:
            state, error = "failed", row["report_summary"]
            parts.say(part, "system", error)
    except Exception:  # noqa: BLE001 - a build that died has to end, or the part builds for ever
        log.exception("Building the design handed over for %s failed", part_id)
        state, error = "failed", "Something went wrong inside the panel; the app's log has the details."
        parts.say(part, "system", error)
    finally:
        designer.release(part_id)
    part["state"], part["state_detail"], part["error"] = state, error, error
    parts.save(part)
