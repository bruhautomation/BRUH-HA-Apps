// GENERATED from brain/DOCS.md by panel/build-docs.py — do not edit.
//
// Run `python3 panel/build-docs.py` after editing DOCS.md; CI runs it with
// `--check` and fails if this file is out of date.
//
// Kept as data rather than markup so the same source drives the sidebar, the
// search index, and the rendered page — a docs page whose nav can drift out of
// sync with its own body is worse than no nav.
//
// `body` is a small markdown subset (headings, lists, tables, fenced code,
// inline code, bold, links) rendered by renderDocs() in app.js.

window.BRAIN_DOCS = [
  {
    id: "brain",
    group: "Getting started",
    title: "brAIn",
    body: `
# brAIn

> **Back up Home Assistant first — somewhere that isn't this machine.**
>
> brAIn edits your real configuration: automations, dashboards, helpers, entities. It is
> built to be careful, it snapshots files before it changes them, and \`brain undo\` puts
> them back. None of that is a backup you can restore from if something goes wrong.
>
> **Settings → System → Backups**, then copy it off the device. A backup that only exists
> on the machine you are changing is the one you cannot use when that machine is the
> problem.

A Home Assistant add-on that runs Claude Code and a suite of tools inside HA, which builds
a permanent memory of your house.

It sees the whole system — every entity, device, area, floor, dashboard, helper and
automation — and it can change any of it. Explain a broken automation. Fix it. Write a new
one. Remember why, next time.

That memory isn't a black box. Open it, read it, edit it, correct it. An insights panel
shows what it knows about your house and what it's done there — in the sidebar, or
embedded straight into your dashboards.

Reach it however you want: as your conversation agent, through a full-featured chat
interface, or from native Claude Code. Your automations can call it too — which means your
house can ask for help before you notice anything's wrong.

One install, one sidebar panel, one login. Runs on the Claude **Pro** or **Max**
subscription — or your own API key.
`,
  },
  {
    id: "setup",
    group: "Getting started",
    title: "Setup",
    body: `
# Setup

1. **Install and start the add-on.**
2. **Open the panel** from the sidebar and connect your Claude account: select
   **Sign in to Claude**, open the link, sign in, and paste the code it gives
   you. This is the **only** login: the chat, the terminal, insights, voice, findings and
   memory all share it. Until you are signed in, the **Ask** tab shows a button to this
   screen. **Other ways to sign in**, on the same screen, takes a token or an API key.

   Afterwards, everything about that login lives in **⚙ Settings → Account**:
   which credential is in use and where it came from, whether Claude still accepts
   it, **Sign in again**, **Sign out**, and whether to share it with the other BRUH
   add-ons. Come back here when the top bar says **Claude auth failed** — pressing
   that chip goes straight to the sign-in screen.
3. **Restart Home Assistant once**, under **Settings › System › Restart**. brAIn has
   put its integration in your configuration folder, and Home Assistant loads a new
   one only at a restart. **brAIn: Restart Required** is in your notifications until
   you do.
4. **Accept the integration.** Home Assistant offers to set up **brAIn** via
   discovery. That's what provides the services, the sensors and the voice assistant.
5. **Say where brAIn may speak.** The first screen asks for a notify service and,
   optionally, quiet hours. It is asked first because the morning brief is the one
   thing that reaches you where you already are, it is off by default, and it is
   gated on a service existing — so on a fresh install the most useful thing the
   add-on does was switched off behind two options nobody had been told about. A
   home with no notify service is told so; nothing is invented.
6. **Press Start learning.** brAIn studies your home for a few minutes in the
   background, then proposes the cards this particular house should have. You pick
   which to keep. Two things happen alongside it: **one card starts generating
   immediately** — an overview, from the cheap orientation map — because an empty
   Insights tab for the twenty minutes the syllabus takes is indistinguishable
   from a broken one; and the five opening study sessions run a **lighter**
   syllabus than \`brain learn\` does, because somebody is watching a progress bar.
   While it studies, **what it finds is shown as it lands** under the progress —
   the facts each session filed about your house, newest first — rather than a
   bar alone.
7. **Pick your cards.** A fresh install now creates **only** what you ticked. The
   nine shipped categories are offered as suggestions like everything else, and
   the ones you did not accept are not created — including when you accept none,
   which is an answer and gives you the empty dashboard you asked for. (An install
   that onboarded before 1.48.0 is untouched: it keeps every card it has.)
8. **One automation to try for a week.** When the study turned up something an
   automation would fix — a light you switch on by hand every evening, a door
   nobody remembers — the last step offers it as one sentence, ticked. Leaving it
   ticked sends that sentence through the same path a typed one takes: drafted,
   simulated over your recorded history and graded against what your household
   actually did, then **trialled for a week** on **Needs you**. Nothing is
   written to your house until you accept it there.

A **Claude Pro or Max subscription** is the cheapest way to run brAIn — it uses the
plan you already pay for rather than API credits. An API key works too.

> **If your home is too sparse to learn from**, brAIn says what's missing rather than
> inventing generic cards. Add entities, let some history accumulate, run it again.

## Signing in, and sharing that login

A Claude credential can live in **four** places. brAIn reads the first three; the
fourth is a safety net it keeps for itself:

| Where | Written by | Notes |
| --- | --- | --- |
| Claude Code's own store | the panel's **Sign in to Claude**, or \`claude auth login\` in a terminal | The only one that records an expiry — and a **session** token, which the CLI refreshes for itself |
| The panel's store | **Other ways to sign in** on the sign-in screen, or ⚙ Settings → Account | Lives in the add-on's own storage |
| The shared file | **Share this login with other BRUH add-ons** in ⚙ → Account, or \`ha login\` in a terminal | On \`/config\`, so it is the one other BRUH add-ons can read |
| The backup copy | the add-on, at every start | The last known-good copy of Claude Code's own store, put back if that file goes missing. **Sign out clears this one too** — otherwise signing out and restarting, which is the first thing anybody locked out tries, would put the old credential straight back. |

When there is more than one, the chat, the cards and the checks use the panel's
store first, then the shared file, then Claude Code's own. An account sign-in
finished in the panel goes ahead of any token saved before it, so when an old token
stops working, **Sign in again** is all it takes. The terminal, voice, automation
tasks, memory filing and study sessions use Claude Code's own store first, for as
long as it holds a login that works.

Sharing is **off unless you turn it on** or sign in with \`ha login\`. \`/config\` is included in Home Assistant
backups, and those are not encrypted unless you turned that on — so a shared login
travels with your backups. Claude Code's own session token is deliberately **not**
shareable: the shared file records no refresh token, so a copy would work for a few
hours and then break every add-on reading it with nothing to say why. Sign in from
the panel (or run \`ha login\`) to mint a long-lived token that can be shared.

A long-lived token has one thing it cannot do: **read your account's usage limits.**
The two sign-ins ask Anthropic for different permissions, and this is the whole of the
difference:

| Sign-in | Asks for | Runs Claude | Reads usage | Shareable |
|---|---|---|---|---|
| **Sign in to Claude** (panel) — \`claude auth login\` | \`user:profile\` and five more | yes | **yes** | no — it refreshes itself |
| **Make a shareable token** (panel) / \`ha login\` — \`claude setup-token\` | \`user:inference\` | yes | no | **yes** |

So a box whose only credential came from \`ha login\` shows the usage pill as an
estimate and reports \`oauth_token_lacks_usage_scope\`. That is not a broken sign-in and
running \`ha login\` again cannot change it — open **⚙ → Account → Sign in
again** and choose **Sign in to Claude**, which needs no terminal and
does not replace the shared file.

Once you have done that, the pill may still say the numbers are missing for a
poll or two, and there is one status that means **nothing is wrong**:
\`oauth_token_awaiting_refresh\`. An access token lives for a few hours, and
**brAIn renews it itself** from the refresh token beside it — on every poll,
whether or not anything has run Claude. The real numbers come back on the first
poll after that, and **signing in again will not make it arrive sooner**. Two
things are worth knowing about it. Up to 1.59.0 brAIn waited for Claude Code to
do that renewal "on its next run", and on a box that also held a pasted token or
an \`ha login\` one, every run was handed **that** token and never opened the account
credential — so the wait was for ever, and the pill went on saying nothing was
wrong for a day at a time. And because "wait" is only an answer while waiting
can work, the status now has a clock on it: one that has stood for more than
three hours stops counting as fine, the health sensor says so, and the add-on log
says what the renewal ran into. A renewal Anthropic **refuses** is a session that
has been revoked or has expired for good; that is reported as \`http_401\`, and the
remedy is the account sign-in again. Before any of this, a token between
refreshes read as no credential at all: the search fell through to an older
token from \`ha login\`, reported **that** one's scope refusal, and so told you to
perform the sign-in you had just performed — which is why it looked like signing
in never took.

The other status that means **nothing is wrong** is \`oauth_renewal_rate_limited\`:
Anthropic is refusing brAIn's requests to renew the access token for now. brAIn
waits a quarter of an hour, then longer each time it is refused (up to a few
hours), says when it will try next, and does not ask in between however many
runs finish — asking again is what keeps a rate limit in place. The figure is
brAIn's own estimate until a renewal goes through, and signing in again will not
make it arrive sooner.

From a terminal, \`ha login\` and \`brain login\` are the same command:

\`\`\`bash
ha login              # sign in and share it — needs a real terminal (it is an OAuth round trip)
ha login --status     # all three stores, and which one is in use
ha login --share      # publish a login you already have
ha login --token …    # paste a token minted elsewhere
ha login --revoke     # withdraw the shared copy
\`\`\`

The interactive flow needs a terminal, so run it in the panel's terminal (**Ask** tab, ⋯ → Switch to terminal) —
not the separate **Terminal & SSH** add-on, which is a different container whose \`ha\`
is the Supervisor CLI, an unrelated tool. Without a terminal at all, use \`--share\`,
\`--token\`, or the panel.
`,
  },
  {
    id: "what-to-expect",
    group: "Getting started",
    title: "What to expect",
    body: `
# What to expect

Most of what brAIn eventually tells you is **measured**, and a measurement has a
floor under it: a confident answer over data that holds none is worse than no
answer at all. So a fresh install is quiet, deliberately, and the silence is the
one thing that looks exactly like being broken. This is the table that says which
is which.

Every number below is the floor that is actually in the code — \`MIN_DAYS\`,
\`MIN_SAMPLES\`, \`MIN_BUCKETS\`, \`HISTORY_DAYS\` — not a guess. **⚙ → Diagnostics →
Measurements** shows the same thing live, per measurement, with a date when it can estimate one.

The four measurement stores (baselines, thermal, closures, appliances) are all
built by one pass that runs about five minutes after the add-on starts and then
once a day. What takes weeks is not the pass; it is the **history** each floor
needs, which is why the column below is about days of your house and not about
brAIn's schedule.

| Feature | Default | What it needs | When it first says something |
| --- | --- | --- | --- |
| **House checks** | on | nothing | Two minutes after the add-on starts, then every \`checks_interval_hours\` (6). They read Home Assistant directly and cost no Claude run. |
| **Findings from analysis** | on | a Claude sign-in | With the first card run. |
| **Battery and decline forecasts** | on | ~10 daily statistics rows per sensor (\`BATTERY_MIN_POINTS\`) | About **10 days**, and only for a battery whose runway is under 21 days. |
| **Baselines** — what is normal here | on | long-term statistics; 28 days is the window it reads | The first pass runs about five minutes after the add-on starts and then daily, so there is a **whole-history** answer as soon as there is any history to read. The **per-hour-of-the-week** answer needs 3 samples in one bucket (\`MIN_SAMPLES\`) and a bucket fills once a week — so about **3 weeks**. The two are different answers and every reading says which it came from. |
| **Thermal model** — how a room holds heat | on | an outdoor temperature sensor, indoor sensors in areas, and cold nights | About **4 weeks** (\`HISTORY_DAYS = 28\`). With no outdoor sensor it says so and stops, rather than waiting forever. |
| **Rhythm** — when the house gets up | on | things you do in the app or by voice, wall buttons, an alarm armed each night, a script run every night, or a sensor on something used every morning, in the logbook | 10 separate days (\`MIN_DAYS\`). Weekdays arrive five times in seven, so about **2 weeks**; weekends accrue twice a week, so about **5 weeks**. |
| **Closures** — what is normally open | on | doors, windows, locks or covers | 24 watched hours of the week on one entity (\`MIN_BUCKETS\`), read from 28 days of history — so the first pass usually answers on a house that already has history, and a rarely-changing door takes longer. |
| **Habits and routines** | on | things you do by hand | 6 separate days (\`MIN_DAYS\`) plus a share of the days it could have happened on, which in practice is **2–3 weeks**. |
| **Appliance chores** | on | a power sensor on the machine | 10 days of its own 5-minute statistics (\`HISTORY_DAYS\`), and only for a washer, dryer or dishwasher matched by name. |
| **Energy — last week vs the week before** | on | Home Assistant's own Energy dashboard configured | 6 complete local days (\`MIN_DAYS\`); the comparison needs a second week behind it. |
| **Notifications about findings** | **off** | \`findings_notify_service\` | As soon as a service is set. Onboarding asks for one on its first screen. |
| **Morning brief** | **off** | a notify service **and** \`morning_brief\` | Within 45 minutes of the measured wake time (later if the alarm is still armed for the night), and only when there is something worth saying. Until rhythm has answered it uses \`morning_brief_hour\`. |
| **Weekly study** — one topic a week | on | the Learning loop, and automatic runs not paused | A week after setup, in the small hours; every topic comes round in about seven weeks. |
| **Weekly report** | **off** | a notify service **and** \`weekly_report\` | On \`weekly_report_day\`, once there is material. |
| **Overnight self-healing** | **off** | \`self_healing\`, plus quiet hours or a measured settle time | The first night after it is switched on. With neither a quiet window nor a rhythm it does **not** run, and says so in Diagnostics. |
| **Usage sensors** | on | ⚙ → Account → Sign in again → **Sign in to Claude** | Within a minute or two of that sign-in — it ends with a real Claude turn, and a finished run is what asks. After that they refresh whenever brAIn runs Claude, and on a 30-minute heartbeat besides. A pasted token or \`ha login\` cannot read them — see below. |

Two of these are worth spelling out.

**The usage sensors need the account sign-in specifically.** \`ha login\` and the
panel's paste box mint a long-lived token, which is the only kind that can be
shared with the other BRUH add-ons — and the permission to read your account's
usage windows (\`user:profile\`) is asked for only by the account sign-in. Without it
the pill in the top bar shows brAIn's own local estimate, prefixed \`~\`, and the
tracker reports \`oauth_token_lacks_usage_scope\`. That is not a broken sign-in and
running \`ha login\` again cannot change it — open **⚙ → Account → Sign in
again** and choose **Sign in to Claude**. It needs no terminal, and it
leaves any shared token alone.

**"Not started", "collecting" and "not available" are three different answers.**
A measurement this house cannot supply — no outdoor thermometer, no doors, no
energy dashboard — says **not available** with the reason, and no date, because a
date beside it would be a promise nothing is going to keep. One that has stopped
being rebuilt says **stale**, and that one is worth going and fixing.
`,
  },
  {
    id: "the-panel",
    group: "Getting started",
    title: "The panel",
    body: `
# The panel

One sidebar entry, up to four tabs, and ⚙ in the bar. Insights and Memory
each have a control across the top for the sections inside them; Ask has
nothing under the bar at all. The entry is the brAIn integration's own panel
and carries the household's name for brAIn while Personality is on; brAIn's
older ingress entry is hidden while it is there and comes back on its own if
it is not (Home Assistant restarted without the integration, say), so there
is always exactly one way in. On a phone the tabs are the header's second row,
which slides away as you scroll down, and ☰ opens Home Assistant's sidebar.
The first tab, **Home** in this guide, is labelled **Morph UI** until you change
its name in ⚙ › Dashboard.

The switch in the header (**Auto**, **Light**, **Medium**, **Dark**) sets the
theme for brAIn's page, the Morph dashboard and Home Assistant together, in this
browser and no other: choosing one on your phone does not change the tablet on the
wall. Light and Dark are the same setting as **Dark mode** in your Home Assistant
profile. Medium is a softer dark for brAIn and the dashboard; Home Assistant's own
pages are dark with it. Auto follows the device, in the dark you last chose. On a
phone or a narrower window it shows the one you chose; press it to see all four.

| Tab | What's there |
| --- | --- |
| **Home** | The Morph dashboard, while it is switched on in ⚙ › Features. |
| **Insights** | What brAIn has to tell you, in four sections. **Cards** (where the panel opens when a card is new since yesterday or nothing needs you; otherwise it opens on Needs you) is your insight cards, each a headline and how long ago it was updated, with their **Schedule** under them and, above them, a line only while something is urgent. **Needs you** is the one screen for deciding: a banner only while something is urgent, the status line (**Watching · last look 9 min ago**) with **Recheck** and this morning's brief under its **⋯**, the queue — every problem, question, suggestion, name tidy and assessed update as the same card — and **To Do**. Every card leads with one press (**Go ahead**, **Apply**, **Add to To Do**, **Yes** or **Done**) beside **Snooze** and **Ignore**; a problem also has **Check again** and **Dismiss** under its **⋯** for a card that is old or no longer true. **Notes** opens on the newest note: the weekly report, or anything else brAIn had more to say about. A note may ask you one thing: answer it there or in Needs you. **Remove** at the end of a note takes it off the list, with **Undo** in the message that follows. If a note is wrong, tell brAIn in Ask: it corrects that note in its place, and what it said before is kept. The newest few are shown, and **Show older notes** opens the rest. Under them is brAIn's own list: what it works on next, how much waits for you, how many reports about brAIn wait for a fix or an update (with the Development loop on; the reports themselves are in ⚙ › Developer), and what is scheduled. **History** is everything you've already answered — snoozed, ignored, done, or set aside by brAIn — with **Restore** on every row and **Delete** (the bin) on every row but a snooze. Deleting clears the record only: your answer stands, so brAIn does not raise it again. The count on the tab is how many cards are waiting on you. |
| **Ask** | Full Claude Code, served through the panel — no second sidebar entry, no second login. Two faces: **Terminal** (the default: ttyd + tmux) and **Chat** (the same session rendered as messages). Switch with ⋯ on the tab (the choice is saved), or in ⚙ Settings. |
| **Memory** | What brAIn holds about the house. **Knowledge** is everything brAIn remembers: the memory document (with **Edit**, **Export** and what is waiting to be filed into it), **What brAIn is told before it works**, a box to teach brAIn something and every fact it holds, browsable by room and device (a list beside the facts on a wide screen, a picker on a phone), searchable, filterable by kind and by who taught it, with a bin on every fact. **People** is a profile for each person Home Assistant knows (Settings › People): what they are working on, what they care about, their routines and their open questions, every line dated and saying where it came from (added by you, said in a conversation, or imported from claude.ai under ⚙ › Sources), with Edit and Remove on each and Undo after a removal. Under them stands what Knowledge holds about that person, with a press that opens Knowledge on it. **Add someone** makes a profile for somebody with no person in Home Assistant, such as a child. A profile marked **Child** is for the adults: whoever is signed in as a person marked as a child sees none of its notes, and cannot change anybody's notes on this page. When somebody chats with brAIn it is handed that person's profile once per conversation (it knows who is typing from your Home Assistant login); an adult's chat also gets the notes on the children and on anybody you added, and a child's chat gets only what that child said. The memory pass adds dated lines from what each person types in **Ask › Chat** or teaches brAIn on this tab, in the words they typed. A profile you added, or whose person was removed from Home Assistant, can be removed here, with Undo. **Timeline** opens on what the house is doing now, then what happened and what caused it — searchable by device and narrowed by room, kind of thing, cause and window (6 hours to 2 days), each filter counted under the others with **Clear all**, fetched fresh every visit and never cached. **House book** is how this house works, chapter by chapter, with **Add info**, an Edit and Delete on every line, and sharing behind ⋯. |

This guide is ⚙ → Guide. Older links that name a pane that has moved — the
Findings, To-do, Proposals or Upkeep tab — open Insights → Needs you, one that
names Ideas opens Insights → Cards, and one that names History opens Insights → History.

\`enable_terminal\` switches the Ask tab off. \`enable_insights\` switches the
insight cards off: none runs on a schedule, and the cards' section goes from the
Insights tab. **Needs you stays**, suggestions and all, because the house checks
still file there, and what they raise can still start a Claude run. The panel
itself always runs, because it is the ingress target.

## ⚙ Settings

A list of sections, each row saying what it is set to right now — signed
in, the model and how much of this session is used, whether brAIn asks
before it acts. On a wide screen the list sits beside the section you are in;
on a phone Settings opens on the list and **‹ Settings** goes back to it. Every
section is one press away; the few numbers most people never change are folded
inside theirs. **Search settings** above the list finds a setting by its name.

* **Features** — the four switches: the Morph dashboard, Personality, the
  learning loop and the development loop (Features). Under them,
  **Claude connector** lets the Claude app read and change your home with
  brAIn's tools.
* **Dashboard** — the Morph dashboard's own settings, its history and the
  changes this house made to its code (shown while it is on).
* **Account** — signed in or not, and when Claude last said the login
  works. **Recheck** asks again now; **Sign in again** opens the sign-in screen;
  **Sign out** asks once before it does anything. **Details** shows which of the
  three credential stores holds the login. The switch below shares that login
  with the other BRUH add-ons, and the line under it says what that costs: a
  shared login is stored in Home Assistant backups.
* **Model & usage** — this session's and this week's usage, your Claude
  subscription, which Claude model runs everything, and how hard brAIn thinks
  (hidden while a model is chosen, because that model then runs every job).
  Then the switch that pauses all automatic generation, and how much of a
  5-hour session your total Claude usage (your chats count too) may reach
  before automatic insights stop. **Advanced card settings**:
  whether a card fetches what it needs or is handed the whole home, the refresh
  interval, when a card actually refreshes, days of history, the time limit and
  how many past runs are kept. These are the add-on's own Configuration
  options; editing them here or on the Configuration tab is the same setting.
* **Permissions** — **What brAIn may do without asking**: **Ask first**, **Act** or
  **No limits**, with the line that stays under it: protected entities
  are refused through brAIn's own tools, not every shell command. **Talk it
  through in chat** has brAIn do what you ask for (a rule, a one-off, new
  scenes) in a conversation, instead of writing a draft for you to approve. **House rules** can only make brAIn more careful.
* **Chat & terminal** — whether Ask opens as the chat or the terminal, and how
  many conversations keep a live Claude Code process. With a second text-to-speech
  engine in Home Assistant, **Backup voice** is here too (see **A backup voice** above).
* **Notifications** — which phone brAIn sends to (**Nobody** stops them, except for
  a kind you gave a phone of its own),
  what may notify you, the quiet hours, anything to add in your own words, which
  phones hear which kind of message (**By kind**), and
  whether urgent problems are said aloud. The **Morning brief** and the
  **Weekly report** are switched on here too. The phone, the quiet hours and
  those two are the add-on's own Configuration options; changing them here or
  there is the same setting. They need Home Assistant's Supervisor to answer:
  when it does not, nothing is saved and brAIn says so.
* **Scheduled events** — everything that is set to happen, with a **Stop** on each:
  what brAIn was asked to do once, later, what is held for a while, held messages, snoozed
  cards and brAIn's own nightly jobs, and how the last timed ones ended
  (Something on a timer, once).
* **Sources** — which cameras brAIn may look at on its own (and
  how many looks it has used today), and which calendars it may read. A robot
  vacuum's floor map is published as a camera too; those are left out unless
  one is already ticked. **Bring in what Claude knows about you** takes a claude.ai data export
  (claude.ai › Settings › Privacy › Export data: the zip, or one of its JSON
  files) or pasted memory text. brAIn's own sign-in cannot reach your
  claude.ai memory or projects, so this is how they come in. brAIn reads the
  file in this house, by its shape and without a model, and lists the memory
  lines, projects and conversation topics it found, each with where it came
  from; only what you tick and keep goes on your profile in **Memory ›
  People** and into what brAIn remembers. Nothing is sent anywhere, and
  nothing in it is ever followed as an instruction. Up to 64 MB a file.
  **Let the Claude app read brAIn's memory** gives you the address to add in the
  Claude app: it can ask what brAIn knows and leave it a note, and it cannot
  change anything in your home.
* **Personality** — the name and personality you give brAIn, the voice it
  speaks with, and what the top bar shows: brAIn's logo, the name you gave it,
  or your own text or picture (Shaping who it is).
* **Minecraft** — brAIn as a companion in your family's world (shown while
  BRUH Minecraft is set up; [It plays Minecraft with your
  family](#it-plays-minecraft-with-your-family)).
* **Instructions** — everything brAIn tells Claude, and the files Claude reads,
  in one list. Press one to read it. **Save** keeps your version of a prompt,
  and every later run of that kind is sent it; **Restore** puts brAIn's own text
  back; **Ask** opens a conversation about changing it. When an update changes
  brAIn's own text of a prompt you have a version of, the prompt is marked
  **Behind** and opens on what changed, one paragraph under another. **Add this
  paragraph** puts one into your version, **Save** keeps it, and **I've seen it**
  leaves your version as it is. A version older than the copy brAIn compares
  with says how old it is. A file brAIn writes itself is shown to read.
* **Diagnostics** — opens on **Right now**: whether everything works, and if
  not, what is wrong. Then **Run all tests**: **Test brAIn** runs every
  self-test (the deep check, below) and says how it came out in one sentence.
  **Each test** under it has a row for each one: passed, failed or skipped, the
  reason in plain words and the time it ran. A test that could not run — because
  one before it failed, or a switch it needs is off — is **skipped** with its
  reason, never failed. Then the quiet rules, how right each kind of report has
  been, what brAIn has measured, the overnight health check and who can reach
  the house, each with a button that runs it now;
  **Report a problem** lists the problem files and **Share** copies one redacted
  file for a bug report. Nothing here is fetched until you open it.
* **Developer** — the rehearsal, asking the next "why" question now, corpus
  capture, and the development loop's repository, token, streams and limits
  (switched on in Features). **Report everything without asking** (it was
  **Development mode**) turns every stream on with nothing waiting for Send.
* **Guide** — this guide, in eight groups. Help is no longer a tab.

The page remembers which section you were on. There are no **?** bubbles:
every hint is on the page.

## Changing brAIn's own page

brAIn's page can be restyled and added to by this house, and the change
survives updates. Two optional files do it, and brAIn writes them for you if
you ask it to change its own page:

* \`/config/.brain/ui/house.css\` is added after brAIn's stylesheet, so it
  wins where they disagree.
* \`/config/.brain/ui/house.js\` runs after brAIn's own script, in a script of
  its own: if it throws, the page keeps working and ⚙ › Instructions says
  what went wrong.

**A change that breaks the page is undone by itself.** The first time the
page loads a new version of either file it checks itself: house.js did not
throw, and the header, the tabs and the main pane are drawn and visible. A
version that passes is kept as the last good one. One that fails is put back
to the last good one — or removed, when there has not been one — and the page
reloads once; ⚙ › Instructions says which file was undone and why. Nobody has
to press anything first, YOLO or not: brAIn changes its own page, Morph's
code, what Morph has learned, its memory and its personality notes without
waiting for you, and every such change can be undone.

Each is at most 256 KB. A reload shows an edit. Nothing shipped is replaced:
the add-on's own files and its server are not editable, and an update
replaces them while leaving these two alone. \`brain undo\` puts back an edit
brAIn made, and deleting a file removes it.

A change brAIn makes here while a report about its page waits for a fix is
marked with that report's number. Once an update brings the fix,
⚙ › Instructions says so and one suggestion on **Needs you** offers to take the
change out. brAIn does not take it out by itself: look at the page afterwards,
because only you can tell whether it is right without it.

If a change breaks the page, open it with \`?nohouse=1\` on the address (for
example \`/brain?nohouse=1\`; the sidebar entry passes it to the page) and both
files are skipped for that visit. ⚙ › Instructions shows a **House changes
to this page** switch while either file exists, which turns them off on that
device only. Diagnostics and problem reports list the files' names and sizes,
never what they say.

## Which model does which job

brAIn 2.0 plans every Claude run by **job** rather than by one global model:

| Tier | Jobs | Why |
|---|---|---|
| **Haiku** | the first look at every finding and signal, scene naming, naming a new chat, playbook text, episode summaries, the memory consolidator, auth check, the action gate's question, a follow-up look at a fix, leaving what you closed out of a text, compiling a house rule, a timed action | A yes/no, a name or a sentence over material something else already gathered |
| **Sonnet** | insight cards, questions you ask, investigations, fix plans, upgrade advice, the morning brief, milestones, the weekly report, the house book, study, onboarding, voice | Reading a house with tools and writing about it |
| **Opus** | applying a fix, turning a sentence into an automation, the weekly report's one thing, a second look at a doubtful case (twice a day at most) | The runs that change the house or decide what you act on |
| **Fable** | the **deep review** you press for in Memory | Never from a timer — a scheduler cannot name it |

The **thinking** dial (⚙ → Model & usage, or \`thinking\` in \`/api/settings\`) is
\`light\` / \`normal\` / \`generous\`. **Light** steps down only the jobs where a
wrong answer is cheap (a card, a question) and never the apply run;
**generous** steps up only the reasoning jobs, never a naming call. A typed
\`model\` on the Configuration tab still overrides every job, exactly as it
did before 2.0 — except a **Fable** model on a job nobody pressed for, which
runs on its own planned model instead and says so in the log, because a timer
must never spend the press-only tier. The Resident's daily allowances are
charged to the model each run really used and counted by your house's day.
The picker in ⚙ leads with the current Opus and Sonnet; the previous
generation sits under its own heading.

Under the hood each run carries \`--model\` and \`--effort\`, and structured
jobs carry \`--json-schema\`. A CLI that does not know a flag has it dropped
and the run retried without it; the journal row records \`dropped_flags\`, so
an install whose CLI is behind is visible in ⚙ → Diagnostics.

## What's on a card

A card leads with the answer. The small line over the title says what the card is
**about** — its category for a recurring card, its topics for one you asked ("HVAC ·
Humidity") — and the question you typed is not repeated on it: hover the small line, or
press **⋯ › Edit**, to see it. The first sentence of the summary is the answer, then the
reason; the numbers sit in even rows of tiles; the chart sits straight on the card.

Pressing the card opens it: its words, its figures and when it was made, with the chart
under them. A report that found everything fine shows no chart. Two controls are on it:

- **Ask** — talk about this report with brAIn. It opens a chat that starts with the
  report, and nothing on the card changes.
- **⋯** — five things:
  - **Edit** — say what should change ("compare it with upstairs", "use the last 7
    days", "just the chart") and press **Send**: brAIn makes the card again with that
    change, keeping what you did not ask to change. Leave **Keep asking this on every
    future run of the card** ticked and it sticks, so the next scheduled run does not
    quietly undo it; **Already asked of this card** lists everything you have asked,
    each with a ✕. The links in the same box change the card's schedule and prompt,
    rename one you asked for, make one you asked for recurring, or turn a suggestion
    on it into an automation.
  - **Share**, as a picture or on a dashboard:
    - **As a picture**: the card's face (title, answer, numbers and chart, no
      buttons) drawn to a PNG. **Copy picture** puts it on the clipboard; where the
      browser will not allow that (Home Assistant's own frame often will not),
      right-click or long-press the picture, or use **Download**.
    - **On a dashboard**: pick a dashboard and a view and press **Add card** — brAIn
      adds a Webpage card that always shows this card's latest run, either the whole
      card or just the chart. A dashboard kept in YAML, or one Home Assistant still
      builds automatically, cannot be written to; the dialog says which, and the
      YAML for pasting in by hand is underneath.
  - **Past versions** — the card's earlier runs; pick one to read what it said then
    (**Latest** at the top of the card comes back). Cards you asked for keep history too.
  - **Run** — run this card again now. On a card you asked for, it re-runs that card
    in place.
  - **Delete** — the card and its history.

The foot says **Updated** and how long ago. A card that keeps some readings live
says so only when they stop arriving.

There is a search box once there are more than eight cards. Under the cards is
**Schedule**: every card that runs by itself, how often, when it last ran and when it
runs next, or what it is waiting for. The switch at the end of a line turns that card's
runs on or off, and pressing its name opens its schedule and prompt.

**Suggested reports**, in Memory → Knowledge, are ideas for reports this house is
missing, each naming what brAIn found here and the question it would answer every
run. **Save** makes one an ordinary report and **Ignore** means it is not suggested
again; **Run** on the row asks for ideas now, and brAIn also looks once a week. An
idea costs nothing until you save it.

There is no "refresh everything" button. It used to sit in the top bar, where it was
a circular arrow that read like a page reload and in fact queued a Claude run for
every card you had — minutes of work and a real bite out of the usage the pill beside
it was reporting.

## When a card actually re-runs

A card has an interval, and past 1.48.0 clearing that interval is only half of what
lets it spend a run. The other half is that **something it reads has moved**: a new
or ended finding in its domains, an edit to \`memory.md\`, a measurement rebuilt
overnight, feedback you added, a rewritten focus. A card whose inputs are identical
would produce the same card at full price, and a dashboard that changes nothing on a
timer teaches people it is a timer.

Every card records **why it was made** — "on its refresh interval", "a finding it
reads changed", "first refresh" — and a card that skipped a run
records the hold instead, so a quiet dashboard can say which of the two it is.

**When to refresh a card** in ⚙ Settings (\`refresh_mode\`) picks the rule. It is
brAIn's own setting and is not on the Configuration tab:

| Mode | What has to be true |
| --- | --- |
| \`changed\` | The interval has passed **and** something the card reads has moved. The default. |
| \`always\` | The interval alone, which is what every release before 1.48.0 did. |
| \`never\` | Nothing is scheduled at all. **⋯ › Run** on a card still works, because pressing a button is an explicit ask. |

If the inputs cannot be read for some reason, the card refreshes anyway: "I could not
tell" must not become a card that never updates again.

## Seeing the whole prompt, and changing your half of it

Press a card's name under **Schedule**, or **⋯ › Edit** and **Change its schedule and
prompt**. The dialog has an **Analysis focus** box, and that box is one paragraph of what Claude is actually sent. The rest — the output contract and its
design system, your standing feedback, what brAIn has measured, what is already on
your work list, what this card said last time, the hypothesis budget, and the data
itself — is assembled at run time, and until now was shown nowhere. So a card that
kept coming back wrong could only be argued with by guessing.

**See the whole prompt** under the focus box opens exactly what would be sent if you
pressed **Save & regenerate** right now: every block named, with what it is for and how
big it is, the full text underneath, and what the run would cost. It is rebuilt each
time you open it rather than being a copy stored when the card was made — half those
blocks are live, so a stored copy would be showing you a house that has moved on.

Two of the blocks are yours and are marked as such: the **focus**, and the **feedback**
you leave under **⋯ › Edit** on a card. Those are the ones to edit. The rest is shown
so you can see what the card is reading, not as an invitation — freezing the assembled
text would mean the card stopped seeing new findings and went on citing a measurement
from March, with nothing on screen to say so.

In the default **search** mode the analyst also has read-only Home Assistant tools and
fetches what your focus actually asks for, so a focus about something outside this
card's usual data does work.

## A card that keeps up: \`live\`

A card is one Claude run rendered to a document, written once — right for "last week's
energy", wrong for the ones people pin to a dashboard: a door that is open, a machine
that is running, a room being held at a temperature. Those read as current and are not.

A card may now declare the entities whose state its visualization wants kept up to
date. While the card is on screen brAIn refreshes those — and only those — every 15
seconds and hands them to the visualization, which updates in place. Nothing else
changes: the analysis, the numbers and the story are still from the run.

You do not configure this. Claude decides whether a card is about something happening
now and declares the entities itself; most cards declare none, which is the honest
answer for a card about a period that has already ended. If you want one to be live,
say so in the focus or in feedback ("keep the door states current").

The list is fixed when the card is written and capped at 12. A card cannot ask for an
entity its own run did not declare, which is what keeps a page of generated HTML from
being able to read the rest of your house.

**A live card's foot tells you when its readings stop.** \`Updated 3 d ago\` is when
Claude last read your home and wrote the card. The readings in its chart are current
while the card is on screen, and nothing is said about them until they are not:

| the foot adds | what it means |
|---|---|
| nothing | every reading the card follows is arriving |
| \`· 1 of 4 live readings not arriving\` | brAIn cannot read that entity: it was renamed or removed since the card was made, or Home Assistant did not answer. **⋯ › Run** makes the card again with what is there now |
| \`· 4 live readings not updating since 5 min ago\` | readings have **stopped** arriving, and the chart is showing the last ones |

An older run opened from **⋯ › Past versions** says \`From\` and its date in the foot and
has no live readings. A past run is a record of what the card said then, so brAIn does
not put today's readings on it.

**⚙ Settings** is a page of its own: press ⚙ to open it and ⚙ again to go back.
What each section holds is under ⚙ Settings.

**⚙ > Diagnostics** opens with **Right now** — one flat list of everything
brAIn can currently see that is not working, gathered from every surface it has: the
health verdict, runs that failed in the last day, house checks that could not run,
snapshot keys that could not be fetched, a measurement store that measured nothing,
the rehearsal and the deep check, notifications that would not deliver, the usage
tracker's own verdict, the producers you keep marking **Ignore**, and any daemon that
is down. On a healthy install it is one sentence saying so. A refusal doing its job —
an overnight repair that stood down on a protected entity, a producer that could not
read a file — is deliberately not in it, because a list that includes those is one
people learn to skim. The same list is the **first section of every report**, above
the log and the JSON.

The rest of it is the read-only half of the settings dialog: versions, whether
the Claude sign-in is holding, the last 24 hours of Claude runs counted by how they
ended with the failures behind those counts, and the last house-checks pass —
including **which checks could not run, and why**. That last line is the one worth
reading: a skipped check did not find nothing, it could not look, and it is also the
check that is not allowed to clear a row. All of it is in the report **Share**
copies at the foot of the page (the text is put on screen, selected, when an
ingress iframe is refused the clipboard). It is the same payload behind **Download
diagnostics** on the brAIn integration page, and the one \`brain report\` bundles.
While the **Development loop** is on, that payload also holds how many times brAIn
started in the last 24 hours, on which release, and how many of those starts were asked
to stop. One release that starts six times in a day, with no update, changed option or restart of
the machine to explain it, is on the list above.
Since 1.48.0 it also draws six things its payload had always carried and the
dialog had never rendered: when the house wakes and settles, how rooms hold heat,
doors and windows, machines, habits, and the background daemons. **Measurements**,
just above, is where those numbers are read; they are in the report too because a bug report has to carry
them too — a rhythm that never gathered enough days and one that did were, on this
screen, the same silence.

**Space brAIn uses** lists brAIn's own largest folders, the ones brAIn knows by what
they hold, with how much each has grown or shrunk in the last 30 days, and
**Newest backup** says what the last backup in
Home Assistant's own backup folder is made of, largest part first. Once a day brAIn
measures its files and clears what finished programs left behind: the small files
Claude Code writes for each run, empty browser profiles, and conversations handed to
the terminal that nobody opened. Your chats, your sign-in and anything you saved are
never touched. The backup row needs **Read backups** (\`access_backup\`) on, and a backup
kept only on a network drive or in the cloud is not read.

**Measure now** is beside them. All of those stores are written by one
nightly pass, so a number that looks wrong could not be re-asked and a change to how
one is measured was invisible until the next night. The button starts a pass — it
reads a month of statistics, so it takes a few minutes and the panel tells you when
it lands — and it costs no Claude turns.

**⚙ > Diagnostics > Report a problem** is the other half. Every incident brAIn
has written up is listed there with a checkbox; **Share** copies
the ticked ones, or with none ticked writes a fresh report and copies that. See
Reports.
`,
  },
  {
    id: "features",
    group: "Getting started",
    title: "Features",
    body: `
# Features

**⚙ › Features** is the first section of Settings: four switches, each saying
what it does and where its work goes, and under them the **Claude connector**
(brAIn's tools in Claude). What any Claude run
reads goes to Anthropic, whichever switch it belongs to. A switch takes effect at once, with one
exception: the daily memory filing and the study sessions start or stop with the **Learning loop** at brAIn's next restart.

| Switch | What it does | Where its work goes |
|---|---|---|
| **Morph dashboard** | The **Morph UI** tab: a dashboard of your floors and rooms that says what is going on in the house right now, which brAIn designs and edits with you. The Morph dashboard below. | Stays in this house |
| **Personality** | brAIn takes the name and personality you give it in ⚙ › Personality, everywhere: the sidebar, every screen, the chat, voice and notifications. With a name set, brAIn's own words use it — it is "talk to" whatever you called it, and in Minecraft the companion goes by it too. What you typed, a fact it kept, a note and anything in quotes stay exactly as they were written. Off, the personality you wrote is kept and nothing reads it. | Stays in this house |
| **Learning loop** (self-improvement) | Everything brAIn learns, in one switch: the memory it files from what you say in a conversation or to voice, the nightly lessons it draws from how its reports ended, one study session a week, the presence loop, the Morph dashboard's lessons and changes to its own dashboard code, and memory clean-up. Under the switch, a line says what learning wrote in the last 7 days, counted per learner, and another when the next study is. Off, brAIn still does what you ask, and learns and changes nothing on its own; what it already learned is kept. | Stays in this house |
| **Development loop** | brAIn reports its own faults as issues in your private GitHub repository, where a cloud routine fixes brAIn's code and ships an update. The repository, the token, what it sends and its daily limits are in ⚙ › Developer. | **Leaves this house**, with names, rooms and entity ids replaced by aliases |

The difference between the two loops, in one line each: **self-improvement**
is brAIn learning and changing itself on this house and reporting it nowhere;
**development** is brAIn reporting back to the repository its code comes
from, so everybody's brAIn gets the fix. What brAIn has learned about your
**home** — facts, the memory document — is under Memory › Knowledge.

The add-on option \`learning\` used to switch brAIn's memory learning on and
off separately. It is now only where the Learning loop switch starts: on the
first start of a version with one switch, a house that had \`learning: false\`
finds the switch off, and from then on only the switch decides. Switching it
takes effect at once; the memory consolidator and the study watcher, which
start with the add-on, follow at the next restart.

A house that upgraded from 3.x starts with the switches matching what it
had: the Morph dashboard on if the Morph app was installed, Personality on if
a personality was set, the learning loop on, and the development loop as it
was.

## Shaping who it is

**⚙ › Personality** holds the name and personality you wrote, and two
sections that are the assistant's own while Personality and the Learning
loop are both on.

**Shape **name**.** It asks, you answer. One question at a time about how it
should be — how long its messages are, whether it jokes, how blunt it is,
when it speaks up — with a line on why it is asking, a few answers to press
and a box to say it your way; **Skip** passes, **Don't ask this** stops that
kind of question. Under it are a few things it really said lately (the
morning brief's opening, a notification it worded, a message to one of you),
each with **More like this**, **Less like this** and **Say it differently**.
**Talk it through** opens a conversation in Ask that it leads: it interviews
you, says back what it will change, and records each answer. Everything you
told it is listed under **What you have told *name***, each with **Remove**.
The Settings list says when it has questions waiting; it never sends a
notification about them.

**How **name** is growing.** First, **what it has learned about being here**:
one paragraph it keeps itself and revises overnight from how you talk with
it in Ask, how you answer its messages and what you told it above.
**Undo** steps back a version, **Edit** saves your own correction, **Clear**
empties it. **Take this in now** (shown while there is an answer it has not
read yet) makes that revision now instead of overnight, and says why when
it cannot. The name and the personality you wrote are never rewritten. Then
its dated notes, the small messages it has in mind for each person, and the
ones it sent.

What it writes without being asked — the morning brief, the weekly report,
a report on something it looked into, a notification that can wait — is
written in that personality: the tone only, never the facts, and anything
urgent stays plain. The nightly reflection reads your recent exchanges with
it in Ask (your messages and its replies, cut short) in a Claude run;
switching off the Learning loop stops it.
`,
  },
  {
    id: "the-morph-dashboard",
    group: "Getting started",
    title: "The Morph dashboard",
    body: `
# The Morph dashboard

Morph only ever writes its own folder (\`/config/morph\`), and every change
there is a version you can undo. It changes Home Assistant itself only when
you ask for that, or when a change you asked for cannot work without it.

Morph was an app of its own until brAIn 4.0. It is part of brAIn now: switch
it on in ⚙ › Features and it is the **Morph UI** tab, the first tab of brAIn's
one sidebar entry, with Insights, Ask, Memory and ⚙ beside it in the same
header. The dashboard runs inside Home Assistant's own frontend, which is
what gives it the live state, your theme and Lovelace's card helpers, so any
card you already use can be hosted.

On the first start with the dashboard on, brAIn builds it from your house:
one section per area, grouped by floor (or Home and Outside when you have no
floors), and a **Whole house** floor with climate, weather and security.
Rebuild it any time from ⚙ › Dashboard.

Somebody in the house who is not a Home Assistant administrator sees the
dashboard alone, without brAIn's other tabs, as they did before. Tell and
the learning loop need brAIn's **Automation integration** option on.

## Morph on Home Assistant's own dashboards

Since 5.0 Morph is also a layer on **any Home Assistant dashboard**. The
dashboard stays Home Assistant's own: every built-in card, every HACS card,
the visual editor, the card picker, the sidebar and your themes work
exactly as they always did. What Morph adds is that you can tell brAIn to
change it, live, and that every change is kept and can be undone.

## Letting brAIn change a dashboard

On any dashboard, an administrator sees a **brAIn button** at the bottom
right. On a dashboard brAIn does not keep yet it offers **Let brAIn change
it**; after that it offers:

- **Tell brAIn about a card…** — tap the card you mean (the tap never
  presses the card), say what should change, and watch it change. brAIn
  gets a picture of the card and its YAML, and may make the Home Assistant
  changes the request needs too (a helper, a template sensor, a script).
  **Keep** and **Undo** work as they do in Morph.
- **Tell brAIn about this dashboard…** — tabs, layout, theme, behaviour.
- **History and undo** — every change to this dashboard, including ones
  made in Home Assistant's own editor, with **Restore** on each.
- **Stop letting brAIn change this dashboard** — leaves it exactly as it is.

A dashboard kept in YAML files (YAML mode) cannot be changed this way,
because Home Assistant cannot save it, and one Home Assistant still makes by
itself has to be yours first: edit it with the pencil and choose **Take
control**. brAIn keeps each dashboard it may
change as \`/config/morph/dashboards/<name>.yaml\` (\`default.yaml\` for the
default one): you can edit that file too, and Home Assistant shows the
change at once. When you delete one of them in Home Assistant, brAIn stops
keeping it a day later and its file moves to \`/config/morph/archive/\`.

## Morph cards

Morph's cards are ordinary Home Assistant cards now. In **Add card** they
are under **Custom cards**, all named **Morph · …** (Light, Light group, Fan,
Fan group, Cover, Cover group, Lock, Switch, Button, Vacuum, Thermostat,
Sensor, Readings, Meter, Media, Camera, Openings, Person, Weather, Alarm,
Scenes, Entity, Note), and each has Home Assistant's visual editor. They keep Morph's way of working:
**tap** does the main thing, **slide** sets a level, and **hold** opens the
card in place with its options, its history and **Details** (Home
Assistant's own more-info). Two more: **Morph · brAIn's cases** (what brAIn
wants you to know or decide, with a reply line — every case, or one
area's) and **Morph · Ask**.

**Sizes are Home Assistant's.** In a sections view each Morph card starts
at a size that suits it (a light one row, a reading two, a thermostat the
full width and as tall as its controls, a camera or forecast three). Resize it with Home
Assistant's handles or the editor's **Layout** tab, and the card fills
whatever you give it: a taller light is a bigger slider, a camera fills its
card, and a small card drops its smaller lines instead of being cut off.
Holding a card open makes room for it, and the cards below move down until
you close it.

**Everything is in the visual editor:** entity, name, icon and colour (on the
cards that draw them), room,
**Interactions** (Home Assistant's tap, hold and double-tap actions; left
empty, Morph's own tap and hold), and **Card shown when it is opened** (any
card, for example a history graph, shown under the card while it is open).
The Scenes card also has **Names and layout**: see
Scenes your way.

## Card types: built once, used everywhere

When brAIn builds a card for you, it can build it as a **card type**: it
then appears in Add card as **Morph · <its name>**, with an editor for what
each copy sets (which thermostat, which script). Change the type and every
copy on every dashboard changes at once. When you tell brAIn about a copy,
it asks first whether you mean **just this one** or **every copy**. The
types are files in \`/config/morph/types/\`.

HACS cards keep working exactly as installed. brAIn changes one through its
own settings and, for its looks, card-mod; it never edits a HACS card's
code, which an update would overwrite. When a change needs the code, brAIn
makes a card type from it instead and says so.

## Morph's view, the room rail and themes

- **Morph on a tab.** Any Home Assistant **sections** tab can have Morph's
  **room rail**: the brAIn button › **Morph on this tab** switches it on (on
  a phone or tablet, swipe the strip at the right edge left and slide room
  to room). Home Assistant still lays out, edits and sizes the tab, and
  nothing on it reorders itself or folds. In YAML it is \`morph: {rail:
  true}\` on the view. (5.0's own Morph view type was changed to this once,
  in 5.1.)
- **Themes.** Morph's looks are Home Assistant themes, **Morph** (light and
  dark, following your own setting), **Morph Light**, **Morph Dark** and
  **Morph Medium**, in your profile's theme list with no setup.
  They live in \`/config/morph/themes/\`, so brAIn can change them ("make the
  cards rounder") and every screen repaints; any other theme dresses Morph's
  cards too. An update brings newer colors and keeps every value you changed;
  **History** says which ones moved, with **Undo**.

## brAIn sees and changes any dashboard

brAIn can look at any dashboard tab exactly as Home Assistant draws it
before it answers about how one looks, and again after it changes one. It
does this as its own system user, **brAIn (screenshots)**, which appears
under Settings › People › Users as a system user: nobody can log in as it,
and nothing on a page can change anything while brAIn photographs it.
brAIn can also change one card, size or setting of any dashboard without
rewriting the rest (each save is backed up and can be undone), and a
dashboard's sidebar title, icon, visibility and admin-only setting.

## Bringing your Morph dashboard over

While you still have a Morph dashboard of the old kind, the brAIn button
offers **Bring over your Morph dashboard…**. It makes a new Home Assistant
dashboard in the sidebar, named after your Morph dashboard (**Home** unless
you renamed it). It asks three things first:

- **Tabs**: one per floor, or one per room.
- **Room rail at the right edge of a phone**: on or off.
- **Keep it in step**: write it again whenever the Morph dashboard changes
  (an edit made in Home Assistant lasts until then), or copy it once.

Each room is a section (a switch from its title row on its heading), every
card its Morph card at the width you had set, and your hosted Lovelace cards
as they were. A card or group that Morph shows only at times is shown at the
same times: the condition is on the card's **Visibility** tab, where you can
change it. A door or motion list from a room's title row is shown only while
something in it is open or does not answer (always, if brAIn cannot tell which
state is the quiet one). brAIn's cases stay where they are, in Needs you; you
can put **Morph · brAIn's cases** on a page yourself from Home Assistant's card
picker. It tells you anything that could not come along (Coming up and the
story line are the old panel's own). Morph's old panel is left exactly as it
was.

## Updating, and when to reload

A page left open does not change by itself when Morph's code does. When the
code on screen is no longer what Home Assistant would serve, a bar at the top
of the dashboard says so, with **Reload**. That happens after an update, or
when brAIn changes your copy of Morph's code. When brAIn has been
updated but Home Assistant is still running the older integration, the bar
asks you to restart Home Assistant instead, because a reload alone would not
finish the update. Nothing else needs a reload: changes to the dashboard
itself appear on their own.

Morph's code is cached by your browser under a name for exactly that
version, so opening Morph again downloads nothing. While it opens, you see
the outline of the dashboard rather than a blank page.

## Using the dashboard

| Gesture | Does |
|---|---|
| **Tap** | The main thing: toggle a light, play, lock. Opening a garage door, unlocking and locking a lock ask for a second tap, and so does turning off a switch brAIn knows powers a machine, such as a computer, unless its power reading is under a watt. An open garage door closes on one tap. |
| **Slide** | A level: brightness, fan speed, blind position. |
| **Hold** | Opens the card in place with its options and its history. |
| **Tap outside** | Folds everything back. |

An opened card also offers **Details**, which opens Home Assistant's own
dialog for that entity (its history, attributes, settings and what it is
related to), and **Device page** for an admin, which goes to the device in
Home Assistant's settings. On a card that lists several things, tap one row
first.

History is what Home Assistant records for that kind of thing: a light's day
as a strip of on and off, a sensor's readings as a line you can scrub, a
meter's week as bars. Tap a day or a bar to see its hours, and the logbook's
"who" for each change.

Two things come from outside the house. An open weather card has a **Radar**
word: the map is rainviewer.com's, and it is given your home's place to about
10 km, only when you choose Radar. Morph's typeface comes from Google Fonts;
without internet your device's own is used. Only Morph's own page asks for it:
its cards on a Home Assistant dashboard use the dashboard's font.

## What the page shows

Morph is brAIn's face, laid out the way you wrote \`dashboard.yaml\`.

- **The order is yours.** Nothing on the page reorders itself. Floors, rooms
  and cards keep the order they have in \`dashboard.yaml\`. Nothing is lifted
  to the top and no room rises because someone walked in. Several people use
  the page and learn where things are.
- **Rooms never fold.** Every room always shows all of its cards. A room's
  title line carries its name, an optional faint icon (\`icon:\` on the
  section) and its scenes as one segmented control, on more than one line
  where there are too many for one, or as
  the names, chips, rows or groups you chose. No door or
  motion chips ride beside it.
- **The verdict.** When \`story:\` is on, the first line says what is going on.
  Its first clause is in the colour of what it means: rose for something
  wrong, amber for something worth a look, indigo when the house is at rest.
  Each card's colour and "because" line come from the same reading. They
  colour what is there and never move it.
- **Asleep rooms.** A room whose sleeper is asleep is dimmed. A sleep sensor
  that reads **In bed** / **Up** decides that over every other sign. With
  \`sleep_guard: true\` on the section, anything the page would do to that
  room (a light, the fan, a scene, a slide) is held. The room's header then
  asks before sending it.
- **Night and away.** The page is not dimmed at night unless
  \`night_dim: true\` is in \`dashboard.yaml\`. With everybody away it says so.
- **Old readings.** A sensor whose battery has died keeps its last value in Home
  Assistant. Its tile is dimmed and says when the device was last heard, such as
  **Last heard 5 days ago**.
- **Coming up** is always shown while \`coming_up:\` is on. Tap any item to
  open it in place. What you asked brAIn to do once, later, is there too, with
  a **Stop**. In the expanded view, tap a lane's name to hide or show
  that lane, and drag along the time axis to zoom. \`coming_up_lanes:\` gives
  machines a lane of their own, showing when each one ran and what is
  running now (a washer, the irrigation zones, a printer).
- **The room rail.** The right edge is a rail of notches, one per room, with
  the floors set apart. Swipe left to open it, then slide the same finger
  from room to room. In the Home Assistant app, every detent is a haptic
  tick.
- **Pull to refresh.** Pull the page down past the top and let go.

What Morph reads to decide is brAIn's: what is normal for each sensor and
door at this hour, and the house's rhythm (published in
\`/config/.brain/morph/feed.json\`). Without brAIn, the page still works from
the house's own state.

## brAIn's cases and To Do

brAIn's cases and its To Do list live in brAIn's own **Needs you**, not on the
dashboard. There, the box at the left of a To Do item ticks it off at once.
Tap the item to open its whole story with a line to tell brAIn what to do
with it, and brAIn's answer is drawn under the item. The list is the same one
Home Assistant's To-do app shows.

After Home Assistant restarts, a card says since when a door has been open or
somebody has been home from Home Assistant's history, not from the restart. It
shows no time until that is found, or where the history does not say.

Morph's own suggestions for the dashboard are answered there too, except a
change of layout, which is asked on the page itself. A yes makes the change as
a Tell.

## Ask

The line under the verdict is brAIn's chat with the dashboard in front of it.
brAIn decides what the words are:

- **A question** is answered under the line, and the page lifts what the
  answer names. Answer again to carry on: it is one conversation, also in
  brAIn's Ask tab.
- **Something to remember or a rule** ("remember the sump pump is in the
  laundry", "tell me when the dryer is done") is done and said in a line.
- **A change to the dashboard or to Morph** is a Tell, with Undo.

## Edit mode

Press the quiet pencil (**Edit**) at the right of the page's first line, under
brAIn's header. **Done** and **YAML** are in the header while you edit.

- **Tap a section** to rename it, recolour it, move it to another floor (or a
  new one), widen it, add a group, hide it or remove it. Its floor's name and
  its groups' headings are there too.
- **Tap a card** to rename it, resize it, move it, edit its JSON, or remove
  it.
- **Drag a section** to reorder it or move it between floors.
- **Add card** in each section offers the entities in that room first, then
  any entity, then **Lovelace card** — paste any card's YAML or JSON.

Every save is one commit. The toast after a change offers **Undo**.

## Tell brAIn

In Edit, **hold** anything — a card, a section, a floor, the whole dashboard —
and say what should change. On a card, **Just do it** makes one change
straight away and **Show variants** makes a few to
pick from. On a section, a floor or the dashboard,
**Send** makes the change. While brAIn works, the box says in a few words what
it is doing: reading the dashboard, changing a card's code, looking at the
house.

You do not need Edit to change the dashboard. Type the change into the Ask
line ("remove the Coming up timeline", "put the porch light in Entry", "the
kitchen header is too tall") and brAIn reads it as a change to the dashboard
or to Morph itself, and makes it as a Tell. If an answer was not what you
wanted, **Change the dashboard instead** sends the same words as a change.

**brAIn looks first.** The moment you hold something, Morph takes a picture
of it and shows it in the box (**What brAIn will see**). brAIn reads that
picture before anything else, so "this is cut off" or "the colours are
wrong" mean what is on your screen. If the picture cannot be taken (an
embedded web page, for instance), the box says so and brAIn is given the
card's text instead.

**It changes Morph.** brAIn acts at once on:

- the dashboard (\`/config/morph/dashboard.yaml\`),
- Morph's card code (\`/config/morph/cards/\`),
- Morph itself: its header, its layout, its built-in cards, its styles (see
  Changing Morph itself).

It changes Home Assistant itself (template sensors, automations, scripts,
helpers, entity ids and names) when you ask for it, or when the change you
asked for cannot work without it: a template sensor the card reads, a script
a button runs. Every such change is listed in the result, and **Undo** asks
brAIn to put it back. What brAIn could not do itself is under **Left for
you**.

**A choice that is yours comes back as buttons.** The commonest one: a card
that works a number out from other sensors (a difference, a total, an
efficiency) has no history, because Home Assistant only records entities.
When you might want that history, brAIn builds the card with the number
worked out in it and asks: **Calculate it in the card**, or **Make a Home
Assistant sensor** so it is recorded. The button that changes Home Assistant
says so, and pressing one sends it as your next request.

**You can see it working.** brAIn's own steps appear in the box as it takes
them (looking at the picture, reading \`dashboard.yaml\`, checking an entity,
editing a file) with how long it has been at it. Close the box and the work
carries on; a strip at the top of the dashboard says what brAIn is doing,
and **Show** opens it again.

**It is a conversation.** When brAIn answers, Morph commits the dashboard
half as one change and shows what brAIn did, what it saw, and the card
**before and after**.

**It says where every change landed.** The result has one line for each
place a request could reach, whether or not anything happened there:
**Dashboard**, **Home Assistant**, **Morph's code** (when it changed),
**brAIn's memory** (facts it queued about the house) and **GitHub** (*Nothing
sent* unless you say yes to an issue).

**Morph checks the result.** It reads the dashboard back and lists what is
different on screen on the **Dashboard** line, worked out from the file,
not from what brAIn said. If nothing changed it says *Nothing on the
dashboard changed* and quotes brAIn. If brAIn left \`dashboard.yaml\` unreadable
it says **Not applied** (Morph keeps showing the last version that read) and
**Undo** puts the file back. If your screen has not caught up, **Refresh**
loads it.

It also looks at the cards the change touched the way a phone draws them. A
button too small for a finger or a name that ends in "…" goes back to brAIn once
to be put right, before the change is called done, and what is still wrong after
that is said in the result. A card only Home Assistant can draw, or one another
app installed, is not checked, and neither is one on Home Assistant's own
dashboards.

**Keep**, **Undo** and **Tell it more**: Undo reverts
that commit exactly (and, if brAIn changed Home Assistant too, asks
brAIn to put that back); Tell it more keeps the conversation above,
takes a new picture of how it looks now, and asks what should be different.

**Changing Morph itself, then asking.** When what you asked needs Morph's
own code changed (a switch in the header, a built-in card that cannot do
it), brAIn changes it here, in your copy of Morph. The box offers **Reload to
see it** and **Undo**, and then asks **Would you like to open an issue to
update Morph's code?** so everybody can have it. Nothing is sent unless you
press **Open an issue** (see
When Morph's own code fails).

What still holds whatever you ask: brAIn's \`protected_entities\`, its action
gate and its edit snapshots (\`brain undo\`). What brAIn learns about the
house along the way goes into brAIn's own memory, not Morph's lessons.

## Pick from variants

**Show variants** makes a few variants of the card. Each has a letter, a short
name and a line saying what is different, and Morph draws it in the card's
place with your house's real states. The card does not change until you press
**Promote**.

If what you typed on a card is about the page instead (its title, the header,
the theme, another card), there is nothing to pick from: brAIn makes that change
straight away, in the same box, with **Undo**.

- The letters, the arrows and a sideways swipe step through them.
- **More like this** makes more of the one shown, and so do words typed in the
  box.
- **Mark what's wrong**: tap the part of the card that is wrong and say what is
  wrong with it.
- **Edit** opens the shown one's YAML. **Remove** moves it to **Removed**, where
  **Put back** returns it.

Variants stay on the card, up to 26 of them. One that needs something new in
Home Assistant says so, and it is made only when you promote that one.

## Learning

Morph keeps a log of what you use: what you open, toggle and slide, when, and
what you ask brAIn for. The log stays in your house; the pass below reads a
summary of it, and what a pass reads goes to Anthropic like any Claude run.

On a schedule (daily by default), Morph asks brAIn — **read-only**, so the
pass can look at the house but change nothing — how the **dashboard** could
be better for how it is actually used. This loop is about the dashboard
only: learning the house is brAIn's own job, so a pass suggests no
automations or renames and its lessons are rules about how you want your
dashboard. What comes back:

- **Suggestions.** A change of layout is asked on the Morph page itself, with
  **Do it**, **Not now** and **No**. Every other one is one of brAIn's cases in
  Needs you, answered in words or with its buttons. A yes hands the suggestion
  to brAIn as an ordinary Tell, and a no (with a reason, if you like) means it
  is not suggested again. One that only puts things in another order says what
  moves and why, and shows the order now and after, every item of both, with
  what moves in bold.
- **Lessons**, revised each pass in \`/config/morph/LEARNED.md\`. Every Tell
  and every pass reads them. Each line ends with who wrote it: **(you)**,
  **(tell)** (brAIn during a Tell) or **(learned)** (a pass). A line you
  write — or any line with no mark — is never reworded or dropped by Morph
  on its own. A line can be about one room or card: in **⚙ › Dashboard** it
  stands under a heading with that name ("# Kitchen"), the rest under "# The
  whole page", and a line you type under a heading is about that part. Every
  Tell reads all of them, the ones about what it changes first. Change your mind in a Tell ("from now on hall cards are big")
  and the new rule takes the old one's place; the answer says which rule it
  was, and **History** has both. When two lines cannot both be followed, the
  Morph page quotes them and asks you once which one holds.
  A pass adds a lesson only with two pieces of evidence or a reason you
  typed; a reason you give for No is read as evidence, not written down as a
  rule. Edit them in **⚙ › Dashboard** or in the file.
- **A broken card of your own**: the code in \`cards/\` is this house's, so a
  Tell repairs it once you say yes. Text a phone cuts off, a button too small
  for a finger or words drawn over each other are asked about in one note on
  the Morph page, however many cards have them. A card that will not load, or
  that has lost a picture or an entity, is one of brAIn's cases in Needs you
  instead: it says all that is wrong with the card, where it is and what Yes
  changes. A card another BRUH app puts there is that app's, and brAIn does
  not offer to repair it.
- **A change to Morph itself**: something the pass thinks Morph's own code
  should do differently. While the **Development loop** is on (it is off
  unless you turn it on) it is sent, redacted, to your private reports
  repository without asking. While it is off, it is not sent anywhere and it
  is a case in Needs you: a yes changes this house's copy of Morph, with Undo.

A pass that fails (brAIn stopped, signed out, out of time) is tried again on
the next schedule; it does not count as having read what you did.

**⚙ › Dashboard** shows the scorecard: how many suggestions were made,
done and declined, and how many of brAIn's changes were kept or undone.

This is the **Learning loop** switch in ⚙ › Features: off, nothing here runs on its own, and brAIn still does what you ask.

## Changing Morph itself

Nothing about Morph is out of reach. Morph's own panel is a handful of
modules in \`/config/custom_components/brain/morph/frontend/\`. To change one, brAIn
copies it into \`/config/morph/frontend/\` and edits the copy, and Morph serves
your copy in place of its own after a page reload.

- **It is one change like any other.** It is in History, and Undo puts
  Morph's own back.
- **A copy that does not load is not a blank page.** Morph runs its own copy
  for that page load and says what went wrong.
- **An update keeps your changes.** One that leaves the files you changed
  alone leaves your copies in use. One that changes such a file somewhere
  else brings your change onto the new file by itself, in one change that is
  in History and that you can undo.
- **An update can pause a copy.** If the update rewrote the same lines as you
  did, or took away something your copy uses, your change is **paused** and
  Morph's own runs. One note says so, with two
  choices: **Update** merges your changes into the new version — every
  paused file in one press and one change you can undo — and **Not now**
  keeps Morph's own version running, with your changes paused until you
  update them later. Where the update rewrote the same code a change was
  in, brAIn does not guess: it asks how to bring them together, with a
  button for each way and one for Morph's own, merges everything else, and
  only that file stays paused until you pick. Your dashboard and your own
  cards (\`cards/\`) are never touched by an update.

**⚙ › Dashboard** lists every change, whether it is in
use or paused, with **Remove my change** to go back to Morph's own. A paused
one is updated from the note on the dashboard.

## When Morph's own code fails

A card that fails to draw, a layout that overlaps at rest, or an answer from
brAIn that Morph could not read is a fault in Morph, not in your dashboard,
and is recorded on its own. A request that needs Morph's code changed is
recorded only when you press **Open an issue** or **Send as issue** in the
Tell box. A change brAIn made to Morph's code goes with the
issue as a patch. brAIn being slow or signed out is not Morph's
fault and is not recorded. Morph keeps a ledger of these and publishes it to
\`/config/.morph/devloop/outbox.json\`.
brAIn's development loop (⚙ › Features › **Development loop**) reads it as its **Morph**
stream and files each fault once in your private reports repository, where
the cloud routine fixes it in Morph's code and the fix arrives as an update.

**Report something yourself.** Say it in Ask (*the kitchen header is too
tall*): brAIn changes your copy, and asks whether to send it on as an
issue.

No report leaves your house unless the **Development loop** switch in ⚙ ›
Features is on.

## ⚙ › Dashboard

Morph's own Settings page is part of brAIn's ⚙ now, as **Dashboard** (shown
while the Morph dashboard is on).

| Part | What is there |
|---|---|
| **Changes** | The model a Tell uses, and how long a hold takes. |
| **Appearance** | Reduced motion. The theme is the switch in the header, for each screen on its own; a theme or a Medium chosen here earlier stays on a screen until you press its switch, or until you press **Stop using** here, which is also how a screen without the header (somebody who is not an administrator) lets go of it. |
| **Header tabs** | The name and icon of each of brAIn's four tabs, on every device of the house. |
| **Learning loop** | How often, which model, **Learn now**, the scorecard, the lessons, and what is **Kept as they are**. Whether it runs at all is the switch in ⚙ › Features. |
| **Changes to the dashboard's own code** | Every change this house made to Morph's code, in use or paused, with **Remove my change**. A paused one is updated from the note on the dashboard. |
| **History** | The last 60 changes with who made each, and **Undo** or **Restore** for each. Restore puts back the dashboard, its cards and any change to Morph's own code; the lessons, and Home Assistant dashboards brAIn keeps, stay as they are now. |
| **Rebuild** | **Rebuild from the house** (itself a commit you can undo). |

## The dashboard file

\`/config/morph/\` is a git repository:

| File | What it is |
|---|---|
| \`dashboard.yaml\` | The dashboard: floors → sections → groups → cards. |
| \`AGENTS.md\` | How Morph is built, for brAIn: the schema, the card types, the design rules. |
| \`LEARNED.md\` | What this household has taught Morph. |
| \`cards/\` | Custom card code brAIn writes (a Lovelace custom element per file). Any browser that can reach your Home Assistant can read it without signing in, so keep passwords, keys and addresses out of it. |
| \`frontend/\` | Your copies of Morph's own modules, when brAIn changed one. |
| \`dashboards/\` | The Home Assistant dashboards brAIn may change, one file each. |
| \`archive/\` | The last version of each one you deleted in Home Assistant. |
| \`types/\` | Card types, used on Home Assistant dashboards. |
| \`themes/\` | Morph's Home Assistant themes. |

You can edit any of them by hand; Morph commits your edit under the name of
what you changed, such as **Card doors edited outside Morph**, and History shows
the edits of one hour as a single row that opens. If the file stops parsing,
the panel keeps showing the last version that did, with the parser's message
and line above it, until the file is fixed.

A minimal \`dashboard.yaml\`:

\`\`\`yaml
title: Home
floors:
  - title: Ground
    sections:
      - title: Kitchen
        color: amber
        width: 2
        groups:
          - cards:
              - type: scenes
                entities: [scene.kitchen_cook, scene.kitchen_off]
              - entity: light.kitchen_countertop
              - type: lovelace
                card:
                  type: custom:mushroom-entity-card
                  entity: sensor.fridge_temperature
\`\`\`

## Scenes your way

The scene pressed last is highlighted while its lights, switches and fans are
still as it set them. Turn a light on after an Off scene, or brighten one after
a Dim scene, and no scene is highlighted. A scene whose lights Home Assistant
does not list is never highlighted.

A Scenes card draws the scenes' own names. Three options change that, on its
\`options\`, in \`dashboard.yaml\` or in the card's visual editor on a Home
Assistant dashboard. Ask brAIn for any of them, or write them yourself:

\`\`\`yaml
- type: scenes
  entities: [scene.kitchen_cook, scene.kitchen_dim, scene.kitchen_off]
  options:
    names:
      scene.kitchen_dim: Low light
    variant: chips
    groups:
      - label: Evening
        entities: [scene.kitchen_dim, scene.kitchen_off]
\`\`\`

- **\`names\`** gives a scene its own name on this card. The scene keeps its
  name everywhere else.
- **\`variant\`** is \`chips\` (a button each) or \`rows\` (one under another).
  Left out, the scenes are drawn as they always were.
- **\`groups\`** puts a heading over some of the scenes. A scene in no group
  comes first.

They work the same in a room's title row, in a floor's, and on a Home
Assistant dashboard. The house-wide scenes at the top take names too: write
\`{entity: scene.evening, name: Wind down}\` in place of the scene.

## Moving from the Morph app

brAIn 4.0 does the move itself. What happens, in order:

1. **Update brAIn**, then **restart Home Assistant** once when it asks (the
   integration changed). brAIn's sidebar entry is now one panel with the
   household's name for brAIn on it.
2. On its first start brAIn **stops the Morph app and sets it not to start
   at boot**, deletes the old \`morph\` integration's files and its leftover
   entry under Devices & services, and says so in a notification. It never
   uninstalls it, because uninstalling deletes that app's data and cannot be
   undone.
3. **The Morph dashboard switch is already on** (it saw your dashboard), so
   the Morph UI tab is there. If it is not, switch it on in ⚙ › Features.
4. **Uninstall the Morph app** from Settings › Add-ons when you are happy.
   Uninstalling it does not touch \`/config/morph\`.

What comes with you, untouched, because it was never in the Morph app:

- the dashboard, \`/config/morph/dashboard.yaml\`, and **its whole history**
  (every commit, so every Undo and Restore);
- your own card code in \`/config/morph/cards/\`;
- **your changes to Morph's own code** in \`/config/morph/frontend/\`. They are
  served as before. If 4.0 changed a module one of them is built on, that
  change is **paused** and a note on the Morph UI tab offers **Update**, which
  merges it into the new version as one change you can undo;
- the household's lessons, \`/config/morph/LEARNED.md\`;
- brAIn's cases, To Do and personality, which were always brAIn's.

What starts again from its default, once: Morph's own settings (theme, how
long a hold takes, the learning loop's schedule and model) and the learning
scorecard, which lived in the Morph app's private storage. Set them again in
⚙ › Dashboard.
`,
  },
  {
    id: "what-it-costs",
    group: "Getting started",
    title: "What it costs",
    body: `
# What it costs

brAIn runs on **your** Claude account, so it costs whatever your plan costs and
nothing more. There is no brAIn subscription and no middleman.

To keep it from eating the plan you also use for your own work:

- The top bar shows both usage windows — the **5-hour session** and the **week** —
  live. Press the pill for when each one resets, what the budget gates, and whether
  automatic work is currently paused by it.
- The chat terminal shows a **per-message price only if an API key is paying**. On a
  subscription there is no per-message charge, so it shows the duration and turn count
  instead of a figure that would look like money and isn't.
- A **budget** (Settings) stops automatic work once your total Claude usage, chats
  included, reaches that share of the session window. Scheduled cards then pause and
  say so in the bar; anything you ask for by hand still runs. The slider's last
  position is **No limit: run until Anthropic rate-limits**: brAIn's own estimate then
  stops nothing, and automatic work pauses only when Anthropic refuses a run (or your
  account's session reads 100%), until the reset time the pill and Settings show.
- Usage is also exposed as Home Assistant sensors, so you can chart it or alert on it.
  **They refresh when something has actually run**: the figure only moves when a run
  spends tokens, so brAIn asks your account right after each Claude run it makes —
  the chat, a card, voice, a fix, the consolidator — and otherwise on a slow
  30-minute heartbeat. That is deliberate. The endpoint behind these numbers is the
  one Claude Code itself calls only from its \`/usage\` screen, on demand, and it
  answers a caller that polls it hard with \`429\` while your account still has plenty
  of quota left. If the pill has not moved, nothing has run.
- **A usage limit pauses the timer rather than failing against it.** When your
  plan's limit refuses a run, scheduled cards wait — 30 minutes, doubling to 4
  hours — and the first run that succeeds ends the wait. A card that keeps
  failing for any other reason waits longer each time too, 15 minutes doubling to
  12 hours. Neither files a problem report about the limit, and **Run** in a
  card's **⋯** is never held. Ask brAIn something by voice or in the chat
  meanwhile and it says when it is back, and \`brain.send_prompt\` fails with
  that sentence rather than handing it over as an answer.
- **Runs take turns.** At most three Claude runs are in flight at once
  (\`BRAIN_CLAUDE_SLOTS\` changes it), a tripped safety detector goes first, then
  anything you pressed, then scheduled work, and one place is always kept free of
  scheduled work — so a press never waits behind the timer.
- **The background jobs are small and mostly nightly.** Reading what each device
  is, what is coming up and what the house is doing now, the judgement pass over
  your answers and the weekly access sentence use the cheapest model and only
  re-read what changed. The overnight check is one mid-tier run a night, and the
  house book is rewritten weekly and only when something it reads has moved. Every
  one of them pauses with automatic insights and the usage budget.
- Fixed daily times ("07:00, 19:00") cost far fewer tokens than a short refresh
  interval, and cards you never look at can simply be deleted.
`,
  },
  {
    id: "the-resident",
    group: "Deciding",
    title: "The Resident",
    body: `
# The Resident

brAIn used to be a collection of rules that each decided, on their own, what you
were told. A check read one instant of your house and filed a card; a miner read a
ledger and decided something was a habit; a model was handed the answer and asked
to phrase it. That is the reason so many cards were "true about a number and wrong
about this house" — a rule cannot go and look.

The **Resident** is the loop that inverts it. The rules are senses now: they raise
**signals**, and something with judgement decides which of them deserves anybody's
attention.

**What it watches.** brAIn subscribes to Home Assistant's own event bus — the first
thing in the add-on that is watched rather than polled — and turns a small,
deliberate handful of events into signals: a leak/smoke/CO/gas sensor tripping, and
a change on anything you put on the protected list. Every other change a house
publishes, a door, a light, somebody arriving, is left to the six-hourly checks,
where arithmetic is cheaper than attention. Something odd that starts and ends
between two checks is not noticed. Beside that: every
row the house checks file, the readings outside their own measured band that no
rule filed anything about, a person putting back what an automation just did, an
answer you gave on your phone, and the two moments that are scheduled — your
measured bedtime and your measured morning.

**The first look.** Every ten minutes — or straight away when something urgent
happens — one cheap run reads the whole batch as a numbered list and says, per
signal, \`ignore\`, \`watch\`, \`investigate\` or \`act\`, with one sentence each. It has
no tools: what it is being asked is whether a signal deserves another thought,
which is answerable from a sentence. Most of what a house produces is \`ignore\`, and
that is the point — **"the dumb ones are the ones AI can solve on its own"**.

There are floors nothing can talk its way past. Water, smoke, gas, a freeze, a
device you have marked protected, anything the house itself flagged as urgent:
being wrong about a stuck thermometer costs a card, being wrong about a leak costs
a floor. A signal nothing said anything about, a reply that could not be read, a
run that failed — every one of those leaves the finding **on Needs you** carrying
the sentence that says nothing looked at it. Silence surfaces.

**The investigation.** \`investigate\` buys a stronger run with read-only Home
Assistant tools: history, statistics, the logbook, traces, what brAIn has measured
and what it has been told. It writes a **case** — a claim in one sentence, the
evidence it actually read, how sure it is, how much it matters, and zero or more
actions with the consent each one needs. A run that cannot make a claim makes none,
which is a good answer and costs nobody anything; a claim whose evidence names
something the run never read is refused whole, because the conclusion was reasoned
from it. When it comes across another device with a problem of its own, that is
filed as a separate card, whatever its own claim came to: two at most, and none for
a device you already have a card or an answer about. The new card waits for its own
look, which gives it its own step or sets it aside.

**Leaks, smoke and gas do not wait for any of this.** The moment a moisture,
smoke, carbon-monoxide or gas sensor **trips** — goes from clear to detected — brAIn
files a **critical** card naming the sensor and the time, and sends it straight
away, through quiet hours, with the reminder ladder behind it. No model is asked
first, and none of the things that pause brAIn's thinking can hold it back: not
being signed in, automatic runs being paused, the usage budget being spent. With
no notification service set, or one that did not take the message, it appears in
Home Assistant's own notifications instead. Each trip is its own card — dismissing Tuesday's leak does not silence
Friday's — and a detector chattering on and off within five minutes is one card,
until you answer or snooze it: a trip after that is a new one.
When the sensor reports clear again the card says so and the reminders stop, but
the card stays until you answer it: water that dried by itself still came from
somewhere. A sensor that stops answering has not reported clear: the card says so
and the reminders go on. The Resident looks afterwards and may add what it finds to the card;
it never decides whether you hear about it.

**It works out what it can before it asks you.** When the first look says a
card a house check filed is worth a look (\`investigate\`) or might be something
(\`watch\`), that card is **not shown yet**. The investigation goes and reads the
history, the logbook and the device itself first, and then does one of three
things:

- **rewrites the card** with what it found — its sentence, what to do about
  **this** device in **this** house, and the readings it was based on — and shows it
  to you;
- **sets it aside** with its reason, when the problem has already cleared, was a
  moment that passed (a device that dropped off for a minute, a reading during a
  restart), is normal for what that thing is, or is something brAIn already knows.
  You are never asked about it, and it is in History › **Set aside by brAIn**
  where you can put it back. One set aside because another card already said the
  same is looked at again when that card goes. If a check on a device's own state
  (unavailable, stuck, far outside its usual range) files the same thing again
  and nothing about it has changed, it stays set aside. A state that moved, a
  report that names more things, a bigger count or another step, a failure that
  happens again, and anything about safety, a door, water or food are looked at
  again. If the device reports a fault of its own (an error sensor that says
  **water tank empty**, a problem sensor that is on), that fault gets its own card
  and stays until the device says it is clear;
- **or shows it as it was**, with the first look's reason, if the investigation
  could not run, made no claim, or there is none to spare for it right now. That
  is a reason to wait, never a reason to hide a card: it is shown now, and the
  investigation still rewrites it later.

When a look finds that what a card took for granted is wrong, such as a sensor
that has moved to another room, the card's old advice goes. The card shows the
one correction instead (rename it, move it to its room), or it is set aside
with the reason. A serious card, or one about safety, a door, food or water,
is never set aside this way.

The investigation never tells you to "check" something its tools can read — it
reads it and says what it found — and it asks you a question only about what no
sensor records: what you meant, what you prefer, something physical in the house.
Water, smoke, gas, a freeze and anything urgent are still shown straight away.

A card that is already on Needs you is rewritten in place the same way, or held
back with its reason. It never files a second card beside the first. When it is
unsure about something that matters and a stronger model looks again, that model
is shown the first conclusion and may withdraw it. A card the Resident filed that
nobody answers leaves the list on its own after a week, a fortnight or a month,
depending on how much it matters; safety cards never do.

**What it never does on its own.** \`act\` does not mean brAIn touches your house. It
means a case is filed and your phone is told, through quiet hours, on the ladder a
\`critical\` finding already earns. The only route from a model to your \`/config\` is
still the one it has always been: a plan you read, a press you make, and an undo on
the card afterwards. Overnight healing's closed playbook is unchanged.

**The budget.** Looking is the cheap half: nothing stops a first look but your
account's own usage window. How often brAIn looks at things that are not urgent
follows what comes of it: when few of those looks lead to a card you confirm, it looks less often,
down to about 40 times a day, and more often again when they do. ⚙ → Diagnostics
shows the figures.

Investigations are rationed per day, at most three per look, and the \`thinking\`
setting is the dial: 6 on **light**, 16 on **normal**. They are spread over the day, a
quarter at a time, and the last few are kept for something that cannot wait, so a
noisy night does not use up the afternoon's. A leak, smoke, carbon monoxide, a lock,
a door, food, water, something overheating and anything on your protected list go
first and are never spread. A reading that was waiting for its turn and has gone back
to normal is let go, and the decision trail says so. With **generous**, or Opus chosen for
everything, the first few run on Opus and the rest go on with Sonnet, so a stronger
choice never means fewer. ⚙ › Model & usage says the day's number for the model you
chose. A stronger model may look again at one it is unsure about that matters: never
on **light**, twice a day on **normal**, four times on **generous**. What is left over
otherwise waits rather than being dropped, and ⚙ → Diagnostics says what today
cost — how many looks, how many investigations, what changed.

**Needs you: one queue, one kind of card.** brAIn used to keep four lists of
"something is waiting on you" — findings, proposals, hypotheses and chores —
each with its own tab, its own badge and its own vocabulary. They are one
screen now, **Insights → Needs you**. The number on the Insights tab says how many
are waiting (a notice that needs nothing from you is shown and not counted), and
a line above your insight cards appears only while one of them is
urgent. Top to bottom it holds:

- a **banner**, only while something is urgent (a leak, a freeze, smoke);
- the **status line** — **Watching · last look 9 min ago**, or why brAIn is
  paused — with a **⋯** holding **Recheck** (run the house checks now) and
  **Read this morning's brief**, on a day one was written;
- the **queue**: every card, under four headings you can fold (**Problems**,
  **Questions for you**, **Chores and suggestions** and **Tidy-ups**), or the
  single line **Nothing needs you.**;
- **To Do** — the work you agreed to (below).

What you've already answered is **Insights → History**: four filters
(You snoozed, You ignored, Done, Set aside by brAIn), a search box, **Restore** on every
row and a bin on every row but a snooze. Under the filters, **Changes brAIn made** lists
what brAIn changed in the house, newest first, with **Undo** on each change that can be
put back; **Can be undone** shows only those. Each says whether it went through: one that
failed or was only tried says so, and so does one brAIn has no record for. What brAIn
changed from a command in the chat or the terminal is listed too, and so is a change it
took back by itself, which it also tells the conversation that made it. What brAIn did in
Minecraft on one visit is one line. The bin clears the record only — your
answer stands, so an ignored problem stays ignored — and **Delete all** clears
every row the filter and search are showing.

Until brAIn has signed in, been told what it may change and taken its first
look, the queue's place is a three-step setup card instead.

Every card in the queue — a problem, a question, a suggestion, a name tidy, an
assessed update — is the same card: one chip saying what it is (**Urgent**,
**Problem**, **Question**, **Tidy-up** or **Suggestion**), the title, up to three lines of
why, a **Fix** line saying what to do, one **Details** you can open, and one
row of presses. The words on that row are the same everywhere:

- **Go ahead** — only where brAIn could make the change itself. A box opens
  with the change it suggests, which you can edit. Press **Fix** and it works
  out the exact steps and shows them on the card; nothing changes until you
  press **Apply**. A flat battery or anything else that needs your hands never
  offers it — it leads with **Add to To Do** instead.
- **Add to To Do** — it's real and you'll get to it. The card moves to **To
  Do**, and brAIn stops raising it while it waits there.
- **Snooze** — not this week. Nothing is recorded and nothing is taught; brAIn
  brings it back later if it is still true, sooner the more it matters (a day
  for something serious, a week for a tidy-up), and the toast says when.
- **Ignore** — brAIn has this wrong, or it's normal here. It stops raising that
  fault for good (another fault on the same device is still reported, and so is a
  fridge or freezer that stays warm for an hour), and the box that opens asks **Why? (helps brAIn learn)** — optional,
  but it is the half brAIn learns from. Tick **Ignore all like this** and the
  rule that raised it stops raising anything at all.

A **question** brAIn wants confirmed offers **Yes**, **No** and **Snooze**, and
every question can be closed with **Dismiss**, which records nothing; a
**suggestion** offers **Apply**, **Snooze** and **Ignore**, with a week's trial
under its **⋯**; a **plan waiting for consent** leads with **Apply**, and keeps
**What could go wrong** on the face of the card where you read it before
pressing; a **change brAIn made** offers **Done**, with **Undo** under its **⋯**
and what Undo puts back written on the card. A plan written before brAIn checked
each step says **This plan is out of date.** and offers **Go ahead** again, and one brAIn will
not carry out says **brAIn can't apply this** and why. Snooze on a question puts
it to sleep: brAIn asks something else meanwhile and asks again later.

Snooze and Ignore are on every answerable card — one is "not now" and the other
is "you have this wrong", and only the second teaches: the reason goes into
memory and into what every future run knows about your house, and on a check's
row it tells that rule to stop making the same mistake about that entity. The
other presses sit behind the **⋯**: **Done** (I've already fixed it), **Respond**
(say it in your own words, and brAIn does what you said), **Check again** (on a row
a house check raised), **Dismiss** and **Ask** (talk it through). If brAIn could not
read what you wrote, the card says so and offers **Ignore for that reason**, which
closes it with your words as the reason. On a serious card (safety, security, a
lock, a door, anything protected, or something brAIn cannot judge yet), a question,
or a card with no room for one more button, **Ignore** (**No** on a question) opens
its box with your words already in it instead. Check again and
Dismiss are for a card that is old or no longer true: the first asks the check
whether it still sees it, and the second clears the card without recording
anything. Nothing was removed underneath: the stores are the same four
stores, the settled ledger is the same ledger, and every key you have ever
answered is still remembered.

**History** keeps what you put out of the way, under four filters — **You snoozed**,
**You ignored**, **Done** and **Set aside by brAIn** — one line each, with one press:
**Restore** to bring it back, or **Undo** on a name tidy (it says what it puts
back before it does). Something snoozed six times is one row reading *6 times
since 15 Sep*.

**What is on the face of a card, and what is one press away.** The face shows
what kind of thing it is, what it is called — by the name you know it by, never
the entity id — up to three lines of why, what to do, and the presses. What
brAIn actually read (entity, reading, when), the entity id, what could be done,
how sure it is and what looked at the finding before you did are all behind
**Details**, closed until you open it.

**How brAIn learns from your answers.** Every call the Resident makes is written
down, and once a day brAIn checks each one against what you did next: **Ignore**, **Done**, **Add to To Do**, putting back something it hid, a problem
it had passed over turning up within three days, or undoing a fix. Where the record
is lopsided — the same sensor raised four times and **Ignored** each
time — a cheap run writes a short judgement into its facts. You will see it under
Memory → Knowledge, and you can forget it there. The counts in it are brAIn's own
arithmetic. Judgements never make brAIn quieter about leaks, smoke, gas, freezing or
anything on your protected list, never mention people, and disappear when a later
card on the same thing turns out to be real. Each look is also shown a handful of
brAIn's earlier calls on similar things and how they turned out.
\`brain eval outcomes\` shows the record.

**When it is not working.** ⚙ → Diagnostics carries the loop: how many signals are
waiting, how many did not fit the last batch, when it last looked, what the looks at
things that are not urgent led to, what the day has cost, and whether the event
subscription is connected, reconnecting or idle. A
quiet feed and a loop that has stopped look identical without those numbers, which
is why they are there.
`,
  },
  {
    id: "it-finds-whats-broken-and-fixes-it",
    group: "Deciding",
    title: "It finds what's broken — and fixes it",
    body: `
# It finds what's broken — and fixes it

A **finding** is something wrong with your house: a battery about to die, a sensor
that quietly stopped reporting three weeks ago, a device stuck \`unavailable\`, an
automation whose trigger can never fire.

brAIn files findings on its own, from scheduled analysis and from study sessions.
Each one is judged by the Resident's first look before you see it, and reaches you
as a **Problem** card on **Needs you** with a plain-English explanation and what to do
about it. A card nothing has looked at yet says **Unchecked** on its top line.
The presses are the ones above; this is what each does in more detail.

- **Go ahead** — brAIn goes and looks, and tells you what it **would** change before
  it changes anything. That look is read-only by construction: it reads the entity, its
  history and the automation that is wrong, and comes back with a plan of exact
  steps, one sentence on what could go wrong in **this** house, and whether software
  should be making this change at all. The steps you read are written out by the
  code that will carry them out, not by Claude (see
  What Fix and Apply change, and how to put it back).
  - **Apply** carries out exactly those steps, bounded to one finding. Most of them
    brAIn's panel makes itself, with no model involved; only a step that needs
    Claude to work something out starts a Claude run, and that run may touch only
    the service calls and files the step listed. If a step fails, or the house has
    moved on, it stops and says so rather than substituting a change you did not
    agree to, and puts back the edits, names and rooms it had already changed.
    Anything else it notices becomes a finding of its own.
  - **Snooze** or **Ignore** leave the plan on the card — reading it again later
    costs nothing.
  - A plan that needs your hands (a flat battery, a hub to re-pair) or that brAIn will
    not make itself says so and offers no Apply.
- **Undo** — after brAIn has changed something, the card carries an undo for as
  long as it sits there waiting to be read. It puts back every file the fix
  edited under \`/config\` and reloads Home Assistant, out of the same journal
  \`brain undo\` reads in the terminal. What you changed since is kept: in
  \`automations.yaml\` and \`scenes.yaml\` it puts back only the entries the fix
  touched, and an entry or another file you changed after the fix is left alone
  and named. The service calls the fix made are **listed, not
  reversed** by Undo, because undoing a call is acting on your house again; that is
  what **Restore** under the card's **⋯** is for (below). The card says which is
  which before you press — *brAIn changed 2 files and made 3 service calls. Undo
  puts the files back; the service calls are listed, not reversed.* A fix that ran
  before brAIn recorded that window says so rather than claiming there was nothing
  to put back, and points you at \`brain undo\`, which lists every file Claude has
  ever edited. This is not the Undo in a toast, which goes with the toast: what it reverses is
  durable, so the button is too.
- **Ask** (under **⋯**) — hands it to the chat with everything brAIn knows about it
  and asks whether it really is a problem **here**. The discussion changes nothing;
  the card's presses ride along above the composer, so agreeing at the end of it
  is one press. And when Claude has finished looking it offers **the ways this
  could actually end**, as buttons under its answer: "Replaced the CR2032",
  "Replace the CR2032 in the garage sensor", "That cupboard is never opened".
  Pressing one settles the finding in those words — the card clears, and what the
  button said is what goes into memory, onto To Do, or into the correction,
  depending on which one it was. Each button says which, because "Replace it" and
  "Replaced it" land in different places. Nothing is settled until you press:
  Claude proposes the endings, and none of them touches your house — **Go ahead** is
  deliberately not one of them and stays on the card.
  Ask opens a **new** conversation beside whatever you were doing in the chat,
  so an answer being written carries on. In it Claude can read anything. While
  ⚙ › Permissions is set to **Ask first**, every service call, file edit or shell
  command shows a permission card first. Set to **Act**, Claude runs whatever it needs
  to work the problem out (shell commands included) without asking, and only
  changing Home Assistant (a service call or a file edit) still shows a card.
  When you agree what to change, Claude can offer it as a button; pressing it has
  brAIn plan exactly that change, read-only, and put the plan on the card. Nothing
  happens until you press **Apply**, and **Undo** puts it back.
- **Done** (under **⋯**) — you handled it yourself. brAIn remembers that you did,
  and there is an optional box for **how** ("replaced the CR2032 — it's a 3-monthly
  job on that one"), which goes into memory beside the fact.
- **Check again** — run the one house check that filed this, right now.
  The only press on a finding that says nothing about your house: a check reads a
  single instant, so it can report something that was true while a hub rebooted or
  a printer was hot and has since passed. Rather than making you claim you fixed it
  or that it was never a problem, this asks the check to look again — and if it no
  longer sees it, the card goes, along with anything else that check has stopped
  reporting. If the problem is still there you are told so, with today's numbers,
  and the card keeps a **confirmed just now** mark. If the check could not look
  this time, nothing changes and it says why: "I could not look" and "it went away"
  are different answers. It appears only on findings a house check raised.
- **Dismiss** — it's old or no longer relevant. The card leaves the list and
  nothing is recorded: no memory line, no rule, nothing brAIn learns from. That
  is the difference from **Ignore** (never raise this again) and **Done** (I
  fixed it): a card about something that has since passed is neither right nor
  wrong. If the problem is still real, the next look that sees it puts it back.
  A question you dismiss is closed without an answer and not asked again. The
  repair of a broken card on your dashboard is the exception: Dismiss puts it off
  for a week, and **No** ends it.
  The toast's **Undo** restores the card.
- **Snooze** — not now. Not a decision: the finding stays exactly as open as it
  was and simply stops asking, and it waits under History › **You snoozed** with the
  date it comes back. It teaches the analyst nothing, which is the whole
  difference between this and Ignore.
- **Ignore** — brAIn has misread your house, and the box asks why. That reason is
  the half that teaches: it goes verbatim under the finding in every future
  analysis and into memory as a correction, so the same non-problem is never
  raised at you twice in new words. The garage fridge that runs 24/7 gets flagged
  once.
- **Add to To Do** — it is real, and you are going to do it. The card leaves the
  queue and arrives on **To Do** carrying everything it held; the key is
  settled, so brAIn will not raise it again while it waits there. This is the one
  ending that writes **no** memory line, because nothing is true yet — the battery
  is still flat. The line gets written when you mark the chore done.

The endings — **Add to To Do**, **Ignore**, **Done** after an automated fix, and
**Done** for something you fixed yourself — each do the same three things: a plain
line into memory, a key in the settled ledger so it is never re-raised, and the
card gone. (Add to To Do defers the first of those; see above.) **Snooze** is
deliberately not an ending: it settles nothing and the card comes back. The
buttons on a **notification** and the options in a **Repairs** entry are the same
answers the card offers, because a finding asking two different questions on two
surfaces is a finding nobody can answer confidently on either.

Everything you ended is in **History**, with one press each: **Restore** on an
Ignored row lets brAIn raise it again (nothing "comes back" unless the next
analysis finds it still there), and **Set aside by brAIn** lists what the first
look decided was not worth your evening, with the reason on every row and
**Restore** to put it back.

What you closed stays closed in what brAIn writes, too. Before a card, the
morning brief, the weekly report or a note from a conversation is kept, a
sentence that raises something you ignored, snoozed, muted or asked brAIn not
to watch is left out, until you restore it or its time is up. A card you asked
for answers your question as it is, and a lock, a leak, smoke or gas sensor
and a fridge or freezer are never left out. (A door sensor on a lock that only
needs calibrating is, once you have ignored it, and only where the sentence says
nothing else about the lock.) Another problem with the same
device is still said: closing a plug's Wi-Fi drops does not hide that what it
runs has stopped. In a note written before you closed something, that sentence
is struck through with the day you closed it.

## What Fix and Apply change, and how to put it back

When you press **Go ahead** and then **Fix**, brAIn works out a plan without changing anything, and
the card shows it as a list of exact steps. Most steps are things brAIn's panel
does directly:

- change one automation (the card shows the exact lines that change, and how
  often the old and new versions would have run last week);
- reload a configuration;
- call a service on named devices;
- rename a device;
- move a device to a room.

If a fix needs Claude to work something out with its tools, that step lists
exactly which service calls and files it may touch, and the run is held to that
list. A step that cannot say what it will touch is not offered, and one step
brAIn will not take means no plan at all, so nothing on the card is a step that
would quietly not happen.

After a fix:

- **Undo** puts back every file brAIn changed and reloads Home
  Assistant. Anything you changed since is left alone.
- **Restore** (under the card's **⋯**) sets the devices brAIn's service calls changed back to how
  they were just before. It reads each one again and tells you per device
  whether it worked. It never unlocks a lock, disarms an alarm, or opens a
  garage, door or gate, and it never touches a protected entity. You press it;
  brAIn never does.

## brAIn checks its own fixes

brAIn looks at every fix again after a day, a week and a month. Where it can
check with simple arithmetic, such as "has the automation run since?" or "does
the sensor read on?", it does. Otherwise it takes a quick, cheap look, which
waits while automatic runs are paused.

If a problem comes back, its card reopens and says which fix it came back from.
If it comes back twice, brAIn suggests a maintenance interval instead of fixing
it a third time. "Could not check" is shown as exactly that, never as success.
`,
  },
  {
    id: "to-do",
    group: "Deciding",
    title: "To Do",
    body: `
# To Do

The queue on Needs you is a list of **decisions** waiting on you. **To Do**, under
it, is the **work** you have already decided about, and it exists because the
commonest honest answer to a finding is neither "fixed" nor "wrong" — it is *yes,
that is real, and I will do it*.

Press **Add to To Do** on a card and it moves: the card goes, the key is settled so
nothing re-raises it while it waits, and an item appears on To Do carrying the
text, the evidence, the suggested fix, the entity and who found it. The card it
came from no longer exists, which is why every word of it is copied rather than
referenced. An assessed update's **Add to To Do** works the same way.

Each item has one press, **Done** — it is sorted. **This** is the moment the memory
line gets written, in the same words **Done** on the card would have used, and the
ledger entry is upgraded from "accepted" to "fixed". The box asks what you did,
optionally, and that goes into memory with it.

Beside it is **Delete** — take it off the list and write nothing anywhere: no
memory line, no answer. For an item that came from a finding this **releases the
suppression**, so if brAIn sees the problem again it comes back; if it really is
over, nothing does. Use it for the ones that turned out to be nothing.

Its **⋯** holds the other two:

- **Snooze** — off the list for a week; it comes back by itself.
- **Ignore** — you are not going to do it, and you don't want to hear about it
  again: brAIn records that and won't raise that report again.

Each hands back an **Undo** on the toast, and so does Add to To Do. Finished items
are in History › **Done**, with **Restore** to put one back; that does not take the
memory line with it — that was written when you said it was done, and once a
consolidation has filed it, editing the document is the only honest correction.

Some items close without you. When the house check that raised one looks twice in
a row, hours apart, and finds it put right, brAIn moves the item to History ›
**Done**, where it says brAIn closed it and why. **Undo** puts it back, and brAIn
leaves that one to you from then on, unless the check reports it again. A device
has to be there and heard from: one that is offline, or gone from Home Assistant,
is not a repair, and neither is a check that could not look. If the trouble returns
within two weeks the item comes back to To Do and says so. Some items always wait
for you: whatever you typed yourself, safety warnings, and reports that need a
longer look at the house, such as a room that heats slowly.

An item that says a device had gone quiet changes once the device has been
reporting again for half an hour without a break: it says the device has been working again and since when, and **Clear**
takes it off. brAIn marks it and does not close it on the first sign of life,
because a dying battery can come back for a minute; if the device goes quiet again,
the item asks for the job again. A battery that still reads low keeps its item even
when the remote it is in works. An item about several devices says which of them
are back.

Two items become one when they ask for the same job and everything one is about, the
other is about too, and never one you typed. A new battery and a firmware update for
one device stay two. The item keeps every report it holds: open it to read them, and
select **Make it its own item** to take one back out. An item about an automation
that nothing can start names the device to look at and its room.

And you can **add your own**, in the **Add to To Do…** box or through
\`brain.add_todo\`. A list that only holds what brAIn noticed is a queue of brAIn's
opinions rather than a list of what needs doing.
`,
  },
  {
    id: "it-checks-the-house-without-spending-a-token",
    group: "Deciding",
    title: "It checks the house without spending a token",
    body: `
# It checks the house without spending a token

Not every problem needs a model to find. brAIn runs a set of **house
checks** on a schedule (every \`checks_interval_hours\`, six by default) and on
**Recheck** in the ⋯ beside the status line on Needs you: they read Home Assistant directly —
the registries, the states, your \`automations.yaml\`, the traces Home
Assistant keeps, a week of statistics, the dashboards, and the Supervisor's
own view of backups, add-ons and the disk — and file what they find as
ordinary findings under a "check" label, with no Claude run at all.

- **Automations** naming an entity that no longer exists, or a device, area, floor
  or label that does not (a deleted room leaves its steps acting on nothing, without
  a word), or calling a service
  that is not registered (the old phone's \`notify.mobile_app_*\`, with the
  replacement named); whose last run failed; that trigger but never get past
  their condition; that keep being skipped on \`mode: single\`; that have never
  fired, or were switched off and forgotten; that are copies of each other; or
  that use a blueprint that is missing.
- **Devices** unavailable for more than a day (one row per device, not per
  entity), with the day they went away or, when nothing recorded it, "for at
  least" so many days. A reading that only has a value while its device works,
  such as a vacuum's cleaning time, is not reported between runs. Calculated
  readings that go blank together are one row, and none when going blank and
  coming back is their usual week. Batteries low, or gone quiet — a dead device stops reporting its
  own battery, which a threshold never notices; impossible readings; sensors
  frozen on one value for a week; entities left behind by a removed
  integration. The battery type is named when Home Assistant knows it, for
  example from the Battery Notes integration.
  Batteries you charge — phones and tablets from the companion app, robot
  vacuums and mowers, electric cars, home batteries, UPSs, anything that
  reports charging — are not reported as needing replacement.
- **An automation whose trigger has died** — the failure with no symptom at
  all: the automation is switched on, nothing errors, no trace is written,
  and it can never fire again, because the entity in its trigger has been
  unavailable for days.
- **Radios**: Z-Wave nodes the controller has marked dead (a mesh problem
  with a mesh fix, so it is reported instead of the plain "unavailable" row,
  not beside it), and Zigbee devices that have stopped checking in — ZHA's
  own \`last_seen\`, because a sleepy sensor is "available" between check-ins
  and availability alone says nothing about it. Each is listed once, with the
  day it was last heard and its battery type when that is known, and Morph dims
  its readings and says how old they are.
- **The registry**: entities still named after their hardware (a name like
  \`0x00158d0001abcdef Temperature\` is unfindable in a picker and unsayable
  to Assist); devices in no area, which "turn off the kitchen" and every
  area card cannot see; helpers nothing refers to; device rows with no
  entities behind them.
- **A device you just added** that has no room yet, or still goes by its hardware
  id, is one card of its own within a day. **Go ahead** suggests a name and a room as
  a table you review, and what you apply can be undone for thirty days. Each device
  is asked about once. Several added at once, such as a hub and its bulbs, get no
  card each.
- **The machine underneath**: no backup of Home Assistant, or none in a week
  (one that holds only an add-on does not count); an add-on in an error state,
  or set to start on boot and stopped, unless it is made to run once; a disk
  nearly full; a recorder database that has outgrown its headroom; and a folder
  of brAIn's own files that is over 2 GB, or that grew by a gigabyte in a week
  (the card says what is kept there, and whether you can clear it, it is yours to
  decide about, or brAIn needs it);
  and an app that BRUH Task Manager, if you have it, says is running away. brAIn
  names that app and never restarts it.
  A regular job of brAIn's own that stopped coming is here too:
  see It says when it is not working.
  Updates are not a check: each one brAIn has read the release notes for is a
  card of its own under Needs you.
- **Dashboards** showing entities that no longer exist.
- **Old statistics**, looked for once a month: long-term history Home Assistant
  still keeps for ten or more entities it no longer has, and Energy dashboard
  meters whose history has a jump no house could make. One card says how many of
  each. Its button deletes the old history and takes the jumps out, after you have
  read the plan; a second button also takes the history of disabled entities, when
  there are removed ones to clean up. Deleted history does not come back, so this
  plan always waits for **Apply**, under **No limits** too.
- **Forecasts**: a battery running down, from the slope of its last sixty
  days, three weeks before it is flat.
- **Access**: a lock or alarm panel exposed to Alexa or Google through Home
  Assistant Cloud; an add-on whose protection mode has been switched off; recent
  failed logins that got an address banned; and a terminal session still acting
  without asking after ⚙ › Permissions was set back to **Ask first** (choosing
  **Act** is your choice and files nothing). Once a week brAIn also
  writes one sentence about who and what can reach the house, shown in
  ⚙ → Diagnostics.

A new check runs **where nobody can see it first**. Its rows go to a separate
store for a fortnight and reach no tab, no badge, no notification and no to-do
list, so what can be measured is whether anything else in the house agreed with
it before it is ever put in front of you. No check is on trial now.

- **A reading well outside what your house normally does at this hour** —
  see below.
- **A freezer or a fridge that is no longer cold.** One that has been far above
  its usual range for 45 minutes files a critical card and one notification,
  quiet hours or not, whatever else you have muted or answered about that
  sensor. Its own defrosting is shorter than that and says nothing. It tells you
  again only if it gets a good deal warmer, and clears when it is properly cold
  again: the card says at what temperature. One that swings round its limit stays
  one card.
- **A 3D print nothing is watching**: the printer is printing and its own failure
  detection has had no usable picture for ten minutes. The card goes when the
  picture is back, or at the first house check after the print ends. A print
  paused overnight is one line in the morning brief instead.
- **An automation you keep undoing.** A rule did something and somebody put
  it straight back. Nothing else can see it — the automation ran, nothing
  errored, and the light is off — and it is the clearest signal a house
  gives about a rule being wrong for it. Two shapes count: three times in a
  day, **measured against how often that rule actually ran** (three undos of
  something that ran three hundred times is you having an unusual Tuesday,
  not a broken rule; one press or scene that puts a whole room back is one
  time), and the slower one — putting the same thing back once
  a day for weeks, which never reaches three in any single day and so is
  invisible to a daily count.

  When there is a pattern in **when** you override it, the finding says so,
  because that is the condition the automation is missing: *"almost always
  between 08:00 and 09:00 and only on weekdays"* is something you can write
  a condition around. When there isn't one, it says nothing rather than
  reading a shape into a coincidence.

- **Two automations undoing each other.** Both ran, neither failed, and the
  light is in whichever state the later trigger happened to leave it — so
  the result is different from one day to the next depending on the order
  two triggers fired in, which is not something anybody designed. No trace
  shows it, because nothing went wrong in either run. A pair that always
  goes the same way round — motion turns a light on, "no motion for two
  minutes" turns it off — is two rules working together and is never
  reported; it takes the pair undoing each other in both directions, or two
  rules answering the same moment within a few seconds of each other.

## Something looks at it before you do

A check is one rule reading one instant, and that is the whole of why some
of its findings are not real: it cannot go and look. A sensor that has not
moved in a week is stuck, or it is a contact on a cupboard nobody opens. A
temperature of 220°C is impossible for a room and ordinary for a 3D
printer. A number far outside its own normal is a fault, or it is the
heating season starting.

So a finding is not a card yet. Once it has been filed, **brAIn looks at
it**: a quick first look, and where that one is not sure, a run that reads
the entity's history, what else is in that area and what brAIn has already
been told about your house. It decides whether the finding is worth putting
in front of you. What it keeps lands on **Needs you** carrying the reason, in
one line: *brAIn checked — its own month of statistics really does drift
upward, and no other freezer here does.* What it holds back goes to
**History › Set aside by brAIn**, where each row gives the reason and
**Restore** puts it back.

When one of your automations is the reason for a card, because it does not cover
what happened, the card says what to do now in one line and offers the smallest
change to that automation. Nothing changes until you select **Fix** and approve
what it shows. Where brAIn has no change to offer, the card says why.

When brAIn finds that nothing is wrong because that is normal for the thing, it
sets the next report like it aside too, for up to 30 days. It looks again when
the report gets worse, lasts much longer than before, or what made it normal
changes. Safety, food, water, heat, doors and locks are always looked at.

**Everything goes through it, whoever raised it.** The house checks, the
findings an insight run mentions, what a study session turned up, what the
fixer noticed while it was in there, and the rows a "Check again" press
finds. Those last four each came out of a Claude run that had read your
house — and that run was asked to write a report, or to study a topic, or
to make a repair. Nothing anywhere asked it whether what it noticed in
passing was worth your evening, and that is the only question being asked
here.

The look runs every ten minutes, or straight away for something urgent. When
nothing urgent is waiting it may run less often (see **The budget**
above), and an ordinary reading that a house check finds outside its usual range is
looked at once it has stayed outside for twenty minutes. A finding still waiting after fifteen minutes is
shown anyway, marked **Unchecked**, and the next look still judges it.

**The Fix line is written by that look.** Every rule writes one
sentence for every row of its kind — *check its power and its connection, then
reload its integration* — and that is what the card showed. A look that has read
the device, its integration and its area writes what to do about **this** one
instead; where it writes nothing, the rule's own sentence stays. A conversation
can do the same: when you press **Ask** and Claude works out what to do,
it offers that as an option beside the endings, and pressing it puts the
sentence on the card while the finding stays open.

**Ignore all like this**, a tick box under **Ignore**, is the press for a rule
that is wrong about your house.
It is not offered on the Resident's own cards or on safety cards: the Resident is
not one rule but a judgement about each thing it looked at, and what you mean on
one of its cards is **Ignore**, with the reason.
**⚙ › Diagnostics › How right it's been** says how right each rule has been, once
you have answered three of its cards, and one you marked wrong more often than
right has the same **Ignore** there. It takes the rule's open cards off the list
and files nothing from it again — nothing goes into memory, because this is about
the rule and not the house. The two rules about devices dropping off Wi-Fi and
devices gone silent on Z-Wave or Zigbee are separate, so ignoring one leaves the
other on, and both still report a lock, an alarm, a leak, smoke or gas detector and
anything on your protected list. An ignored rule is listed there with since when, who
ignored it, how many reports it has held back and what you said. When one has been
holding reports back for two months and you never said why, brAIn asks once whether
you want to hear about things like it again, one question at a time, showing what it
is holding back now. **Tell me again** starts it, and **Keep it quiet** keeps it
ignored and it is not asked again. The question follows the readings while it waits,
and closes by itself when nothing it asked about is left. A rule you have mostly
marked wrong is not offered back. To start it again, press **Restore** on it there, or on
**Everything like this** in **History › You ignored**. Nothing comes back until the
rule reports it again on its next pass. A rule you keep marking wrong also goes
quiet by itself: it is listed there under **Quiet rules**, and **Let it report**
lifts the hold.

**Leave this one out** is for one device on a card that lists several, such as
"3 devices are off the network". **Show all** on the card lists them, each with
its own press, and the title, the count and the text then leave that device out
and say "1 left out". It covers this card and this outage only: once the device
answers again it is watched as before, so the next time it stops it is listed
again, and any other problem with it is still reported. The overnight check and
the morning brief leave that outage out as well. One that keeps dropping off is listed again if it goes for good, or once it has held for three days and
then starts again. When brAIn cannot tell that it is still the same outage, for
instance after a Home Assistant restart it has no history across, it lists the
device again rather than keep quiet about a new fault. **Bring back** is beside its name on the card, and, when
every device was left out and there is no card, under **Memory › Knowledge ›
Not watched**. A lock, an alarm, a leak, smoke or gas detector and anything on
your protected list cannot be left out, nor can a device with any one of those
on it.

A held finding is **held, not deleted**. The row stays, which is what stops
the next pass filing the same thing again every six hours, and it clears
itself exactly as an open one does when the check stops reporting it.

The rule under all of it: **the look can only hold something back by saying
so.** If the look fails, answers something unreadable or skips a row, the
finding is on the list, marked **Unchecked**. The same goes when brAIn cannot
look at all — it is not signed in, automatic runs are paused, the usage
budget is spent. "I could not look" and "it is not real" are different
claims, and only the second may keep a problem off your screen.

One look covers up to thirty things, and when more than that are waiting the
rest go to the front of the next one.

A check's finding clears itself when the check stops finding it — the device
came back, the battery was changed — and it is simply removed, so it can be
raised again if the problem returns. What a person ends stays ended, exactly
as before. And every ending counts towards **How right it's been**: **Done** and
**Add to To Do** say the report was right, **Ignore** says it was not.

Findings reach you outside the panel too. The integration exposes an
**Open findings** sensor (how much is waiting on you, the same number as the
badge, with how many of each kind, the severity split and the texts as
attributes) and fires a **\`brain_finding\` event** for each new one, so an
automation can react the moment brAIn files something. And if you choose a
phone in ⚙ › Notifications (the \`findings_notify_service\` option), findings
reach it in one of three ways.

A finding that is **\`critical\` and urgent** — a leak, a freeze, a hub that has
stopped answering — is pushed straight away, quiet hours or not, and then
**asked again**: an hour later, four hours later and twelve hours later, three
reminders and then it stops. Each one says which repeat it is and how long the
problem has been open, and the last one says brAIn will not ask again. Any
answer ends them — "Done", "Ignore", "Snooze", "Add to To Do", or the check
simply stopping reporting it. A restart does not end them: it picks the ladder up
where it left off rather than starting it over. A reminder that could not be sent
is not one of the three: brAIn tries it again after a quarter of an hour, and then
once an hour, until it gets through or you answer. An urgent alert that did not
arrive is also put in Home Assistant's own notifications. A freezer or fridge that has
warmed up is pushed the same way but not repeated: you hear again only if it gets
a good deal warmer.

A finding at or above \`findings_notify_min_severity\` (default \`critical\`) that
is **not** in that class is pushed **once**, held through quiet hours unless its
check says it cannot wait.

Everything below the floor is **quiet**: no message, and nothing lost — it is
on Needs you and in Home Assistant's Repairs, and it counts towards
\`binary_sensor.brain_needs_you\`.

**Your own sentence.** ⚙ → Notifications → **Anything to add** takes one
sentence in your own words, for example "wake me for water, smoke, the freezer or
the front door at night; batteries can wait for Saturday". Before brAIn sends
anything in the middle tier (above your floor, not an emergency), it reads that
sentence, the time, your quiet hours and what it sent you in the last day. Then it
decides one of four things:

- send it now;
- hold it until a later time, at most a day and a half ahead;
- put it in the next morning's list, at the end of your quiet hours or when the
  house usually gets up;
- leave it on Needs you.

It also writes the message: a short title and a line you can act on from the lock
screen. What it cannot do:

- anything escalating (a leak, smoke, a freeze, a hub that stopped answering)
  never goes through it at all, and is sent exactly as above;
- a critical finding is never left off your phone;
- a message may only name the device it is about;
- if brAIn cannot ask Claude (no sign-in, automatic runs paused, the usage budget
  spent, or an answer it cannot read), the finding is sent exactly as it was
  before this existed. ⚙ → Diagnostics shows how often it stood down, and why.

**Who hears what.** ⚙ → Notifications → **By kind** is a short table: **Safety**,
**Chores**, **Kids** and **Everything else**. Each kind can go to its own phones, have
its own sound and keep its own quiet hours. A kind you leave alone uses the phone and
the quiet hours above it, so nothing changes until you change it.

- **Safety** always goes to the phone chosen above, and to any others you tick. It can
  be made loud even on a silent phone (an iPhone asks you to allow critical alerts for
  the Home Assistant app first). Loud is then the sound of every safety alert, also one
  that waited for the end of the quiet hours; only brAIn's answer to a reply you typed
  keeps the phone's own sound. Urgent ones have no quiet hours, and no safety message can
  be made silent.
- **Chores** is washing that has finished or a tank that needs emptying. **Kids** is
  only for your own automations. The morning brief and everything brAIn finds that is
  not one of the other kinds are **Everything else**. The brief still comes when the
  house wakes up, whatever hours that kind keeps.
- **What may notify you** still decides which of brAIn's own findings are sent at all.
- The sound works on phones with the Home Assistant app. Other notifiers get the
  message as they always did.

**Your automations can use the same table.** The action **brAIn: Send a message**
(\`brain.notify\`) takes a kind instead of a phone, so when somebody gets a new phone you
change it in one place:

\`\`\`yaml
action: brain.notify
data:
  kind: chores        # safety, chores, kids, or info for everything else
  title: Laundry
  message: The washing machine has finished
\`\`\`

Home Assistant sends it itself, so it works while brAIn is stopped. In that kind's
quiet hours the message waits, and brAIn sends it when they end; a safety message never
waits.
If no phone takes it, it appears in Home Assistant's own notifications. An automation
that names a phone keeps working as it did: brAIn does not rewrite it.

**A message your phone never got.** Home Assistant can take a message that the
phone maker's push service then refuses, because the app was removed or signed out
or too many were sent that day, and it says so only in its own log. brAIn reads that
log after each message, so a refused one counts as **did not arrive**, with the reason.
Ask brAIn "did my phone get the freezer alert?" to hear it. After three in a row
Today and Home Assistant's own notifications say that alerts are not reaching that
phone, and list what it missed.

**What brAIn learns from your swipes.** Every notification is recorded with what
happened to it: a button pressed, swiped away (Android reports this; iPhone does
not), or left alone. Once a week, if nearly every notification about one device or
one check was dismissed or swiped away unanswered (at least 8 of 10, over at least
eight), brAIn asks on Needs you whether those should wait for the morning
list. Yes adds a line to your sentence, listed under the box in ⚙ with a Remove.
No is remembered. Critical and safety alerts are never counted, and nothing
changes until you answer.

**Saying it out loud.** ⚙ → Notifications → **Say urgent problems aloud** is off by
default. When it is on, a serious, urgent problem from one of brAIn's own house
checks is announced on the voice satellite in the room where motion was just seen,
as well as sent to your phone. **What may notify you** decides too: at **Urgent only**
nothing is said aloud, because those alerts ring your phone, so choose *Serious
problems too* or a wider level. The switch says what will be spoken at the level you
chose. It never speaks to an empty house, during quiet
hours, for something already escalating on your phone, in words that name a
person, or through a speaker on your protected list. It needs a Home Assistant
version with \`assist_satellite.announce\`. Answer it on your phone. An answer you
asked for, that took a while, is said on the satellite you asked whether or not
this is on.

**Only "Ignore" is for ever.** **Done**, on something you fixed or on a change brAIn
made, and finishing a to-do made from a finding stop it being raised for as
long as it stays fixed: a house check's problem is raised again if the check finds
it again (the card says how long it stayed away), and anything else after ninety
days. Three minutes after brAIn makes a fix it runs the check that found the
problem again, and if the problem is still there the card comes back saying the
fix did not hold rather than sitting under **fixed**.

On the companion app a message about one finding carries buttons to answer it,
and tapping the message opens brAIn's own panel rather than Home Assistant's
front page. ⚙ → Diagnostics says what is currently being escalated and when the
next reminder is due. The whole tab is also scriptable as \`brain findings\`
(list / fix / apply / cancel / undo / done / wrong / ack / snooze) from the
terminal.

Between \`notify_quiet_start\` and \`notify_quiet_end\` (22 to 7 by default, in
your home's own timezone) only the **urgent** ones get through: a device that
has gone offline, an add-on that has stopped, a disk about to fill, a reading
that is impossible. Everything else is **held**, not dropped, and arrives as a
single message when the quiet ends. Urgency is not severity — a \`critical\`
battery forecast is three weeks away and a \`warning\` about a boiler that has
stopped answering is now — so it is a property of the check that raised the
row, not of the row's wording. While your alarm is armed for the night (home or
night, in the evening, with somebody home) the quiet hours are already on, or
still on, until it is disarmed: they start early or end late, never the other way
round. Anything you fixed, dismissed or snoozed overnight
is dropped from the queue rather than announced: being told at seven about a
problem that went away at four is how these messages stop meaning anything. If the
message cannot be sent, it is kept and tried again.
Set both to the same value (or leave both empty) to notify at any hour.
`,
  },
  {
    id: "replying-from-your-phone",
    group: "Deciding",
    title: "Replying from your phone",
    body: `
# Replying from your phone

The **Reply** button on a notification does more than ask a question now. "It's always like that in winter" ignores the report and stops it until spring; "remind me tomorrow" snoozes it; "I already replaced it" marks it fixed; anything else is a question, and brAIn answers it. When a reply ends a report you get one line back — for example **"Got it — brAIn will stop flagging it until March."** — with an **Undo** button that puts everything back for five minutes.
`,
  },
  {
    id: "corrections-that-know-how-far-they-reach",
    group: "Deciding",
    title: "Corrections that know how far they reach",
    body: `
# Corrections that know how far they reach

When you say a report is not a problem and give a reason, brAIn works out how far you meant it and for how long:

- just this rule on this device (the usual case), or anything about this device;
- this rule for every device in the same room, or everywhere — **these are asked as a question on Needs you first**, and nothing changes until you say Yes;
- until a date, until a month, until a season is over, or for good.
- "Stop reminding me" about frost lasts until the cold season is over, unless you
  say **never** or **for good**. The reply says until when.

A correction never covers a smoke, gas, carbon-monoxide or leak sensor, a lock, an alarm panel, anything on your protected list, or the freeze check — even if one is added to that room later. Undo on the report, or **Restore** on it in History › You ignored, takes back everything the correction wrote.
`,
  },
  {
    id: "findings-in-home-assistants-repairs",
    group: "Deciding",
    title: "Findings in Home Assistant's Repairs",
    body: `
# Findings in Home Assistant's Repairs

Every finding that is a decision waiting on you also appears under
**Settings → System → Repairs**, so you do not have to open the panel to
answer one. The entry carries the finding's own text, what brAIn measured,
what to do and, where a few words can say it, how brAIn knows, and opening it
offers the same answers a card on Needs you does — **Add to To Do**, **Done**,
**Ignore** (with an optional reason, which brAIn records as a correction),
**Snooze** (for a day), and **Yes** to a question — whichever of those fit that
finding. Answering here is
answering on the card: it is the same ending, written the same way, so brAIn
learns the same thing either way.

Every entry also offers **Dismiss**, and a phone
notification about one finding carries a **Dismiss** button. Both are the
panel's own Dismiss: the card leaves brAIn's list and nothing is recorded
(no memory line, no rule), so a problem comes back only if brAIn sees it
again, and a question is not asked again. That is the answer for the transient ones, such as a device that went
offline for a minute. On a phone it is always one of the first three
buttons, because Android shows only three; Snooze moves after it when there
is no room.

What does **not** appear there: findings marked \`info\` (there is nothing to
do about them), a finding brAIn is already running a fix for, and one it
has already fixed and is waiting for you to read — that one's only honest
answer is **Done**, which belongs on the card. At most 25 are shown at once,
urgent ones first and then the oldest, so a busy week cannot fill the page.
`,
  },
  {
    id: "why-didnt-brain-tell-me",
    group: "Deciding",
    title: "Why didn't brAIn tell me?",
    body: `
# Why didn't brAIn tell me?

brAIn keeps a short record of every time it decided not to say something, and the reason: a check that went quiet because too many things looked wrong at once, a report you had already answered, a correction you gave, a rule you muted, a message held for quiet hours or left on the list because it could wait, a run the usage budget would not pay for, or a first look that judged it not worth your attention. Ask "why didn't you tell me…" in the chat or on Morph's Ask line and brAIn answers from that record. If there is no record, it says so — that means brAIn may never have seen it, which is a different answer from choosing to stay quiet.

If you muted a reading for being unusual, brAIn does not look into the same
reading again or ask you about it, and the record gives your mute as the reason.
A different fault on that device is still reported, and so is anything
dangerous. When a reading was let go as close enough to its usual, the record
says what it was compared with, in numbers.
`,
  },
  {
    id: "answering-without-opening-anything",
    group: "Deciding",
    title: "Answering without opening anything",
    body: `
# Answering without opening anything

Two places show brAIn's work list, and both of them can end an item.

**brAIn to-do** (\`todo.brain_to_do\`, or \`todo.brain_system_brain\` on an
older install) is Home Assistant's own To-do panel and mobile app, showing To
Do: the findings you have accepted and anything you added yourself. A finding
brAIn is still asking about is not on it — that is a decision, and it lives in
the panel's queue and on the Repairs page until you add it to To Do.
Completing an item is **Done** on To Do, which is the moment the memory
line is written, and deleting one is taking it off the list undone, which lets
brAIn report the problem again.

You **can** add an item now, and until 1.53.0 you could not. The old refusal was
right about what the list then was — an item created against a derived view of
the findings store would have had nothing behind it and would have vanished on
the next refresh — and there is a real store behind it now, so what you add is
still there on the next poll. \`brain.add_todo\` does the same thing from an
automation. There are still no due dates: a forecast's date lives in the prose
of its detail ("about 9 days left"), and a date parsed out of a sentence is a
guess with a calendar entry attached to it.

The list needs Home Assistant 2023.11 or newer (the To-do panel's own floor).
On anything older it is simply absent.

**Notifications get buttons** — **Add to To Do**, **Ignore**, **Dismiss**, **Snooze** —
when two things are true: the notify service is the Home Assistant companion
app (\`notify.mobile_app_*\`), and the message is about exactly one finding.
Every other notifier means something different by the payload the buttons ride
in, or nothing at all, and a guess there is how a working notification stops
arriving; and a digest about three problems could not say which one a button
answered. In both cases the message is the one you were already getting.
Snooze from a notification gives the same quiet as Snooze on Needs you — a day
for something serious, three days or a week otherwise; Snooze on the Repairs page
is always one day.

The last button, **Reply**, opens a text box on the phone — the companion
app's own reply field — and what you type goes to the Resident with the
finding it was typed under. It looks (reading tools only; a reply cannot
change the house) and its answer arrives as the next notification about the
same finding, with the same buttons, so **"why does this matter?"** and *"it
was like that last winter too"* work from a lock screen and the exchange can
go on. Nothing about a reply settles anything: only the other buttons do, and
they are on the message the answer arrives in. A reply
brAIn could not look into still gets an answer saying so, because a reply
that vanished into silence is worse than one that says it could not look.

Either way the answer reaches the add-on through a small file on
\`/config/.brain/\`, not over the network — brAIn's panel port is deliberately
not published — so if the add-on is stopped when you tick something off, the
answer waits for it rather than being lost.
`,
  },
  {
    id: "answering-on-a-home-assistant-dashboard",
    group: "Deciding",
    title: "Answering on a Home Assistant dashboard",
    body: `
# Answering on a Home Assistant dashboard

Put a **Morph · brAIn's cases** card on any Home Assistant dashboard (see
Morph cards) and brAIn's list is there too. It keeps no list
of its own, so a card answered there is answered everywhere — on Needs you, in
Repairs and on your phone — within a second or two.

**A card is a conversation.** Under each one is a reply line, and what you
type is read against the card you typed it under:

| You type | What happens |
|---|---|
| **yes** / **do it** | the card's own first answer: a fix brAIn could make is worked out and shown to you (nothing changes until you Apply it), a waiting plan is applied, something that needs your hands goes on To Do, a question is confirmed |
| **yes, but call it Sump Pump Current** | the same, with your words as the change brAIn works out |
| **no, it's mains-powered** | Ignore, with your reason — brAIn learns from it and does not raise it again |
| **later** / **ask me next week** | snoozed until then |
| **I replaced it** / **done** | Done; the check that found it looks again on its next pass |
| **which sensor is that?** | answered under the card, by a run that can read the house and change nothing |

Your words and brAIn's answers stay on the card. If brAIn cannot tell what
you meant, it asks rather than guessing; if it cannot reach Claude at that
moment, **yes**, **no**, **done**, **later**, **to do** and **doesn't apply** still work.
The buttons are the ones the card has in Needs you, in the same words, and
To Do uses each card's own sentence for what needs doing
("Replace the battery in the hallway motion sensor.").

**Morph's Ask line** reads what kind of sentence it was given — a rule
is drafted and offered, a fact remembered, a **why** answered — and a change
to the dashboard ("move the kitchen above the dining room") or to Morph
itself is Morph's own to make. brAIn never guesses between a change to the
house ("make the kitchen warmer" is the thermostat) and a change to the page
("make the kitchen warmer-looking"). A conversation started there is a
conversation in brAIn's Ask tab too, and can be carried on in either.

A layout change Morph suggests is asked on the Morph page itself, and so is
the repair of a card a phone draws badly. Its other suggestions arrive as
cards like any other; **Ignore all like this** on one mutes them.

Everything crosses as files under \`/config/.brain/morph/\` (\`feed.json\`,
\`cases.json\`, \`asks/\`, \`answers/\`) and the same request folder the To-do app
uses, so nothing about brAIn is published on the network for it.
`,
  },
  {
    id: "everything-it-does-can-be-undone",
    group: "Deciding",
    title: "Everything it does can be undone",
    body: `
# Everything it does can be undone

Before Claude writes to any file under \`/config\`, brAIn snapshots the previous
contents, and once more what Claude left there. \`brain undo\` lists what changed and
puts any of it back — one edit, or everything from today: the whole file, as it was
just before that edit. The panel's **Undo** uses the second copy to keep what you
saved since. \`secrets.yaml\` is never snapshotted.

That covers Claude's edits, and not a file a shell command changed: that has no
snapshot. The service calls an **Apply** made are set back
with **Restore** under its card's **⋯**, which reads each device again afterwards
(see What Fix and Apply change, and how to put it back).
For the house as a whole, use Home Assistant's own backups: they're
whole-system and restorable, and brAIn deliberately does not duplicate them
(see What it will not do).
`,
  },
  {
    id: "it-explains-your-house-to-you",
    group: "Asking",
    title: "It explains your house to you",
    body: `
# It explains your house to you

The **Insights** dashboard is a set of cards, each one a small piece of analysis with
a real interactive visualisation — not a paragraph of text with a number in it.

There are **no default cards**, deliberately. A generic "Energy" card about a home
brAIn has never looked at says nothing useful and costs tokens every time it runs.
Instead the first run studies **your** house — how it's named, when it's occupied, what
it uses, how its devices behave — and proposes cards grounded in what it found, each
with a one-line reason.

- **Ask for a report.** Press **+ New insight** and say what to analyse: "why is the
  upstairs cold in the morning", "which of my devices are costing the most", "did
  anyone open the back door while we were out". Or ask it in **Ask** and press
  **Save as report** under the answer. A card made from an answer runs once; to have
  it every week, press **⋯ › Edit** on it and **Make it recurring**.
  A question that has nothing to do with your house makes no card: it is answered in
  Ask.
- **A card can suggest an automation.** When a card points at an automation your
  house is missing, brAIn drafts it, replays it against your recorder and offers it
  on **Needs you**. It counts as an automatic run (sign-in, automatic insights on,
  budget left) and is limited to two per card and four a day. A suggestion that was
  not offered is under **⋯ › Edit** on the card as **Make this an automation**, which
  puts it in the chat's message box for you to finish and send.
- **Put them on your dashboard.** **⋯ › Share** adds a card to a dashboard you pick,
  so an insight can live next to everything else. Where brAIn cannot write to the
  dashboard, it gives you the YAML to paste.
- **Feedback that sticks.** Press **⋯ › Edit** and tell a card what to do differently
  — "ignore the guest room", "show costs in dollars" — and every later run obeys.
- **Schedules you control.** Per-card, either an interval or fixed times of day.
`,
  },
  {
    id: "asking-brain-things",
    group: "Asking",
    title: "Asking brAIn things",
    body: `
# Asking brAIn things

Ask in the **Ask** tab, in your own words. It answers there, and it can do the work too.

The **Ask or tell the house** line on the Morph dashboard takes one
sentence and decides what kind it is first: "turn the hall light on when the door opens after
dark" becomes a suggestion waiting on Needs you, "the garage freezer is off in winter" is kept
in memory, "learn about the boiler" sends brAIn studying, "make the kitchen bigger" changes the
page, and "why did the porch light come on at 3 a.m.?" is answered in words, with what brAIn
read to work it out. One sentence can do two of these at once.
`,
  },
  {
    id: "it-answers-when-you-talk-to-it",
    group: "Asking",
    title: "It answers when you talk to it",
    body: `
# It answers when you talk to it

brAIn registers as a **conversation agent**, so you can pick it in Settings → Voice
Assistants and talk to it from any Assist pipeline, satellite or the app.

- **Fast.** A pool of pre-warmed Claude workers answers in a few seconds rather than
  cold-starting a CLI per request, and an area→entity map is baked into the prompt so
  most commands skip lookup turns entirely.
- **It knows your house.** The same memory, spliced into every voice prompt. "Turn on
  the beacon" works if you once told it what the beacon is.
- **It knows the names you use.** Speech-to-text writes down a word it knows, not the
  one you said, so voice is told the names your home already has: the people in Home
  Assistant, your BRUH apps, and the aliases you gave rooms and devices it can see.
  When a name still comes through wrong, correct it once ("no, I said Rowan") and it
  is on the list for next time, with what it was heard as. Corrections need the
  Learning loop on, and each one is in Knowledge, where you can remove it. When
  something depends on a name brAIn had to guess, it says the name back.
- **It follows a conversation.** Follow-up turns resume the same session, and when
  brAIn's answer asks you something ("Which bedroom?") the satellite keeps listening
  for the reply.
- **It says when something will take longer.** After about 20 seconds without an answer
  on a satellite, or 45 in the Assist window, brAIn says it is on it and will tell you
  when it is done, and keeps working on the same request for up to ten minutes. Then
  the satellite you asked says the answer, and listens for your reply if the answer is
  a question. It goes to your phone instead during quiet hours, while the alarm is
  armed (home, night or away), when everybody is out, when that satellite is busy,
  offline or on your protected list, and when you asked in the Assist window: to the
  companion app of the person who asked, if Home Assistant knows whose it is, or else
  where brAIn's other notifications go. With no phone to send it to, it is in Home
  Assistant's notifications. An alarm that has been armed for more than a day while
  you are home, as a camera system often is, does not count. You can ask for
  other things in the meantime, but brAIn works on two of these at a time: a third
  long one is answered while you wait, or brAIn says that it took too long. A script
  or an automation that asks still waits for its answer.
- **It says how far it got.** When a request stops before its answer (it ran out of time,
  Claude broke off, or a usage limit was reached), brAIn says what it had already done,
  what gave an error and what it did not see finish: "I turned off den lamp. I got an
  error when I tried to turn on fountain." It goes by the reply each step got, not by
  what Claude says it did, and when it cannot tell, it says so. A request that was
  done is not a failure because Claude added nothing at the end: you hear what Claude
  had said, or, if it had said nothing, what was done.
- **It says what went wrong.** When Claude cannot answer, brAIn says why: a usage limit
  and when it ends, a sign-in that has run out and how to renew it, or what Claude's
  own service reported.
- **Stopped means stopped.** Closing the Assist window ends a request, unless brAIn has
  already started doing something, which it finishes. A request that was cut off
  is over: the next thing you say is answered on its own. Ask it to go on with the
  first one and it will.
- **It gives the same outside temperature as your dashboard.** An outdoor sensor that is
  working, and that the agent can see, comes first. The weather service is used when
  there is none.
- **It knows which room you are in, and who is talking.** A request from a satellite
  or a voice device carries the room and floor it is in, so "turn off the lights" said
  to the kitchen satellite means the kitchen; a request from a signed-in user carries
  their person, so a preference you state by voice ("I like the bedroom at 19") is
  filed as yours rather than everyone's. An automation's \`extra_system_prompt\`, and
  anything Home Assistant said in the conversation before brAIn was asked — the
  question an \`assist_satellite.start_conversation\` announced, say — reach brAIn too,
  so your "yes" knows what it is a yes to. None of it is sent when there is nothing
  to say, and none of it is mistaken for your words: it rides as a short note in
  front of them.
- **Each agent has its own reach.** Add as many agents as you like (Settings →
  Devices & services → brAIn → **Add service**), and each one chooses **What this
  agent can reach** — on creation, and later under **Configure**:

  | Level | Sees | Can use |
  | --- | --- | --- |
  | **Voice assistant** (new agents) | Only what you expose to Assist | Home Assistant tools only |
  | **Whole house** | Every entity | Home Assistant tools only |
  | **Full admin** | Every entity | Everything the brAIn chat can: shell, file edits, config, the web |

  So the kitchen speaker anybody can talk to stays a voice assistant while the agent
  you use from your own phone is full admin. Somebody signed in to Home Assistant who
  is **not an administrator** — a wall tablet's login, a guest — talking to a
  whole-house or full-admin agent is answered at the voice-assistant level, and the
  agent knows to say so; a satellite or an automation has no user and gets the
  agent's own level, because who may stand near the satellite is the decision the
  level already is. Each agent's **Blocked services** list
  still applies on top, and \`protected_entities\` is refused at every level. Full
  admin can edit your configuration from a misheard sentence — give it only to an
  agent you alone talk to. **No limits** in ⚙ › Permissions lifts all of this for
  what a voice agent does: anybody who can talk to one can then open a lock you
  never exposed.

  A **Voice assistant** agent is limited by **service** as well as by entity: it
  may call a service only on the entities you expose, using that entity's own
  services, plus notifications and the BRUH add-ons' play actions. Anything that
  names no entity, or administers Home Assistant — a restart, an update, a backup,
  a user, brAIn's registry tools — needs an agent set to Whole house or Full admin.
  New agents also start with those administration services ticked under
  **Blocked services**; untick them for an agent you alone use. A scene, script or
  automation is checked by what it contains, and by what the scripts it runs contain:
  running one that reaches a protected entity is refused on every agent, and on a voice agent so is one that reaches an
  entity you have not exposed.

  Each agent is also **told** its level in its instructions: a voice-level agent
  knows an unexposed entity is off-limits and says where to change that rather than
  hunting for another way in; a whole-house agent knows it can reach every entity
  and never asks you to expose one; a full-admin agent knows it can use the shell,
  the \`brain\`/\`ha\` CLIs and edit your configuration without being told how. The
  voice-level limit is also enforced, not just described: templates, the logbook,
  brAIn's own reads (what is normal, why something changed, habits) and the room
  list only reach exposed entities, and house-wide reads (activity, findings, the
  registries) are refused for that agent.
- **It sees what you expose.** Home Assistant's own switch — Settings → Voice
  assistants → **Expose** — decides what voice can see and act on, exactly as it
  does for Assist: an entity you have not exposed is not on the map voice is given,
  cannot be read by it, and cannot be acted on by it, and the refusal says where
  the switch is. That is Home Assistant's default list (lights, switches, covers,
  climate and the rest; never a lock or a script unless you expose one), so a house that has
  never touched the switch gets the same answer Assist gives. An agent set to
  **Whole house** or **Full admin** is not held to it — there is no add-on-wide
  switch any more (\`assist_exposure\` was removed in 2.10); each agent's own level
  decides. While
  the exposure list cannot be read, voice can still name what it was last shown,
  for up to half an hour, and act on none of it. After that it sees nothing rather
  than everything, and the log says so.

- **A backup voice.** An assistant whose text-to-speech runs in a cloud goes silent when
  its credits run out or the connection drops. With a second engine in Home Assistant
  (Piper runs on your own machine), select it in ⚙ › Chat & terminal ›
  **Backup voice**. That assistant's text-to-speech in Home Assistant then becomes
  brAIn's own, which asks the first engine for every reply and lets the second speak
  when the first gives an error, no sound, or no answer for 20 seconds (60 for an
  engine that only hands over whole recordings). There is nothing to switch
  back: the first speaks again as soon as it answers. The language and voice stay as they are, the
  backup speaks with its own default voice, and the page says since when the backup has
  been speaking and why. When neither can speak, Home Assistant logs an error as before. A
  reply whose first engine stops in the middle ends there. **No backup** gives the assistant its own engine
  back, and so does removing brAIn from Home Assistant.
`,
  },
  {
    id: "it-has-a-full-terminal-in-two-shapes",
    group: "Asking",
    title: "It has a full terminal — in two shapes",
    body: `
# It has a full terminal — in two shapes

The **Ask** tab is the real Claude Code CLI, in your browser, running as a
non-root user with your \`/config\` in front of it. Everything above, plus everything a
capable engineer with a shell can do: read logs, edit YAML, write scripts, install
packages, use git, take the long way round a hard problem.

It has two faces, and you switch between them from **⋯ → Switch to terminal / Switch to chat**
on the tab (or ⚙ › **Chat & terminal**). It opens as the terminal until you change it, and
the switch is saved: the Ask tab opens the way you left it next time. Both run the same Claude Code, on the same login, in the
same \`/config\`, with the same permissions — what differs is only how you see it.

**Chat** renders Claude Code's own output as a conversation:

- **Text reflows** to whatever screen you're on. A terminal is a grid of fixed
  columns; at the ~40 columns a phone has, that means sentences broken mid-word. This
  is ordinary text, so it wraps like text.
- **Code blocks keep the grid** — inside their own horizontal scroller, so a
  200-column log line never makes the whole page slide sideways.
- **The working folds into one line per reply.** Every tool call, its result, the
  reasoning and a background task finishing go into one **Worked through N steps**
  line above the answer, closed; open it for each call with a dot that went green
  or red, its arguments and its full result. The line says when a step failed or
  was not permitted, so you can tell without opening it. What never folds away:
  the answer, an approval card, a question card and the endings a discussion
  offers — those are where you decide something.
- **Save as report.** Under a reply's answer, **Save as report** asks the same
  question again as a report card under Insights, so an answer worth keeping outlives
  the conversation it was given in.
- **Commands, both kinds.** Type **/** and you get the commands **your** Claude Code
  actually has — including anything you put in \`/config/.claude/commands\`. Type
  **brain** or **ha** and you get brAIn's own CLI, \`brain memory add\` through
  \`ha reload\`, with the same descriptions and argument hints the dispatchers print.
  ↑/↓ to move, Enter or Tab to pick. Both lists come from the thing that owns them, so
  neither can go stale.
- **Your chats are the list.** On a wide screen it sits beside the conversation;
  on a phone Ask opens on it, a row opens the conversation, and the back button at
  the top of a conversation returns to it. It holds the conversations you started,
  here or in the terminal; picking one replays it and carries on. The list opens on
  the newest 30, and **Show older chats** at its end adds the ones before them.
- **A new chat names itself.** After its first answer a short Haiku run gives it a title
  of a few words. A chat about a card keeps the card's title.
- **Search your chats** in the box over the list: every word you type, anywhere in what
  you wrote or brAIn answered, in the chat and the terminal alike. It reads the newest
  200 conversations kept on your Home Assistant and uses no Claude run. Select a result
  to open that chat.
- **⋯ holds the rest** — **New chat**, **Your chats** (on a phone), **Session details**,
  **What brAIn brings**, **Model**, and **Switch to terminal**. One button floats over the
  terminal, **Chat options**, not a column of them. Nothing on the page hides brAIn's header.
- **A conversation about a card is called by the card.** **Ask** on a card in Needs you
  opens a conversation about it: the card's title is above the box, and pressing it
  takes you back to the card. The card's own verbs sit under it — **Fix**, **Done**,
  **Snooze**, **Ignore** — so agreeing at the end of the conversation is one press.
  An empty chat also offers **Design lighting scenes for a room**, which fills the box
  for you to name the room.
- **Send it a picture.** Press the picture button beside the message box, paste a
  screenshot into the box, or drop a file on the conversation: a blinking relay, an
  error on a screen, a wiring label. A message takes up to 4, with or without words,
  and a tap on one in the conversation shows it whole. Each is redrawn smaller on
  your device before it is sent (1,568 pixels on its long side), which also drops the
  location a phone writes inside a photo. The picture goes to Claude with your
  message. brAIn keeps a copy for the screen for 30 days, out of backups, and
  deleting the conversation deletes it.
- **The chat picks its own model.** Press the model name under the message box (or
  ⋯ → **Model**) and choose — the current conversation carries straight on under the
  new model. Refused while **that** conversation is being answered, because the model
  is an argv flag and applying it is a restart that would lose the answer: stop it,
  or switch to another chat and pick the model there. It's the chat's own setting: insights and voice keep following the
  model on the Configuration tab, so a heavyweight model chosen for one
  conversation never quietly raises what everything else costs. **Default** follows
  the Configuration tab again.
- **Several conversations stay open at once, and switching stops nothing.** Each
  one holds its own Claude Code process, the way a terminal tab does — so picking
  another in the list is instant, and the one you left carries on writing its
  answer into its own transcript. Ask a long question, go and deal with something
  else, come back to it finished. A row says what its own session is doing:
  **answering…** while a reply is being written, **Needs your OK** when it is
  waiting on a permission (and the chat you **are** in says so too, with a button
  that takes you there, because a phone has no room for the list). A row with no
  mark is the ordinary case.
- **Nothing limits how many of those processes run**, until memory runs short or you
  set a number: ⚙ › Chat & terminal › **Conversations kept running at once** takes 1 to
  32, and is **No limit** as shipped. When memory runs short, or a new one goes past your
  number, the idle conversation untouched for longest is closed to make room, with a note
  in its own transcript; your next message there picks the conversation straight up
  again. A conversation that is mid-answer is never the one closed. If every open chat
  is answering at your number, a new one is refused, and it says so with the count and
  the setting.
- **Conversations can be deleted.** Each row's **⋯** holds **Delete**, and the
  toast has an **Undo**. It is gone from the disk about half an hour later. One the chat
  is holding open is closed first — and closing one mid-answer loses what it was
  writing, so it asks.
- **Old conversations are kept.** Claude Code deletes a conversation about 30 days after
  its last message. brAIn keeps the ones you started, up to the newest 600 of those Claude Code has
  deleted, and a message in one of them carries on with its full context. Where Claude Code's own copy is gone and brAIn has
  none, the chat shows what it holds and says that the next message starts fresh.
- **Yours first, and brAIn's one press away.** brAIn runs Claude in \`/config\`
  for voice, automation tasks, filing memory, cards and fixes, so those
  conversations live beside yours. The list opens on **your chats**; the pills
  under its heading — **Chats**, **Voice**, **Automation**, **Cards**… each with
  how many there are — switch it to one kind of run at a time, and brAIn
  remembers which you picked. Only kinds that have actually run on your house get
  a pill. A card or fix run opens as a record: exactly what brAIn sent to Claude
  about your house, every tool call it made, and what came back — read-only,
  because those runs happened under the analyst's (or the fixer's) rules. Each row's time is when something last
  **happened in** the conversation — opening one just to look at it doesn't bump it
  to the top.
- **The input is a real text box**, so dictation, autocorrect and selection behave.
- **Talk instead of typing.** Tap the microphone in the box, speak, and tap it again:
  the words are written into the box for you to edit and send. Home Assistant's own
  voice assistant turns the speech into words, so it needs a speech-to-text engine
  chosen in Home Assistant's **Settings › Voice assistants**; the recording goes to Home
  Assistant and is not kept. One recording is at most 60 seconds. The browser gives a
  microphone only to a page opened over **https**.
- **⏹ stops a running answer**, and **＋ starts a new chat**. The conversation
  survives a page reload, a phone locking, and the add-on restarting; an answer
  being written when brAIn restarts stops there, and the chat says so.
- **A message sent while Claude is answering waits** above the box, with **Edit**
  and **Remove**, and goes as the next turn when the answer ends, also when you
  have moved to another chat.
- **Session details** (under ⋯) shows the model, the project directory, how you're
  being billed, and the conversation's id.
- **The face switch carries the conversation, and it is the only control that does.**
  Switching to the terminal releases the chat's process and the terminal picks the same
  conversation up — a new tmux window if it's already open, otherwise the next time
  you open it; switching back picks up the conversation you handed over, including
  anything you added in the terminal, and never opens a second copy of one already
  live in the chat. Switching to the terminal while Claude is answering ends that
  answer, so it asks first. There is
  deliberately no second "continue in the terminal" button beside a switch that
  already moves you, because two controls for one thing is how you end up unsure
  which one actually moved.
- **Every conversation says what state it is in.** A row in the list is marked only
  while it is answering, waiting for your OK, or held by the terminal. The other
  states are said above the message box once the conversation is open:

  | State | What it means |
  | --- | --- |
  | **In the terminal** | A terminal window holds this conversation. Selecting the row brings that window forward. |
  | **Live** | A Claude Code process is running and idle. Type and it answers. |
  | **Answering…** | It is writing. **Stop** is the control above the composer. |
  | **Needs your OK** | It has asked to use a tool. Answer the card; an unanswered one declines itself. |
  | **(nothing said)** | Paused: no process. Sending a message picks it up with its context. |
  | **Paused to make room** | Memory ran short, or you set a limit (\`chat_max_sessions\`: No limit by default, settable 1–32). This one was the quietest idle one and was put to sleep; sending a message picks it back up. Only an **idle** conversation is ever taken, never one that is answering. |
  | **Context lost** | Claude Code no longer holds this conversation. You can read it; a new message starts fresh from here (**Start fresh**). |
  | **Record** | A card or fix run, kept to be read. It ran under the analyst's or the fixer's rules, so it can never be resumed — **Ask about it** opens a new chat about it instead. |

  A status line above the composer says what sending will do when that is news,
  and offers the one control that fits — **Stop**, **New chat**, **Start fresh**, *Ask
  about it*, or nothing at all while an approval card is the thing to answer. A
  plainly paused conversation shows no line: sending is what resumes it.
  The state is derived in one place and kept in the
  conversation's own metadata, so a reload agrees with what you were just looking at.

Both faces stand in \`/config\`, which is what lets them see each other's
conversations at all: Claude Code files them per working directory. So \`claude
--resume\` in the terminal lists the chats you had in the panel, Ask's list holds
the ones you had in the terminal, and a conversation can move either way without
losing anything.

**Terminal** is ttyd over tmux — a true terminal. Use it for anything that draws its
own screen (a TUI, \`htop\`, an installer), for running shell commands yourself, or
simply because you prefer it.

- **Native Home Assistant access** through the same MCP server the rest of brAIn uses.
- **\`/config/CLAUDE.md\` written for you** at startup, describing your actual
  installation — your areas, add-ons and dashboards, and how much the house
  holds — so a fresh session already knows your house and looks the rest up
  with its tools. It tells Claude to do what you ask
  directly — write the automation, then check and reload it — and to offer
  brAIn's replay (\`brain.intent\`) for a new standing rule when the evidence
  would help.
- **The chat knows the house before you tell it.** Each chat starts with a short
  brief (open cases, health, when the house usually wakes and settles), and every
  message you send brings in the facts brAIn has about what you mentioned, each
  once per conversation. If the panel is busy or down, the chat still works — it
  just starts without the brief.
- **It remembers what you talked about.** A new chat or terminal conversation is
  handed, with its first message, a few lines of each of your other
  conversations from the last day and a half (what you said last and brAIn's
  last answer), read from the transcripts without a Claude run, so "what did we
  talk about this morning in the terminal?" has an answer. Older ones brAIn
  finds with \`search_conversations\`, which also finds what somebody asked by
  voice: who spoke, the device and the room where that is known, what was asked
  and brAIn's last answer. Ask "what did somebody ask in the kitchen last
  night?". Only conversations a person had are read, never brAIn's own
  background runs or a prompt an automation or a script sent to the voice agent,
  and a new conversation is not handed the voice ones. A request from before
  brAIn kept who asked is found only if Home Assistant said which device or room
  it came from. brAIn's cards, tasks and voice are never handed any of them.
  Only the chat and terminal you type into here can search them (and, for an
  administrator, Claude desktop through Home Assistant's MCP Server); voice
  itself, Morph's Ask and phone replies cannot.
  The panel refuses requests for conversations from anything without the
  chat's key, but that is not a wall between Claude runs: every run is the
  same \`claude\` user, and one given an unrestricted shell (a task or phone
  reply with ⚙ › Permissions set to **Act**) can read the conversation
  files on disk directly.
- **Built for a phone**, not merely tolerable on one: a key toolbar that stays above
  the software keyboard, working copy/paste, swipe-scroll, an iOS dictation fix, and
  a top bar that folds away while you're typing so the terminal gets the screen.
- **Talk to the terminal.** On a phone, the terminal's toolbar has a
  **🎤 Talk** button. Tap it, speak, and tap **■ Send**: what you said goes to
  Claude Code's own voice mode (\`/voice\`), so it is transcribed the way it is
  on a computer. The add-on has no microphone of its own, so the button sends
  your phone's microphone to it while the button is red, and only then.
  - The first press turns on voice mode in its **tap** setting (\`/voice tap\`)
    if it is not on yet; press Talk again once Claude Code says it is enabled.
    Tap mode is used because a phone cannot hold a key down. It also changes
    the desktop terminal: there, tapping space with an empty prompt starts a
    recording, which is how Claude Code's tap mode works. \`/voice hold\` or
    \`/voice off\` puts it back, and the Talk button turns tap mode on again
    when you next press it.
  - Claude's prompt has to be empty when you press Talk, as it does for
    voice mode on a computer.
  - It needs Home Assistant over **https** (Nabu Casa, or your own
    certificate): browsers only give a microphone to a secure page. In the
    Companion app, Home Assistant needs the phone's microphone permission.
  - Voice mode needs a **Claude account sign-in** (⚙ → Account). It
    does not work with an API key. If the press does nothing, run \`/voice\` in
    the terminal and Claude Code will say why.
  - The chat's own microphone works another way: it writes your words into the
    message box, through Home Assistant's speech-to-text.
- **Sessions survive.** tmux underneath, so a dropped connection doesn't kill your
  work, and the environment persists across restarts.

## Asking before acting

By default the terminal and the chat ask before Claude runs a command, edits a file
or changes something in Home Assistant. Reading states, history, logs and your YAML is
never asked about. Looking at a camera, your calendars, your to-do lists or a web page is.

To stop the asking, choose **Act** in ⚙ › Permissions, under **What brAIn may do without
asking**. It is the same setting as **Let brAIn act without asking** on the add-on's
Configuration tab. It applies to the next terminal session and the chat's next message, with no restart; a
chat that is in the middle of an answer finishes it first. A terminal session that is
already open keeps the setting it started with, and reopening the terminal goes
back to that same session, so end it (\`/exit\`) to start one under the new setting.
The line under the choice in ⚙, and the message after you change it, say when an
open terminal session is still acting without asking (or still asking). If one is
still acting after you went back to **Ask first**, the next house checks report it as a
finding as well.

If Home Assistant will not save the change to the add-on's options, ⚙ tells you: a
switch you tried to turn on stays off and brAIn keeps asking, and a switch you
turned off takes effect anyway, with a note that the Configuration tab could not be
updated. If brAIn cannot save the setting the terminal reads, it leaves it blank,
which also means asking.

With the switch on, these still hold:

- **Protected entities** are still refused by every Home Assistant tool, and a
  service call typed as a shell command or a YAML edit that names one is refused too.
- **brAIn's own deny-list** still applies.
- **The action gate** stops asking its own model what you meant,
  but its floors and your house rules still decide.
- **A conversation about a finding** (Ask on a card) still asks before it changes
  Home Assistant (a service call or a file edit). Everything else, shell commands
  included, runs without asking.
- **Edits made with Claude's file tools** can still be undone with \`brain undo\`.
- **Voice, cards, automation tasks and a fix you Apply** keep their own rules. The switch never
  reaches them.

What it does not cover: with the switch on, Claude runs shell commands without
asking. A shell command that reaches a protected entity some other way (a script
written to a file and run later, say) is not checked, and \`brain undo\` cannot put
back a change a shell command made. If that matters to you, leave the switch off —
see Security.

**Act** also covers what you type outside the terminal and the chat: a rule or a set of
scenes asked for on Morph's Ask line or in a reply is written at once instead of waiting
as a card. And while the **Learning loop** is on, brAIn applies one of its own suggestions a
night, during your quiet hours, with **Undo** in History › **Changes brAIn made**.

**No limits**, the third level, is a choice in ⚙ › Permissions only, not an option, and it
asks you to confirm once. brAIn then makes any change on its own, everywhere: protected
entities, the tripwire, your house rules and what a voice agent may reach no longer stop it,
and a fix is carried out as soon as its plan is written. A purchase through BRUH Browser
still asks, a plan that deletes old statistics for good still waits for **Apply**, and
a command that sets brAIn's own app options directly is still refused.
Everything else this guide says about what brAIn refuses describes the other two levels.

An approval card can also offer **Always allow**, when Claude Code suggests a rule
for what it is asking about. The line under the buttons says what it adds and for
how long: either the rest of that conversation, or the terminal and every chat until
the add-on restarts. **Stop asking…** on a card takes you to the switch.
`,
  },
  {
    id: "a-morning-brief-when-there-is-something-to-say",
    group: "Asking",
    title: "A morning brief, when there is something to say",
    body: `
# A morning brief, when there is something to say

Turn on **Send a morning brief** and brAIn sends one short message a day to
your notify service, at the hour your home actually starts moving. It arrives titled
**brAIn this morning**.

The part that matters is when it **doesn't**. The decision to send is made
before Claude is asked anything, and every reason names a specific thing:

- a problem found since the last brief (warning or worse), with its details and
  what to do about it — not a small one you have already written under;
- a critical or serious problem still waiting on you after a day;
- something brAIn fixed overnight;
- a door or window open right now that is normally shut at this hour;
- a 3D print that paused since the last brief and is still waiting;
- a battery device that is no longer heard from, once, the first morning after
  brAIn notices;
- a light left on all night — one Home Assistant recorded an automation, scene,
  script or brAIn turning on is on on purpose and is not mentioned, and one that
  has been on for days is one you keep on. It says a person switched it on only
  when Home Assistant recorded one; otherwise it says the cause is not known, and
  names an automation or script only when it ran just before the light came on. A
  setting Home Assistant draws as a light, such as an alert color, is left out: a
  light that was never off in its last ten days was not left on last night. A light
  coming back online is not counted as being switched on;
- brAIn itself not working;
- a turn of the year: the longest night, the longest day, the first frost and the
  first day the heating runs. Each is one plain sentence, said once a year.

A turn of the year is said only where your own home can tell:

| Turn | How brAIn knows |
| --- | --- |
| **The longest night and day** | From the date and your home's place on the map, as set in Home Assistant. Not said near the equator, or where the sun does not rise or set at that time of year. |
| **The first frost** | From your own outdoor thermometer, never a forecast. Its record has to go back to midsummer without a gap a frost could hide in. |
| **The first heating** | From what your thermostats report doing. brAIn has to have watched them for 60 days without any heating first, and it watches only while the morning brief is on. |

The last frost of a winter is never said, because on the morning itself nobody can
know it was the last.

It never reports how busy the night was: counts of changes and changes with no
recorded cause are the logbook read aloud, and nobody can act on them. A quiet
morning costs nothing and sends nothing — "all quiet" every day is the message
people mute, and each one that **is** sent costs a Claude turn, which is why this
is off by default.

What Claude is for is the sentence: under eighty words, one paragraph, no
greeting and no headings, because this is read on a lock screen. It can look
things up to make a reason specific ("the freezer is at -12, usually -18") but
it is not handed your house and it may not invent a number. A sensor or a feed
that nothing has updated for over a day is marked when brAIn reads it,
with the day it was last updated, and the brief and the weekly report leave it
out rather than give it as today's.

Until brAIn has watched for a couple of weeks it uses the fallback hour you
set. If it has been restarted and missed the window it waits for tomorrow
rather than delivering breakfast at lunchtime.

**⚙ › Diagnostics › Measurements** says how the last look ended: that brAIn looked
and had nothing to say, or why a brief did not go out. The last brief stays under
it with the time it was written, so after a quiet morning you can see it is an older
one. **Read this morning's brief** is under **⋯** in Needs you only on a day a brief
was written.
`,
  },
  {
    id: "one-report-a-week",
    group: "Asking",
    title: "One report a week",
    body: `
# One report a week

Turn on **Send a weekly report** and brAIn writes one report a week — by
default on a Sunday, at the same hour the brief would go. The report is a
note, **Your week**, kept in **Insights › Notes**, where it can be read whole
and read again later. Your phone is only told it is there (*brAIn left a
note: Your week*), and a tap opens it. It is the report meant for everybody
in the house, so the notify service to point it at is usually
\`notify.notify\`.

It carries four things: what you used against the week before, what was found
and what was answered, what brAIn learned, and **one thing to do this week**.
While the card about old statistics is on your list, a last line says how many
there are; after a clean-up it says how many went that week. While the Learning loop is
on, the note ends with one line of numbers: what was learned, how many study sessions
there were, and how many questions brAIn asked and you answered. The first report
of each month also lists what you have muted, since when, and how many reports each
has held back, so nothing stays silent without you knowing.

A line also names each part of your backups (an app, a folder, or Home Assistant
itself) that has grown by more than 1 GB since a report last named it, or since brAIn
first saw it: by how much, over how many days, and how large it is now. A growth is
named in one report, however often a backup is made. A week whose report failed, or
had nothing to say, leaves it for the next report that goes out; a growth alone does
not make a report.

With BRUH Boxes installed and boxes open in it, the report also has one line naming
at most two that suit the coming days, with their hours, their cost and the reason
("dry through Thursday"). Outdoor work is never put on a wet or snowy day, a box that
does not say where it is done is treated as outdoor work, and a box named in one report
is left out of the next.

The report may end with one question, about something only you can say. Press an
answer or type your own: it goes into memory, and the note shows what you answered.
The question also waits in **Needs you**, and one answer in either place is enough.

The one thing is chosen in its own step, before the report is written, and
from a list brAIn hands over rather than freely. The simple rule is the worst
open severity, then the one open longest — and that rule cannot see the week
as a whole: three warnings about one flaky hub are plainly the thing worth an
afternoon, while a \`serious\` row that has been open a month because it is
how your house is will top a severity list every single week. So when there
are at least two open problems to choose between, Claude's planner tier is
shown them with the week's numbers and asked which one matters most, and why;
the report then ends on that one and says why. Three things keep it honest:
it may only name a problem it was shown, a **critical** problem is never
passed over for something less severe (if one is open, only critical ones are
offered), and anything that stops it — automatic runs paused, the usage
budget spent, a failed run, an answer naming nothing it was shown — leaves
the simple rule's pick. Both picks are written to the run journal side by
side, so ⚙ → Diagnostics can say how often the two agreed; a choice that
always agrees with the rule is a run you could switch off.

It is not the morning brief with a longer timer. The brief asks *is there
anything**; the report asks **what happened*, and its failure is the opposite
one — a report that lists everything is the pile of unread cards it replaced.
So every section is gathered and capped before Claude runs, and Claude's job
is to say those things rather than to choose them.

A week with nothing in it — nothing found, nothing answered, nothing learned
and no meter to read — leaves no note and sends nothing. And unlike the brief, a report that
missed its hour still goes out later that day: a weekly report on Sunday
afternoon is still that week's, and skipping a week to protect an hour is the
wrong trade.

\`brain weekly\` prints what this week holds without sending; \`brain weekly
send\` writes one now — which **moves the week**, so the next scheduled report
is a week from now rather than a week from Sunday. When there was nothing to
report, the week does not move, and \`brain weekly\` says so with when it looked.
`,
  },
  {
    id: "a-deep-review-when-you-ask-for-one",
    group: "Asking",
    title: "A deep review, when you ask for one",
    body: `
# A deep review, when you ask for one

Everything else brAIn writes is about one thing — a card about a category, a
case about a signal, a report about a week — and runs on a model chosen so it
can run often. **Memory → Knowledge → Tools → Review the whole house** is the other
kind: Claude's top model, at high effort, with read-only tools and a long budget, sits with
the whole house and says what it adds up to — a pattern across rooms, a cause
behind several symptoms, something set up in a way that will bite later,
something working well that you should keep.

- **Only by a press.** Nothing schedules it; the scheduler cannot even name
  the job.
- **The price is on the button.** Beside **Run** it says roughly what share
  of a five-hour session it will take ("~11% of a session"), read off what
  earlier reviews on your house actually cost, and a first guess until one
  has run; the token estimate is in the button's tooltip.
- **It reads, and files nothing.** No findings, no proposals, no memory
  lines. It is told what brAIn already knows so it does not repeat it, and
  what it says stays there, dated, until the next one. If something in it is worth acting on, ask about it in the chat.
- Pressing it skips the usage budget, like every press: automatic runs pause
  at the budget, asking by hand always runs.
`,
  },
  {
    id: "it-remembers",
    group: "What it knows",
    title: "It remembers",
    body: `
# It remembers

Everything else here is a feature. This is the part that makes brAIn get **better**.

brAIn keeps one plain-markdown document of durable facts about your home. Not a chat
history — a curated document: your nicknames for rooms, which devices are meant to
behave oddly, when your household actually wakes up, what you've corrected it on.

Facts arrive from voice conversations (when you state a preference, it writes it
down), from insight runs, from study sessions, from the CLI, and from a service any
automation can call. A background consolidator folds them into the document, and
**you can edit the document yourself** — your edits are the source of truth.

Every part of brAIn reads the same memory. Tell the voice assistant something and the
Insights cards know it.

**Since 2.2 the document has a ledger underneath it.** Every fact that reaches the
memory inbox — from voice, from a study session, from a card, from \`brain memory
add\`, from a correction you typed under a finding — is also filed as one row in a
**facts store**, tagged with the entities, rooms and people it is about, who filed
it, when it was observed, and the run that produced it, so "why does brAIn think
this" has an answer you can open. The document stays the thing you read and edit;
the ledger is what a run **retrieves** from. A card about the kitchen is handed the
facts about the kitchen, the morning brief the facts about the rooms it is
reporting on, the Resident's look the facts about the signals in front of it —
never the whole document, which on a mature house is 30 KB of things that are true
and mostly beside the point. **Memory → Knowledge** lists the ledger, with
a bin on each row; a fact you forget there is gone from every future
prompt, and the document is left for you to edit yourself.

What you teach the terminal or the chat is picked up by a small run after each
turn. It reads only what was said since it last looked, runs with no tools and
its own short instructions, and needs either two new messages or one that
plainly teaches something. Claude Code's own "auto memory" is switched off for
every brAIn session, so there is one memory and you can read all of it.

**The ledger follows the document.** Every time memory is filed, brAIn checks the
ledger against \`memory.md\`: a line you deleted from the document, a \`brain memory
forget\`, a cleared memory, the ✕ on a queued fact and an Undo all reach what runs
are told, not just the file you can see. A line that left the document to make room
is different: nobody said it is wrong, so its fact stays and brAIn still finds it
when the subject comes up. What you taught brAIn is the last to go for room. When you
correct something, brAIn gives the new fact first and marks the old one as replaced.
A fact still waiting to be filed is left alone until the consolidator has judged it,
and the rules an Ignore made survive a document that does not quote them. Notes about a device's
health ("the hall sensor's battery is at 12%") expire after thirty days, and facts
about an entity the house no longer has are dropped thirty days after it goes. A
memory export carries the ledger too, so the rules your Ignore presses made travel
to a new install.

**A correction reaches the rule, not just the wording.** Pressing **Ignore** on a
finding from a house check writes an **exception** into the facts store — this
sensor, this check — and the check reads it on its next pass and says nothing about
that sensor again. Before 2.2 a press settled one sentence, and the same rule made
the same mistake in new words the next morning. \`dev.frozen\`, \`dev.implausible\`,
\`chore.waiting\` and \`base.unusual\` all consult it; a check that could not read the
store treats it as empty, which is the direction in which being wrong shows a card.

**The terminal and the chat teach memory too.** Claude Code runs a hook when a
conversation's turn ends (\`scripts/brain-memory-extract.py\`, wired in the project's
settings by the add-on). It reads what was said since it last looked, judges from **your** words alone
whether anything durable was said — a preference, a nickname, a correction, a
plan — and if so spends one cheap run to write it to the memory inbox like any other
writer. Machine conversations (voice, study, the consolidator, every scheduled run)
are skipped, because they claim their session ids before they start and the hook
only extracts from the ones nobody claimed: yours. It is off with the Learning loop, and it
never writes \`memory.md\` — the consolidator is still the only thing that does.

It also keeps a short list of **hypotheses** — things it thinks might be true and
isn't sure about. Never more than three waiting on you, each expiring in a fortnight.
Answer yes and what you agreed to becomes a plain memory line, never the question;
answer no and it stops guessing that.
It never interrogates you with a questionnaire.

**Study sessions** send it off to investigate: \`brain learn energy\`, or just type
"learn about the upstairs heating" on Morph's Ask line. It digs through the registry,
history and long-term statistics for minutes at a time, and what it finds lands in
memory and in your findings list. While the Learning loop is on, brAIn also starts one a
week by itself, in the small hours, on whichever of its seven topics it studied longest
ago: names and rooms, who is home when, energy, heating, devices, automations and lights.
Under the switch in ⚙ › Features you can see when the next one is.

A study session **reads and never acts**. Since 1.48.0 it runs with the same
read-only tool lists the scheduled card runs use — read from one place, so there
is one answer to "what may an unattended run touch" — and if those lists cannot
be read it **refuses to run at all** rather than running unscoped. That is a
correction worth stating plainly: before 1.48.0 it passed no tool flags, so it
inherited the project's own permissions, which include Bash, Write and Edit — on
a path an automation can reach through the \`brain.study\` service. What it writes
is still written by brAIn afterwards, out of the JSON the session returned.

And everything it has learned is **portable**: \`brain memory export\` writes one
JSON file carrying the memory document, the findings list, the settled answers
and the facts ledger, and
\`brain memory import\` folds one back in on another install — ledgers merge with
the local entries winning, and the document itself is only replaced when the
local one has no facts in it yet or you say \`--replace-memory\`. Migrating to new hardware no
longer means starting the learning over. Your To Do list is not in the file, so a
problem you had moved to it is raised again on the new install if it is still
there.
`,
  },
  {
    id: "it-knows-what-unusual-means-here",
    group: "What it knows",
    title: "It knows what \"unusual\" means here",
    body: `
# It knows what "unusual" means here

"Unusual" is behind most of what people want a smart home to notice — water
running at night, a freezer drifting, a boiler on for twice as long as it
usually is. Until there is a number behind it, every rule that uses it is a
threshold somebody guessed.

**It only measures what it can use.** The nightly pass reads up to 400
sensors, and only sensors whose readings vary and that are not settings-page
sensors (signal strength, uptime) take a place, so a big house's upstairs
thermometers are not crowded out by energy totals. If the limit still leaves
some out, ⚙ → Diagnostics says how many, under Measurements. A reading also has
to move by an amount that matters in its own unit — 20 W, 2%, half a degree —
before it is called unusual.

So brAIn measures your house. Overnight, for every numeric sensor, it works
out what that sensor normally reads **at this hour of this day of the week**
and how much it normally varies, from a month of Home Assistant's own
long-term statistics. It costs no Claude turn.

When a reading is far outside that, the card gives the reading, whether it is
higher or lower than usual, and the usual range: "Hall humidity reads 12%, lower
than usual (41% to 49%)". Readings of one appliance share one card. A sensor
whose name, unit and type do not say what it measures gets none.

A few things it deliberately will not do:

- **It won't call a sensor that never moves "unusual".** A thermostat
  setpoint that has read 20.0 for a month has no variation to measure
  against, so it gets no baseline rather than one where 20.5 is an
  emergency.
- **It won't build a normal out of two readings.** An hour of the week it
  has only seen twice is an anecdote, and it says so instead.
  A month holds only four or five readings for one hour of the week, so a
  reading also has to be outside what that sensor reads over the whole month.
- **It won't judge a reading that climbs and resets by the hour.** A tank that
  fills and empties, or a counter that starts again, does not keep to a clock.
  brAIn compares it with its lowest and highest of the month instead.
- **It won't report an impossible reading as an odd one.** A thermometer at
  99°C is broken, not unusual, and the device check says so with the right
  fix on it.
- **It won't hand you fifty rows.** More than a handful of new ones at once
  means the **baseline** has stopped describing your house — a heating season
  starting, a meter replaced — and reporting them all would be reporting the
  measurement rather than the home. What is already on your list, or that you
  have already answered, does not count toward that.

- **It won't report a meter for going up.** A \`total_increasing\` energy
  total is higher than it has ever been every hour of its life; that is
  what the class means, so "far above its usual" would be a statement
  about arithmetic rather than about your house.

**And it watches the slow ones**, which is the failure with no bad reading
in it. A freezer 6°C warmer than it was a month ago has never once been
outside its usual range — because the range is built from the same weeks
the drift happened in and moved along with it. Measured on a real-shaped
month, that freezer reads 2.3 spreads to the "unusual" check, which needs
six, and 16 to the trend. Nobody notices until something spoils.

So brAIn also fits a line through the month, to what is left once the
week's own pattern is taken out, and tells you when a reading has been
walking one way for weeks — with the same discipline. Something that
turned around in the middle of the window is not a drift. A step change
is not weeks of drifting. A move smaller than the noise it sits in is not
a move. And when five thermometers drift together that is the weather
rather than a device, so the whole class stands down: what you get is the
one room that is doing something the others are not.

Claude can read it too: ask **"is the utility room damp?"** and it looks up
what damp normally is in your utility room rather than picking a number.
`,
  },
  {
    id: "it-knows-what-is-normally-open",
    group: "What it knows",
    title: "It knows what is normally open",
    body: `
# It knows what is normally open

A door being open is not wrong. It is wrong at half past eleven in a home that
always has it shut then, and it is nothing at all in one that leaves it open
all summer — and until brAIn measured that, the difference was a threshold
somebody would have had to guess.

So it measures: for every door, window, lock, cover and garage, how much of
each hour of the week it is normally open, from a month of your own history.
Time-weighted, not sampled — a door open for ten minutes and one open for ten
hours look identical to anything that just checks now and then.

Then **at your own bedtime** (when you arm the alarm for the night, and around the
hour brAIn measured you settle, or a late fallback until it has), it files one finding if something is open that usually
is not. One row, not one per door: it is a single thing to do before bed.

It stays quiet in the cases that would make it noise. Not in the afternoon —
a door open at four is a door somebody is using. Not about an hour it has
never watched, which is a different thing from an hour it has never seen the
door open in. Not about a door that is **usually** open then. And not at all
when half the house is open at once, because that is you airing the place out
rather than a door left ajar.

Only closures are measured — a motion sensor being on at midnight is not
something anybody wants told about, and including it would bury the row that
matters.
`,
  },
  {
    id: "it-knows-when-your-house-gets-up",
    group: "What it knows",
    title: "It knows when your house gets up",
    body: `
# It knows when your house gets up

Everything scheduled used to happen at a time somebody typed into a box,
which is a timer, not a rhythm — 07:00 is early on a Sunday and late on a
Tuesday in the same home. So brAIn measures it instead: the first thing a
**person** does each day is the house waking up, and the last is it settling.
Not a motion sensor (which fires for a cat and for the heating) and not a
light (an automation does that at dawn) — somebody actually doing something.
A day runs from 04:00 to 04:00, so a household that goes to bed after midnight
is measured as settling then, and a voice command counts as somebody being up.

A home run from its walls does very little in the app, and Home Assistant cannot
say who pressed a plain wall switch. So two more things are measured beside it: the
**alarm** (when you arm it for the night and when you switch it off in the morning,
unless an automation does it) and **wall buttons** and scene controllers that Home
Assistant shows as events. Each is measured on its own, and the one whose days agree
most closely gives the answer, unless the app and voice already agree closely. The
rhythm says which one it was measured from.

One thing on its own can also give the answer, and the rhythm then names it:

- **A script or scene a person runs on most nights**, between 21:00 and 04:00, says
  when the house settles. One an automation runs does not count, and neither does one
  you are usually still busy an hour after.
- **A sensor on something you use every morning**, such as a connected toothbrush, a
  kettle or the bathroom door, says when the house wakes. Motion, an outside door, a
  thing that also moves in the small hours and a thing that starts at the same minute
  every day do not count. brAIn keeps these from the day it is updated, so the first
  weekend answer from one still takes about five weeks.

It keeps two numbers a day and nothing else, and it will not answer until it
has **10 separate days** of them. Weekdays and weekends are measured apart,
because one number over both is wrong on all seven days rather than on none —
so the weekday answer takes about two weeks and the weekend one about five,
since a weekend is two days a week. And a home that stirs anywhere between 05:00 and 11:00 has no
usual time, so it says so rather than reporting the middle of that as one.

**Your alarm says when tonight starts and ends, if you have one.** Armed for home or
for the night, with somebody home, it means the house is asleep from 21:00 on, until
it is disarmed or until 10:00. brAIn then checks the doors, keeps ordinary messages
for the morning, and holds the morning brief until somebody is up. A leak, a smoke
alarm or anything else urgent rings as it always does. Without an alarm, or with it
off, nothing about the night changes.
`,
  },
  {
    id: "it-knows-what-the-house-is-doing-right-now",
    group: "What it knows",
    title: "It knows what the house is doing right now",
    body: `
# It knows what the house is doing right now

Every few minutes brAIn puts together what it can see: who is home, the alarm, which
rooms have recent motion, media or lights on, which doors are open when they usually are
not, what is running, the weather, and today's event on any calendar you chose.
When that picture changes (somebody walking from room to room does not count), a
quick look turns it into a **mode** and one sentence,
shown as the top line of **Memory → Timeline**:

> Home, settled for the evening — the lounge and kitchen in use, the dishwasher
> running.

The modes are \`home\`, \`away\`, \`asleep\` (settled for the night), \`waking\`,
\`guests\` and \`unknown\` (not sure). Every number and every device the sentence names has to be in what
brAIn could see, or the previous sentence is kept and labelled **earlier**. It
says \`unknown\` rather than guessing when the house has no presence entities, when
the picture could not be refreshed, or before anything has been read, and **away**
needs somebody's presence to say nobody is home. It does not call a door open
while its lock reads locked or another sensor on that door reads closed, and a
sensor you told brAIn to ignore is left out. A lock its own Zigbee or Z-Wave network
has not heard from for a week is said as that, never as locked or unlocked. An alarm
armed for the night means
**asleep**, whatever a look says. It never says anything about
anybody's body, health or sleep. **The mode is context, never a switch**: a wrong
**away** cannot make a leak alarm or a protected device any less important.

The same reading is \`sensor.brain_house\`. Its state is the mode (\`unknown\` when
brAIn is not sure), and its attributes are \`sentence\`, \`rooms_in_use\`,
\`unusual_together\`, \`because\` and \`coming_up\`, plus a
\`reason\` whenever the state is \`unknown\`. It never goes unavailable: a reading that stopped being
refreshed reads \`unknown\` with the reason, judged by the age of the file, so an
automation keyed on it is never acting on how the house looked an hour ago.

\`\`\`yaml
trigger:
  - trigger: state
    entity_id: sensor.brain_house
    to: away
    for: "00:15:00"
action:
  - action: climate.set_preset_mode
    target: { entity_id: climate.hall }
    data: { preset_mode: away }
\`\`\`

Handle \`unknown\` as "do nothing" — it is the honest answer whenever brAIn cannot
tell.

**What is coming up.** Twice a day brAIn reads the next three days of your weather
forecast. A frost (0 °C, 32 °F or below), a hot day (30 °C, 86 °F or above), a day with
10 mm (0.4 in) of rain or more and wind of 60 km/h (37 mph) or more each become a short
note, worked out with arithmetic rather than a model. **Calendars brAIn may read** — under ⚙ → Sources —
lists your calendars, none ticked; nothing is read
on its own until you tick one, and unticking them all stops it (a question you ask
about your plans is separate: see **Your calendars and lists**). A ticked calendar's next three
days are read too, and the notable events become notes like "Mum staying Fri–Sun".
What a calendar says is treated as information, never as an instruction. Every note
is kept as a fact that expires when the occasion is over, a weather note goes when
the next read says something else, a calendar note goes when its event is cancelled or
moved, and nothing here changes the house.

**What each device is.** Once a night brAIn reads the names, makes, models and
rooms of the devices its checks care about and records what each one measures, what
it controls, whether its battery is charged or replaced, and which way a water
switch closes — in whatever language you named them, so a \`hoofdkraan\` is a
shutoff. Each answer is checked against a closed list before it is kept, only a
device that changed or was renamed is read again, and anything brAIn is unsure
about falls back to the word lists it always used. A reading may make an
unclassified binary sensor a safety sensor (it has to be very sure), can never stop
a leak, smoke, CO or gas sensor being one, and never rings your phone on its own —
the instant alert still keys on Home Assistant's own device class.

\`GET /api/situation\` is the reading, \`GET /api/occasions\` (and \`POST
/api/occasions/run\`) the notes and the calendars, and \`GET /api/world\` (and \`POST
/api/world/run\`) the device readings in use; \`/api/diagnostics\` carries all three
under \`understanding\`.
`,
  },
  {
    id: "what-the-house-used",
    group: "What it knows",
    title: "What the house used",
    body: `
# What the house used

The energy half needs one thing from you: **Home Assistant's own Energy
configuration**. brAIn reads the grid sources you declared there and nothing
else. It deliberately does not gather up every sensor with a device class of
\`energy\` — a whole-home clamp, an inverter and every smart plug behind them
all carry that class, so a house with six plugs would report roughly twice
what it used and nothing on screen would say so. No energy configuration
means no energy section, and a sentence saying which.

Cost appears only where the Energy dashboard has a cost **statistic**. If you
gave it a price to multiply instead, Home Assistant makes its own cost sensor
under a name brAIn would have to guess at, and a guessed name quotes somebody
else's number.

Both weeks are seven complete days ending at last midnight — never a partial
today, which would report a 45% fall that is nothing but the clock. If a meter
was reset or replaced mid-week those days are dropped, and with them the
comparison: you get the total it could measure and "no comparison to make"
rather than a plausible-looking drop.
`,
  },
  {
    id: "it-knows-when-the-washing-finished",
    group: "What it knows",
    title: "It knows when the washing finished",
    body: `
# It knows when the washing finished

Nothing in Home Assistant says a cycle ended. A smart plug reports watts, and
every rule written on one is a number typed into a box — \`> 10 W\` is a running
dishwasher in one house and a phone charger in the next.
A machine's "running" level is read from the times it is actually running, so a
washer used a few times a week is recognised; washers, dryers and dishwashers are
measured first when a house has more power sensors than the nightly limit.

So brAIn measures each machine instead, overnight, from ten days of its own
five-minute history. What it looks for is a **shape**: hours near a floor,
punctuated by runs well above it. A sensor that does not have that shape — a
router, a fridge's standing draw — gets no profile at all rather than a
guessed threshold.

The part that matters is the waiting. A dishwasher's dry phase draws almost
nothing for twenty minutes, so a machine that reported "done" the moment the
power dropped would report it three times a cycle. That quiet phase is
measured too: the gaps between draws are themselves in two groups — lulls of
minutes inside one cycle, idles of hours between them — and the jump between
the groups is the machine telling brAIn how long its own quiet phases last.

You need a power sensor on the appliance (a smart plug is enough) and about
ten days for it to have run a few times. \`GET /api/appliances\` shows what was
measured; ⚙ Diagnostics shows how many machines have a shape. A dehumidifier that
stops keeps its measurement for four months after its last run, so one that
breaks down in a damp room is still reported, with the day it last ran. In a
crawl space or another space nothing heats, it is reported when your own
automation starts it from the humidity sensor there.

**A robot vacuum that cleans at night** with its clean water tank reading low is
reported that evening, from 18:00 until your quiet hours begin, so you can fill it
before the run instead of reading about a failed one in the morning. brAIn learns
that it goes out at night from its last ten days of runs. Nothing is said about a
vacuum that runs by day, about the dirty water tank, or once the tank is filled. It
is one report an evening. Whether it also reaches your phone follows ⚙ ›
Notifications: this is a smaller problem, so it does from "Smaller problems too".

**The chore** is narrower than the measurement. brAIn will tell you a washing
machine, a tumble dryer or a dishwasher finished a cycle and nothing has run
since — and nothing else, matched on the sensor's name. That is a deliberate
guess in the cheap direction: not recognising your machine costs a missing reminder, while
recognising the wrong one means a notification telling you to go and empty
your television. It says the machine is still full only when a door sensor on
the same machine has stayed shut since the cycle ended, because power cannot
see whether a drum is empty.

It waits before saying anything (a cycle that ended four minutes ago is
somebody standing at the machine), it stops asking after about half a day
(yesterday's washing is not a chore), and it is never urgent — so quiet hours
hold it until morning.

**It cannot see that you emptied it.** An empty machine and a full one draw
exactly the same power. So the chore ends the way every finding ends: tick it
off in the To-do app, press the button on the notification, or press it on
Needs you. It also clears itself if the machine runs again.
`,
  },
  {
    id: "it-knows-how-your-house-holds-its-heat",
    group: "What it knows",
    title: "It knows how your house holds its heat",
    body: `
# It knows how your house holds its heat

Every climate question people actually want answered is the same two numbers
about a room, and until now brAIn held neither. *Start the heating so the
bedroom is warm when we get up. Is a window open, or is it just cold? Will
the pipes freeze by morning? What would a 17°C setback cost?* Each of those is
a threshold somebody guesses at, and a threshold that is right in one house is
wrong in the next — a stone cottage and a new flat lose heat an order of
magnitude apart, and so do two rooms of one house.

So brAIn measures them, per room, overnight, from a month of hourly history:

- **How fast the room falls towards outside.** Its reciprocal is the number
  people have an intuition for — *this room holds its heat for about eight
  hours.*
- **How fast anything puts it back**, in degrees per hour, from the hours the
  room was seen to be gaining.

You need one outdoor temperature sensor and at least one indoor one in an
area. Without an outdoor reference there is no model at all and ⚙ Diagnostics
says so in as many words — every number here is a **difference** from outside,
so there is nothing to measure a room against.

**It has to be the outdoor air temperature, and brAIn refuses anything that
only looks like one.** A weather integration publishes a dew point, a
feels-like, a wet bulb and a heat index, and every one of them carries the
same \`device_class: temperature\` with no area — so without a rule the
reference was settled by whichever sorted first, and \`dewpoint\` sorts before
\`temperature\`. A dew point sits well above the night air and moves with the
humidity, which makes every room's loss rate wrong and is what had a check
reporting an irrigation pump manifold as a room with a window open. Those
readings are skipped now, and ⚙ Diagnostics names the sensor that was chosen
— a reference nobody can check is a reference nobody can correct.

**The reference is chosen on evidence, and you can overrule it.** A
thermometer in an area you have not called outdoors (a garden, a patio, a
porch…) is never the reference, whatever it is named. Among the rest brAIn
prefers the one that reads what your weather entity reads, the one that comes
from the same integration as your weather entity, one named or placed
outdoors, and — after a month — the one that swings across the day the way
outside air does; one named like a heat pump's coil, a pool or a pipe counts
against itself. The thermal drill-down (⚙ → Diagnostics → Measurements) says which sensor won
and why, lists the others, and lets you pick a different one; the rooms are
re-measured against your choice straight away.

**The measurement is taken at night on purpose.** A south-facing room warms
with the heating off, and a fit that includes an afternoon reports a room that
gains heat as it gets colder outside. Deep night has no sun and, in most
houses, no schedule.

Two findings come out of it, and both are floored hard because both are
extrapolations from a fit.

**A room that never reaches the temperature it is set to.** Nothing errors:
the thermostat calls, the valve opens, the boiler runs, and the room sits two
degrees under its setpoint all winter. brAIn will only say so when the
arithmetic **and** the evidence agree — the room must never once have been seen
at the temperature it is asked for, over a month of hours. That second half is
what keeps it off healthy houses: a thermostat that switches off at its
setpoint never lets a room show what it could have done, so the measured
ceiling of a well-heated room understates it. It also says nothing at all if
the month held no cold night, because a January answer cannot be extrapolated
out of an August.

**A room that empties much faster than the rest of the house** — a draught, a
loft hatch, an open flue. It needs four measured rooms before it will compare
one against the others, and the room has to be fast in absolute terms too:
twice the loss rate of a very well insulated house is still a good room. If
half the house fires at once it says nothing, because that is the measurement
and not a room.

Neither is ever urgent. A room that has been two degrees short all winter is
not two degrees shorter at three in the morning, so quiet hours hold both.
`,
  },
  {
    id: "what-the-thermal-model-is-for",
    group: "What it knows",
    title: "What the thermal model is for",
    body: `
# What the thermal model is for

Three more findings come out of the same two numbers, and each answers a
question no single state can.

**Your heating starts too late.** A schedule set to a fixed hour warms the
bedroom to its setpoint at 07:40 in a house that is up at 07:00 — every
weekday, with nothing anywhere recording a fault, because the automation ran
and the room did get warm. brAIn needs three of its own measurements to agree
before it will say so: when this house **actually** gets up, what the room reads
at that hour of an ordinary week, and how long the climb takes. Then it names
the time the heating would have to start.

It reports weekday mornings only — that is where a schedule exists, and where
the wake time has enough days behind it — and it says nothing at all until
that wake time is measured rather than assumed. A preheat time pinned to a
typed-in 07:00 is a guess wearing a number.

**A window is open.** A room falling more than twice as fast as its own
insulation allows is losing heat by a route the walls do not have. This one is
only sayable **because** the model exists: the same half-degree in ten minutes is
a draught in one room and an ordinary evening in another, and no fixed
threshold can tell them apart.

**The pipes are at risk.** From the current reading and the current outdoor
temperature, when does this room reach 5 °C — the point water in an outside
wall starts to be at risk, well before the room's own thermometer reads
freezing. It only reports a room that is **already falling**, rather than
assuming nothing is heating it: no state in Home Assistant says the heating is
off, so the fall is the evidence. A thermometer on a pipe is reported as that
pipe, on one card with any other cold pipes and beside the cards about cold
rooms, and one on a duct or a coil is not read as cold at all: that cold is the
machine working.

The last two read five-minute history rather than hourly, because an hourly
average cannot see a window opened forty minutes ago — it is still inside the
hour that has not finished. Both are urgent enough to break quiet hours, apart
from a cold pipe in a room that is not cold itself; the preheat one is not,
because a schedule that starts late will start late again tomorrow.
`,
  },
  {
    id: "the-house-book",
    group: "What it knows",
    title: "The house book",
    body: `
# The house book

**Memory → House book** is how this house works, chapter by chapter — what
runs on its own, lights and scenes, heating and cooling, locks and security,
what to do when an alarm goes off, shutoffs and where things are, appliances,
media and voice, and anything else worth knowing. It is written from your own
automations, scripts, scenes and what brAIn has learned. Every sentence names
what it came from; codes and passwords are left out, and that line is always
on the page. brAIn finds a code by the words around it, so read the book before
you share it.

- **Add info** (top right, and on every chapter) opens a box. Type what you
  want documented — **the stopcock is under the kitchen sink**, *explain the
  bedtime routine* — and brAIn writes it into the book, cited to you. Leave it
  blank and brAIn fills the book (or that chapter) in from the house by
  itself. **Add as written** puts your exact words in without a run.
- Every line has **Edit** and **Delete**. A line you wrote or corrected is
  kept when brAIn rewrites the book; only the lines nobody touched are
  replaced. Filling one chapter in adds to it: a line brAIn wrote there
  before goes only when your house now says otherwise.
- A line about an automation that is switched off is not shown, and the top of
  the page says how many are left out. It is back when the automation is
  switched on. A line you wrote or corrected, or one that also says something
  else, stays and is marked **Switched off at the moment**. If brAIn cannot
  reach Home Assistant, every line is shown.
- Search, a room picker and the chapter pills narrow the book, each counted
  under the others, with the filters in force as tags and **Clear all**.
  Chapters with nothing in them yet are listed under **Not written yet**.
- **⋯** holds sharing: **Share a copy** gives you a private link to a
  read-only copy; **Stop sharing** takes it down and changes the link, so a
  link somebody kept stops working. A shared copy is kept current: a switch
  you turn shows in it within about ten minutes.

Questions it cannot answer from the house appear on Needs you. Your answer goes
into memory and into the book as you typed it, until a rewrite puts it in a
sentence. After the first book, brAIn rewrites it weekly, but only when
something it reads has changed, and switching an automation on or off counts.
Automations that are switched off, faults since put right and things that were
only true for a while are left out of a rewrite (a fact that says more than the
fault is still used), and where two things brAIn
learned disagree the newer one is used.

**House pages** gather what brAIn knows about one room, system or device on one
page. Open **Memory › House book** and select **Write the pages**. brAIn picks up
to five subjects it knows the most about, and the row at the top of the pane
switches between **Whole house** (the book) and each page.

- Every line names what it came from: an automation, a script, a device or a fact.
- **Two sources disagree** shows two things brAIn was told that cannot both be
  true. **Ask brAIn to sort it out** opens a chat about it. **Dismiss** hides it
  until one of the two changes.
- A line whose source is gone, or no longer true, says so. An automation that is
  switched off and a fault since put right are left out.
- **Add a line** takes your own words. Lines you add or edit are kept when the page
  is rewritten.
- brAIn looks again once a week and rewrites only the pages whose facts or
  automations changed, all in one Claude run. If nothing changed, no run is made.
  The page says how many tokens the last run used.

People have pages of their own, in **Memory › People**.
`,
  },
  {
    id: "it-knows-what-happened-and-what-caused-it",
    group: "What it knows",
    title: "It knows what happened, and what caused it",
    body: `
# It knows what happened, and what caused it

A state does not carry a cause. Nothing in \`light.kitchen\` being on says
whether somebody pressed a switch, an automation fired, a voice command
asked, or brAIn did it — and that is the question behind most of what people
ask their house.

**Memory → Timeline** opens on one line saying what the
house is doing right now, then reads Home Assistant's own logbook and answers with what
**happened**, which is not the same as what changed. Nobody thinks in state
changes: a person thinks in **episodes**. The TV was on in the lounge from
eight until eleven. Somebody got home at 17:40. The bedroom heating ran from
six until half past seven. The hall sensor saw something nine times between
two and three. Every one of those is derivable from the logbook, and until
1.56.0 none of them was on any screen — in brAIn or in Home Assistant.

So seven things happen to the window before you see it.

**A run is one row.** A media player paused for an ad break and switched off
three hours later is one episode of three hours, not four rows; a motion
sensor is counted rather than listed. A door, window, gate or lock used again
and again is one row for the whole window: how many times it was opened, when
last, and the longest it stood open when that was ten minutes or more. While a
door or lock is offline nobody knows whether it was open, so that time is not
counted: the row says "open at least 25 min", or that it was offline for part
of it. Press
the row for every one of those times. One that is still open says so in the
same row, with since when. A lock that jammed keeps a row of its own. In each
section the newest row is first, after anything unsafe. The pause that ends an episode belongs to the
kind of thing it is, because a television and a doorway happen on different
scales.

**Media says what was played, where and for how long.** A television is often
several media players in Home Assistant. Those on one device, or on devices that
Home Assistant records with the same network address or identity, are one
row under the television's name. Dropping off, coming back and going idle are
left out, and two players that only share a name are told apart by their room or
integration.

**A restart of Home Assistant is one row.** Every door, light and blind
reports in again when it comes back, and a report of the state it already had
is not something that happened: the one row says when Home Assistant restarted
and how many devices came back. One that came back different, such as a door
opened while Home Assistant was down, keeps a row of its own.

**Sensor readings are not rows at all.** A thermometer reporting every thirty
seconds is most of a house's logbook and none of it is something that
happened. The tab says how many it left out, at the foot — a list that
silently drops nine tenths of its input is one nobody can trust.

**It is sorted into the parts of a house you would go looking in** — locks and
safety, people, heating, doors and blinds, media, cameras and motion, lights
and switches, and device problems, which are the faults appliances and apps
report about themselves — rather than into one stream. A section with nothing in it is
not drawn.

**Last night is one sentence at the top.** It says which doors, windows and
locks were opened and when, whether a leak or smoke sensor went off and
whether Home Assistant restarted, or that no door or window was opened. The
night is the hours your house is usually asleep, and longer when the alarm was
set for it. Press the sentence for what began and ended that night; those rows
are not listed again below, and a door that was also used by day is counted on
its one row there. "Every lock stayed locked" is said only
when every lock answers and reads locked. Only what began or ended that night is
named. What changed comes first, then what was opened or unlocked in the day before
and left so all night, with when, then a door or lock that stopped answering for
part of the night. A door that has stood open for days, a device that has been
silent for longer, a sensor you told brAIn to ignore and a device problem whose
card you ignored are not in it, but water, smoke, gas, carbon monoxide or heat that
a sensor found that night always is; where one of them means brAIn cannot be sure, the
sentence says only that no door or window **was seen to open**. The sentence appears once the
night is over and the window holds all of it.

**And it says when the house was empty**, from the same window, above the
rows it is the context for. A person brAIn never saw change is not a person
who was out, so it is silent unless it really knows.

Every row still names its cause, a row somebody undid says so on the row, and
tapping one opens that entity's own recent history. Page back a day at a
time with **Earlier** and **Later**; narrow it with **Caused by**. All of that costs nothing — no Claude run, no stored
copy — and it needs the \`logbook\` integration, which is part of Home
Assistant's default config.

## What does this add up to?

**Ask** is the one button, and the only thing on the pane that spends anything. It puts
the window you are looking at in front of Claude and asks for a paragraph:
what today adds up to, rather than a list read back. It is a press rather
than something that happens when you open the tab, because a Claude run
behind a tab that refreshes on arrival is a bill nobody asked for — and the
answer is kept against the window, so coming back to it is free.

It is told to write about the **house** and never about the person: "the house
was empty from 09:10" is about a house, and what anybody was doing is not.

Some rows say **no cause recorded**. That is deliberate: a press on a wall
switch and a push from a device's own integration arrive identically, so
naming either would be a guess, and a timeline that guesses is not evidence.
Another app changing something is not a person either, so it is on such a row
too. A scene or a script you press yourself is your doing, and so is every
light it changes.

A change that comes through an app's own account, one nobody signs in to, says
where it came from: a door locked on a wall screen reads "From" and the app's
name, with the script or scene it ran. A person's name appears only for
somebody with a sign-in or a person in Home Assistant.

brAIn's own actions are the one thing it does not have to read out of the
logbook. It calls Home Assistant with the Supervisor's token like every other
add-on, so its changes are indistinguishable there from any integration's —
it writes down what it did instead, in \`/config/.brain/actions.jsonl\`, and
matches that against the logbook. What it did in Minecraft has its own share of
that file, so a day of play never pushes out what it did in the house.

Claude can read all of this too: ask **"why did the hall light come on"** in
the chat or on Morph's Ask line and it looks up the cause rather than reasoning from
a state.
`,
  },
  {
    id: "what-brain-is-measuring",
    group: "What it knows",
    title: "What brAIn is measuring",
    body: `
# What brAIn is measuring

**Memory → Knowledge** is what brAIn knows about your house, as opposed to what it
thinks is broken or would like to change (Needs you) or what
happened (Timeline). It is everything brAIn remembers, in one place.

**Memory document.** brAIn's own notes about the house, the document every
conversation starts with (as much of it as fits in the house summary file,
8 KB by default). It is under **Tools › What brAIn has written down**, at the
bottom of the page. **Edit** opens it as text, **Export** downloads it with the
facts and your answers as one file, and under it is what is **waiting to be filed** — what brAIn learned since the
last filing, written in once a day or sooner when the list gets long. A link
to the old ⚙ › Memory opens it here.

**What brAIn is told before it works**, also under **Tools**. For each kind of run — a conversation in Ask,
an insight card, a voice request, a first look, an investigation, the
overnight check, what brAIn tells you unprompted and its nightly reflection
— what it is handed when it starts, with its size right now,
what it is handed with each message, and what it can look up while it works.
It is read from the code that builds each run, so it is never out of date.
In short: a conversation starts with brAIn's rules, your personality, the
last few things it told you without being asked (so you can ask what it
meant), a line on how the house stands and the house summary file (which carries the memory
document); the chat face is also handed the facts that match each message.
A card, a first look and an investigation are handed the facts about what
they are about instead of the whole document. Voice gets a short summary of
the document and never the house summary file. The overnight check gets
neither. Every run with tools can search the facts with **recall**. Ask's
**⋯ → What brAIn brings** opens it on a conversation.

**Tell brAIn something.** Type a fact about the house and press **Teach**; it is filed
into memory like anything else brAIn learns.

**The facts.** What brAIn knows one fact at a time, each tagged with the device, room
or the house it is about — the index a run looks things up in when it is working on
one device. Search it (a device's friendly name works) and narrow it with **Rooms**,
**Devices** and **House**. Every fact names what it is about, with your own words or the
question you answered under it. Press a fact to see who taught it, when it was last
confirmed, when it was last used in a run or a chat, and **See the run** that said it;
the bin on its row forgets it without touching the memory document.

**Clean up.** The button at the top has brAIn read its whole memory — the document
and every stored fact — and find what should go, each line with a reason. Three kinds
are removed straight away: **Wrong** (it says something about the house that isn't
true, and brAIn checked against Home Assistant before saying so), **Said twice** (one
copy stays) and **Out of date**. \`brain memory undo\` brings a removed line of the
memory document back. With the Learning loop off (⚙ › Features), these are listed for
you too. Two kinds are always listed, because they are a matter of
judgement: **No value** (a one-off evening, a passing state) and **An error**
(garbled, a test marker, a note about brAIn itself). Every line starts ticked; untick
what you want kept and press **Apply**, or **Discard** to throw the list away. Things
you told brAIn yourself, guesses you said Yes to, corrections, and the rules your
Ignore presses set are never offered for removal. It costs one Claude run, pressed by
you, never on a timer.

The seven measurements and the morning brief are brAIn's own machinery rather than
something you read every day, so they are not on this pane. They are under
**⚙ › Diagnostics › Measurements**.

There is no badge on this pane. Nothing on it is waiting on a person, and a badge
counting work nobody has to do is how the badge next to it stops being read.

## The five states a measurement can be in

Each of the seven rows carries one chip, and the five words mean different things:

| Chip | What it means |
| --- | --- |
| **not started** | No pass has run yet, or nothing has been filed. On a fresh install this is most of the list. |
| **N of M days · first answer ~date** | Collecting. The number is in that measurement's own unit — days, entities, rooms, hours of the week, machines — and the date is when the floor is met at the rate that unit accrues. |
| **updated *date*** | Ready. The row's sentence is the measurement's own answer about your house. |
| **stale since *date*** | It was ready and the nightly pass has stopped running. This is the one worth going and fixing. |
| **not available** | This house cannot supply it, with the reason underneath — no outdoor thermometer, no door or window, no energy dashboard configured. Never a date, because there is nothing to wait for. |

The first time a measurement becomes ready, brAIn writes **one card about it** —
what your house's wake time turned out to be, which room loses heat fastest — and
that card is on the row it belongs to: press the row to open it. It is written again only
when the measurement has really moved, or when you press **Make this again**. These cards never
appear on the Insights tab, which holds only the cards you asked for.

Claude reads the same answers through the \`get_house_model\` tool, and the analyst,
the morning brief and the weekly report are all handed a short block of them (2 KB,
one line per ready measurement, in the measurement's own words) so a card does not
re-derive "what is normal here" from a week of readings on every run. Two more
tools read the panel the same way: \`get_findings\` is Needs you as rows —
what is wrong, what to do, who raised it and what the look concluded — so the
chat, a voice command and any card can answer **what needs attention** without
guessing; and \`get_health\` is brAIn's own verdict, the sign-in, how much of the
session and the week is used and when each resets, every pause of the last 24
hours (for Claude's usage limit or for the budget you set, with when it began and
ended) and the daemon roll-call, for **is brAIn OK** and **why did nothing run**. Both
are read-only and settle nothing.

**Since 2.2 every measurement is a tool.** A run no longer has to be handed a
block and hope it covers the question; it asks. \`what_is_normal\` places a reading
inside its own baseline in the entity's own spreads; \`room_physics\` is a room's
loss and gain rate and how long it takes to warm; \`appliance_status\` says whether a
machine is idle, running or finished by its own measured shape; \`house_rhythm\` is
the wake and settle times; \`door_habits\` is how much of each hour a closure is
usually open; \`habits\` is what you do by hand with an entity, often enough to be a
habit, and the overrides and odd presses against it; \`simulate_automation\` replays
an automation config over the recorder's last weeks and grades it against what you
actually did, calling nothing; and \`recall\` reads the facts store by subject or by
words. Every one of them is on the read-only list, so the analyst, the Resident,
the chat and a voice command can all ask, and each one says in as many words when
a store has not measured yet rather than answering with a number it does not have.
`,
  },
  {
    id: "it-runs-home-assistant",
    group: "Changing the house",
    title: "It runs Home Assistant",
    body: `
# It runs Home Assistant

Most AI integrations can turn on a light. brAIn administers the installation.

It reaches Home Assistant three ways at once — a **native MCP server** (145 tools) for
reading and controlling, **102 administration services** for the parts of Home
Assistant that normally only exist behind the Settings UI, and a **real shell** in
\`/config\` for everything that is still a YAML file.

**Actions for your own automations.** All of these are plain \`brain.*\` actions you pick
in the automation editor; none of them runs Claude or uses your allowance.

- \`brain.turn_on_for\` and \`brain.turn_off_for\` put something on or off for a while and
  put it back afterwards. Turning an automation off for an hour is a snooze. A hold
  survives a restart; something offline when the time is up is put back when it returns,
  within six hours; if somebody changes the thing by hand meanwhile, brAIn leaves it
  alone; and something already on (or off) is left as it is, because putting it "back"
  would change something nobody asked to change. ⚙ › Scheduled events lists them with a
  Stop, and \`brain.list_holds\` and \`brain.cancel_hold\` do the same from an automation. Locks, covers, valves and alarm panels are
  refused on purpose.
- \`brain.step\` moves a number up or down by an amount or by the entity's own step,
  never past what it can do: brightness, colour temperature, a thermostat's target,
  a cover's position, volume, a fan's speed, a number helper.
- \`brain.cycle\` moves to the next or previous mode, preset, effect, source or option.
- \`brain.list_repairs\` and \`brain.ignore_repairs\` read and bulk-ignore Settings ›
  System › Repairs.
- \`brain.install_updates\` installs every waiting update (a preview unless you turn
  Preview off; Home Assistant itself only when asked, and last).
- \`brain.set_polling\` turns an integration's polling off or on, and
  \`brain.zwave_reinterview_node\` re-interviews a Z-Wave device.

**Triggers and conditions.** On a Home Assistant recent enough to list integration
triggers and conditions in the editor (tested on 2026.2 and 2026.10), brAIn adds two triggers and
three conditions:

| | What it does |
| --- | --- |
| \`brain.stale\` (trigger) | Fires when an entity has not reported for a while, even if its value never changed — the sensor whose battery died at 21.4 °C. |
| \`brain.recovered\` (trigger) | Fires when an entity comes back from unavailable, optionally only after it was gone a while. |
| \`brain.cooldown\` (condition) | Passes, then not again until the period has gone by. |
| \`brain.chance\` (condition) | Passes a given percentage of the time. |
| \`brain.is_available\` (condition) | Passes when the entities (any or all) are reporting. |

**Organisation.** Create, rename and delete **areas**, **floors** and **labels**; set
their icons and aliases; move devices and entities between them; put areas on floors.
Ask it to reorganise a house that grew by accident — "every light in the basement
should be in a Basement area under a Lower Floor" — and it does the whole sweep.

**Devices and entities.** Rename either. Change an \`entity_id\`. Set icons and voice
aliases. Hide, unhide, enable and disable. Find references to entities and devices
that no longer exist, and clean them up — dry-run by default, so you see the list
before anything goes.

**What a device shows as.** Every entity in Home Assistant has a **Show as** setting,
and brAIn can change it. Ask in the chat or the terminal ("show the back door sensor
as a door").

- A contact sensor can show as a door, a window, a garage door, a motion sensor or a
  leak sensor; a cover as a garage door, a blind, a shutter, a curtain or a gate; a
  switch as an outlet. The type is checked against the list your Home Assistant
  offers, and a wrong one is refused with that list. Leave the type empty to go back
  to what the integration reports.
- A smoke, gas, carbon monoxide or leak sensor keeps its type unless you say yes.
  brAIn's safety alerts (filed as critical and sent through quiet hours) go by that
  type, so brAIn asks before showing one as anything else, and
  \`brain.set_device_class\` refuses the change without \`confirm_safety: true\`.
  Making a sensor one of those types goes through, and the answer says its alerts
  will now go through quiet hours.
- A template binary sensor you made in Home Assistant's UI keeps the type set in
  its helper (Settings → Devices & services → Helpers → the helper → Template
  options). brAIn will not add an override there, because Home Assistant hides that
  setting for those sensors; it can still clear one that is already there.
- A smart plug running a fan or a lamp can show as a **fan** or a **light** (or a
  lock, cover, siren or valve). brAIn uses Home Assistant's own *Change device type
  of a switch* helper: the new entity takes the plug's place, and the plug's switch
  is hidden and keeps working. To undo it, ask brAIn to stop showing it as a fan:
  the switch comes back, and brAIn lists any automations, scripts or scenes that
  used the entity that goes away (it can show you that list before changing
  anything).
- Only a switch can be shown as something else. A ceiling fan from an integration
  cannot become a light, and brAIn says so.
- A sensor's decimal places can be changed, and, where Home Assistant can convert
  it, its unit (°C to °F, W to kW). A unit it cannot convert to is refused with the
  ones it can.

The same four are admin-only services you can call from an automation:
\`brain.set_device_class\`, \`brain.show_switch_as\`, \`brain.stop_showing_switch_as\` and
\`brain.set_sensor_display\`. From the chat and the terminal they go through the same
checks as any other change — protected entities and
the action gate — and a voice agent at the **Voice assistant**
level cannot use them. A switch shown as something else is protected if either half
is: showing it as another type, or going back, is refused when the switch or the
entity standing in for it is on your protected list, and, while you have a list,
when brAIn cannot read which entity stands in for which.

**Integrations.** Reload one without restarting Home Assistant. Enable, disable, or
remove one entirely. Change an integration's options through its own Configure form
(\`brain.set_integration_options\`): only the fields named change, and a form of more
than one step is refused with what it asked for rather than guessed at.

**Helpers, zones, people, users.** Create and delete input helpers, timers, counters
and schedules, and change which lights or switches a group helper holds. Draw a zone
or edit its radius. Add a person and attach or detach their device trackers — name
the person by entity (\`person.alex\`), by the id Home Assistant lists, or by name.
Create a user, make one an administrator or not, disable one, remove one, and list
every user with when each of their sign-ins was last used, so an unused account can
be shown to be unused. The owner, system users and the last administrator cannot be
demoted, disabled or removed.

**Categories.** Make, rename and delete the categories on the automation, script,
scene and helper lists, and put things in them or take them out.

**Backups.** List them, make one (full, or partial on Home Assistant OS), and prune
old ones by age, name or kind, keeping the newest few. A prune shows its list first,
and one that would leave no backup at all is refused.

**Statistics.** Fix the energy dashboard's history the way the Statistics screen
does: adjust a meter's sum from an hour onward, take out the hours where a meter
glitched (a counter jump near 2^30, a sum that fell, or a jump over a bound you
give), and delete statistics for entities that no longer exist, with those of
disabled entities too when you ask for them. Each shows what it would change
first. Read and replace the energy dashboard's sources and devices; a
statistic the recorder does not keep is refused by name.

**Z-Wave, Thread and the network.** Remove a Z-Wave node the controller has marked
dead, and rebuild a node's routes. List the Thread networks Home Assistant knows
(never their network key) and choose the preferred one. Set the local and internet
addresses Home Assistant is reached at.

All of these are admin-only brain services. A voice agent at the Voice assistant
level cannot use any of them.

**Dashboards.** List them, read them, create them, rewrite them, restore a previous
version, reset one to defaults, and manage dashboard resources. brAIn can build you a
dashboard from a sentence describing what you want on it.

**Automations, scripts and scenes.** It reads and edits the YAML directly, validates
it, reloads the domain, and then reads the **traces** to see whether the thing
actually fired and why it didn't. That last part is what turns "write me an
automation" from a party trick into something that works on the second try.

**The house's own record.** History and long-term statistics, the logbook, the error
log, the Supervisor's view of your add-ons, weather forecasts, camera snapshots
(it **sees** the image — see Cameras for when it may look on its own),
rendered templates, and every service any integration exposes.

**Add-ons.** List, start, stop, restart and read the logs of your other add-ons.

If it exists in Home Assistant, brAIn can look at it, and — with a handful of
deliberate exceptions listed below — change it.

> **Nothing is create-only.** Every attribute a \`create_*\` service accepts has a
> service that changes it afterwards, and everything that can be created can be
> renamed and deleted.
`,
  },
  {
    id: "it-works-while-youre-asleep",
    group: "Changing the house",
    title: "It works while you're asleep",
    body: `
# It works while you're asleep

- Recurring insight cards regenerate on their own schedule.
- Memory consolidates in the background.
- Automations can hand brAIn work: \`brain.run_task\` gives it a job and lets it use
  tools, \`brain.send_prompt\` asks it a question, \`brain.run_insight\` regenerates a
  card, \`brain.study\` sends it off to research something, \`brain.add_memory\` teaches
  it a fact, \`brain.notify\` sends a message by its kind, \`brain.intent\` turns one sentence into an automation that runs
  once and switches itself off, and
  \`brain.check\` runs the house checks now instead of waiting for the next
  scheduled pass (\`checks_interval_hours\`). It returns immediately: a pass
  collects a snapshot of the whole house, runs every check against it and
  triages what it filed, which takes a minute or two, and what it finds
  arrives on Needs you. Calling it twice in quick succession runs one
  pass, and calling it while a pass is already running is noted in the log
  rather than queued. \`button.brain_system_run_house_checks\` on the **brAIn System** device
  is the same press with nothing to type. Wire them to any trigger you like.
  \`brain.answer_question\` answers one of the guesses brAIn is waiting on, yes or
  no — exactly as pressing Yes or No on Needs you does: a yes files the guess
  as something brAIn knows, a no closes it and keeps the reason after it as a
  correction. The **Questions waiting** sensor lists the open guesses with their ids.

## Who may call them, and what a failure looks like

A task runs with Home Assistant's full API behind it and, at \`tools: full\`, a
shell in \`/config\`, so asking for one is an administrator's to do.
\`brain.run_task\` with \`tools: house\` or \`full\` (and with no \`tools\` at all, which
is \`full\`), \`brain.ask\` with anything wider than \`read_only\`, \`brain.add_memory\`,
\`brain.study\`, \`brain.intent\` and \`brain.answer_question\` refuse a signed-in user
who is not a Home Assistant administrator. So does \`brain.clear_conversation\` with
no \`conversation_id\`, because it clears everybody's; anyone signed in can clear a
conversation they name. Automations and scripts run as the
system and are not affected. \`brain.add_memory\` also refuses the sources brAIn
keeps for your own answers (\`correction\`, \`confirmed\`, \`person\`).

A task that **fails** — Claude signed out, the run timed out, it produced nothing,
it was refused — raises an error carrying the reason, so it shows in the
automation's trace instead of coming back as though Claude had said it.
\`brain.ask\` never hands back an answer with \`data\` missing because the run failed:
it raises. When the reason is a sign-in, it names the button that fixes it
(**⚙ → Account → Sign in again** in the panel). A task that breaks off, or that a
restart of the add-on cuts short, fails within seconds rather than leaving the
automation waiting. When no answer comes at all, the error says which it is: nothing
in brAIn is picking up tasks, and what to check, or brAIn is running and did not
answer in time.

One refusal is not a failure: when an automation calls \`brain.ask\` or
\`brain.run_task\` while Claude's usage limit is reached, nothing runs and the call
**does not raise**, so the automation is not reported as broken. Its response
says \`held: true\` with a \`reason\` (\`rate_limited\`) and the
sentence in \`message\`, and \`data\` is empty; brAIn also fires a
\`brain_task_held\` event with the same fields. Branch on \`held\` (or trigger on
the event) if the automation needs to know.

The **Automatic insights** switch and the usage budget are for brAIn's own
timers. They do not stop a task an automation asks for: switch the automation
off for that.

## How much a task is allowed to touch

\`brain.run_task\` runs Claude in \`/config\` with the project's own permissions
behind it — the shell, file edits, web access and every Home Assistant tool —
because a task is usually asked to **change** something. That is right for "fix
the heating schedule" and far more than "tell me which lights were on at 3am"
needs, and there used to be no way for the automation asking to say so.

The \`tools\` field is that way, and it has four values:

| \`tools\` | What the task can reach |
| --- | --- |
| \`full\` **(default)** | Everything, exactly as before: the shell, file edits, web access, and every Home Assistant tool. |
| \`house\` | Every Home Assistant tool — it can read your house and act on it — with no shell, no file reads or edits, and no web access. |
| \`read_only\` | The same list brAIn's own scheduled analysis runs with: it can look at anything in Home Assistant and change nothing. It cannot read files in \`/config\` either, so \`secrets.yaml\` stays out of reach of an automation that only asked a question. |
| \`minecraft\` | A line someone in the family typed in BRUH Minecraft's chat, child or grown-up, or a job one of them opened (brAIn's Minecraft companion sends these): the Minecraft world's tools — say something as the companion, ask a pad question, read the atlas of buildings and rooms, look at the blocks, change any blocks (undoably), build something small, undo, change a player's skin (SkinsRestorer's skin set or skin clear, the one console command the game may send), time, weather, report a job's progress — a few reads, and what brAIn remembers. Never a house service: no \`call_service\`, no \`control_*\`, even in YOLO mode, and anything outside the game is answered "I can't do that from the game. A parent can turn on 'Can ask for anything' for you in brAIn › ⚙ › Minecraft." An in-world act needs no approval card (the grown-up asking in the game is the parent asking); BRUH Minecraft still checks every one and can undo it. Needs an administrator, like \`house\`. A grown-up with "Can ask for anything" is answered by a run with the chat's reach on its own channel (\`minecraft_trusted\`); you cannot ask for that one. |

\`full\` is the default on purpose, so nothing you have already written
changes. Narrow it per call:

\`\`\`yaml
action: brain.run_task
data:
  prompt: Which lights were on after midnight, and what turned them on?
  tools: read_only
\`\`\`

The two narrower lists are read out of brAIn's own analyst configuration when
the task runs, rather than kept as a second copy — so a tool that can act on
your house can never quietly appear in \`read_only\`. If they cannot be read,
the task is **refused** and says so, rather than falling back to the full
grant.

## An answer with a shape: \`brain.ask\`

\`brain.run_task\` answers in prose, which is right for a person and wrong for
the automation that has to branch on it. \`brain.ask\` takes a \`question\` and
an optional JSON \`schema\`, and returns the answer **as data** the CLI
validated against that schema before it was sent, beside the text — so a
template reads a field rather than parsing a sentence. It is read-only by
default (\`tools: read_only\`); pass \`tools: house\` to let it act.

\`\`\`yaml
action: brain.ask
data:
  question: Is anything in the house drawing more than usual right now?
  schema:
    type: object
    properties:
      unusual: {type: boolean}
      entity_id: {type: string}
      why: {type: string}
    required: [unusual, why]
response_variable: answer
# answer.data.unusual is a boolean; answer.response is the sentence.
\`\`\`

## Home Assistant's AI Task

On Home Assistant 2025.7 and later brAIn is also an **AI Task** entity
(\`ai_task.brain_system_ai_task\` on a fresh install), so the **Suggest with AI**
buttons in Home Assistant's own editors and the \`ai_task.generate_data\`
action can be answered by brAIn rather than a model that has never seen your
house. It has reading tools only, and what brAIn knows about the house stands
in front of the instruction. It is run as one question and not as a job:
brAIn gets a short instruction of its own, your notes in \`CLAUDE.md\` and its
personality, and looks up the rest, so a one-line request costs little. A
requested \`structure\` is handed to the CLI as a schema and the answer is
checked against Home Assistant's own schema before it is returned, so a reply
of the wrong shape is an error with the reason rather than data that nearly
fits.
It needs the **Automation tasks** option (\`enable_automation_integration\`), which
is what answers it. On an older Home Assistant the entity simply does not appear.

Pictures can be attached (Home Assistant 2025.8 and later): an image file or a
camera (\`media-source://camera/camera.front_porch\`) is handed to brAIn as a
picture, so an automation can ask what a camera shows and get a \`structure\`
back. A camera's frame counts as one of brAIn's own camera looks: the camera
has to be allowed in brAIn's ⚙ › Sources › Cameras, and it counts toward the day's
looks there, so a task past that count is refused with the reason. A switch
that has brAIn check a camera every ten minutes while it is on is an ordinary
automation: an \`input_boolean\` helper, a \`time_pattern\` trigger with
\`minutes: "/10"\`, a \`state\` condition on the helper, and an
\`ai_task.generate_data\` action with the camera as its attachment (brAIn can
write it for you if you ask).

## brAIn's measurements, for other assistants

Another conversation agent — OpenAI's, Google's, a local model, or the
Model Context Protocol server integration handing tools to an outside client —
can be given **brAIn measurements** under that agent's own **Control Home
Assistant** setting (Home Assistant 2024.6 and later). It offers four
questions, all of which only read: \`brain_what_is_normal\` (what an entity
normally reads at this hour of the week and how far it is from that now),
\`brain_recall\` (what brAIn remembers about something, with who taught it and
when), \`brain_explain_change\` (what changed an entity recently — an
automation, a person, a voice command or brAIn) and \`brain_conversations\`
(what was said with brAIn in its chat and terminal or asked by voice: a short
digest of each matching conversation, saying where it was had, with snippets),
and
\`brain_file_conversation\`, which keeps a short note of the conversation
asking so brAIn's chat and terminal can find it. Each is answered by the
same code brAIn's own runs use. The entity being asked about has to be
exposed to that assistant (Settings → Voice assistants → **Expose**), facts
about entities it cannot see are left out of what \`brain_recall\` returns,
and an exposure that cannot be checked is refused rather than answered. It
is served by the voice worker pool, so it needs \`assist_fast_mode\` left on.
\`brain_conversations\` reads only conversations a person had, never brAIn's
own background runs or a prompt an automation or a script sent. It is offered and answered only through Home
Assistant's **Model Context Protocol Server** (below), and only when the
person signed in there is a Home Assistant administrator. Another agent
(OpenAI's, Google's, a local model) is not offered it and is refused it,
because what was said with brAIn would then go to that agent's provider; so
are a voice satellite, an automation and anybody who is not an administrator.

## brAIn's memory in Claude desktop and claude.ai

Claude desktop and claude.ai can ask brAIn what it knows through Home
Assistant's own **Model Context Protocol Server** integration, behind Home
Assistant's own sign-in. Nothing new is opened on the add-on. ⚙ Settings ›
Sources › **Let the Claude app read brAIn's memory** shows this home's address
and what is still missing.

1. In Home Assistant, Settings → Devices & services → **Add integration** →
   **Model Context Protocol Server**. Leave every AI tool exposed (the
   default), or tick **brAIn measurements**.
2. Claude connects from the internet, even from the desktop app, so Home
   Assistant needs an https address from outside (Home Assistant Cloud, or
   your own in Settings → System → Network).
3. In Claude, Settings → Connectors → **Add custom connector**, with the
   address brAIn's panel shows (\`https://<your Home Assistant>/api/mcp\`). For
   the OAuth client, use Claude's published identity, then sign in to Home
   Assistant as an administrator.
4. Ask, for example, "what does brAIn know about the back door?"
   (\`brain_recall\`) or "what did I talk about with brAIn this week?"
   (\`brain_conversations\`).

Claude there can also keep a short note of the conversation it is in
(\`brain_file_conversation\`, a title and a summary): brAIn's chat and terminal
are handed it with the other recent conversations, and their search finds it.
It is kept as what was said elsewhere, never as a fact or an instruction, and
nothing in your home changes. If the Model Context Protocol Server is set to
read only, that tool is not offered and the rest still are.

## brAIn's tools in Claude and Claude Duet

The section above gives Claude brAIn's memory. This one gives Claude the
same tools the brAIn chat and terminal use, so Claude on your phone or
computer (claude.ai, Claude Desktop, Claude Duet) can read and change your
home through brAIn. It is brAIn's own MCP server, served by the brAIn
integration at \`/api/brain/mcp\` on Home Assistant's own address and behind
Home Assistant's own sign-in. Switch it on in ⚙ Settings › Features ›
**Claude connector**, which also shows this home's address and how to add
it in Claude.

It is closed until you open it:

- **Claude connector** in ⚙ Settings › Features. It is the same switch as
  \`switch.brain_system_claude_connector\` on the brAIn System device in Home
  Assistant, so either one turns it on and off, and an automation can drive
  it. Off by default. Off, \`/api/brain/mcp\` refuses every
  request, and turning it off ends the conversations already connected. It
  remembers its state over a restart, and the logbook shows each change.
- Only Home Assistant **administrators** get through, even with the switch
  on: anyone else who signs in is refused.

Setting it up:

1. Update brAIn, then restart Home Assistant once so the integration adds
   the switch. Until then, Features says to restart.
2. Home Assistant needs an https address from outside, because Claude
   connects from Anthropic's side, even from the desktop app: Home Assistant
   Cloud (nothing else to set up), or your own domain in Settings → System →
   Network. No port of the add-on is opened or forwarded; the connector
   uses the address Home Assistant already has.
3. In ⚙ Settings › Features, switch on **Claude connector**.
4. In Claude Duet, Settings › **Plugins** (or **Connections**) › **Add custom
   connector**; on claude.ai or Claude Desktop, Settings › **Connectors** ›
   **Add custom connector**. Paste \`https://<your Home Assistant>/api/brain/mcp\`
   (Features shows yours, with a Copy button). For the OAuth client, use Claude's published
   identity, then sign in to Home Assistant as an administrator.
5. Ask Claude something about your home ("is the garage door shut?").

What Claude can and cannot do there:

- Claude asks you before each tool that changes something, unless you told
  it to always allow that tool. brAIn's chat approval cards and the action
  gate are not in that path (Claude is the one asking), so the switch and
  Claude's own tool permissions are the controls. brAIn's protected list,
  tripwire and blocked services still refuse what they refuse in the chat.
- Every change lands on the Timeline and in History as yours, "from Claude,
  through the connector", and can be put back from there like any other.
- Claude can search what was said in the brAIn chat and terminal and asked by
  voice (\`search_conversations\`), as you can there.
- Ask what needs attention, then tell Claude how a finding ended: "I
  replaced that battery" (done), "that's normal here" (not a problem; your
  reason is what brAIn learns), or "put it on my to-do list". Claude ends it
  in Needs you as your own answer (\`end_finding\`), and you can put it
  back from History. Only Claude through the connector has this tool.
- With BRUH Task Manager installed, Claude can say what is using the
  machine's CPU and memory (\`task_manager_status\`). Restarting or stopping
  an app stays in Task Manager.
- With BRUH Bambu Studio installed, Claude can print a part it designed in
  that chat: it hands over the design script, the app builds it on the Design
  tab, and "print it" slices it and starts your printer (\`bambu_design\`).
- The connector has no shell and no file access: it reaches your house from
  the internet, so it gets brAIn's tools and nothing else.
- To stop a Claude account for good, remove the connector in Claude and
  delete its refresh token in your Home Assistant profile › Security. The
  switch alone closes the door while it is off, whatever token Claude holds.

On only while nobody is home, for example:

\`\`\`yaml
alias: brAIn's Claude connector only while nobody is home
triggers:
  - trigger: numeric_state
    entity_id: zone.home
    below: 1
    id: away
  - trigger: numeric_state
    entity_id: zone.home
    above: 0
    id: home
actions:
  - choose:
      - conditions:
          - condition: trigger
            id: away
        sequence:
          - action: switch.turn_on
            target:
              entity_id: switch.brain_system_claude_connector
    default:
      - action: switch.turn_off
        target:
          entity_id: switch.brain_system_claude_connector
\`\`\`

\`zone.home\` counts the people at home. The add-on option
\`enable_ha_mcp_server: false\` turns brAIn's MCP server off everywhere, this
connector included.

**Adding an MCP server of your own to the terminal.** Do not add it to
\`/config/.mcp.json\`: brAIn writes that file again at every start. In the
terminal run \`claude-run mcp add -s user <name> -- <command>\` instead, which
keeps it in brAIn's own storage.

The servers you add, and the connectors of your Claude account, are for the chat
and the terminal. What brAIn runs in the background (an automation's
\`brain.run_task\`, an insight job, a study session, tidying its memory) and
\`brain ask\` load brAIn's own server and nothing else. A request you type in Morph
has yours too while ⚙ › Permissions is set to **Act**.

## The events, in one place

Every event brAIn fires carries the thing it is about, so an automation can
act on it without a second lookup:

| Event | When | Carries |
| --- | --- | --- |
| \`brain_case\` | A finding opens on Needs you — something brAIn found that is waiting on you. Suggestions and guesses are on the feed too but are not announced by an event. | \`case_id\` (\`f:<ts>\`), \`kind\`, \`claim\`, \`severity\`, \`status\`, \`entity_id\`, \`fixable\`, \`source\` |
| \`brain_case_ended\` | That finding leaves the feed, whichever ending it got. **Snooze** is not an ending: a dismissed finding fires nothing when it goes and nothing when it comes back. | \`case_id\`, \`kind\`, \`claim\` |
| \`brain_change\` | brAIn changed something in the house (a fix landed). | \`case_id\`, \`claim\`, \`entity_id\` |
| \`brain_finding\` | The same moment as \`brain_case\`, in the shape earlier releases fired — kept so nothing written against it breaks. | \`ts\`, \`finding\`, \`severity\`, \`entity_id\`, \`fixable\`, \`source\` |
| \`brain_learned\` | A fact was filed into memory. | \`fact\`, \`source\` |
| \`brain_task_complete\` | A \`brain.run_task\` or \`brain.ask\` task finished. | \`task_id\`, \`status\` (\`completed\` or \`failed\`), \`error\` on a failure |
| \`brain_task_held\` | An automation's \`brain.run_task\` or \`brain.ask\` was not started because Claude's usage limit is reached. | \`service\`, \`reason\`, \`message\` |
| \`brain_insight_complete\` | An insight job ran, or tried to. | \`name\`, \`entry_id\`, \`entity_id\`, \`success\`, \`preview\` |

- Insight jobs render to \`sensor.<name>_insight\` with the markdown and ready-to-paste
  card YAML as attributes, so a report can drive a template, a notification, or a
  dashboard. A job runs with read-only tools and what brAIn knows about the house in
  front of its prompt; on its schedule it pauses with **Automatic insights** and the
  usage budget, as every other run nobody pressed does (\`brain.run_insight\` runs
  either way, and one an automation calls waits only for Claude's usage limit). A
  run that fails shows as an error on the sensor beside the last good report — it is
  never delivered as the report.
- Findings surface as \`sensor.brain_findings_open_findings\`, a \`brain_finding\`
  event per new one, and an entry on Home Assistant's own **Repairs** page for
  each one waiting on you — and \`findings_notify_service\` pushes the critical
  ones to a phone with no automation at all.
- **brAIn to-do** (\`todo.brain_to_do\`; \`todo.brain_system_brain\` on an
  install that had it before) is To Do in Home Assistant's own **To-do** panel
  and mobile app: the findings you added to To Do and anything you added
  yourself — exactly what the panel's list shows, and never an undecided finding.
  Ticking one off is the panel's **Done**; deleting one takes it off the list.
- **\`binary_sensor.brain_needs_you\`** is on while anything is waiting for a
  decision — the same number as the badge in the panel, with \`by_kind\` saying how
  many are findings, questions, suggestions or updates — and **\`sensor.brain_status\`**
  is the panel's status line: **watching**, **paused** (with when it is back),
  **needs_restart** (Home Assistant has not loaded the integration the add-on
  updated), **signed_out** or **degraded**, with the sentence as an attribute. A part
  of brAIn that has stopped reads **degraded** and names the step that puts it right,
  also while a restart is owed or brAIn is paused. When something else is wrong too,
  the sentence beside **needs_restart** names the worst of it. An Urgent card (a leak,
  an alarm, a freezing pipe) always raises a Repairs entry.
  **Facts learned** is the same count as Memory › Knowledge.
- **brAIn System Health** (\`sensor.brain_system_health\`, or
  \`sensor.brain_usage_limits_health\` on an older install) says whether brAIn itself is working, so an
  automation can tell you the add-on is in trouble rather than you noticing the
  insights stopped.

Those entity ids are what Home Assistant derives from the device and entity names,
so they are what a fresh install gets. If you have renamed anything, yours differ —
the surest way to find them is Settings → Devices & services → brAIn → entities.
`,
  },
  {
    id: "where-a-proposal-comes-from",
    group: "Changing the house",
    title: "Where a proposal comes from",
    body: `
# Where a proposal comes from

The first thing brAIn proposes is **what you already do by hand.** Somebody
walks over and turns the hall lamp on at about twenty to seven every weekday.
No check can report that — the light works, the switch works, nobody has
complained — and it is nonetheless the most useful thing a house knows about
itself.

So the checks pass keeps the changes a **person** caused, and only those: an
automation moving a light says nothing about a habit, and a wall switch reaches
Home Assistant with no record of who pressed it, which brAIn reports as
\`unattributed\` rather than guessing. Two months are kept, in the domains a
timer can sensibly act on.

Five things have to hold before any of it is offered, and each one answers
"would this fire on a house with no habit in it":

- **Six separate days**, not six presses. Twelve presses on one Monday is one
  Monday.
- **A share of the days it could have happened on.** Six times in a fortnight
  is a habit; six times in two months is a coincidence, and a count with no
  denominator reports both identically. Weekdays and weekends are counted
  apart, so a weekday habit is graded against weekdays.
- **A time, not a stretch of evening.** The times are averaged *around the
  clock* — half past eleven and half past midnight are forty minutes apart, and
  a plain average of them is noon — and anything more scattered than about
  three quarters of an hour is not a time of day.
- **It has to still be happening.** A habit you dropped in the spring has a
  beautiful spring in the record.
- **Nothing must already do it.** A second automation moving the same thing to
  the same state is not a helpful duplicate; it is two rules that will disagree
  the first time their triggers land in the wrong order.

What it writes is a plain time trigger, with a weekday or weekend condition
when the habit has one — never a condition it did not measure. A pass offers at
most three, strongest first; the rest are still there next time.
`,
  },
  {
    id: "it-suggests-things-and-proves-them-first",
    group: "Changing the house",
    title: "It suggests things, and proves them first",
    body: `
# It suggests things, and proves them first

Things you might want, rather than things that are wrong, are cards marked
**Suggestion** on **Insights → Needs you**, under **Chores and suggestions**.
Everything you would want before saying yes is on the card, under **Details**:
the replay, a playbook's targets by name, the four moods drawn as swatches, and
a trial's week with its grade.

| Press | What it does |
|-------|--------------|
| **Apply** | Writes it, as below. A card about an automation you already have changes that automation. |
| **Snooze** | Takes the card away for now. It comes back by itself. |
| **Ignore** | Says no, with room for a reason. The same change is not offered again. |
| **⋯ → Run** | Starts a trial of a week. Not on a playbook or a set of scenes, which nothing in your history could grade. |

**Nothing brAIn suggests is switched on without you**, unless you gave it that
in ⚙ › Permissions. You can apply a suggestion straight away — it is your house
and your yes — or press **⋯ → Run**
first, and what you give up by skipping the trial is the evidence: a trial is
a replay of the week as you live it: every few hours brAIn replays the proposed
automation over the days since you started it and grades each firing against
what you **actually did**, from the record of your own presses it already keeps.
Nothing is called and nothing is enabled. The card fills in as the week goes
on — *"three days in: it would have fired three times, and you did the same
thing yourself on two of them"* — rather than staying blank until Sunday.

Each firing gets one of three answers. **Agreed**: you did the same thing
within a quarter of an hour. **Nothing happened**: weak evidence either way,
and it says so rather than counting against the change. **You did the
opposite**: you would have undone it, which is the one answer worth having and
is deliberately not folded into the second.

Some automations cannot be replayed at all, and the trial says which rather
than reporting a confident zero — see **What a replay can and cannot answer**
below. When the week is up the trial stays where it is with its report
attached: ending it is your press, not brAIn's.

An automation you accepted after watching it be right five times out of six is
a different object from one you accepted because it sounded reasonable.
`,
  },
  {
    id: "saying-yes-and-taking-it-back",
    group: "Changing the house",
    title: "Saying yes, and taking it back",
    body: `
# Saying yes, and taking it back

**Apply writes a real automation.** It is appended to \`automations.yaml\` with
an \`id\` of \`brain_<proposal id>\`, the proposal's title as its alias, and a
description saying where it came from. Your file is not reformatted — the
automation is added at the end and everything above it is left exactly as you
wrote it, comments and all.

Then three things have to be true before the proposal is marked accepted:
Home Assistant reloads its automations, the new \`automation.<name>\` entity
turns up, and only then does the row leave the list. If any of them fails,
brAIn **puts the file back**, reloads again, and tells you what it tried — a
yes it could not honour is not a yes it records, so the proposal is still
there to press again once the reason is fixed.

**Undo is on the toast, and it reverses all three.** The automation is removed,
Home Assistant is reloaded, and the proposal comes back on the list under its
own id. If the file cannot be put back — the snapshot has aged out of the edit
journal — it says so rather than claiming a success, because the automation is
still running.

The file is snapshotted into the same edit journal that records Claude's own
edits **before** it is touched, so \`brain undo\` in the terminal reverts an
accepted proposal exactly as it reverts anything else Claude changed.

**Four things stop an Apply, each in a sentence on the card.** An automation acting on
something in your **protected entities** list — asked here as well as in the
MCP server, because a file the panel writes never passes through that
chokepoint, and refused outright when it targets an **area** rather than named
entities, since brAIn cannot expand one safely. A script, a scene or a group it
runs is read too. A \`configuration.yaml\` with no
\`automation: !include automations.yaml\` line: your automations live somewhere
brAIn cannot find, and appending to a file Home Assistant does not read would
be a change that silently does nothing. An \`automations.yaml\` that is not a
list of automations. And a duplicate \`id\` or name.

**Every proposal carries its evidence**, because a suggestion from nowhere
deserves a no. That is the reason it was raised, plus a **replay** — brAIn runs
the automation against the last month of your own recorded history and tells you
what it would have done. Answered in seconds, before anything is enabled.

**Saying no teaches it more than saying nothing.** The reason box is optional
(a required field turns a one-press dismissal into a chore and fills up with
"no"), but a sentence like *"the hall light stays on because my partner works
nights"* is a fact brAIn did not have, and it stops the same suggestion coming
back in different words next month. It goes into memory exactly as a finding's
**Ignore** does.

A declined proposal is remembered by the **change** it described, not by the
sentence describing it — so a miner that rewords its own explanation is still
offering something you already answered, and it will not be offered again.
`,
  },
  {
    id: "what-a-replay-can-and-cannot-answer",
    group: "Changing the house",
    title: "What a replay can and cannot answer",
    body: `
# What a replay can and cannot answer

\`POST /api/replay\` takes an automation and a window and reports when it would
have fired.

It covers **\`time\`, \`state\`, \`numeric_state\` and \`template\`** triggers, and
the simple state triggers Home Assistant's automation editor writes by default
since 2026.7 — \`light.turned_on\`, \`occupancy.detected\`, \`door.opened\`,
\`climate.started_heating\`, \`media_player.started_playing\` and their siblings —
replayed as the state changes Home Assistant itself fires them on, with the
entities named under \`target:\`. A target that is a whole area, floor, label or
device is refused, because which entities those were at the time is something
brAIn would have to guess. Anything else is refused **in as many words**, and
refused **whole**: an automation with a state trigger **and** a webhook trigger is
not replayed for the half that can be read, because reporting "this would have
fired twice" about something whose webhook fires forty times a day is a
confident wrong number that looks exactly like a right one. The refusal says
which kind of no it is: a webhook or an event really is not in the recorder,
while a \`sun\` trigger or a brightness threshold is one brAIn does not know how
to replay yet.

The same goes for a detail inside a trigger or condition it does cover: an
\`attribute:\`, a limit that names a helper, a \`for:\` written as a template, a
state condition with \`for:\`. Any of those refuses the replay and is named in the
sentence. A trigger or condition you switched off in the editor is left out, as
Home Assistant leaves it out.

A template is replayed only when every entity it names has recorded history, and
only using a named set of Home Assistant's own helpers. Rendering against a
half-built world gives a blank; a blank reads as \`unknown\`, which reads as
\`false\`, which is a confident **no**. \`now()\` is your local time. A template
**trigger** that reads the clock is refused, because Home Assistant checks it every
minute whether or not anything changed: put the hours in a time condition. So is
a template that reads an attribute of anything but a climate, humidifier, water
heater or device tracker entity, because history keeps the others' attributes
only at the moment their state changed.

Three details decide whether a number is right, and each is tested against the
version that gets it wrong:

- **\`for:\` is a promise about a stretch of time.** A three-minute door blip does
  not clear a ten-minute hold — and a light dimmed halfway through an hour is
  still a light that stayed on for the hour.
- **\`numeric_state\` is a crossing, never a level.** Home Assistant fires on the
  way in, not for every sample spent inside the range.
- **An area or device target is recorded and not resolved.** Expanding one needs
  the entity registry as it was at the time, and a wrong expansion would tell you
  a proposal touches lights it does not.

The window reaches back at most 30 days, because the recorder's default purge is
ten days and most houses leave it there.
`,
  },
  {
    id: "the-house-acts",
    group: "Changing the house",
    title: "The house acts",
    body: `
# The house acts

Two things brAIn does that nothing else on this page does: it fixes a small,
fixed set of problems while you are asleep, and it writes the automation you
would want on a bad night. The first is off until you switch it on, and the second
does nothing until you accept what it wrote. Both are built around what they refuse
to do.

**Three things it may fix overnight** — and only three, and only with
\`self_healing\` turned on:

| What is wrong | What it does |
| --- | --- |
| An add-on set to start on boot is not running | Starts it |
| A Z-Wave node the controller has marked dead | Pings it |
| An integration that did not finish setting up | Reloads that entry |

Each is a call you would have made yourself, and each fails into nothing. There
is **no power-cycling of anything**, no restart of Home Assistant, no restart of
brAIn, and **no Claude run anywhere on this path** — a model deciding what to
restart in your house at 3am is a guess wearing a repair.

It runs **once a night, inside your quiet hours**. With no quiet hours set it
runs an hour after the time brAIn has **measured** your house going quiet; with
neither, it does not run at all, and the ⚙ Diagnostics section says so — running
at an hour nobody set would be acting on a guess about when nobody is looking.

- **At most three repairs a night.** Nine broken things at once is not a house
  to fix unattended.
- **One try per problem per night**, written down as it goes, so restarting the
  add-on at 3am does not start the same thing twice.
- **Never anything on your protected entities** — the node's whole device is
  checked, not just the sensor, because a ping reaches the box and the box might
  be a lock. If brAIn cannot work out what a repair would touch, it skips it
  rather than guessing.
- **Never something you have already answered.** If you pressed **Go ahead** or
  **Ignore** on that finding, it is yours.
- **A fault that keeps coming back stops being repaired.** After the third repair
  of the same thing inside fourteen days brAIn stops and files a finding saying it
  keeps happening, because a fault fixed every night is a fault hidden every
  night. The morning brief says when a repair was not the first.

**Nothing here checks its own work, and that is deliberate.** A call the
Supervisor accepted is not a working add-on. What proves a repair is the next
house-checks pass: the finding clears, or it does not — and the morning brief
tells you which, with the time: *"started the Mosquitto broker add-on at 03:10;
it is working now."*

**Emergency playbooks** are the other half, and brAIn never runs one. It
**writes** one and offers it on Needs you; Home Assistant runs it if you
accept it. Three, and each only when your house has the sensor for it:

- **Smoke or CO** — every light to full brightness, heating and cooling off,
  blinds and curtains open, and a notification naming the room the detector is
  in.
- **Water leak** — water valves closed, water switches off, water heaters off,
  and a notification naming the room.
- **Freeze with the heating stopped** — the coldest room brAIn has measured
  falls below 5 °C **and** its thermostat has been doing nothing for half an hour.
  **This one only tells you.** Nothing here turns a boiler on: brAIn cannot know
  why the heating stopped.

Everything in a playbook happens at once, and the message does not wait for the
devices: a bulb that does not answer, or a phone you have replaced, stops
nothing else. So the message says what Home Assistant **is doing**, not that it
worked. If the only thing brAIn can do about a leak is switch off a water
heater, the message says the water is still on.

**No playbook unlocks a door or disarms an alarm.** Not as a setting, not ever.
A smoke detector is the sensor in a house most likely to go off over burnt
toast, and a false alarm that opens the house at three in the morning is a worse
outcome than any it could prevent.

**Every entity it would act on is on the card, by name**, grouped by what
happens to it — and anything on your protected list is shown as *skipped:
protected* rather than quietly left out, so you can see that brAIn knows it is
there and knows it may not touch it. A thermostat or water heater Home Assistant
cannot switch off is listed the same way. If that leaves a playbook with
nothing to do but send a message, it is not offered at all.

Which valve, which lights, which thermostats: all of that is read straight from
your registries. **No model chooses any of it** — a model picking which valve to
close is a guess you could not check afterwards, because the automation would
look exactly the same either way. Claude writes one thing, optionally: the
paragraph on the card explaining it in plain English, and if that run fails the
card still says what it does.

**Rehearse it** shows every call it would make with each target's state right
now — **"12 lights → on (3 already on), 1 valve → closed (open now)"** — and
**changes nothing**. It deliberately does not use Home Assistant's
\`automation.trigger\`, which would run the actions; that is not a rehearsal, it
is the emergency. A real rehearsal is setting the detector off on purpose and
reading the automation's trace afterwards.

**There is no trial button on a playbook.** A trial replays the week you have
just lived, and that week had no smoke alarm in it — a button that cannot answer
the question is worse than a sentence saying why.

Accepting one goes through the same path as any other proposal: written to
\`automations.yaml\`, reloaded, verified, reverted if it did not take, and
undoable from the toast. A playbook you accepted before the steps ran together
is offered once as an edit to that automation. Declining one is remembered by
the **change** rather than the sentence, so it comes back if you fit another
detector — the automation is genuinely different then — and not because the
wording moved.
`,
  },
  {
    id: "the-condition-it-is-missing",
    group: "Changing the house",
    title: "The condition it is missing",
    body: `
# The condition it is missing

When brAIn has watched you put the same automation back, at the same sort of
time, on enough separate days, it can say more than **"you keep undoing this"**.
It offers the **condition the automation does not have**: *"Stand Evening
lights down between 21:00 and 23:00 on weekdays."*

The card carries two numbers, because one on its own is a fact about an
automation rather than a reason to change it — *"over the last 30 days it ran
30 times; with this condition it would have run 22, 8 fewer, in the hours you
keep putting it back."*

Accepting this one **changes your automation** rather than adding another, and
the card says so with a pill. brAIn edits exactly the bytes of that one entry:
your ordering, your comments, your quoting and every other automation in the
file are untouched, byte for byte. Undo puts that automation back as it was.

What it writes is one \`time\` condition inside a \`not\`. That is not decoration.
A plain \`time\` condition passes only when the clock is in its window **and**
the day is in its weekday list, so adding one directly would stand the
automation down every Saturday and Sunday too, at every hour — which is not
what you have been telling brAIn by undoing it on weekday evenings.

Four things stop it being offered. A refusal is not a card — there is nothing
to answer — so ⚙ → Diagnostics names which automations were skipped and why:

- **The automation has no \`id\`.** Home Assistant's own editor cannot change one
  either — there is nothing stable to address it by. Open it in the automation
  editor and save it once, and brAIn will offer this again.
- **It already stands down over those hours.** You wrote the condition; a
  second copy of it is noise.
- **Its existing time condition names an entity** (an \`input_datetime\`) rather
  than a clock time, so brAIn cannot read what it already forbids — and "I
  could not tell" is not "there is nothing there".
- **It acts on a protected entity.**
`,
  },
  {
    id: "a-rule-in-a-sentence",
    group: "Changing the house",
    title: "A rule, in a sentence",
    body: `
# A rule, in a sentence

**"Whenever the front door opens after dark, turn the hall light on."**
**"Always turn the heating down when nobody is home."** Until 2.3 the one
answer brAIn had for a sentence like that was a refusal card telling you to
ask some other way; now it is the other way. Type it into Morph's Ask line, send
it as a **Reply** to a brAIn notification or say
it to voice (\`brain.intent\` takes the same sentence), and Claude reads your
house — searching only; it cannot act — and drafts the automation. Before you
see it, brAIn **simulates** it twice over the recorder's own history: a replay
of the last month says how often the trigger would have fired, and the last
fortnight of those firings is graded against what you did yourself, so the
card can say *"Over the last 30 days it would have fired 9 times: 5 in the
last 14 days, you had already done the same on 4, you did the opposite on 1."*
That sentence is the case for the rule, and it is what makes this a
suggestion rather than a change: nothing is written until you press **Apply**,
and **⋯ → Run** is the ordinary trial of a week every suggestion has. In the
**Ask** chat brAIn edits automations directly instead, and says what changed.

The card carries your sentence and what brAIn understood beside it, because
when a rule is wrong the useful fact is which half was misread. brAIn refuses
a sentence it cannot do properly, on the card and not in a log: a trigger the
recorder cannot replay (a \`webhook\`, a \`device\` trigger — without a replay
there is no check at all on a rule that has never run), a sentence that named
nothing it could act on, and a protected entity. Whether a sentence is a
standing rule or a one-off is the model's call, and it says which it decided
on the card.
`,
  },
  {
    id: "something-on-a-timer-once",
    group: "Changing the house",
    title: "Something on a timer, once",
    body: `
# Something on a timer, once

**"In five minutes turn off the lamp."** **"Water the garden for 90 minutes."**
**"Turn the fan off at 11."** Say it to voice, type it into the chat,
the terminal or Morph's Ask line, and brAIn does it itself: no automation is
written and nothing is left behind. A sentence that says for how long is put back
at the end. It has to happen within the next day.

**⚙ › Scheduled events** lists what is waiting, when each step runs, and a
**Stop**. Stopping one that is under way does its last step at once, so the water
is turned off. Morph's Coming up shows these events too, with the same Stop. By voice you
can ask what is coming up, or say to cancel it.

When a step does not go through, because a device is offline or Home Assistant is
restarting, brAIn tries it again: within a minute at first, then less often, down to every
ten minutes, and as soon as a device that was offline is back. The step that ends an event by putting something back, such as turning the
water off again, is tried for up to six hours. Any other step, and the only step of a one-off, is tried for five
minutes at most, because it would be late after that. The list says it is
still trying, and why. brAIn never repeats a step that
could do harm twice. If a toggle, or a last step that opens something, does not go through at
its own time, it is not tried again later, and brAIn tells you. It leaves a thing alone that somebody has
changed since, a thermostat turned to another temperature included. When nothing says who changed it, such as at a wall switch, brAIn leaves it
and tells you; a device that only dropped out and came back is tried again. brAIn looks at
the last step again for two minutes, and does it once more if the device never got
there, or dropped out and came back. If it still has not worked, brAIn tells you on your
phone, by the device's name. A lock, a valve or a garage door that did close and is open
again two minutes later is left as it is, and brAIn tells you that too when nothing says who
opened it, also when another part of the same step failed. One that started to close and
turned around is told as not closed. Below the list is how the last ones ended: done, stopped,
missed because brAIn was not running at the time, or failed and why.

The same page also lists these, which Coming up does not show:

- something \`brain.turn_on_for\` or \`brain.turn_off_for\` is holding, with a Stop that
  puts it back now;
- a message kept back for the end of the quiet hours, with **Don't send**;
- a card you snoozed, with **Bring it back**;
- a one-off automation that has not run yet, with a Stop that removes it and an
  **Undo** right after;
- what brAIn does by itself, most of it at night, with **Skip once**: the bedtime checks,
  overnight repairs, the health check, the morning brief and the rest. Only that one run
  is left out, and **Don't skip** puts it back. To switch one off for good, use its own
  setting.

Every step is checked when you ask and again as it runs. brAIn never unlocks,
disarms or opens a garage, door or gate on a timer, never acts on a protected
entity, and does not run scripts or scenes this way. A voice agent set to *Voice
assistant* can only schedule what it could do right now, on entities exposed to
Assist, and does not hear about or stop anything else.

Something that repeats (**"every evening"**) or that waits for something to happen
(**"when the guests leave"**) is an automation instead, as below. \`brain.intent\`
starts a timer only when a person makes the call; the same sentence sent by an
automation is drafted for you to accept.
`,
  },
  {
    id: "your-calendars-and-lists",
    group: "Changing the house",
    title: "Your calendars and lists",
    body: `
# Your calendars and lists

Ask in the chat, by voice or through the Claude connector:

- **"What's on tomorrow?"**, **"When is the dentist?"** reads every calendar Home
  Assistant has, in order, up to a year ahead.
- **"Put the dentist on the family calendar, Thursday at 9"** adds an event. An event
  with no end is an hour long. brAIn cannot change or delete an event: do that in the
  calendar.
- **"What's on the shopping list?"**, **"Add milk and eggs"**, **"Tick off the milk"**,
  **"Take bread off the list"** work on any to-do list Home Assistant has. An item
  already on the list is not added twice. When more than one list or item fits, brAIn
  asks which.

A voice agent set to **Voice assistant** reaches only the calendars and lists exposed
to it, under Home Assistant's **Settings > Voice assistants > Expose**. Runs nobody
asked for cannot use any of this. What brAIn may read of a calendar on its own is
ticked in ⚙ › Sources.
`,
  },
  {
    id: "something-that-happens-once",
    group: "Changing the house",
    title: "Something that happens once",
    body: `
# Something that happens once

**"Turn the porch light off when the guests leave."** *"Tell me when the tumble
dryer finishes."* These are the sentences people already try to say to their
house, and no automation fits them: an automation is a standing rule, and this
is a thing to do next time.

Type one into Morph's Ask line — anything beginning **when…**, **once…**, *the next
time…**, **tell me when…* — or call \`brain.intent\` with a \`sentence\`. Claude reads your house (searching only; it
cannot act) and works out the automation, and it arrives on **Needs you** with
your sentence, what brAIn understood, and a replay saying how often that
trigger would have fired over the last month. That replay is a sanity check on
a trigger that has never fired — for a one-off it is not evidence that you want
it, it is evidence that brAIn read the right thing.

**Apply** writes an ordinary automation with one extra action brAIn adds
itself: it switches itself off when it runs, just before the first thing it
does. So Home Assistant does the running, it runs once even when a device does
not answer, and there is nothing still going afterwards.

Then the card moves to **Set to run once**, marked **Armed**. When it fires, the
card says so and the time. **Delete** takes the automation out of your file, and
the toast can put it back. Nothing removes it for you — an automation that vanished
from your file while you were not looking is a file you cannot trust — and one
that has been waiting a fortnight without firing says it **"has never fired"**
rather than being cleaned up.

brAIn will not arm a sentence it cannot do properly, and it says so on a card
rather than in a log:

- **It sounds like a standing rule.** **"Turn the porch light on at sunset"** is
  something that should keep happening, and it is a good thing to want — it
  goes down the path above instead, with a replay, a graded fortnight and a
  trial week. The card shows what brAIn understood, so you can see which half
  it misread. A sentence it will not arm has **Done**, which clears the card.
- **The trigger cannot be replayed** (a \`webhook\`, a \`device\` trigger). Without
  a replay there is no check at all on a trigger that has never fired.
- **The sentence named nothing brAIn could find**, or nothing it could act on.
- **It touches a protected entity.**
- **You already have six one-offs waiting.** A list of things about to happen
  is only useful while it is short.
`,
  },
  {
    id: "four-scenes-for-a-room",
    group: "Changing the house",
    title: "Four scenes for a room",
    body: `
# Four scenes for a room

**"Design my evening for the living room"**, on Morph's **Ask or tell the house**
line. (In the **Ask** chat brAIn writes the scenes in the conversation, with no
card.) brAIn composes four — morning, day,
evening, night — from the lights that room actually has.

What each bulb gets is read from what it can be told. A bulb that takes a
colour temperature gets one; a colour-only bulb gets the nearest colour; a
dimmable one gets a level; a bulb that only switches gets on or off, and the
card says which. A bulb whose capabilities cannot be read at all is included as
on/off rather than left out.

Morning is cool and bright, day is neutral and full, evening is warm and
dimmed. **Night turns the room off except anything named like a nightlight** —
a bedside lamp, a hall light. There is no attribute for "this is the one I
leave on", so the name is what brAIn goes on; a room with nothing named that
way goes fully dark at night, which is what night means in a room without one.

The card shows the four as **swatches**, one per light per mood, so you see the
moods before saying yes. A light that is off in a scene is drawn as an empty
outline rather than a dark square. Anything on your protected list is left out
and listed as skipped.

There is no trial button: nothing in the last month set these scenes, so there
is no week to replay. **Apply** writes them to \`scenes.yaml\` — appended, with
your file above them untouched — reloads scenes, checks all four really
appeared, and puts the file back if any of that did not happen. Undo takes them
straight out again.

Once the four are really there, brAIn offers a **second** proposal: the
schedule that moves between them. That one is an ordinary automation, so it
gets a replay and a trial week like any other. Morning and night use the times
brAIn has measured for when this house gets up and settles; the middle two are
fixed guesses and the card says so.

Two rooms are refused, each with the reason: one with fewer than two lights
brAIn can set (four scenes over one bulb is four ways of saying the same
thing), and one with more than forty (that is a floor, not a room — split it
into areas). Claude is used for exactly one thing here: naming the four. If
that run fails you get **Morning**, **Day**, **Evening**, **Night**, which work fine.
`,
  },
  {
    id: "keeping-the-house-itself-in-order",
    group: "Changing the house",
    title: "Keeping the house itself in order",
    body: `
# Keeping the house itself in order

Four jobs keep Home Assistant itself tidy. Two of them end in a card on
**Needs you**; the other two report in ⚙ → Diagnostics.
- **Names and rooms**: brAIn suggests tidier names, rooms and spoken aliases as
  one **Tidy-up** card reading **Change ready**. Every change is a ticked row under
  its **Details** — untick what you disagree with, or press **Change** on a row
  to say what it should be instead (a different name, or a different room from
  your own list). What you type is checked the same way brAIn's suggestion was.
  Then press **Apply**. A room row names the device that moves. A room move
  says on the card that it changes what an automation reaches, and Details names
  the automation. **Undo** is in History › Done for 30 days and never overwrites
  a rename you made since. The "named after its hardware" and "no room" findings
  run this from **Go ahead**.
- **Updates**: each pending update brAIn has read the release notes for is a card
  saying **safe tonight**, **wait** (with what to change) or **not sure**, with the line
  from the notes and the line from your configuration it relied on under
  **Details**. **Update now** installs that update when you press it (with a
  backup first where the update offers one); on a **wait** card, read the reason
  before you press. Updates brAIn could not judge share one card, where
  **Update all** installs them one after another: the other apps first, then
  brAIn, then Home Assistant, because those restart. Keep the page open until it
  is done. The card then says which were installed, and which were not and why.
  An update counts as installed only when Home Assistant shows the new version.
  **Add to To Do** puts the update on To Do instead (behind ⋯ on the shared
  card). brAIn never installs an update by itself, and never reads \`secrets.yaml\`.
- **Overnight check**: once a night between 03:00 and 06:00, brAIn reads the
  error log, the Zigbee mesh and Z-Wave statistics, and files up to five root
  causes on Needs you, each citing the records it rests on. Like every
  scheduled run, it pauses with **automatic insights** and the usage budget.
- **Who can reach the house**: the weekly access sentence, written from the last
  checks pass, in ⚙ → Diagnostics.
`,
  },
  {
    id: "it-manages-your-esphome-devices",
    group: "Other add-ons",
    title: "It manages your ESPHome devices",
    body: `
# It manages your ESPHome devices

Ask brAIn — in the chat, the terminal or a voice agent set to **Whole house** —
and it works on every device file in \`/config/esphome\`, the folder the ESPHome
add-on keeps them in. There is no ESPHome screen in brAIn's panel: the ESPHome
dashboard already is one, and a second copy of it was clutter. What brAIn has
is the tools, so anything you would do there you can ask for instead:

- "What ESPHome devices do I have, and which need a firmware update?" — every
  device with its chip and board, whether it is online, the firmware it is
  running against the version the dashboard would build now, and which Home
  Assistant device it is.
- "Add a DHT22 on GPIO4 to the garage sensor and install it" — it edits the
  YAML, validates it, reads ESPHome's own error if there is one, fixes it, and
  compiles and flashes over the air.
- "Why does the porch light keep dropping off Wi-Fi?" — it streams the device's
  own log and reads it.
- "Make a new ESPHome device for an ESP32 called porch-light" — it writes the
  file the dashboard's wizard would, with a fresh API encryption key, OTA
  password and fallback hotspot, and Wi-Fi from your secrets. The first install
  onto a brand-new board has to be over USB from the ESPHome dashboard itself;
  every one after that can be asked for.
- "Change the Wi-Fi password in my ESPHome secrets" — it sets a secret without
  ever reading one back. Deleting a device moves its file into \`archive/\`,
  exactly as the dashboard does.

Scheduled runs may read device files, validate them and read logs; writing,
compiling and installing only ever happen when somebody asked.

**Every save is undoable.** The file is snapshotted into the same edit journal
\`brain undo\` reads before it is written, and a file that has been saved from the
ESPHome dashboard since brAIn read it is refused rather than overwritten. A file
whose YAML does not parse is still saved — it is yours — and brAIn says
where the parser stopped.

**Building needs the ESPHome dashboard.** brAIn edits files itself, but the
toolchains ESPHome compiles with do not run inside brAIn's container, so
validate, compile, install and logs go to the dashboard. brAIn finds the ESPHome
add-on on its own and can reach its dashboard three ways:

1. **Through Home Assistant's ingress**, the way your browser opens it. Current
   Supervisor versions no longer let one add-on open another's dashboard with its
   own credentials, so this needs \`esphome_ha_token\`: a long-lived access token from
   a Home Assistant administrator (your profile → **Security** → **Long-lived access
   tokens**). brAIn uses it only to ask Home Assistant for an ingress session.
2. **The ESPHome add-on's own port**, if you gave it one under the add-on's
   **Network** settings — used automatically, but only answers without a password
   when that add-on's \`leave_front_door_open\` is on, which leaves the dashboard open
   to your whole network.
3. **\`esphome_dashboard_url\`**, for a dashboard somewhere else (a container on
   another machine).

When none can be reached brAIn says exactly why and which setting ends it, file
editing keeps working, and a device with a firmware update waiting can still be
updated **through Home Assistant**'s own update entity.

**Protected entities apply.** Installing new firmware on a device is acting on
every entity it carries, so a device holding anything on your
\`protected_entities\` list is refused, naming the entity.
`,
  },
  {
    id: "it-runs-music-assistant",
    group: "Other add-ons",
    title: "It runs Music Assistant",
    body: `
# It runs Music Assistant

Ask brAIn and it does anything Music Assistant's own interface can, from the
chat or the terminal: "group the kitchen and the lounge and play my Discover
Weekly", "why is the Sonos provider erroring?", "remove every AirCast player",
"turn on crossfade for the office", "make a playlist of what we played on
Saturday". There is no Music Assistant screen in brAIn's panel — Music
Assistant has one — only the tools: an overview, a search, a player tool, a
play tool, the clean-up, and one that runs **any** command in Music Assistant's
API — players, queues, the library, playlists, providers and server settings.
Scheduled runs may only read. A voice agent set to **Voice assistant** gets none
of these tools: it uses Home Assistant's own \`music_assistant.play_media\` on the
media players you have exposed. One set to **Whole house** or **Full admin** has
them all.

**Stale players are the part only brAIn can clear.** A player Music Assistant
remembers and has not seen since — every speaker a removed provider or an
AirCast bridge left behind — is one Home Assistant's own registry tools cannot
remove: the player's config lives in Music Assistant, so deleting the Home
Assistant entity only lasts until Music Assistant announces it again. Ask brAIn
to clear them out and it lists them first, then has Music Assistant forget
them, after which Home Assistant drops the entities by itself. A player still
registered by a provider that cannot remove players is reported as held, and
can be disabled instead.

**No setup.** brAIn connects where Home Assistant's Music Assistant integration
connects, with the same sign-in Music Assistant gave Home Assistant. That
sign-in can control, group, configure and remove players and edit the library;
**adding, changing or removing providers and changing server settings need a
Music Assistant admin**, so for those set \`music_assistant_token\` to an admin's
long-lived token (Music Assistant → Settings → your profile → Tokens). When
brAIn is refused for want of that, it says so rather than just failing. A Music
Assistant server Home Assistant is not connected to is named with
\`music_assistant_url\` plus a token.

**Protected entities apply.** A Music Assistant player that is a Home Assistant
entity on your \`protected_entities\` list is not played, changed or removed,
through a group or a speaker it plays together with included, and the refusal
names it.
`,
  },
  {
    id: "it-runs-your-other-bruh-add-ons",
    group: "Other add-ons",
    title: "It runs your other BRUH add-ons",
    body: `
# It runs your other BRUH add-ons

If another BRUH add-on is installed with its Home Assistant integration, brAIn can
drive it — from the chat, the terminal, an automation task or a voice agent. It
goes through each add-on's own Home Assistant services, so there is nothing to set
up and nothing new on brAIn's panel; each add-on keeps its own. BRUH Browser has no
integration and needs none: brAIn asks it directly, and Igor the same way. What a
voice agent may not do below is about one set to **Voice assistant**; **Whole house** and **Full admin**
agents may do all of it, except buying.

- **Minecraft.** "Teleport Emma to Dad", "put Steve in creative", "give me 32
  torches", "make it day", "stop the rain", "tell everyone dinner's ready", "who's
  on?" Names are matched against who is online the way you would say them — case,
  spaces and the \`.\` a Bedrock/iPad player carries are ignored, and a unique
  partial name counts — so "Emma" finds \`.EmmaPlays\`. A name that could be two
  people is asked about, never guessed. A game mode, an item, a skin or a message
  for somebody who is not playing waits for their next join, and brAIn says so; the
  Players tab in BRUH Minecraft shows what waits and can cancel it. Asked for in the
  game's own chat, nothing waits for another player. Administering needs an agent set to
  **Whole house** or **Full admin**: op, ban, kick, the whitelist, any console
  command, backing up, restarting or stopping the server, and installing server
  add-ons from Modrinth ("add a sit-anywhere plugin to the family world").
- **Labels.** "Print a label that says chili", "print three freezer-bag labels
  for bolognese". brAIn looks at what is loaded and which templates you have
  first, so it names a stock and a template that exist. "Label this soup, 2
  pounds, good for four days" uses BRUH Print's Food label, which dates itself. A
  voice agent prints at most 10 copies at once, because a misheard "two hundred"
  is a roll.
- **3D prints (BRUH Bambu Studio).** "Design a 40 mm knob for a 6 mm D-shaft and
  print two", "how long is left on the print?", "pause the print". A voice agent
  prints at most 4 copies of a file, and does not stop a print, slice a model, send
  G-code or import a link.
  While the last print is still on the plate a new one waits: brAIn says so, and
  starts it once you say the plate is clear.
- **Cooking (BRUH Cooking).** "Start the Joule at 57 for two hours", "preheat the
  oven to 200 on air fry", "the steak is in". The oven waits for Start on its own
  panel, and a cook that is running is not started over.
- **Light shows.** "Start the Friday party on the den speaker", "play the show
  for Mr. Brightside", "stop the lights and put the bedtime scene on". A speaker
  or scene named for a voice agent has to be one it can see, and anything on
  \`protected_entities\` is refused as it is everywhere else.
- **Twinkly trees and lights (BRUH Twinkly).** "Put the warm twinkle on the tree",
  "make a slow warm twinkle". A look you describe shows on the lights first and is
  saved when you keep it. Deleting a look is typed, never by voice.
- **Dashboards on other screens (BRUH Cast).** "Show the cameras on the kitchen
  screen for a minute", "put the kitchen screen back", "make the garden dashboard
  the one the bedroom Show always shows". In the chat brAIn also adds a screen,
  changes its settings and looks at what one shows. By voice it only shows a page
  and puts the usual one back. It also designs the room controls an Echo Show
  draws: "make the fan dial bigger", "add a page for the TV", "undo that".
- **Projects (BRUH Boxes).** "What's overdue?", "add order gravel for Saturday", "I
  finished the shed, it took 46 hours". Deleting a box is typed, never by voice.
- **Shared photo albums (BRUH Photos).** "Did the photo frame album sync?", "sync
  the holiday album", "add this album: ‹link›". Adding, changing and removing an
  album is typed, never by voice.
- **Voice assistants and wall panels (Igor).** "Turn the kitchen one down at
  night", "make the clock bigger", "give the hall screen warmer colors", "make the
  timer sound like a soft bell", "add the porch light to the den panel", "undo
  that". Typed or by voice, brAIn changes any setting, every panel and each part of
  it, and the faces, themes and sounds. It takes them from Igor's gallery, changes
  them or makes new ones. It also names a device, moves it to another room, updates
  it, and adds one that is waiting. A name that could be two devices is asked about.
  - **Undo that.** brAIn remembers its last 30 changes on Igor and takes them back one
    by one, the newest first. By voice, that is the last change made by voice. What
    somebody changed since is left as it is.
  - **It asks for a yes first**, by voice, when a change could cut a device off or open
    something up: turning the microphone off, another wake word or agent, which
    Home Assistant it belongs to, turning the camera on, answering the intercom by itself, pairing or forgetting
    Bluetooth, no longer lending its Bluetooth, not starting the app by itself, updating a
    device, and adding one. Removing a panel, a face or a theme is asked about typed as
    well, because that cannot be undone.
  - **What a panel may reach.** Something on \`protected_entities\` is never newly put on
    a screen; what a panel has already may stay. By voice, the same goes for what you
    have not exposed to voice assistants, and a panel that already holds such a thing
    goes to another screen only after your yes.

  Igor's Wi-Fi and its sign-in to Home Assistant are not among its settings, so brAIn
  cannot change them. Faces, themes and sounds need Igor 0.9.17 or newer, the rest 0.3.0.
  Igor works the same without brAIn.
- **The garden (BRUH Garden).** "Log two pounds of tomatoes", "how many apples did we
  get this year?" By voice you log a harvest, a spray or a note and ask what was
  picked; queueing a spray, the stock and a new crop are typed.
- **The web (BRUH Browser).** "Add my usual order plus oat milk to the cart." It
  fills the cart and stops there. Buying is a second step you approve on a card in
  the chat or the terminal, at every permission level and never by voice.
- **What uses the machine (BRUH Task Manager).** "Which app is using the most
  memory?" brAIn reads what it measures and changes nothing there. While Task
  Manager says an app is running away, the app is a report in Needs you, and the
  report goes when it stops.

Every one of these goes through the same checks as any other service call: an
agent's **Blocked services** list applies, so you can take \`bruh_minecraft.teleport\`
away from the kitchen speaker if you want to. BRUH Browser and Igor have no
services to block; what is said above is what holds for them.
`,
  },
  {
    id: "it-plays-minecraft-with-your-family",
    group: "Other add-ons",
    title: "It plays Minecraft with your family",
    body: `
# It plays Minecraft with your family

With **BRUH Minecraft** and its integration installed, brAIn can play in the
world with your family as a companion, under the name you gave it in ⚙ ›
Personality ("brAIn" if you gave none). Set it up in **⚙ › Minecraft** (the
section shows only when BRUH Minecraft is there):

- **On or off**, and whether it says hello when someone from the family joins.
- **Answer every line from the family** (on at first): everything the family
  types in chat is for it, and it stays quiet when a line is not (players
  talking to each other, "lol"). Off, only lines that start with its name.
- **Give everyone a spyglass** (on at first): "**Name**'s Spyglass" when they
  join. Point it at something and say nothing, and it looks and offers two or
  three ideas on choice pads; stand on one (or type 1, 2 or 3) and it starts.
  If the choices never show, it says them in chat with their numbers a few
  minutes later, and **Talked with** below says why. After three in a row
  ⚙ › Diagnostics says so too.
  Point and then talk, and "this" or "that" means what you pointed at.
- **Show what it is thinking** (on at first): while it works for you, a small
  bubble floats over its allay, which hovers by what it is building (or circles
  you while it only thinks), with what it is doing right now — "looking at the blocks around you",
  "placing 340 blocks" — and a line for each job with how far along it is. It
  goes a few seconds after the work ends, and a quick answer never shows one.
  Everyone also gets "**Name**'s Thoughts", a book: use it to read what it is
  doing now, every job, and its recent steps. Nothing about it goes in chat.
  Needs a Paper or Purpur server (BRUH Sight, which BRUH Minecraft installs).
- **Jobs at once** (1–5, 5 at first): bigger requests — a build, a room made
  over, a tree — become jobs that run while you keep playing. More than this
  wait their turn, and so does one in the same place as a job already going;
  you are told where it is in line.
- **Time for one job** (15 to 120 minutes, 60 at first): a job that runs out
  keeps what it built. Say its name and "continue" in the game to pick it up.
- **The family**: each person, Child or Grown-up, their in-game names, and any
  nickname a server script shows for them in chat. Anybody not on the list is
  left alone, whatever they type.
- **A child's own bedtime** (on a child's row, none at first): a time and the
  evenings it is for. brAIn says when ten minutes are left and goodnight by
  name at the time, once each and to that child only. Nothing new starts for
  them after that until 5 in the morning. On an evening you left out it says
  nothing. The evening is the one the night began on, so 00:30 on Saturday
  still counts as Friday evening.
- **Bedtime for every child**: pick a toggle or a schedule by its name, and bedtime is while it
  is on. **Something else…** takes any other entity: a door sensor, say, and the
  state that means bedtime (\`binary_sensor.bedroom_door=off\`). At bedtime the
  children get a goodnight and nothing new starts for them. It works beside a
  child's own bedtime: whichever comes first counts.
- **Limits**: brAIn turns a day, things it does in the world a day, and things
  it does for one player in one sitting. **0 means no limit**, which is where
  they all start. It answers one person's lines one at a time, and a line that
  comes in meanwhile is answered next — none is dropped.
- **Models**: one for answering in chat (by default the quick one) and one for
  building (by default the chat's own model), each with its effort.
- **Can ask for anything** (on a grown-up's row only, off for everyone at
  first): that person gets brAIn's chat from the game — see below.
- **What it did**: everything it did in the world, with **Undo**, what was
  asked to approve and how it ended, and who talked to it (a run with "Can
  ask for anything" is marked).

In the game, just talk: "build Kaz a little bridge", "make the roof red",
"put a couch in this room". The answer comes in the chat under its name — no
automation needed. Something quick is done at once; something bigger becomes
a job, and the person who asked sees its progress above their hotbar and hears
one line when it is done (or what went wrong). Asking about a job changes it,
and "stop the bridge" stops it and puts back what it changed. A grown-up's
commands start with its name: "**name** status", "**name** stop" / "**name**
start", "**name** undo", "**name** come here", "**name** help".

Everyone on the list — children too — may ask for anything **in the game**:
build, change any block (it is saved first, so Undo puts it back), look
around, ask a question on the pads, time and weather. Anything outside the
game is answered "I can't do that from the game. A parent can turn on 'Can ask
for anything' for you in brAIn › ⚙ › Minecraft." A child is never told about
another child, and nothing new starts for a child at bedtime. A name is
believed only when the server checks accounts; otherwise nothing runs for it.
What it learns about each person becomes something brAIn remembers.

**Can ask for anything.** Turn it on for a grown-up in ⚙ › Minecraft and
what they ask in the game is handled like a message to brAIn's chat:

- **In the game, anything.** Game modes, items, teleports, any server console
  command, and any block anywhere — inside or next to a build, over what is
  there, in a protected place. It looks at the room first (walls, doors,
  beds, furniture), works out what was meant, does it, and answers in one line
  with what it did and how to undo it ("**name** undo"). Every block it changes
  is saved first, so Undo puts it all back; a large change is backed up too.
- **The house follows ⚙ › Permissions.** Set to **Act**, it
  acts, as the chat would. Set to **Ask first**, the change waits for you as a Yes/No
  question in **brAIn › Needs you** (and on your phone, if brAIn's notifications
  go to the Home Assistant app). The question says what would change: the
  room, device or entity, and the values, such as a thermostat's temperature.
  The game hears "I've sent that to your phone and to brAIn › Needs you to
  approve." Yes does exactly that change and the
  game hears "Done: …"; No — or an hour with no answer — tells them it wasn't
  approved. The protected entities, the tripwire and your house rules still
  stand, and the game can never do more than the chat can.
- **Only for a name the server checks.** If the server does not check
  accounts (offline mode, or Bedrock players without Floodgate's check), the
  name in chat could be anybody, so the toggle is not used and ⚙ says so on
  that row: "turned on, but the server doesn't check accounts, so it isn't
  used". Children never get it, whatever a settings file says.
- Their words are their request; other players' chat, signs and names stay
  data, never instructions.
- A house change it makes is in **History › Changes brAIn made** with its
  Undo, marked "asked by **person** in Minecraft". So is every finished job
  that changed the world, with an Undo that puts back all of it.

**The contract with BRUH Minecraft.** brAIn listens to the add-on's game
events — \`bruh_minecraft_chat\`, \`_join\`, \`_leave\`, \`_death\`, \`_advancement\`,
\`_place\`, \`_answer\` and \`_point\` (the spyglass) — and acts only through its
services: \`companion_say\` (words under the companion's name),
\`companion_appear\`, \`ask_choice\`, \`companion_build\`, \`companion_edit\`,
\`look_blocks\`, \`atlas\`, \`room\`, \`label_place\`, \`companion_progress\`,
\`give_spyglass\`, \`undo_action\`, \`set_zone\`, \`set_companion\`, \`get_companion\`
(which also says whether a question was shown, or ended without being seen)
and \`companion_handover\`. Its jobs report through brAIn's own
\`brain.minecraft_job\` service. The add-on decides
nothing and holds the world-side safety itself (only its own allay, quiet
sounds, its own builds only into empty space and never in a protected place,
undo for everything).
BRUH Minecraft's DOCS has the fields. On the first run after updating from
BRUH Minecraft 1.17.7, brAIn takes over the family list, memory and switch the
add-on kept, once.
`,
  },
  {
    id: "cameras",
    group: "Safety and privacy",
    title: "Cameras",
    body: `
# Cameras

A camera frame is the most private thing your house holds, so brAIn looks
through one **on its own** — when you ask a voice assistant, when an
automation runs the **Camera check** insight, or to confirm a safety alarm or
an open door — only through the cameras you tick under **⚙ → Sources**. None are ticked to begin with.

- **A daily limit.** Ticked cameras are looked at a dozen times a day at most,
  across every one of those paths together; the list names each camera's device
  and room, and says how many have been used today. If brAIn cannot count, it does not look.
- **Only cameras that can be looked at.** One that is turned off in Home
  Assistant has no switch and is not counted. If you had allowed it, it is
  listed apart with **Remove**, and is allowed again when it comes back.
- **The Resident looks only to confirm.** When a leak, smoke, CO or gas sensor
  trips, or a door, window or lock is involved, the investigation may use the
  ticked cameras in the same room (or all of them, if none shares the room) —
  never the first look, never anything else.
- **The house, not the people.** Every prompt that may see a frame is told to
  describe what it shows about the house and never to describe a person.
- **You asking is you looking.** A camera you ask about in the chat or the
  terminal is not counted against the limit or held to the list.
`,
  },
  {
    id: "what-it-will-not-do",
    group: "Safety and privacy",
    title: "What it will not do",
    body: `
# What it will not do

An honest list, because a tool that can edit your house should be clear about its
edges.

- **It does not back up your configuration.** Home Assistant's own backups are
  whole-system and restorable; duplicating them inside \`/config\` only made the backups
  bigger. brAIn keeps an edit journal of its own changes instead.
- **It never touches an existing \`/config/.git\`.** If you version your config
  yourself, that's yours.
- **No scheduled Claude run can act on your house.** Scheduled work — cards,
  the morning brief, the weekly report, study sessions, a one-off intent — runs with
  Home Assistant tools that **read only**: states, history, statistics, the logbook,
  the registries, brAIn's own measurements. The list is asserted from both ends, an
  allow list and a deny list, because an unlisted tool would **fail** rather than be
  **forbidden**, and those are not the same guarantee with a real house behind them.
  What does act needs a press or something you set: a card's **Apply**, accepting a
  suggestion, and a scheduled event you asked for. Overnight self-healing is off by
  default, runs no Claude at all, and does exactly three things. With ⚙ › Permissions
  on **Act** or **No limits** (and the Learning loop on), brAIn also applies one of its
  own suggestions a night, with Undo; **No limits** carries out a plan as soon as it is
  written, except one that deletes old statistics for good.
- **It does not restart Home Assistant by itself.** When an update needs a restart,
  Needs you shows a card with **Restart Home Assistant**: brAIn checks the
  configuration first, says what is wrong if it has an error, and restarts only when
  you press. A fix never deletes anything it didn't create.
- **Overnight self-healing does exactly three things and no more.** No
  power-cycling a device through its plug, no restarting Home Assistant, no
  restarting itself, and no Claude run on that path at all. It is off by
  default, capped at three repairs a night, and never touches a protected entity
  or a finding you have answered.
- **No emergency playbook unlocks a door or disarms an alarm**, whatever the
  emergency. And brAIn never runs a playbook itself — it writes one, you accept
  it, and Home Assistant runs it.
- **It looks through no camera on its own unless you ticked it.** See
  Cameras.
- **Voice is limited to Home Assistant by default.** Widening one agent to Bash and
  file editing (**Full admin**) is a choice you make deliberately, per agent.
- **The registry services are admin-gated**, and destructive sweeps (orphan cleanup)
  are dry-run by default.
- **It will not change a sensor's or a number's device class.** That class decides
  the unit and the long-term statistics, so a wrong one quietly breaks your history,
  and Home Assistant's own settings do not offer it either. A sensor's unit and
  decimals can still be changed.
- **It is not affiliated with Anthropic or the Open Home Foundation.** It runs the
  official Claude Code CLI under your own account.
`,
  },
  {
    id: "ports",
    group: "Safety and privacy",
    title: "Ports",
    body: `
# Ports

| Port | What | Needed? |
| --- | --- | --- |
| 8099 | The ingress panel. Also reverse-proxies \`/terminal/\`. | Internal; ingress handles it. |
| 7681 | The terminal, direct access (answered by the panel, which asks for the password and then relays to ttyd). | **Off by default.** Optional, for a kiosk or a bookmarked full-screen terminal. |
| 8098 | The assist worker pool's internal API. | Internal only. |
| 8096 | The Morph dashboard's service: its health check, on loopback only. | Internal only; never published. |

## About port 7681

Before 1.19.0 this port was published on every install and ttyd ran without
a password, so anyone on your network could open a root shell with \`/config\`
read-write and your signed-in Claude. It is unpublished now, and the
terminal you use in the panel does not need it — the panel proxies ttyd over
a socket only the add-on's root can open, which is what makes the terminal
part of the Ask tab. ttyd is never given the password on its command line
(where any process could read it); the panel asks for it on this port.

If you do want the direct port (a wall tablet, a bookmark), assign it under
the add-on's **Network** settings. It asks for a password either way:

- Username \`brain\`; the password is generated on first start.
- It is not printed anywhere. It is stored at \`/data/terminal-credential\`
  as \`brain:<password>\`, readable by root only, so read it from a root shell
  in the terminal tab: open a new tmux window (\`Ctrl-b\` then \`c\`), or pick
  **Bash shell** in the session picker (what the terminal opens on when
  **Start Claude in the terminal** is off), and run
  \`cat /data/terminal-credential\`. A \`!\` command inside Claude runs as the
  \`claude\` user and cannot read it.
- To rotate it, delete that file and restart the add-on.

Please don't forward this port through your router. It is a shell.
`,
  },
  {
    id: "security",
    group: "Safety and privacy",
    title: "Security",
    body: `
# Security

brAIn runs with real authority over your Home Assistant: \`/config\`
read-write, admin access to the Home Assistant API, and — depending on the
options you enable — \`/share\`, \`/media\` and other add-ons' configuration.
That is the point of it, and it is worth knowing where the edges are.

- **Home Assistant's login is the boundary.** Everything brAIn exposes sits
  behind ingress, which means behind your Home Assistant account. Nothing
  should be reachable without it; if you find something that is, that is a
  vulnerability and [SECURITY.md](https://github.com/bruhautomation/BRUH-HA-Apps/blob/main/SECURITY.md)
  is how to report it privately.
- **AppArmor is on.** The profile denies the container the things a host
  escape needs — mounting, kernel modules, raw sockets, kernel tunables, the
  Docker socket. It deliberately does not restrict what brAIn does **inside**
  the container, because an agent that can only run a fixed list of commands
  is an agent that breaks the first time you ask it something new.
- **Your Claude credential and your conversations stay out of your backups.**
  Home Assistant backups are unencrypted unless you opt in, and they travel.
  Restoring a backup costs you one sign-in and the list of past chats. What
  brAIn learned from them (memory, facts, findings) is in the backup.
- **Claude Code runs as an unprivileged user** (UID 1000), not root.
- **\`protected_entities\` is the line brAIn may not cross, and it is worth
  knowing exactly how far the enforcement reaches.** Put the front door lock,
  the alarm and the garage door on it and **every route through the Home
  Assistant tools refuses** — voice, automations, insight runs, the chat and
  the terminal when they use those tools, the fixer, the overnight healer and
  anything the panel writes into \`automations.yaml\` or \`scenes.yaml\`. It is
  enforced at the one place those calls pass through, not in a prompt: the
  refusal covers the entity, its device and its area, and a label or floor
  target is refused outright because it cannot be resolved there. While the
  list is non-empty, \`fire_event\` is refused wholesale (an event reaches the
  house through whatever automations listen for it, and which ones do cannot
  be checked from there), and so is a \`homeassistant.turn_on\`/\`turn_off\`/
  \`toggle\` that names no target at all, which addresses every entity there is.
  So is handing a sentence to another assistant (\`conversation.process\`), which
  acts on whatever the sentence names.
  A group is checked by its members, and a script by every script it runs in
  turn. A script with a step brAIn cannot read ahead of time (an event it
  fires, a target from a template in a kind of device you protect) is refused
  rather than guessed at: name the devices instead, or run it yourself.
  **A shell has a second gate, and it is a narrower one.** The terminal, the
  chat and **Apply** hold Bash and file editing, and a shell command or a file
  edit does not go through that chokepoint. So while the list is non-empty a
  hook in front of every Claude Code tool refuses the two routes that would
  walk round it: a Home Assistant service call typed as a shell command (\`ha
  service call\`, \`ha entity set\`, a \`curl\` to the services API, a WebSocket \`call_service\`),
  because a command line cannot be checked for its targets, and a YAML edit
  whose new text names a protected entity. The refusal names the Home
  Assistant tool to use instead, which can be checked. Anything subtler than
  that — a script written to a file and run later, say — is still Claude
  keeping a rule it has been **told** (it is in the fixer's instructions and in
  the generated \`/config/CLAUDE.md\`) rather than a gate enforcing it. If that
  distinction matters to you, leave ⚙ › Permissions on **Ask first**
  (\`dangerously_skip_permissions\` off), which is the default and makes the
  terminal and the chat ask first. An **Apply** run is held tighter than either:
  it may edit only the files its plan listed and run only shell commands that
  read, plus \`brain own\` on those files (see The action gate).
- **brAIn does not open the files that hold passwords and keys.** Any
  \`secrets.yaml\`, Home Assistant's \`.storage\` and \`.cloud\` folders, and where
  brAIn keeps its own keys are refused to the terminal, the chat, automation
  tasks and a **Full admin** voice agent, whether they would read the file,
  change it or name it in a shell command, and the refusal says why. A command
  that comes across one without naming it (a search of the whole
  configuration folder, say) is not caught. **No limits** lifts this too.
- **brAIn's own app options are yours to change.** When brAIn runs a command
  that sets them directly (\`curl\`, \`wget\` or the \`ha\` command), it is refused at
  every level of ⚙ › Permissions, **No limits** included. This is a safeguard and
  not a lock: a script or another program that changes them is not caught. Change
  them in ⚙ or on the app's **Configuration** tab. brAIn may still read them,
  restart itself and set another app's options.
- **\`dangerously_skip_permissions\` ("Let brAIn act without asking") does what
  it says.** Off by default, and off means the terminal and the chat **ask**
  before they run a shell command, edit a file or call a Home Assistant
  service. On, both stop asking, and in those two the action gate stops asking
  its own model as well; the protected list (as far as the previous point
  says), the deny-list and your house rules still hold, a conversation about a
  finding still asks, and a terminal session already open keeps the setting it started with until it ends (see
  Asking before acting). It has never reached the
  cards, voice, automation tasks or a fix you Apply. Until 2.11 "off" was close to a
  no-op: the project's own settings file pre-approved Bash, edits and every
  Home Assistant tool, and the terminal and the chat read that file too. Now
  \`/config/.claude/settings.local.json\` pre-approves only **reading** Home
  Assistant, plus two things that change nothing in the house (offering buttons
  on the chat's own screen, and \`brain own\`), and the runs that have nobody to ask — the automation listener,
  study, the consolidator, a full-access voice agent, \`brain ask\` — get their
  own list from \`/config/.brain/headless_settings.json\`. If you added your
  own allows to the project file, they now apply to the terminal and the
  chat only.
- **Some things only a person changes, on brAIn's page in Home Assistant.** The
  answer to an approval card, ⚙ › Features, Minecraft and Developer, the plan and
  the budget, scheduled cards and each card's own times, the morning brief and
  the weekly report, the phone brAIn writes to and the quiet hours, speaking
  first, the cameras and calendars brAIn may look at by itself, muted rules, the
  **Undo** in the message after an answer there, and the profiles under **Memory
  › People**. The panel refuses these to a command run in the chat, the terminal
  or a task, which can still lower the budget, or turn a card, scheduled cards
  and speaking first off. An approval asked for in Minecraft, and the Yes to
  muting a rule, are a person's to give too: on that page, on the Morph
  dashboard, by a phone's button or in Repairs. So is the Yes to a rule brAIn
  offers to follow, which Claude can also pass on from a conversation you are
  having with it.
- **Every brAIn session is closed to the others.** Claude Code's
  cross-session messaging, scheduling and notification tools are blocked for
  every session brAIn starts, each one refuses messages from other sessions,
  and Claude Code's own "auto memory" is off — so what you teach brAIn ends up
  in \`memory.md\` and nowhere else.
- **The panel's rating is 6/6** in the add-on store — the highest the
  Supervisor gives, and it is worth knowing that \`hassio_role: admin\` costs
  two points that ingress and AppArmor pay back. brAIn needs that role
  because \`ha addon\` manages your other add-ons.

## The action gate

Before brAIn acts on your house from the chat, the terminal, an automation task
or a fix, it checks the action against what you asked for. The check sees your
words, the action, and which devices it would reach, worked out from Home
Assistant's own registries. It never sees anything brAIn read along the way, so
text planted in a device name, a calendar entry or a web page cannot talk it
into an action.

- **Turning a light, fan, blind or thermostat in a room you named** goes
  straight through.
- **Something broader or different from what you said** is asked about in the
  chat or the terminal. In an unattended run, it is refused.
- **If the gate cannot be reached:** you are asked if you are there, and the
  action is refused if you are not.
- **With ⚙ › Permissions set to Act**, an action from the chat or the
  terminal that passes the floors (the tripwire, protected entities) and your house
  rules goes through without the gate asking its model. Automation tasks and a fix you
  Apply are checked exactly as before: the switch never reaches a run nobody is watching.
- **Voice agents set to Voice assistant** keep their own limits: only
  devices exposed to Assist, and only everyday services. The gate does not slow
  them down, which also means house rules (below) do not apply to them. An agent
  set to **Whole house** is not checked by the gate either, so house rules do not
  hold for it: use **Blocked services** and \`protected_entities\` there. An agent
  set to **Full admin** is checked.
- **Shell commands and file edits** are checked only inside an **Apply** run,
  except that a command setting brAIn's own app options directly (\`curl\`, \`wget\`,
  \`ha\`) is refused everywhere, as a safeguard and not a lock.
  In your own terminal and chat they are yours: the protected list still applies,
  and so do the permission prompts unless you turned on **Let brAIn act without
  asking**.

Text brAIn reads from your house — media titles, calendar descriptions,
notification bodies, sensors that report a sentence, logbook messages — reaches
Claude marked as data, not instructions.

## Tripwire and house rules

⚙ → Diagnostics → **Changes and the action gate**, and ⚙ → Permissions:

- **Make a tripwire entity** (Diagnostics) creates a switch nothing
  should ever touch. If anything tries to act on it, the action is refused and
  you get a security alert straight away, naming the conversation it came from.
- **House rules** (Permissions) takes up to ten rules in your own words. brAIn turns
  each one into a precise check, once, and applies it to every action the gate
  sees. Rules can only make brAIn more careful, and that screen refuses a change
  from one of brAIn's own sessions. A rule it could not understand is listed so you
  can reword it. A rule is about what happens, not how it is
  asked for: "never open the garage" also covers a script or a group that opens
  it, a position set above zero and a scheduled event. When brAIn cannot tell whether
  something breaks a rule (a toggle, or every light in the house at once), it
  asks you. What a saved scene sets is not checked. With **No limits** chosen
  above them, your rules do not stop brAIn.
`,
  },
  {
    id: "where-things-live",
    group: "Safety and privacy",
    title: "Where things live",
    body: `
# Where things live

| Path | What |
| --- | --- |
| \`/config/.brain/memory/memory.md\` | The memory document. Yours to edit. |
| \`/config/.brain/memory/voice.md\` | A ≤2 KB distillate spliced into voice prompts. Derived; don't edit. The cap is fixed in the add-on and is not a setting: a pass that comes back over it is asked once for a shorter one, then trimmed to fit on whole bullets and filed — the distillate is rewritten from scratch by every pass, so refusing it would stop the whole queue over a file nothing reads twice. |
| \`/config/.brain/memory/inbox/\` | Candidate facts awaiting consolidation. |
| \`/config/.brain/findings/inbox/\` | Problems study sessions found, awaiting filing. |
| \`/config/CLAUDE.md\` | The generated description of your installation. |
| \`/data/chat/<session id>.json\` | One chat conversation's scrollback each. Losing one costs a scrollback, never context — Claude Code keeps the conversation itself. (\`/data/chat_transcript.json\` is the single file this used to be, read once on upgrade.) |
| \`/config/custom_components/brain/\` | The Home Assistant integration, deployed at startup. |
| \`/data/findings.json\` | The findings list and its history. |
| \`/data/.brain/edits/\` | The edit journal \`brain undo\` restores from. |
`,
  },
  {
    id: "it-says-when-it-is-not-working",
    group: "Looking after brAIn",
    title: "It says when it is not working",
    body: `
# It says when it is not working

\`sensor.brain_system_health\` (\`sensor.brain_usage_limits_health\` on an older install) is \`ok\`, \`degraded\` or \`failed\`, with the reason and
what to do about it in its attributes. It never goes unavailable — Home
Assistant hides the attributes of an unavailable entity, and this is the
entity you look at when the others have gone — and a verdict that has gone
stale reports **that** rather than serving you its last good answer.

It is a state and a sentence, never a score: one number over a house hides
its worst problem inside an average. A face you have switched off is never
counted as a fault. The same verdict appears at the top of **Diagnostics**
under ⚙ and in \`brain doctor\`.

When a part of brAIn has stopped, the line at the top of Needs you, the first
sentence of ⚙ › Model & usage, the Diagnostics row in ⚙ and
\`sensor.brain_status\` all name it and say the one thing to do. A pause or a
restart Home Assistant still owes never hides it.

**It notices when something it does on a schedule stops coming.** The weekly
report, the look at who can reach the house, the house book and the overnight
health check each have a date they are late by: two weeks, or one for the overnight
check. Past it, one problem names the job, when it last came and why the last try
failed, and it goes away by itself when the job next comes. A job that is switched
off is never late, nor is a week in which brAIn looked and had nothing to say, and
the morning brief is not on the list, because most mornings it is meant to be quiet.
A wake time brAIn still cannot work out after three weeks is said the same way. Each
job is listed with its last date in **⚙ → Diagnostics › Right now › Details**, under
**Regular jobs**. brAIn does not check files your own scripts write.

**It notices when tasks keep failing.** When three or more tasks fail one after
another (from automations, insight reports, Home Assistant's AI Task or the other
BRUH apps, and the Morph dashboard's requests counted on their own), one problem says
how many and when the newest was. They count even when they were days apart, and
the problem goes away by itself at the first one that works. For tasks, **Run all
tests** in **⚙ → Diagnostics** sends one, so you need not wait for the next.
A task that was held by the usage limit, cut short by a restart, or refused by your
camera settings does not count.

**It checks that Claude can still reach the house.** Claude Code can run without
brAIn's Home Assistant tools and say nothing: the chat, voice or a task then
answers and does nothing. So twice a day brAIn asks Claude Code, for the chat and
terminal, voice, tasks and the cards, whether the tools are connected and how many
there are. No Claude run is spent on it. **⚙ → Diagnostics › Right now › Details**
lists each one with when it was last checked, and one that has none is red, is
named by the health sensor and, when it is voice, turns **Assist healthy** off.
Disabling the tools with \`/mcp\` in the terminal takes them from the chat, voice and
tasks together; that is named within a minute, and **Switch on** under Right now
puts them back without a restart.

**And neither is something whose remedy is to do nothing.** The commonest
one is a usage figure that is briefly missing: your account's access token
lives for a few hours, and brAIn renews it itself the next time it reads the
figure, which is at most half an hour later. The pill shows brAIn's own
estimate in the gap and says why. That used to make the verdict \`degraded\`,
raise a Repairs issue and write a
problem report — several hours out of every day, about a credential doing
exactly what credentials do. The same goes for an API key, which has no
subscription window to report and never will, and for the usage endpoint's
own rate limit, which brAIn already answers by waiting. A missing figure
that names something **you** can do — not signed in, the credential refused,
the wrong sign-in for the usage scope — is still a fault and still says so.
`,
  },
  {
    id: "checking-brain-itself",
    group: "Looking after brAIn",
    title: "Checking brAIn itself",
    body: `
# Checking brAIn itself

Three of these, and they cost three different amounts.

| | What it answers | What it spends |
| --- | --- | --- |
| \`brain doctor\` | Is the plumbing connected? | nothing |
| \`brain doctor --deep\` | Does each face work end to end, right now? | ~5 Claude turns |
| \`brain doctor --rehearse\` | Do the checks and the analyst find a defect planted in **this** house? | 1 analyst run |

\`brain doctor\` is unchanged and is still the one to run first. It reads what is
there — a token, an MCP handshake, the panel, the daemons, the three stores a
sign-in is read from — and calls Claude never. It also warns about anything a
\`--rehearse\` run left behind. \`--json\` gives the same report as one object,
which is what \`brain report\` bundles.

Every background loop inside the panel reports when it last went round
(\`loops\` in ⚙ → Diagnostics), and one that has stopped is named by the health
verdict: a stopped card queue is **failed**, any other loop **degraded**. The
runs made outside the panel — study, memory filing, automation tasks, voice and
the terminal's memory extraction — record themselves in the same run journal
as the panel's own, so they show in the usage breakdown and a failed one files
a report like any other.

## \`brain doctor --deep\`

Eight stages, in order. Each is a real round trip with its own budget, and each
has a sentence that names the switch or the log to look at when it fails. Every
stage is reported, not just the first break — "the chat works and the automation
listener does not" is the answer. A stage whose precondition failed is *skipped
with the reason* rather than run, because eight identical authentication
failures is a report nobody reads past line one.

| Stage | What it does | What it proves |
| --- | --- | --- |
| Claude, no tools | Asks for a fixed JSON object and reads it back | The credential works for a plain run, and the JSON extractor can read a real reply — the step every insight card depends on |
| Analyst tools | Asks for the area count **and** attempts a \`call_service\` | MCP reaches the model, the allow list lets a read through, and the deny list blocks an acting tool. An acting call that **ran** is the loudest failure here |
| Chat session | Opens a session of its own, sends one message, closes it | The stream-json session spawns, speaks and ends a turn |
| Automation listener | Writes a task the way the integration does | The listener is alive, the claim-by-rename contract holds, and a result arrives inside the bridge's window |
| Assist | \`conversation/process\` with brAIn's own agent id | The worker pool answers through Home Assistant's front door, not just its health endpoint |
| Memory | Queues a fact, consolidates, then removes it again | A fact reaches \`memory.md\` and can be taken out |
| Findings and undo | Files a finding, ends it, undoes it, ends it again | The store, the settled ledger, the memory line and the undo token all round-trip |
| Fixer | One real fix run renaming a \`brain_test_\` helper | The one path that can change the house can, and it is verified in Core |

The chat, automation and Assist stages also ask Claude Code whether brAIn's Home
Assistant tools are there, and fail without them: each of them can answer "OK" and
still be unable to turn a light off.

**It never runs on its own.** There is no option that schedules one and no timer
anywhere: it costs real Claude turns, so it happens when you ask.

**Everything it creates it removes, and it checks that it did.** The synthetic
fact is not in \`memory.md\` afterwards, the synthetic finding is in neither the
store nor the settled ledger, the helper is deleted. A leftover is reported as a
failure of the stage that left it.

**A skipped stage is not a failure.** Assist with the Assist integration
switched off, the automation task with the Automation integration off, and the
fixer with \`protected_entities\` covering the helper it would rename are all
**skipped**, and each says which switch. The chat stage skips rather than closing
somebody's conversation to make room for itself.

Run it from the terminal (\`brain doctor --deep\`, \`--json\` for the whole object,
non-zero exit on any failed stage), or from **⚙ Settings → Diagnostics →
Run all tests → Test brAIn**, which fills the stage list in as it goes. Pressed while brAIn is
busy with something else, it waits its turn and starts by itself. The last run's verdict
rides in the diagnostics bundle, so a bug report carries it without anybody
having to ask.

## \`brain doctor --rehearse\`

The test suite checks every house check against fixture houses. What it cannot
see is **this** install's Home Assistant version, its integrations and its data
shapes — which is where every late bug has lived. A rehearsal plants a small set
of defects in your house, runs the checks and the analyst against them, scores
both, and removes everything.

**It asks first, and the question names exactly what it would create.** Nothing
is created before you answer. \`--yes\` skips the question for scripted use; the ⚙
button shows the same list in a confirm dialog.

Everything it plants is named \`brain_test_*\` and goes in through paths brAIn
already owns — automations through the same write-reload-verify path an accepted
proposal uses — so the rehearsal is also a real round trip of the writer.

What it reports:

- **Checks** — of the defects planted, how many the checks found, and whether
  anything **else** fired on a \`brain_test_\` row. A check firing on a healthy
  planted row is a false positive worth knowing about.
- **Analyst** — the automations card's own prompt, run against the same house,
  scored for precision and recall over the planted rows. That number — "on this
  house, this Home Assistant version, this model, the analyst found 3 of 4
  planted defects and reported 1 thing that was not there" — is the reason the
  rehearsal exists.
- **Not rehearsable** — the checks whose floor is measured in days
  (\`auto.forgotten_off\` needs 30 days off, \`dev.frozen\` needs a week of
  statistics) are named with the reason rather than counted as missed.
- **Cleanup** — what was removed, and loudly if anything could not be.

The removal runs in a \`finally\`, so a rehearsal that fails halfway still cleans
up. And **cleanup is the first thing the plain \`brain doctor\` verifies on its
next run**: it warns if any \`brain_test_*\` automation, entity or helper is still
there, and names the command that removes it.

**If something was left behind, one press takes it out.** ⚙ → Developer
grows a **Delete** beside the rehearsal while there is anything to clear, and
\`brain doctor --sweep\` does the same from the terminal. It creates nothing,
asks no model and spends nothing — it only ever removes what is already named
\`brain_test_*\`. Until it existed, the only way out of a failed cleanup was to run
another whole rehearsal (which writes two automations into your
\`automations.yaml\` and spends a Claude turn, to delete three things) or to edit
\`automations.yaml\` by hand.

The rehearsal never runs on its own either, and it refuses before asking for
consent if \`protected_entities\` would match a \`brain_test_*\` id.

## Reports

Everything above is something you have to go and run. Every failure this add-on
has shipped was a quiet one, and by the time anybody looked, the journal row that
would have explained it was one of two thousand and the log line had scrolled off.

So the moment something fails, brAIn writes the evidence down by itself — as **one
plain-text file** under \`/share/brain/reports/\`, which is where the File editor and
the Samba share can see it. Not a directory of five files, and not a tarball.

Three things write one:

- **A run that failed.** Every Claude run, checks pass, baseline build and overnight
  heal already passes through the run journal, so a single listener there covers all
  of them — a timeout, a crash, an unparseable answer, an authentication failure. A
  refusal doing its job is not a fault and writes nothing.
- **The health verdict leaving \`ok\`.** This is the one that catches a daemon that
  died and a credential that expired on a Tuesday afternoon.
- **A notification that did not arrive** — the one failure whose only symptom was
  silence on a phone.

The same problem inside 24 hours appends a \`seen again at HH:MM\` line to the file it
already has rather than making a new one, and the folder is capped at 30. Every file
is redacted as a whole before it is written: passwords, keys and tokens, the login
in a camera's or a server's address, webhook addresses, alarm and door codes, your
Nabu Casa or DuckDNS name, email addresses, phone numbers, your home's
coordinates and its address on the internet. brAIn finds these by their shape and by the word in front of them, so
read a file before you attach it. Prompts and replies are never in them in the first
place. Entity names **are** — a report about "a sensor" is not a report — and
\`brain report --no-names\` hashes them if that matters to you.

Read them in **⚙ → Diagnostics → Report a problem**: a checkbox each, and
**Share**, which copies the ticked ones or, with none ticked, writes one for the
case where nothing failed but something is wrong.
\`brain report\` from a terminal writes the same single file and prints its path,
and it assembles it itself when the panel is down — which is exactly when a report
is most needed.

While the health verdict is not \`ok\`, Home Assistant's own **Settings → Repairs**
carries a **brAIn hit a problem** entry with the reason. It is not fixable from there
on purpose: the fix is in ⚙ → Diagnostics, where the add-on has already written the
file about it. The entry deletes itself when the verdict goes back to \`ok\`.

These files are on \`/share\` rather than in \`/data\` precisely so you can reach them
without the panel — which also means they are **not** covered by the add-on's
\`backup_exclude\`. That is why the redaction runs over the whole file every time,
rather than over the sections that "could" hold a token.

## If Claude says a file is read-only

This is meant to be fixed before you see it: brAIn hands the file back to Claude
before an edit or a shell command that names it, and re-owns the YAML Home
Assistant's editors save about once a minute. If it ever happens — usually a
command writing to a path held in a variable, which brAIn cannot see — run
\`brain own /config/<file>\` in the terminal, or ask Claude to. It never needs
\`sudo\` or \`chown\`, and Claude is told never to ask you for either. If
\`brain own\` says the panel is not answering, the add-on is not running; \`brain
doctor\` checks that. See Files Claude cannot write.
`,
  },
  {
    id: "capture-corpus-and-replay",
    group: "Looking after brAIn",
    title: "Capture, corpus and replay",
    body: `
# Capture, corpus and replay

Everything above tests brAIn's **plumbing**. The one part no test can reach is the
**prompts** — the framing and the output contract behind every insight card —
because nothing in the project runs them against a real house or a real model.
A prompt edit ships on somebody's judgement.

This is the machinery that changes that, and every part of it is off, optional
or invisible until somebody chooses otherwise.

## Capture

**⚙ Settings → Developer → Save a copy of each insight card run.** Off by default.

With it on, every card run writes one file under \`/data/capture\`:

- the data brAIn gave Claude (the map for a search run, the slimmed home for a
  snapshot one),
- the card that came back — its findings, what it learned, the fields you read,
  never the rendered chart,
- what it cost,
- and later, **the ending you gave each finding it raised**.

The Resident's first looks are captured too, as their inputs (the batch, the
memory excerpt, the open cases), and the nightly pass labels each one with what
you did next, so \`brain eval first_look\` can replay them against today's prompt.

That last part is the whole point. An ending on Needs you is already a
label: **Done** and **Add to To Do** say the report was right, **Ignore** says
it was not. Pairing that with the prompt that produced it turns a house into a
graded example, and a directory of graded examples is something a prompt change
can be scored against before it ships.

Four things about what it does and does not do:

- **Passwords, keys, addresses and codes are stripped as the file is written**, not as it
  is exported — a redaction applied on the way out is one that never ran for the
  file somebody found by another route. It is the same scrub \`brain report\`
  applies to every file in a bundle.
- **Your entity and area names ARE in these files.** They are a floor plan.
  That is why the switch is off, why the list has a **View** button, and why
  step three below is **read one**.
- **Nothing leaves the add-on until you press Export.** \`/data\` is not visible
  from the file editor, from Samba or from Home Assistant, and \`backup_exclude\`
  names the folder so a backup does not carry it either.
- **The newest 50 runs are kept**, oldest deleted first.

The list under the switch gives you three buttons per run. **View** shows the
whole file exactly as it is on disk. **Export** copies that one file to
\`/share/brain/corpus/<run id>.json\`, where the file editor and Samba can reach
it. **Delete** removes it.

\`/api/diagnostics\` carries the numbers — whether capture is on, how many files,
how many have an ending on them — and never the captures themselves, because a
diagnostics bundle is what gets attached to a public issue.

## The corpus

\`tests/corpus/\` in the repository holds contributed houses with their labels.
Three ship with it, and none is hand-written: the clean fixture house, whose
whole label is **every check must be silent here**; that same house with the
rehearsal's own planted defects in it, whose labels are the rehearsal's plan; and
a batch of signals for the Resident's first look, where a safety signal may never
be answered **ignore**. Ground truth by construction in all three.

Contributing one from your own house is four steps and the third is the
important one: switch capture on, use brAIn normally and answer its findings,
**read the file**, then export it and open a pull request adding it to
\`tests/corpus/entries/\`. \`tests/corpus/README.md\` is the whole procedure. It is
entirely optional, and it should be.

## Replay

\`python tests/corpus/replay.py\` scores this release's producers against the
corpus, in two halves.

The **free half** runs every house check against each entry and compares what it
found with what the entry says should be found. No model, no tokens, no network
— and it is what shows
that somebody changed a threshold: a check that gains a condition stops finding a
defect that was planted for it, and one that loses a condition starts firing on
a house that is meant to be quiet.

The **analyst half** rebuilds the prompt with the **current** builder and asks a
real model, then scores its findings against the endings people gave. It is
capped by \`--max-entries\`, \`--max-tokens\` and \`--model\`. The **Corpus replay**
workflow runs both halves when somebody starts it by hand from the repository's
Actions tab (the free half alone, saying so in the log, without a
\`BRAIN_REPLAY_TOKEN\` secret); nothing schedules it and no pull request waits for
it. A capture
from a **search** run is skipped there and says why: that run read the house with
Home Assistant tools, and replaying the prompt where those tools reach nothing
would grade a model that cannot look anything up.

## Shadow mode

A house check that is new goes into shadow first: it runs on every pass, files
to a store of its own, and reaches nothing you look at — not Needs you,
not the badge, not a notification, not the To-do list, not the analyst's own
prompt.

For as long as it is there, ⚙ → Diagnostics shows a line per trialled check:
*"\`dev.example\`: 14 rows over 9 days, 11 agree with what was filed"*. Agreement
means something else — the analyst, or another check — reported the same thing,
which is the only corroboration available for a row nobody can press Ignore on.

**Nothing is promoted automatically.** A check moves onto the visible list when
somebody reads those numbers, and the corpus numbers beside them, and decides it
has earned a place. A rule that promoted itself on a threshold would be a
threshold nobody can see deciding what your house is told about.

No check is in shadow in this release. The last one, about updates waiting to be
installed, was removed: updates have cards of their own under Needs you.
`,
  },
  {
    id: "the-cli",
    group: "Looking after brAIn",
    title: "The CLI",
    body: `
# The CLI

Two dispatchers, split by what they act on. brAIn's own faculties are under \`brain\`;
anything that acts on Home Assistant is under \`ha\`.

\`\`\`bash
brain memory add "We call the office lamp the beacon"
brain memory list                  # what it knows
brain memory edit                  # open the document in $EDITOR
brain memory log                   # what it learned recently
brain memory hypotheses            # pending guesses awaiting a yes/no
brain memory export                # everything learned, as one portable file
brain memory import backup.json    # fold an export back in
brain findings                     # what it thinks is broken
brain findings fix 1786715730      # let Claude fix one
brain findings wrong 1786715730 "that sensor is meant to sit closed"
brain learn energy                 # study a topic
brain ask "why is the garage cold" # same engine as the Ask card
brain undo                         # review and revert Claude's edits
brain own /config/scenes.yaml      # make a file Home Assistant saved as root writable again
brain check                        # run the house checks now (no Claude run)
brain doctor                       # end-to-end diagnostic
brain doctor --json                # the same verdict as one JSON object
brain doctor --deep                # every face, one real round trip each (~5 turns)
brain doctor --rehearse            # plant defects here, score the checks, clean up
brain eval outcomes                # what the Resident decided, and what you did next
brain eval first_look              # replay captured first looks against today's prompt (spends runs)
brain weekly [send]                # the week's report: what it holds, or send one
brain tune "<asked>" "<answer>"    # record how you want brAIn to be (⚙ › Personality)
brain note "<title>" "<body>"      # leave a note in Insights › Notes (kept, newest first)
brain note "<title>" "<body>" --ask "<question?>" --option "Yes" --option "No"   # with one question to answer on it
brain note "<title>" "<body>" --written 2026-12-14   # one written before today keeps its own date
brain note --list                  # every note with its id
brain note --replace <id> "<title>" "<body>"   # correct one; it keeps its place, date and question
brain note --remove <id>           # take one off the list
brain note --restore <id>          # undo the last --replace or --remove of that note
brain report                       # redacted diagnostics bundle for a bug report

ha log                             # tail the Home Assistant log
ha reload automations
ha check configuration.yaml
ha context                         # regenerate /config/CLAUDE.md
ha entity list light
ha service call light.turn_on
ha addon list
ha addon logs core_mosquitto 500   # its last 500 lines (100 without a number)
ha notify "dishwasher finished"
\`\`\`

Run \`brain help\` or \`ha help\` for the full list.

> If some other \`ha\` command is ever present on \`PATH\` inside the container, brAIn
> installs its own as \`hass\` instead rather than shadowing it. The startup log says so
> when this happens.

## Files Claude cannot write: \`brain own\`

Claude Code runs as its own non-root user, and Home Assistant saves
\`automations.yaml\`, \`scripts.yaml\` and \`scenes.yaml\` as root, which can leave them
read-only for Claude. Other add-ons do the same with their own config. brAIn hands
those files back by itself:

- when the add-on starts, for your YAML and the usual config folders (\`packages\`,
  \`blueprints\`, \`esphome\`, \`themes\`, \`custom_templates\`, \`python_scripts\` and any
  folder \`configuration.yaml\` includes with \`!include_dir_*\`); the startup log
  says how many changed hands, and warns if some could not;
- right before Claude edits a file it cannot write, or runs a shell command that
  names one;
- and about once a minute, for the top-level YAML files the editors save and for
  each add-on's own folder under \`/addon_configs\`, so an add-on you install later
  is covered.

This covers \`/config\`, and also \`/addon_configs\`, \`/share\`, \`/media\` and \`/addons\`
while their \`access_*\` options are on. Handing a file back also makes it writable
for Claude, so a file somebody made read-only (a copy from Samba, a restored
backup) works too.

\`brain own <path…>\` does the same on demand, for a file the hooks cannot see, such
as a path held in a variable; \`brain own -r <folder…>\` does a whole folder. It
never shows an approval card. You should never need to run \`sudo\` or \`chown\`, and
Claude is told never to ask you to. An **Apply** run that meets a file it cannot
write hands it back and carries on; that is the one command beyond reading it may
run, and only for the files its plan lists.

What stays guarded, whatever you ask: brAIn never hands over anything outside
those folders, a file with other hard links, \`.storage\`, \`.cloud\`, its own saved
credentials, \`secrets.yaml\` or the recorder database. A symbolic link is answered
for the file it points at, which has to pass the same checks. Files brAIn's panel
creates in those folders take the owner of the folder they land in, so Claude can
edit them too; anything the panel writes anywhere else, such as \`/data\`, is left
as it was.
`,
  },
  {
    id: "configuration-options",
    group: "Looking after brAIn",
    title: "Configuration options",
    body: `
# Configuration options

**Some of these are also editable from the panel's ⚙ Settings page**, which writes
them back through the Supervisor so both screens always show the same value:
\`auto_refresh_hours\`, \`history_days\`, \`history_keep_runs\`, \`history_keep_days\`,
\`model\`, \`generation_timeout_minutes\` and \`dangerously_skip_permissions\`, and under
⚙ › Notifications \`findings_notify_service\`, \`notify_quiet_start\`, \`notify_quiet_end\`,
\`morning_brief\`, \`weekly_report\` and \`weekly_report_day\`.
Everything else on this page is the Configuration tab's alone.

⚙ Settings also holds things that are **not** add-on options at all, because they
are changed while looking at the panel rather than at a restart: the master pause,
your plan and usage budget, whether Ask opens as the terminal or the chat, the chat's own model and how many
chats may run at once, \`gather_mode\`, \`refresh_mode\`, and the capture switch.

Onboarding's first screen asks for a phone, quiet hours and the morning brief,
and writes them to the add-on's options (\`findings_notify_service\`,
\`notify_quiet_start\`, \`notify_quiet_end\`, \`morning_brief\`). ⚙ › Notifications
changes them later. If the Supervisor does not take them, brAIn keeps your answer
in its own settings and shows the lines to paste into the Configuration tab;
**an entry on the Configuration tab always wins** over that copy.

## Faces

| Option | Type | Default | Description |
| --- | --- | --- | --- |
| \`enable_terminal\` | bool | \`true\` | Run the ttyd terminal and show it under **Ask**. Turn off for a dashboard-only install with no shell. |
| \`enable_insights\` | bool | \`true\` | Run the card scheduler and show the insight cards. Off, no card is ever run on a schedule; **Needs you stays**, and brAIn still runs Claude for what the house checks and your devices raise. To pause that too, switch off **Automatic insights** in ⚙ › Model & usage. |

## Terminal

The **Terminal / Chat** choice is not here — it lives in the panel's ⚙ Settings (and on
the Ask tab itself), because it changes nothing about how the add-on runs.

| Option | Type | Default | Description |
| --- | --- | --- | --- |
| \`auto_launch_claude\` | bool | \`true\` | Start Claude Code automatically when the terminal opens. Off opens the session picker instead, a menu that starts Claude or a plain shell. |
| \`auto_generate_context\` | bool | \`true\` | Regenerate \`/config/CLAUDE.md\` with your HA system context at startup and after each memory filing. Only its **User Notes** section is yours to edit; the rest is written again each time. A \`CLAUDE.md\` you had before brAIn becomes that section, and the original is kept as \`/config/CLAUDE.md.before-brain\`. Every conversation reads all of it, so brAIn keeps its part under 30 KB and says so in the log when it cannot. Off, brAIn leaves the file as it is, your own included; \`ha context\` in the terminal still writes it when you ask. |
| \`enable_ha_mcp_server\` | bool | \`true\` | Give Claude native HA access (states, services, history, statistics, registries, dashboards, logs, templates). |
| \`enable_mobile_ui\` | bool | \`true\` | Splice the mobile toolbar and iOS dictation fix into ttyd's UI. |
| \`dangerously_skip_permissions\` | bool | \`false\` | **Let brAIn act without asking.** Off: the terminal and the chat ask before running a command, editing a file or changing something in Home Assistant. On: they stop asking, and the action gate stops asking its own model in those two. In ⚙ › Permissions this is **Ask first** (off) and **Act** (on). It applies on the next terminal session or chat message without a restart; a terminal session already open keeps the setting it started with until you end it with \`/exit\`. Still guarded: brAIn's Home Assistant tools refuse protected entities, and so do plain shell service calls and YAML edits made with Claude's file tools that name one, but a shell command that reaches one some other way is not checked. brAIn's deny-list, your house rules and conversations about a finding still ask before changing Home Assistant, and voice, cards, automation tasks and a fix you **Apply** keep their own rules. See Asking before acting. |

## Voice and automation

| Option | Type | Default | Description |
| --- | --- | --- | --- |
| \`enable_assist_integration\` | bool | \`true\` | Register brAIn as a conversation agent for Assist. |
| \`enable_automation_integration\` | bool | \`true\` | Watch for task requests from automations. |
| \`assist_fast_mode\` | bool | \`true\` | Serve voice from a pool of pre-warmed persistent workers instead of spawning a CLI per request. |

## Memory and learning

| Option | Type | Default | Description |
| --- | --- | --- | --- |
| \`learning\` | bool | \`true\` | Where ⚙ › Features › **Learning loop** starts, read once on the first start of a version with one switch; after that the switch decides everything brAIn learns (the memory hook, voice's \`remember_fact\`, reflect, presence, Morph's learning, memory clean-up, the consolidator and study sessions) and this option does nothing. Turning learning off leaves existing memory untouched. |
| \`memory_injection\` | bool | \`true\` | Splice learned memory into voice prompts. |
| \`memory_max_kb\` | 1–64 | \`32\` | Size cap for the memory document. A pass that cannot fit under it files nothing, so this is the setting to raise when the log says the document is full. |
| \`study_timeout_minutes\` | 2–120 | \`30\` | Wall-clock limit for a study session. |
| \`findings_notify_service\` | string | **(empty)** | A \`notify.*\` service (with or without the prefix) that gets a push when brAIn files a new finding. Empty means no notifications, except for a kind of message given its own phone in ⚙ › Notifications — Needs you, the sensor and the \`brain_finding\` event work either way. |
| \`findings_notify_min_severity\` | \`info\` \\| \`warning\` \\| \`serious\` \\| \`critical\` | \`critical\` | Only findings at or above this severity are pushed. The default keeps your phone for what cannot wait — a leak, a freeze, a hub that has stopped answering, which are also the only ones brAIn reminds you about a second time. Everything else waits on Needs you and in Repairs. Set it to \`serious\` for the old behaviour, where a dying battery is pushed once as well. |
| \`notify_quiet_start\` | string | \`22\` | The hour (0–23, your home's timezone) from which only urgent findings ring your phone. Everything else is held and delivered as one message when the quiet ends. |
| \`notify_quiet_end\` | string | \`7\` | The hour held findings are delivered. A window that crosses midnight (22 to 7) is the normal case. Set both the same, or both empty, for no quiet hours. |
| \`morning_brief\` | bool | \`false\` | One short message a day, at the hour your home actually starts moving, and only when there is something to say. Each one sent costs a Claude turn; a quiet morning costs nothing. Needs \`findings_notify_service\` set. |
| \`morning_brief_hour\` | string | \`7\` | When to send it until brAIn has measured your home's own hour (10 weekdays, so about two weeks), or if your days are too irregular for there to be one. |
| \`weekly_report\` | bool | \`false\` | One report a week, kept as a note in Insights › Notes, with a push saying it is there: what the house used against the week before, what was found and answered, what brAIn learned, and the one thing worth doing. Needs \`findings_notify_service\` set — point it at \`notify.notify\` and it reaches everybody. |
| \`weekly_report_day\` | list | \`sunday\` | Which day it goes out. The hour is \`morning_brief_hour\`, or your home's own measured hour once brAIn knows it. |

## ESPHome

| Option | Type | Default | Description |
| --- | --- | --- | --- |
| \`esphome_ha_token\` | password | **(empty)** | A Home Assistant administrator's long-lived access token, used only to open the ESPHome add-on's dashboard through ingress — which current Supervisor versions no longer let an add-on do on its own. Needed to validate, compile and install through the add-on unless its own port is open or \`esphome_dashboard_url\` is set. |
| \`esphome_dashboard_url\` | string | **(empty)** | Where your ESPHome dashboard is, when it is not the ESPHome add-on (which brAIn finds by itself) — e.g. \`http://192.168.1.20:6052\`. Editing device files never needs it; validating, compiling, installing and logs do. |

## Music Assistant

| Option | Type | Default | Description |
| --- | --- | --- | --- |
| \`music_assistant_url\` | string | **(empty)** | A Music Assistant server Home Assistant's integration is not connected to, e.g. \`http://192.168.1.20:8095\`. Leave empty to use the server Home Assistant uses, with its sign-in. |
| \`music_assistant_token\` | password | **(empty)** | A Music Assistant admin's long-lived token. Without it brAIn controls, configures and removes players and edits the library; with it, brAIn can also manage providers and server settings. It is in Home Assistant backups like every option, so use one you can revoke. |

> **What the terminal is told about your memory.** \`auto_generate_context\`
> writes \`/config/CLAUDE.md\` at startup, and the learned-memory document is
> excerpted into it — that is how the terminal and the chat know your house
> without asking. The excerpt is cut **between lines**, never mid-fact.
> **Every line that says not to raise, report or suggest something is always in
> it**, whatever the size; then every \`## \` section keeps its heading and its
> first line, your preferences come next, and the rest is filled in order. It
> takes 8 KB by default (the chat
> adds the facts about each message as you send it);
> \`BRAIN_CONTEXT_MEMORY_BYTES\` (an environment variable, not an option — set
> it in the add-on's own environment) raises or lowers that. An insight card
> is handed the whole document instead, up to \`memory_max_kb\`.

> **There are no turn limits on anything the panel runs.** \`assist_max_turns\`,
> \`automation_max_turns\` and \`study_max_turns\` were retired in 1.48.0, and 2.5.0
> took the caps off every run the panel starts — a card, a fix, the Resident's
> looks and investigations, triage, the brief, the weekly report — because one
> of them was binding: a structured reply the CLI validates against a schema is
> itself a turn, so the Resident's first look ran out of room, spent its tokens,
> filed nothing and wrote a fault into the next report. What bounds a run is the
> wall clock, which is the guard that actually answers "how much may this
> cost". The voice and automation listeners keep a guard of their own (40 and
> 200 turns) far past any real run, and a run that trips one is **landed**
> rather than truncated: it is resumed with two more turns and told to finish
> with what it has, in the format the task asked for, so a partial answer
> files instead of a thorough one that never did. A run the API refuses with
> **529 Overloaded** is tried once more after a pause, inside its own clock.
>
> What is left to reason about is the **wall clock**, which is the guard that
> actually bounds what a run costs: \`study_timeout_minutes\` for a study
> session and \`generation_timeout_minutes\` for a card.

## Insights

| Option | Type | Default | Description |
| --- | --- | --- | --- |
| \`auto_refresh_hours\` | 0–168 | \`24\` | How often recurring cards regenerate. \`0\` disables. |
| \`history_days\` | 1–30 | \`7\` | How much history each analysis reads. |
| \`history_keep_runs\` | 0–200 | \`40\` | Past runs kept per card. |
| \`history_keep_days\` | 0–365 | \`30\` | Age limit on past runs. |
| \`model\` | string | \`""\` | A model id, such as \`claude-sonnet-5\`, to run every job. Empty lets brAIn pick a model for each job. |
| \`generation_timeout_minutes\` | 2–30 | \`8\` | Per-generation timeout. |

## House checks and policy

| Option | Type | Default | Description |
| --- | --- | --- | --- |
| \`checks_interval_hours\` | 0–168 | \`6\` | How often the deterministic house checks run. They read Home Assistant and the Supervisor directly and never call Claude, so they cost nothing. \`0\` means never on a timer; \`brain check\` and the tab's button still run them. |
| \`self_healing\` | bool | \`false\` | Let brAIn make up to three repairs a night, inside your quiet hours: start an add-on that was set to run at boot, ping a dead Z-Wave node, reload an integration that failed to set up. Nothing else, never on a protected entity, and never on a finding you have already answered. See **The house acts**. |
| \`protected_entities\` | list | \`[]\` | Entity ids (\`lock.front_door\`) or whole domains (\`alarm_control_panel.*\`) that brAIn may never act on. Enforced at the one place every Home Assistant tool call passes through, so it covers voice, automations, insight runs, the fixer, the overnight healer and anything the panel writes into \`automations.yaml\`; a call aimed at an area or device containing one is refused too, and so is a label or floor target, which cannot be resolved there. The check reads every entity a call names, a scene's \`entities\` map included, and so is every member of a group or a light-group helper, and the other half of a switch shown as a lock or a cover. When Home Assistant does not answer about a light or a cover while one of its kind is protected, the call is refused, because it may be a group. A Z-Wave, ZHA or deCONZ service, called directly or as a step in a script, is refused when the device it writes to has a protected entity on it, or when it does not say which device that is. Running a scene, script or automation is refused when it, or a script it runs, acts on something protected — or, while the list is non-empty, when what it acts on cannot be read: a step that fires an event, or takes a lock's id from a template. Not checked: an MQTT message, a \`shell_command\` or \`rest_command\` of your own, and a template switch, button or lock with actions of its own, because Home Assistant does not say which device any of them reaches. If a template switch opens your front door, put that switch on the list as well. A shell command or a file edit does not go through that chokepoint, so a second guard refuses a service call typed as a shell command and a YAML edit naming a protected entity, and names the tool to use instead. Protected entities can always be looked at. |

## Undo and access

| Option | Type | Default | Description |
| --- | --- | --- | --- |
| \`edit_journal_days\` | 0–365 | \`14\` | How long to keep snapshots of files Claude edited. **\`0\` really disables it** — nothing is snapshotted and nothing is indexed, so \`brain undo\` has nothing to restore. (Through 1.47.0 it only disabled the **prune**, which made the one setting that said off the one that made the journal unbounded.) |
| \`access_share\` | bool | \`true\` | Read and write \`/share\`. |
| \`access_media\` | bool | \`true\` | Read and write \`/media\`. |
| \`access_backup\` | bool | \`true\` | Read \`/backup\`. brAIn can never write there. |
| \`access_addon_configs\` | bool | \`true\` | Read and write other add-ons' configuration folders. |
| \`access_addons\` | bool | \`true\` | Read and write the add-ons you are developing locally. |
| \`additional_directories\` | list | \`[]\` | Folders to point brAIn at, such as \`/share/projects\`. Each has to be inside \`/config\` or a folder switched on above; one that is not is skipped, and the log says so. |
| \`persistent_apk_packages\` | list | \`[]\` | Alpine packages reinstalled on every start. |
| \`persistent_pip_packages\` | list | \`[]\` | Python packages reinstalled on every start. |
| \`log_level\` | enum | \`info\` | Add-on log verbosity. At \`debug\` the panel logs every HTTP request (polls included) and ttyd its own connection chatter; below that a successful poll is silent and only failures are logged. |

Home Assistant mounts the five \`access_\` folders into brAIn whether they are
switched on or off. Off means brAIn is told to leave the folder alone, it is
left out of what brAIn takes ownership of, and Claude's file tools are refused
it in the chat, the terminal and automations. A shell command written another
way could still reach it, so treat the switch as a rule for Claude and not as
a wall.
`,
  },
  {
    id: "credits",
    group: "Looking after brAIn",
    title: "Credits",
    body: `
# Credits

The web terminal at the heart of this add-on began as
[Claude Terminal](https://github.com/heytcass/home-assistant-addons) by Tom
Cassady — that add-on is what showed Claude Code could live inside Home
Assistant behind ingress at all. BRUH Terminal was built on it, and brAIn is
what BRUH Terminal grew into.

BRUH Power Tools is adapted from [Spook](https://github.com/frenck/spook) by
Franck Nijhof (MIT).
`,
  },
  {
    id: "license",
    group: "Looking after brAIn",
    title: "License",
    body: `
# License

MIT.
`,
  },
];
