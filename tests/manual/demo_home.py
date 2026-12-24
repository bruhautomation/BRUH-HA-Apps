"""The demo home's content: insight cards with real visualizations, a chat
transcript, and a memory document. Kept apart from seed_panel.py so the
cards can be edited without touching the wiring.

The HTML follows the same design system the real generation prompt hands to
Claude (categories.SYSTEM_PROMPT): one focused visual, inline CSS, system-ui,
light and dark via prefers-color-scheme, the fixed categorical hue order.
"""

VIZ_HEAD = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
  :root{--bg:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--muted:#898781;
        --grid:#e1e0d9;--axis:#c3c2b7;--c1:#2a78d6;--c2:#008300;--c4:#eda100;
        --warn:#fab219;--crit:#d03b3b;--good:#0ca30c}
  @media (prefers-color-scheme: dark){:root{--bg:#1a1a19;--ink:#fff;
        --ink2:#c3c2b7;--muted:#898781;--grid:#2c2c2a;--axis:#383835;
        --c1:#3987e5;--c2:#008300;--c4:#c98500}}
  body{margin:0;background:var(--bg);color:var(--ink);
       font:14px/1.45 system-ui,-apple-system,sans-serif}
  .wrap{padding:14px 16px 16px}
  .t{font-size:12px;color:var(--ink2);margin:0 0 10px;letter-spacing:.01em}
  text{font-family:system-ui,-apple-system,sans-serif}
  .ax{fill:var(--muted);font-size:10px}
  .lbl{fill:var(--ink2);font-size:11px}
  .num{font-variant-numeric:tabular-nums}
  @media (prefers-reduced-motion: no-preference){
    .grow{transform-origin:bottom;animation:g .7s ease-out both}
    @keyframes g{from{transform:scaleY(0)}to{transform:scaleY(1)}}
    .draw{stroke-dasharray:1200;stroke-dashoffset:1200;animation:d .8s ease-out both}
    @keyframes d{to{stroke-dashoffset:0}}
  }
</style></head><body><div class="wrap">"""
VIZ_FOOT = "</div></body></html>"


def _bars(rows, unit, hi_index):
    """Horizontal bars, one hue, magnitude by length."""
    top = max(r[1] for r in rows)
    out, y = [], 0
    for i, (name, val) in enumerate(rows):
        w = round(val / top * 430)
        fill = "var(--c4)" if i == hi_index else "var(--c1)"
        out.append(
            f'<rect class="grow" x="118" y="{y + 4}" width="{w}" height="18" rx="4" '
            f'fill="{fill}" style="animation-delay:{i * 60}ms"/>'
            f'<text class="lbl" x="110" y="{y + 18}" text-anchor="end">{name}</text>'
            f'<text class="lbl num" x="{124 + w}" y="{y + 18}">{val} {unit}</text>')
        y += 28
    return f'<svg viewBox="0 0 620 {y + 8}" width="100%" height="{y + 8}">' \
           + "".join(out) + "</svg>"


ENERGY_HTML = VIZ_HEAD + """
<p class="t">Electricity by device — last 30 days</p>
""" + _bars([("Dehumidifier", 41), ("Fridge", 22), ("Freezer", 14),
             ("Heat pump", 12), ("Living room TV", 6), ("Office TV", 4)],
            "kWh", 0) + """
<p class="t" style="margin:12px 0 0">Humidity in there has not been above 50% since 14 July.</p>
""" + VIZ_FOOT

HEALTH_HTML = VIZ_HEAD + """
<p class="t">Last time each device reported — 31 of 34 are healthy</p>
<svg viewBox="0 0 620 168" width="100%" height="168">
  <line x1="118" y1="140" x2="600" y2="140" stroke="var(--axis)" stroke-width="1"/>
  <text class="ax" x="118" y="156">24 Jul</text>
  <text class="ax" x="359" y="156" text-anchor="middle">28 Jul</text>
  <text class="ax" x="600" y="156" text-anchor="end">today</text>
  <text class="lbl" x="110" y="26" text-anchor="end">Back door battery</text>
  <line x1="118" y1="20" x2="238" y2="20" stroke="var(--c1)" stroke-width="2" class="draw"/>
  <circle cx="238" cy="20" r="4.5" fill="var(--crit)"/>
  <text class="lbl num" x="252" y="24" fill="var(--crit)">silent since 26 Jul</text>
  <text class="lbl" x="110" y="60" text-anchor="end">Loft temp 1</text>
  <line x1="118" y1="54" x2="178" y2="54" stroke="var(--c1)" stroke-width="2" class="draw"/>
  <circle cx="178" cy="54" r="4.5" fill="var(--warn)"/>
  <text class="lbl num" x="192" y="58" fill="var(--warn)">silent since 24 Jul</text>
  <text class="lbl" x="110" y="94" text-anchor="end">Loft temp 2</text>
  <line x1="118" y1="88" x2="178" y2="88" stroke="var(--c1)" stroke-width="2" class="draw"/>
  <circle cx="178" cy="88" r="4.5" fill="var(--warn)"/>
  <text class="lbl num" x="192" y="92" fill="var(--warn)">silent since 24 Jul</text>
  <text class="lbl" x="110" y="128" text-anchor="end">31 others</text>
  <line x1="118" y1="122" x2="600" y2="122" stroke="var(--c2)" stroke-width="2" class="draw"/>
  <circle cx="600" cy="122" r="4.5" fill="var(--good)"/>
</svg>
<p class="t" style="margin:10px 0 0">Both loft sensors went quiet the minute the Zigbee
coordinator moved from channel 15 to 20.</p>
""" + VIZ_FOOT

PRESENCE_HTML = VIZ_HEAD + """
<p class="t">"Home" according to the phone tracker vs. actually home — this week</p>
<svg viewBox="0 0 620 150" width="100%" height="150">
  <text class="lbl" x="110" y="34" text-anchor="end">Tracker says home</text>
  <text class="lbl" x="110" y="86" text-anchor="end">Really home</text>
  <line x1="118" y1="120" x2="600" y2="120" stroke="var(--axis)"/>
  <g class="draw">
    <rect x="118" y="20" width="52" height="20" rx="3" fill="var(--c1)"/>
    <rect x="196" y="20" width="6" height="20" rx="2" fill="var(--crit)"/>
    <rect x="238" y="20" width="6" height="20" rx="2" fill="var(--crit)"/>
    <rect x="286" y="20" width="6" height="20" rx="2" fill="var(--crit)"/>
    <rect x="352" y="20" width="6" height="20" rx="2" fill="var(--crit)"/>
    <rect x="430" y="20" width="170" height="20" rx="3" fill="var(--c1)"/>
    <rect x="118" y="72" width="52" height="20" rx="3" fill="var(--c2)"/>
    <rect x="430" y="72" width="170" height="20" rx="3" fill="var(--c2)"/>
  </g>
  <text class="ax" x="118" y="138">Mon</text>
  <text class="ax" x="290" y="138" text-anchor="middle">Wed</text>
  <text class="ax" x="600" y="138" text-anchor="end">Sun</text>
  <text class="lbl num" x="196" y="58" fill="var(--crit)">4 phantom arrivals, all under 90 s</text>
</svg>
""" + VIZ_FOOT

ASK_HTML = VIZ_HEAD + """
<p class="t">automation.night_bathroom_run — the 03:04 trace</p>
<svg viewBox="0 0 620 190" width="100%" height="190">
  <g class="draw">
    <line x1="60" y1="26" x2="60" y2="160" stroke="var(--axis)" stroke-width="2"/>
  </g>
  <circle cx="60" cy="30" r="6" fill="var(--c1)"/>
  <text class="lbl" x="80" y="34">03:04:22 — landing motion detected</text>
  <circle cx="60" cy="74" r="6" fill="var(--c2)"/>
  <text class="lbl" x="80" y="78">condition: sun below horizon — passed</text>
  <circle cx="60" cy="118" r="6" fill="var(--c2)"/>
  <text class="lbl" x="80" y="122">action: light.turn_on — no brightness given</text>
  <circle cx="60" cy="162" r="6" fill="var(--crit)"/>
  <text class="lbl" x="80" y="166" fill="var(--crit)">light restored 100%, its last evening value</text>
</svg>
<p class="t" style="margin:6px 0 0">The night scene sets 15%, but the automation never
says so — so the light comes back at whatever it was last set to.</p>
""" + VIZ_FOOT



def _cycle_chart(title, lo, hi, ticks, series, note=None):
    """One small line chart of three cooling cycles, drawn to the 2.8 card
    contract: no panel of its own, a viewBox so it scales, text at 11px."""
    w, h, left, top, right, bottom = 320, 200, 34, 10, 8, 26
    x = lambda m: left + m / 80 * (w - left - right)          # noqa: E731
    y = lambda v: top + (hi - v) / (hi - lo) * (h - top - bottom)  # noqa: E731
    out = [f'<figure><figcaption class="ct">{title}</figcaption>'
           f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="{title}">'
           f'<rect x="{left}" y="{top}" width="{x(15) - left:.1f}" '
           f'height="{h - top - bottom}" fill="var(--band)"/>'
           f'<text x="{x(15) + 4:.1f}" y="{top + 12}" class="ax">first 15 min</text>']
    for t in ticks:
        out.append(f'<line x1="{left}" x2="{w - right}" y1="{y(t):.1f}" y2="{y(t):.1f}" '
                   f'stroke="var(--grid)"/><text x="{left - 5}" y="{y(t) + 4:.1f}" '
                   f'class="ax" text-anchor="end">{t}</text>')
    for m in (0, 20, 40, 60, 80):
        out.append(f'<text x="{x(m):.1f}" y="{h - 8}" class="ax" '
                   f'text-anchor="middle">{m}</text>')
    for colour, pts in series:
        d = " ".join(f"{x(a):.1f},{y(b):.1f}" for a, b in pts)
        out.append(f'<polyline class="draw" fill="none" stroke="var({colour})" '
                   f'stroke-width="2" stroke-linejoin="round" points="{d}"/>')
    if note:
        out.append(f'<text x="{x(note[0]):.1f}" y="{y(note[1]) + 14:.1f}" class="ax" '
                   f'text-anchor="middle" font-weight="600">{note[2]}</text>')
    out.append("</svg></figure>")
    return "".join(out)


HUMIDITY_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
  :root{--ink:#0b0b0b;--ink2:#52514e;--grid:#e1e0d9;--band:#eef1f4;
        --c1:#2a78d6;--c2:#008300;--c3:#e87ba4}
  @media (prefers-color-scheme: dark){:root{--ink:#fff;--ink2:#c3c2b7;
        --grid:#2c2c2a;--band:#1d2b3b;--c1:#3987e5;--c2:#1f9a1f;--c3:#d55181}}
  html,body{margin:0;background:transparent;color:var(--ink);
       font:14px/1.45 system-ui,-apple-system,sans-serif}
  .lg{display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:var(--ink2);margin:0 0 8px}
  .lg i{display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:6px;
        vertical-align:middle}
  .g{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px}
  figure{margin:0}.ct{font-size:13px;font-weight:700;margin:0 0 4px}
  .ax{fill:var(--ink2);font-size:11px}
  .foot{font-size:12px;color:var(--ink2);text-align:center;margin-top:2px}
  @media (prefers-reduced-motion: no-preference){
    .draw{stroke-dasharray:600;stroke-dashoffset:600;animation:d .8s ease-out forwards}
    @keyframes d{to{stroke-dashoffset:0}}}
</style></head><body>
<div class="lg"><span><i style="background:var(--c1)"></i>12:01 PM cycle</span>
<span><i style="background:var(--c2)"></i>3:12 PM cycle</span>
<span><i style="background:var(--c3)"></i>7:45 PM cycle</span></div>
<div class="g">""" + _cycle_chart(
    "Relative humidity (%)", 47, 61, (48, 52, 56, 60),
    [("--c1", [(0, 60), (8, 59), (20, 56), (40, 52), (50, 51), (60, 50), (75, 51), (80, 48.5)]),
     ("--c2", [(0, 58.5), (5, 58), (15, 55), (30, 52), (50, 49), (60, 49), (80, 49)]),
     ("--c3", [(0, 58.5), (10, 57), (20, 54), (35, 53), (50, 52), (70, 53), (80, 53)])],
    (55, 49, "flat for 30 min")) + _cycle_chart(
    "Air temperature (°F)", 70.8, 73, (71, 72, 73),
    [("--c1", [(0, 72.4), (15, 72.5), (40, 72), (55, 71.4), (70, 71.2), (80, 71.0)]),
     ("--c2", [(0, 72.6), (3, 72.7), (20, 72.2), (40, 71.6), (55, 71.1), (65, 71.2),
               (75, 71.05), (80, 71.1)]),
     ("--c3", [(0, 72.35), (12, 72.5), (25, 72.0), (45, 71.4), (60, 71.2), (80, 70.95)])]) + """
</div><div class="foot">minutes into the cooling cycle · Tue 15 Sep</div></body></html>"""

CARDS = [
    {
        "id": "custom-1722", "category": "custom",
        "title": "Why did the hallway light come on at 3 am?",
        "question": "Why did the hallway light come on at 3am?",
        "summary": "Night bathroom run fired on landing motion and turned the light "
                   "on at 100% — it never sets a brightness, so it restored the "
                   "evening value.",
        "highlights": [
            {"label": "Fired at", "value": "03:04:22"},
            {"label": "Triggered by", "value": "Landing motion"},
            {"label": "Brightness", "value": "100%",
             "delta": "night scene is 15%", "status": "warning"},
        ],
        "html": ASK_HTML, "minutes_ago": 14,
        "tags": ["asked", "lighting", "automations"],
    },
    # The card the 2.8 docs are built around: an asked question, answered
    # with the answer first, five tiles and a pair of charts that stack on
    # a phone. Its `question` is shown only in Refine, as on a real card.
    {
        "id": "custom-1723", "category": "custom",
        "title": "Downstairs dries 15 min before it cools",
        "question": "How quickly does the downstairs humidity drop when the AC "
                    "turns on? Can I dehumidify before making it super cold?",
        "summary": "Yes — the drying comes first and nearly free. Downstairs sheds "
                   "~10 RH points per hour of compressor but only 1.5 °F per "
                   "80-minute cycle, and the air doesn't start cooling for the "
                   "first 15 minutes.",
        "highlights": [
            {"label": "Drying rate, compressor on", "value": "−10 RH pts/hr",
             "delta": "vs only −1.1 °F/hr of cooling"},
            {"label": "Lag before the air cools", "value": "14–16 min",
             "delta": "RH already down 3–4 pts by then"},
            {"label": "Cost of the dry", "value": "≈7 RH points per °F",
             "delta": "80-min cycle: −11 RH, −1.5 °F"},
            {"label": "Drying stops early", "value": "Flat at 49%",
             "delta": "for the last 30 min of a cycle"},
            {"label": "Downstairs right now", "value": "66% RH",
             "delta": "no cooling yet today", "status": "warning"},
        ],
        "html": HUMIDITY_HTML, "minutes_ago": 60 * 24 * 8,
        "tags": ["asked", "hvac", "humidity", "cooling"],
    },
    {
        "id": "energy", "category": "energy",
        "title": "The dehumidifier is your quiet £12 a month",
        "summary": "The utility-room dehumidifier used more power than the fridge and freezer "
                   "combined, and humidity hasn't been above 50% since 14 July.",
        "highlights": [
            {"label": "Dehumidifier", "value": "41 kWh", "delta": "+86% vs the fridge",
             "status": "warning"},
            {"label": "Cycling", "value": "19 h/day"},
            {"label": "Costing", "value": "£11.70/mo", "delta": "at 28.6p"},
            {"label": "On a humidity trigger", "value": "£2.50/mo", "status": "good"},
        ],
        "html": ENERGY_HTML, "minutes_ago": 40,
        "tags": ["energy", "utility room", "£12/mo"],
    },
    {
        "id": "health", "category": "health",
        "title": "Three sensors have gone quiet this week",
        "summary": "The back door battery sensor died on 26 July at 8%, and both loft "
                   "sensors stopped the minute the Zigbee channel changed.",
        "highlights": [
            {"label": "Silent devices", "value": "3 of 34", "status": "serious"},
            {"label": "Back door battery", "value": "last seen 26 Jul",
             "delta": "at 8%", "status": "critical"},
            {"label": "Mesh quality", "value": "LQI 187", "delta": "+25 since the move",
             "status": "good"},
        ],
        "html": HEALTH_HTML, "minutes_ago": 112, "tags": ["health", "batteries", "zigbee"],
    },
    {
        "id": "presence", "category": "presence",
        "title": "The house thinks you're home when you aren't",
        "summary": "Ben's phone reported home four times this week while it was on the "
                   "office Wi-Fi — each under 90 seconds, and each turned the hallway light on.",
        "highlights": [
            {"label": "Phantom arrivals", "value": "4", "delta": "all under 90 s",
             "status": "warning"},
            {"label": "Lights triggered", "value": "4 afternoons"},
            {"label": "Phone was on", "value": "OfficeNet"},
        ],
        "html": PRESENCE_HTML, "minutes_ago": 240, "tags": ["presence", "needs a fix"],
    },
]


# --------------------------------------------------------------- findings
FINDINGS = [
    {"text": "Evening lights fires at 3 pm on Wi-Fi presence flaps",
     "detail": "device_tracker.bens_phone reports home for under 90 seconds while the "
               "phone is on the office network. The presence trigger has no duration "
               "guard, so the hallway light came on on four afternoons this week.",
     "fix": "Add `for: 00:02:00` to the presence trigger in automation.evening_lights.",
     "severity": "warning", "fixable": True,
     "entity_id": "automation.evening_lights"},
    {"text": "Back door battery has reported nothing since 26 July",
     "detail": "Last reading 8% on 26 July at 04:11, then silence. The door sensor "
               "itself still reports state, so this is the battery entity only — but "
               "the low-battery automation can no longer see it.",
     "fix": "Replace the CR2032 in the back door sensor; re-pair if it stays silent.",
     "severity": "serious", "fixable": False, "entity_id": "sensor.back_door_battery"},
    {"text": "Two loft sensors never rejoined after the Zigbee channel change",
     "detail": "Aqara WSDCGQ11LM ×2, silent since 24 July at 14:30 — the same minute "
               "the coordinator moved from channel 15 to channel 20.",
     "fix": "Re-pair both from the loft hatch, within range of the landing repeater.",
     "severity": "warning", "fixable": False},
    {"text": "13 entities belong to devices that no longer exist",
     "detail": "Left behind by the old Hue bridge and two removed Sonoff plugs. They "
               "show as unavailable on three dashboards.",
     "fix": "Run brain.delete_orphaned_entities — dry run first, it lists them.",
     "severity": "info", "fixable": True},
]


# ---------------------------------------------------------------- memory
MEMORY_MD = """# What I know about this home

## The household
- Ben and Sarah, plus a lurcher called Biscuit. Both work from home on Tuesdays
  and Thursdays; the house is empty Monday, Wednesday and Friday, 08:30-17:30.
- "The office" means the upstairs back bedroom, not the study downstairs.
- Sarah is a light sleeper. Nothing in the hallway should go above 15%
  brightness between 23:00 and 06:00.

## The house
- 1930s semi, solid brick, loft insulation retrofitted in 2021. The loft runs
  4-6 C colder than the rest of the house in winter, and that is why the
  landing radiator never satisfies.
- Heating is a Daikin 8 kW air-source heat pump on weather compensation. It is
  not a boiler, so "boost the heating" means raising the flow temperature.
- Electricity is Octopus Agile. The cheap window is usually 23:30-05:30.

## Devices and their quirks
- The garage fridge is meant to run 24/7. Its draw looking abnormal at 3 am is
  the defrost cycle, not a fault. (Confirmed by Ben, 12 July.)
- The utility-room dehumidifier has no schedule and never had one.
- The Zigbee coordinator moved from channel 15 to 20 on 24 July 2026.
- Two Shelly 1PMs in the kitchen are named for the previous owner's layout
  ("dining spot", "breakfast bar") and neither matches where they actually are.

## Conventions to keep
- Automations get a `# why:` comment on the first line. Ben reads these.
- Never rename an entity_id without asking - several are referenced in a
  Node-RED flow I cannot see.
- Notifications go to notify.mobile_app_bens_phone, never to persistent
  notifications, unless it is a safety issue.
"""

PENDING_FACTS = [
    "The 'garden' lights are actually the side return, not the back garden.",
    "The guest room is used as a home gym on weekday mornings.",
    "Octopus Agile tariff; the cheap window is usually 23:30-05:30.",
]

HYPOTHESES = [
    ("Biscuit sets off the living-room motion sensor during the day, which is why "
     + "the away-lighting automation never engages.", "presence"),
    ("The loft sensors only feed the winter frost automation, so their being "
     + "offline in July is not urgent - right?", "device reliability"),
]

# Work this house has already agreed to. A chore is the fourth kind of case
# and it outlives the card that raised it, so the demo carries one of each
# origin: a moved finding, which is holding a suppression open on brAIn's
# side, and one somebody typed in, which is not.
TODOS = [
    {"text": "Replace the CR2032 in the garage door sensor",
     "detail": "Forecast to reach 0% around 3 October",
     "fix": "CR2032 — the pack is in the utility drawer",
     "entity_id": "sensor.garage_door_battery", "severity": "warning",
     "origin": "finding", "source": "check:forecast.decline",
     "source_title": "Battery forecast",
     "finding_key": "garage door sensor battery"},
    {"text": "Move the loft sensor off the joist", "detail": "",
     "fix": "", "entity_id": "", "severity": "info", "origin": "hand",
     "source": "", "source_title": "", "finding_key": ""},
]

# What could be better, which is the one list in the panel that is not
# about something being wrong. Each is a change with the evidence behind it,
# and each rides the Home feed as a `Could be better` case as well as
# keeping its own tab.
PROPOSALS = [
    {"kind": "routine", "source": "routines",
     "title": "Turn the porch light off at 23:10 on weekdays",
     "why": "You have done it by hand on nine of the last twelve weekdays, "
            "between 23:02 and 23:18.",
     "config": {"trigger": [{"platform": "time", "at": "23:10:00"}],
                "action": [{"action": "light.turn_off",
                            "target": {"entity_id": "light.porch"}}]}},
    {"kind": "condition", "source": "conditions",
     "title": "Stop the away-lighting rule running on weekday mornings",
     "why": "You have put those lights back on eleven weekday mornings "
            "between 07:10 and 08:40, and never at a weekend.",
     "config": {"id": "away_lighting", "trigger": [{"platform": "state"}]}},
]


# ------------------------------------------------------- chat transcript
def chat_events():
    """A conversation in the Terminal tab's chat face, as the panel sees it."""
    ev, seq = [], 0

    def add(obj):
        nonlocal seq
        seq += 1
        ev.append({"seq": seq, **obj})

    add({"type": "user",
         "text": "The hallway light came on at 3am again. Find out why and fix it."})
    add({"type": "thinking",
         "text": "Start from the logbook around 03:00 rather than guessing at "
                 "automations — I want the event that actually fired, then its trace."})
    add({"type": "tool", "id": "t1", "name": "get_logbook",
         "summary": "light.hallway",
         "input": '{\n  "entity_id": "light.hallway",\n  "hours": 24\n}'})
    add({"type": "tool_result", "id": "t1", "ok": True,
         "text": "03:04:22  light.hallway turned on\n"
                 "          triggered by automation.night_bathroom_run\n"
                 "03:06:51  light.hallway turned off"})
    add({"type": "tool", "id": "t2", "name": "get_automation_trace",
         "summary": "automation.night_bathroom_run",
         "input": '{\n  "automation_id": "automation.night_bathroom_run"\n}'})
    add({"type": "tool_result", "id": "t2", "ok": True,
         "text": "trigger: binary_sensor.landing_motion -> on\n"
                 "condition: sun below horizon -> true\n"
                 "action: light.turn_on {entity_id: light.hallway}\n"
                 "  result: state on, brightness 255"})
    add({"type": "text",
         "text": "Found it. `automation.night_bathroom_run` calls `light.turn_on` with "
                 "no brightness, so the hallway light comes back at whatever it was "
                 "last set to — 100%, from the evening scene. Your night scene is 15%.\n\n"
                 "I'll add the brightness to the action. Memory says Sarah is a light "
                 "sleeper and the hallway is capped at 15% overnight, so that's the "
                 "value I'll use."})
    add({"type": "tool", "id": "t3", "name": "Edit",
         "summary": "/config/automations.yaml",
         "input": '{\n  "file_path": "/config/automations.yaml"\n}'})
    add({"type": "tool_result", "id": "t3", "ok": True,
         "text": "  - service: light.turn_on\n"
                 "    target: {entity_id: light.hallway}\n"
                 "+   data: {brightness_pct: 15, transition: 2}"})
    add({"type": "tool", "id": "t4", "name": "Bash",
         "summary": "ha check", "input": '{\n  "command": "ha check"\n}'})
    add({"type": "tool_result", "id": "t4", "ok": True,
         "text": "automations.yaml: OK\nconfiguration valid"})
    add({"type": "tool", "id": "t5", "name": "call_service",
         "summary": "automation.reload",
         "input": '{\n  "domain": "automation",\n  "service": "reload"\n}'})
    add({"type": "tool_result", "id": "t5", "ok": True, "text": "ok"})
    add({"type": "text",
         "text": "Done — the automation now sets 15% with a 2-second fade, the YAML "
                 "validates and I've reloaded automations. The old file is snapshotted, "
                 "so `brain undo` puts it back if you'd rather it didn't fade."})
    add({"type": "result", "duration_ms": 24100, "turns": 6})
    return ev


# ---- Knowledge and History (the Memory and Insights › History panes) ----
AREAS = {"kitchen": "Kitchen", "lounge": "Lounge", "loft": "Loft",
         "utility": "Utility room", "hall": "Hallway"}
NAMES = {
    "light.kitchen_ceiling": {"name": "Kitchen ceiling", "area": "Kitchen"},
    "sensor.fridge_temperature": {"name": "Fridge temperature", "area": "Kitchen"},
    "switch.dehumidifier": {"name": "Dehumidifier", "area": "Utility room"},
    "sensor.loft_temperature": {"name": "Loft temperature", "area": "Loft"},
    "binary_sensor.back_door": {"name": "Back door", "area": "Hallway"},
    "light.hallway": {"name": "Hallway light", "area": "Hallway"},
    "media_player.lounge_tv": {"name": "Lounge TV", "area": "Lounge"},
}
FACTS = [
    ("The kitchen ceiling light is on a smart switch, not smart bulbs.", "light.kitchen_ceiling"),
    ("The fridge sits at 3–4 °C; above 6 °C for an hour means the door was left open.", "sensor.fridge_temperature"),
    ("The dehumidifier runs on a humidity trigger since July, not a timer.", "switch.dehumidifier"),
    ("The loft is unheated and drops to 8 °C on winter nights; that is normal.", "sensor.loft_temperature"),
    ("The back door sensor runs on a CR2032 that lasts about three months.", "binary_sensor.back_door"),
    ("The hallway light comes on at 15% after 23:00 for the night run.", "light.hallway"),
    ("The lounge TV is usually off by 23:30 on weeknights.", "media_player.lounge_tv"),
    ("Nobody uses the kitchen before 06:30 on weekdays.", "area:kitchen"),
    ("The utility room gets damp when laundry dries indoors.", "area:utility"),
    ("Bins go out on Thursday evenings.", "house"),
    ("The house is empty most weekdays between 09:00 and 16:30.", "house"),
]
SETTLED = [
    ("demo-1", "Automation 'Notification - Vacuum Live Activity' failed the last time it ran",
     "fixed", ""),
    ("demo-2", "Some devices are not assigned to an area", "fixed", ""),
    ("demo-3", "Loft Mini is a name someone set by hand", "ignored", "We moved it on purpose"),
    ("demo-4", "Lounge TV draws 14 W in standby", "ignored", ""),
]


# The house as Home Assistant would answer for it: what the house pages are
# written from.
def _snapshot() -> dict:
    rooms = {"light.kitchen_ceiling": "kitchen", "light.kitchen_counter": "kitchen",
             "climate.lounge": "lounge", "light.lounge_lamp": "lounge",
             "media_player.lounge_tv": "lounge", "lock.front_door": "hall"}
    routines = [
        ("kitchen_evening", "Counter lights at sunset", "light.kitchen_counter", "light.turn_on"),
        ("kitchen_night", "Kitchen off at night", "light.kitchen_ceiling", "light.turn_off"),
        ("morning_heat", "Morning heating", "climate.lounge", "climate.set_temperature"),
        ("film_time", "Film time", "light.lounge_lamp", "light.turn_off"),
        ("lounge_off", "Lounge off at bedtime", "media_player.lounge_tv", "media_player.turn_off"),
        ("night_lock", "Lock up at 11", "lock.front_door", "lock.lock")]
    return {
        "now": 0, "available": {}, "errors": {}, "scripts": {}, "scenes": [], "services": set(),
        "areas": [{"area_id": a, "name": a.capitalize()} for a in ("kitchen", "lounge", "hall")],
        "devices": [],
        "states": {e: {"state": "off", "attributes": {
            "friendly_name": e.split(".")[1].replace("_", " ").capitalize()}} for e in rooms},
        "entities": [{"entity_id": e, "area_id": a} for e, a in rooms.items()],
        "automations": [{
            "id": i, "alias": name, "triggers": [{"trigger": "time", "at": "22:30:00"}],
            "actions": [{"action": does, "target": {"entity_id": e}}]}
            for i, name, e, does in routines]}


SNAPSHOT = _snapshot()


def pages_answer(prompt: str) -> dict:
    """What a run would answer: a line for each source, one line citing
    nothing, and a disagreement on the first page."""
    import json
    pages = json.loads(prompt[prompt.index("["):])
    return {"pages": [{
        "id": p["id"],
        "lines": [{"text": f"{words.split(' {')[0].split(' [')[0]}.", "sources": [key]}
                  for key, words in p["sources"].items()]
        + [{"text": "A line with no source.", "sources": ["fact:nothing"]}],
        "disagreements": [{"text": "One says the lights stay on until 11:00 PM, the other "
                                   "turns them off at 10:30 PM.",
                           "sources": list(p["sources"])[:2]}] if not i else [],
    } for i, p in enumerate(pages)]}
