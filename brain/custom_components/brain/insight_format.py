"""Pure helpers for insight jobs — no Home Assistant imports, so the
formatting/truncation logic is unit-testable outside an HA install."""

from __future__ import annotations

import hashlib
import json

# Recorder drops attribute payloads over ~16KB; stay comfortably under and
# keep dashboards snappy.
MARKDOWN_MAX_CHARS = 12000


def truncate_markdown(text: str, limit: int = MARKDOWN_MAX_CHARS) -> str:
    """Cap insight markdown on a line boundary with a visible marker."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    nl = cut.rfind("\n")
    if nl > 0:
        cut = cut[:nl]
    return cut + "\n\n*…truncated*"


def make_preview(markdown: str | None, limit: int = 180) -> str | None:
    """First line(s) of the report, flattened — readable in the attributes
    pane without expanding the full markdown blob."""
    if not markdown:
        return None
    flat = " ".join(markdown.split())
    return flat[:limit] + ("…" if len(flat) > limit else "")


def build_card_yaml(entity_id: str, title: str) -> str:
    """Ready-to-paste Lovelace markdown card for an insight sensor."""
    return (
        "type: markdown\n"
        # Quoted: a job's name may hold a ":" or a "#".
        f"title: {json.dumps(title, ensure_ascii=False)}\n"
        "content: >-\n"
        f"  {{{{ state_attr('{entity_id}', 'markdown') or 'No insight yet — run the brain.run_insight service.' }}}}"
    )


# Shipped prompt templates. Each leans on the MCP tools the agent already
# has (states, history, statistics, cameras) rather than assuming injected
# data — users can still embed HA Jinja in custom prompts, which the
# integration renders before sending.
INSIGHT_TEMPLATES: dict[str, str] = {
    "daily_briefing": """You are the situational-awareness layer for this household. Write a short markdown card for the dashboard that surfaces what the residents would actually want to know right now — not a system status report.

Use your MCP tools to look around: get_all_states for anything that looks off (filter by domain), get_history/get_statistics to judge whether something is unusual, get_areas for context.

PRIORITIES, in order:
1. Anomalies and connections — things that are weird TOGETHER ("garage open AND nobody home" matters; "garage open with someone in the driveway" doesn't).
2. Quiet things they'd miss — a device on for hours that shouldn't be, a critical battery, an unavailable entity that matters, maintenance wearing due.
3. Today's context — weather or calendar ONLY if it changes a decision.

STRICT RULES:
- Do NOT enumerate every system. If something is fine, omit it. Silence means fine.
- No "all-OK" sections, no fixed structure, variable length (a quiet day is 2-3 lines).
- Start with one short natural weather sentence unless an urgent problem should lead.
- Use emojis sparingly: warning sign for real problems, wrench for maintenance, clock for time-sensitive.
- Leave brAIn's own upkeep out: an update, a restart Home Assistant or the add-on owes, sign-in, usage limits, brAIn's health. The household reads this card on the dashboard; brAIn's panel and Repairs say those.
- The card is read for hours after it is written: say what is true now, never a habit as tonight's plan ("usually in bed around 8"), which the house can overtake within minutes.

Write the card now.""",
    "anomaly_watch": """Scan this Home Assistant instance for anomalies RIGHT NOW using your MCP tools (get_all_states by domain, get_history to compare against recent behavior).

Report ONLY genuine anomalies: doors/covers open that are normally closed, devices unavailable that matter (cameras, locks, climate), devices on far longer than usual, sensors flatlined or reporting impossible values, anything unsafe.

Output: a short markdown list, one line per finding, most important first. If nothing is anomalous, output exactly: "All quiet." """,
    "battery_maintenance": """Audit batteries and maintenance using your MCP tools.

1. get_all_states with domain sensor and name_filter battery — list everything at or below 20%, lowest first, with its device.
2. Look for maintenance-style sensors (filters, brushes, consumables) below 15%.
3. Flag battery-powered devices that have gone unavailable (they often die silently).

Output a compact markdown checklist grouped by urgency (replace now / soon / watch). Omit healthy items entirely. If everything is healthy, output exactly: "All batteries and consumables healthy." """,
    "camera_check": """Use get_camera_snapshot to look at the cameras in this home (find them with get_all_states domain camera, skip unavailable ones). brAIn only looks at the cameras the homeowner has allowed it to (the brAIn panel, ⚙ → Sources → Cameras) and only so many times a day; a camera that refuses is one it may not look at — skip it without comment.

For each camera you could look at: one line describing anything NOTABLE about the house — vehicles, packages, open doors/gates, weather damage, anything out of place. Never describe a person. Skip cameras showing nothing notable.

Output a short markdown list. If nothing is notable anywhere, output exactly: "Nothing notable on any camera." If brAIn was not allowed to look at any camera, output exactly: "No camera has been allowed — choose which ones in the brAIn panel." """,
}

# The presets that look through cameras. Their task asks the listener for
# the snapshot tool (which the read-only scope denies), and every frame is
# then asked of the panel's opt-in list and daily count at the MCP server —
# the one camera rule, not a second one here.
CAMERA_TEMPLATES = frozenset({"camera_check"})

# The presets as earlier versions worded them, for `own_prompt`: a job saved
# then holds that text. Reword one above and add what it was, as
# hashlib.sha256(text.strip().encode()).hexdigest()[:16].
_EARLIER_PRESETS = frozenset({
    "ed6a15d1de063350",  # daily_briefing, before 5.5.74
    "e52a1b8ee83ea326", "544e6021f92e6c5d", "9a8918e5c1ca9db3",  # camera_check
})


def own_prompt(text: str | None, template: str | None) -> str:
    """The words somebody wrote for a job, or "" when a preset's are meant.

    The settings form shows a preset's whole text to be read, and used to
    save it back as the job's own words: a Camera check lost its cameras to
    a change of schedule, and picking another preset changed nothing. So a
    preset's text beside a preset means the preset that is picked.
    """
    text = (text or "").strip()
    if template in INSIGHT_TEMPLATES and (
            any(text == preset.strip() for preset in INSIGHT_TEMPLATES.values())
            or hashlib.sha256(text.encode()).hexdigest()[:16] in _EARLIER_PRESETS):
        return ""
    return text
