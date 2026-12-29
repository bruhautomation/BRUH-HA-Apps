# BRUH BRight

> ## ⚠️ Under active development
> **BRight is not finished.** Features described below may be partial,
> missing, or broken, and updates may change behavior without ceremony.
> Treat every release as a preview until this banner goes away.

Music-driven light show director: local music in, compiled light shows out,
everything in sync with the speaker actually playing the music.

Point BRight at your music. It analyzes each track once — tempo, the beat
grid, song sections and drops, synced lyrics where they exist — and compiles
a light show for *your* lights ahead of time. Then it plays the track on your
speaker and runs the show against a clock anchored to that speaker's measured
delay, so the lights land on the beat instead of two seconds behind an
AirPlay buffer.

---

## What you need

| | |
|---|---|
| **Home Assistant** | 2024.11 or newer, with the app store (HA OS or Supervised) |
| **Music** | Audio files under Home Assistant's `/media` folder — mp3, m4a, aac, flac, ogg, opus or wav |
| **A speaker** | Any `media_player` entity Home Assistant can send media to: Chromecast/Google, AirPlay, Sonos, DLNA, a wired output |
| **Lights** | LIFX bulbs on the same LAN (driven directly), and/or party lights and lasers on any HA `switch`/`light` entity |
| **Optional** | The [brAIn](../brain) add-on, which lets Claude design the choreography instead of the built-in algorithm |

BRight works with no LIFX bulbs at all (the aux-light channel still runs), and
with no brAIn (the algorithmic director is the floor and always compiles).

**One Home Assistant setting matters and is easy to get wrong** — see
[When nothing plays](#when-nothing-plays). If your speaker is a Chromecast or
a Google/Nest speaker, read that section *before* concluding BRight is broken.

---

## Install

Home Assistant 2026.2 renamed add-ons to apps. On an older Home Assistant,
read **Settings → Add-ons** wherever this says **Settings → Apps**.

1. Add this repository under **Settings → Apps → Install app → ⋮ →
   Repositories**.
2. Install **BRUH BRight** and start it. The sidebar calls it **BRight**.
3. Restart Home Assistant once. The add-on deploys its integration on first
   start, and the log says *restart Home Assistant to load it*. An update
   needs a restart only when that line asks for one.
4. Accept the discovered **BRUH BRight** integration under **Settings → Devices &
   services**. That adds the services and the show sensor.
5. Open the panel from the sidebar. It opens on **Party**; on a phone the
   first three tabs show and **5 more ▾** opens the rest.

---

## The order things want to happen in

You can wander, but this is the path with the fewest dead ends:

1. **Calibrate → Test playback.** Before anything else, prove your speaker
   can play a file from Home Assistant. It takes ten seconds and it is the
   step everything downstream depends on.
2. **Lab** — discover your bulbs, probe their round-trip times, measure a
   switch's service latency, run the waveform demo.
3. **Calibrate** — measure each speaker's delay, phone in hand.
4. **Library** — pick the folders to scan and analyze the music.
5. **Light Map** — place the lights in the room and give each one a role.
6. **Shows** — compile a track, play it, judge it in the room.
7. **Party** — one button, or one automation.

---

## The tabs

### Lab — measure the house

Nothing here changes your lights permanently; it measures.

- **LIFX bulbs — direct LAN.** Discovers bulbs by UDP broadcast, then
  measures each one's round-trip time with an invisible echo (not a flash),
  ramps its sustained message rate to find its real ceiling, and can fire a
  waveform demo — one packet that makes a bulb pulse on the beat *by itself*,
  which is how shows stay in sync without a packet per beat. **Check the N on
  the Light Map** checks, one after another, the lights that play in shows and
  are not checked yet. **Check the other N** does the same for the rest of the
  house. The line above the list says how many of the map's lights are checked.
- **Aux lights — through Home Assistant.** Party lights and lasers on smart
  plugs ride HA service calls, which are slower. Choose a switch or light
  (the list fills in when the Lab opens) and press **Measure latency**: the
  probe toggles the device
  a few times, measures the real call-to-state round trip, and puts it back.
  Compiled shows send those cues early by exactly that much.
- **🧪 Test mode — beats & drops.** Pick an analyzed track and a calibrated
  speaker, tick the bulbs that join in (grouped by zone, with a tick for the
  whole zone), and press **Start**. The ticked bulbs pulse on the beat and
  flash on every drop. No choreography, just the whole chain end to end. If
  this hits the beat, shows will. One bulb you can see is enough.
  **Stop & restore** ends it. **Analyze the song again →** opens the song in
  the Library, where BRight can listen to it once more: for flashes on
  nothing, or a drop it missed.
- **Latency report.** Everything measured so far, in one read. It fills in
  as the tab opens and after every check.

### Light Map — where the lights are

The director's cast list. Drag each light to roughly where it is in the room
(left ↔ right matters most — sweeps travel across x) and give it a **role**:

| Role | What the director does with it |
|---|---|
| `candle` | Glows and drifts. Never strobes. |
| `downlight` | Carries the beat. |
| `lamp` | Carries the beat, with more colour latitude. |
| `strip` | Carries sweeps across the room. |
| `party` | Saved for the moments that earn them (drops, choruses). |
| `laser` | Same, rarer. |

Tap a light to select it: the dot, its row in the list, and the bar above the
floor all highlight together, and the bar lets you change its role or zone or
**Remove this light**. Lights too close to tell apart show as one dot with a
count; tap it to list them. The map opens zoomed to your lights; **Show the
whole home** and **Zoom to the lights** switch between the two. On a big map,
**Find a light or zone** filters the list.

A light on the map plays in every show; a found bulb that is not on the map
plays in none. To add bulbs, go to **Add lights** under the floor. The found
bulbs that are not on the map yet are listed by their Home Assistant room.
Tick a room or single bulbs, choose a role under **Add them as**, and press
**Add to the map**. Each bulb joins the map in its room (its zone), in the
middle of the floor, ready to drag. Adding never overwrites a light you have
already placed. Party lights and lasers on switches are added with **Add a
switch light…**: pick the entity and `party` or `laser`, then **Add**.

The map is not decoration: it is what an effect travels *through*. A chase
ordered by `x` runs left to right across the room you drew, `center_out`
starts in the middle, and `zone` walks room by room. Getting the positions
roughly right is what makes the automatic shows look deliberate.

#### Roles and zones are two different questions

A **role** is what a light *is*, and it changes how BRight drives it. A
`candle` stays warm and low (capped at 45%) and is kept out of strobes and
hard pulses however enthusiastic a show gets; a `lamp` or `downlight`
carries the beat at full range; a `strip` is the one that reads best for
motion; `party` and `laser` are switches — on or off, no colour, and sent
early to cover Home Assistant's latency. A light is only offered the roles
that fit it: `party` and `laser` for a switch, the others for a bulb. Getting
a role wrong is how a bedside candle ends up strobing.

A **zone** is just a name you give a group of lights, usually a room. Type
the same word on several lights and they are one zone. There is no list to
maintain and nothing needs a zone — a zone exists exactly as long as a
light is in it, and deleting the last light in one deletes the zone.

What zones buy you is being able to talk about *part* of the house:

- `"select": {"zones": ["kitchen"]}` — this effect owns the kitchen and
  leaves everything else exactly as the scene put it.
- `"order": "zone"` — a chase or a sweep travels zone by zone rather than
  straight across the floor plan, which is what you want in an open-plan
  space where "left to right" crosses three areas.
- A party's allowed-fixture list and the Claude director both read them, so
  "keep it to the lounge after 11" is one word rather than five bulb ids.

A bulb added from **Add lights** takes its Home Assistant room as its zone.
To change it, select the light on the map and type into the zone box beside
its role, or set it on the light's row under **Every light**. The box offers
the zones you already have and accepts a new name. When lights have no zone,
the map offers **Suggest zones from rooms and names**; nothing is saved
until you press **Use these zones**.

### Effects — what the lights actually do

An **effect** is a thing some of your lights do for a stretch of music: a
chase across the room, a build into the drop, a strobe on the last four bars.
It is the unit everything else in BRight is made of — the automatic director
writes effects, this tab builds them by hand, and a show script is a list of
them. There is no private vocabulary the automatic show can use and you
cannot.

Every effect has four parts:

1. **What it does** — one of the types below, with its own parameters.
2. **Which lights it owns** — ticked individually, or by role. *Everything
   you do not tick is left exactly as the rest of the show left it.* That is
   the whole reason for building effects rather than scenes: most of the room
   is usually meant to stay still.
3. **How it travels** — the order it moves through those lights, taken from
   the Light Map: `x` (left to right), `-x`, `y` (front to back), `-y`,
   `center_out`, `edges_in`, `snake` (reading order through the room),
   `zone`, `random` (seeded, so it is the same every night), or `listed`.
4. **What it locks to** — `beat`, `downbeat`, `bar`, or plain `time`. Everything
   that steps, steps on the beat grid, which is why a chase stays with the
   music when the tempo is not a round number.

| Effect | What it is for |
|---|---|
| `wash` | Hold a colour. The still ground everything else moves against. |
| `fade` | Travel from one level to another across the window — a section transition that reads as intent rather than a cut. |
| `build` | Tension: climb in stages, optionally lighting one more fixture per stage, so the drop has somewhere to land. |
| `pulse` | The beat itself. One packet carries eight beats of motion. |
| `strobe` | Hard flashing for a short burst — one packet per bulb however fast it runs. |
| `chase` | Jump between bulbs in order. Width and bounce make it a runner, a comet or a ping-pong. |
| `sweep` | One wave travelling across the room, phase-shifted by where each light stands. |
| `breathe` | Slow rise and fall under everything else. |
| `sparkle` | A few random lights catch each beat. Texture, not pattern. |
| `colour_cycle` | Rotate the palette through the lights — motion without brightness. |
| `rainbow` | Hue spread across the room, turning slowly. |
| `theater` | Alternating groups answering each other. |
| `stab` | One hit, at one moment. |
| `blackout` | Take the selected lights down. Silence is a lighting cue. |
| `melody` | Follow the tune. Each note lands on the next light along and its pitch picks the colour, so a rising phrase climbs across the room. |
| `colour_drift` | The colour travels and the brightness never moves — the bulb walks its hue around the wheel on its own. The only motion a candle can join. |
| `saturate` | Saturation breathes: the room washes out toward white and back, with the level untouched. |
| `level` | Brightness follows how loud the song actually **is**, moment to moment — the audio itself, not the beat grid. Pick a band and the lights breathe with the kick, the vocal or the shimmer. |
| `harmony` | The palette follows the chords: the selection crossfades on every harmony change, so the room turns over with the song rather than with its sections. |
| `hit` | A drum hit: full brightness the instant the beat lands, then a decay. |
| `accent` | A hit on every drum the analyzer heard, at the strength it heard it. Put the kick on one set of lights and the snare on another. |
| `aux` | Party lights and lasers: on, off, or flashed on the beat. |

**One rule about layering, and it is physics rather than taste.** `pulse`,
`strobe`, `breathe`, `sweep`, `stab`, `hit`, `accent`, `colour_drift` and
`saturate` are run
*by the bulb* — that is the sync trick, and it is why they cost one packet
however long they run. A LIFX bulb runs exactly **one** of them at a time,
so two overlapping on the same light is not a layered effect: the later one
cancels the earlier, and from across a room that reads as an effect that
mysteriously does nothing. Give them different lights or different windows.
Everything else layers freely — a pulse on the lamps under a chase across
them is two different things at once, which is the good case. The show
editor says so on the effect's own row when a script does it anyway.

`colour_drift` and `saturate` are the only two effects that move **colour
without touching brightness**. Nothing else here can: an ordinary waveform
carries a whole colour and moves all of it, so before these existed every
effect in BRight was ultimately a brightness effect. They are what a quiet
section wants, and the only motion a candle is allowed to join.

`melody` and `harmony` are the two that need the song's *musical* analysis
(see below) rather than just its beat grid. On the Effects tab they preview
against a stand-in tune, because the bench has no track; in a show they use
the real one. On a track analysed by an older version of BRight they render
to nothing, and the effect's row in the show editor says so.

**Preview** renders the effect and shows it two ways: the room, animated on
the same floor plan you placed the lights on, and the whole effect as a
strip — one row per light, time running left to right — which is the view
that tells you whether a chase actually chases. Both are drawn from the same
render the compiler turns into packets, so a preview that looks wrong is an
effect that is wrong. Scrub with the slider; play and pause with ▶.

Underneath, the price: how many cues it costs and the busiest bulb's messages
per second against the 18/s budget. **Run it on the lights** does exactly
that — no music, the real bulbs, restored afterwards.

**Keep role manners** (on by default) is what stops a candle strobing and
holds each light under its role's brightness ceiling. Turn it off when an
effect means to own a fixture outright.

To save an effect, type a name beside **Keep** in the Preview card and press
**Keep**. Saved effects keep their **lights** as well as their settings,
because "kitchen chase" is the chase *and* the three lights it runs across —
which is the part that took the time. **Load** and **Delete** are on each
saved effect. **Put it in a show** asks for the **Song**, then the **Scene**,
then **Add to this scene**; the effect goes into that scene and the show
recompiles.

### What BRight hears in a song

Analysis answers two different questions, and shows need both.

**When it hits** — the beat grid, the sections, the drops, and the ranked
*accents* (the punches that sit exactly on the beat). This is the
skeleton: it tells a show where to be bright, where to build, and where a
stab lands.

**What it is playing** — the harmony (chord changes, and the track's key),
the melody (the dominant line, note by note), the phrases that melody
breathes in, and the passages that repeat. This is the half that lets a
show follow the *song* rather than its structure. Chords in particular
change every bar or two on their own clock, almost never where the energy
changes — so a palette that follows them keeps moving through the long
stretches where the section map is doing nothing at all.

The `melody` and `harmony` effects consume this directly, the automatic
director places both, and Claude gets all of it in its brief.

The accents carry **which drum** as well as how hard: the analyzer compares
the low band against the mid at each hit, so a kick and a snare are
different events and the `accent` effect can put them on different lights.
The two bands are scaled to each other before that comparison, because
they cover very different numbers of frequency bins and comparing them raw
answers a question about the band edges rather than about the drum.

### How a show is built: four layers, on different lights

This is the design the automatic director follows and the one Claude's brief
teaches, and it is worth knowing because it is also how to read a show you
are editing.

A show is four layers with different time constants, and what makes it read
as musical rather than busy is that they are **separate**:

- **ground** — the room's colour, moving with the harmony. Seconds-long.
  The only layer that should feel like fading. Candles, a strip, whatever
  is not keeping time.
- **pulse** — the beat, on lights doing nothing else. A `hit`, not a
  `pulse`: mostly felt rather than watched.
- **hits** — the kick and the snare as different instruments, landing on
  the drums the analyzer actually heard rather than on the beat grid, so
  they catch the fills a grid knows nothing about.
- **voice** — the melody, tracking real pitch. Each note lands on the
  light its pitch points at, so a run up the scale is a run of light
  across the room and coming back down runs back. The layer that makes a
  room feel like it is playing along, and it belongs in the chorus as
  much as anywhere else.

Two rules hold the arrangement together, and the first is physics: **a LIFX
bulb runs one waveform at a time**, so two rhythmic layers on one bulb is
the second cancelling the first. A fixture therefore belongs to exactly one
layer, and where a room has fewer kinds of light than there are layers, the
director **splits a role** — the left lamps are the kick, the right ones the
snare. The second rule is what actually makes a chorus land: **a layer
arriving is itself an event**. A chorus is not brighter than the verse; it
is the strip joining the kick and the lamps switching from washing to
following the tune.

### Swells and strikes

Every effect in the vocabulary is one or the other, and it is the single
biggest difference between "a light show" and "mood lighting".

A **swell** travels smoothly up to a level and smoothly back: `pulse`,
`breathe`, `sweep`, `colour_drift`, `saturate`. A **strike** is at full
brightness the instant it lands and decays from there: `hit`, `accent`,
`stab`, `strobe`. An instrument has an attack; a show made only of swells
does not, and reads as a row of lights fading in and out near the music.

`hit` and `accent` are drawn as a linear decay because `saw` is the only
one of LIFX's five waveform shapes that is monotone across a cycle — the
others come back up inside it, which ducks rather than decays. Both still
cost one message per light however many beats they cover, because the bulb
runs the envelope itself.

### Where the lights land

A LIFX waveform runs between the bulb's **current** colour and the one in
the packet, so a sine anchored on the beat is at its dimmest exactly where
the kick is and brightest halfway to the next one. BRight sends every
rhythmic cue early by that shape's own peak phase, so the brightest instant
falls on the beat. If you are writing effects by hand you do not have to
think about this; it is in the compiler.

**If a track was analysed by an older version of BRight it has less of
this**, and the Library says so once, above its list, naming what analyzing
again would add for those tracks. A stale track still plays and its shows
still run, but BRight used to lose the beat partway through many songs, so
it is worth doing once. **Party** (for the songs it would play) and **Shows**
say how many there are in one line, with a button to the Library; the line
goes once they are analyzed again. The Analyze button says what it will do (**Analyze
new tracks**, **Analyze older tracks again**, or both) and re-hears
out-of-date tracks along with the new ones.
A show such a track already has is built again on the new beats, with the
same scenes and effects; the old one stays in *Versions of this show*. The
status line says how many tracks were re-heard and how many shows were built
again.

### Library — the music, analyzed ahead of time

Analysis is the slow part of a show and it happens once per track: tempo and
beat grid, onsets, energy bands, song sections and drops, and time-synced
lyrics from LRCLIB when they exist. Tracks are identified by **content**, not
by path — renaming a file doesn't re-analyze it, and the same track in two
folders is one track.

The lyrics come from the internet: once per analysis BRight sends the song's
artist, title, album and length to [lrclib.net](https://lrclib.net). A file
with no artist in its tags is not looked up. The music itself stays in your
house.

- **Browse media** lists the folders under Home Assistant's media folder.
  **Open** goes into one; **Scan this** adds it (and **Stop scanning** takes
  it off). Each is scanned all the way down, so a parent covers everything
  under it. Your `music_folder` and `additional_music_folders` are scanned
  without this. Nothing here needs the add-on restarted.
- The folders being scanned are listed at the top of the card, and one that
  has gone missing says so rather than silently contributing nothing.
- **Analyze new tracks** works through everything unanalyzed (and anything
  analysed by an older BRight, when the button says so), one at a time
  (analysis is CPU-bound; two at once just thrash), reporting progress per
  track. One bad file is reported and skipped, never the end of the folder.
  A track not analyzed yet also has its own **Analyze** on its row, which
  analyzes just that one. Shows and Party cannot play it until then, so each
  names it above its list, with a button that goes to that row. When there are
  several, **Show names** opens the list of them.
- **⋯** on an analyzed track's row holds **Analyze again**, for one song whose
  flashes or beats are wrong. Its show is built again on what BRight hears,
  with the same scenes; the old one stays in *Versions of this show*. The row
  says when it is done.
- Full songs are listed first, then short clips under their own heading: a
  track under 90 seconds in a folder of mostly such tracks, or a cut of a
  longer song in the library. The Library keeps them folder by folder; Shows
  and Party list them A to Z by the name shown. **Play** on the Party tab with nothing ticked
  leaves clips out; `bright.party_mode` plays every analyzed track in the
  folders, clips included.

### Shows — compiled choreography, and the file it comes from

One show per track, compiled ahead of time so playback is nothing but a clock
and a cue list. Compile after changing the Light Map — the show is built for
the lights that existed when it was compiled. Playing needs a calibrated
speaker, and the bulbs switched on: a show never switches one on.

Pick a speaker at the top of **Songs** (it starts on the best calibrated
one). Each song's row has one button: **Build show** for a song with no
show, **▶ Play** for one that has one. **⋯** holds the rest: **Rebuild
show**, **✨ Ask Claude to write it**, and **🧪 Test beats and drops** —
every mapped light pulsing on the analyzed beat and flashing on drops, with
no choreography, which is the honest test of whether the sync is right
before you spend an evening on it. While something plays, **■ Stop & restore
lights** and the same **±25ms** nudge buttons the party has appear under the
list. Tap a song's name to open its show below.

**Notes for the director.** Under the show's editor there is a box for
what you noticed watching it — "the chorus needs more movement", "less
strobe, warmer verses" — and **✍ Revise with Claude** sends the whole
script back to the director with your words. The revision goes through the
same validator and compiler as everything else; a failed one costs an
error message and never the show. Needs brAIn, like everything else the
Claude director does, and runs on the `director_model` below.

**The show, as a picture.** Select a track and the show opens as what it is:
your room on the floor plan at the top, the whole song as a strip beneath it
with one row per light, the scenes as blocks across the top of that strip,
and the effects as rows you can press.

Drag the scrub bar and the room shows you that instant. Press ▶ and the show
plays through at real speed — on the screen, not on the bulbs, so you can
read a show at midday without lighting the house up. Press a scene block to
jump to it.

**The song is drawn too, under the same ruler.** Beneath the waveform are
three lanes of what the track is actually playing: the **chord changes** as
labelled blocks, the **melody** as a pitch contour against the song's own
range (a rising line rises), and the **drums** with the kick low in the lane
and everything above it high, each tick as tall as the analyzer ranked it.
Under the strip is one **named row per effect**, drawn from what the
compiler really rendered — so an effect that produced nothing has a visibly
empty row saying so, which is the one thing no other view could tell you. A
line under the transport says what is running at the playhead and what
starts next. Pressing anywhere on the song or its lanes scrubs to that
instant.

**Every show is kept.** *Versions of this show* lists every compile,
revision and hand edit, newest first, with who wrote it and how big it is.
The one marked *playing* is what a party runs; **Play this one** makes an
older version live again. **Name it** keeps a version for good — unnamed
ones are dropped oldest-first past a dozen — so asking Claude to try again
can never cost you the show you spent an evening on. Versions are not in Home
Assistant's backups (see [Where BRight keeps things](#where-bright-keeps-things)).

**Editing is the picture, not the file.** Press **Edit** on any effect row
and you get the same form the Effects tab builds — type, travel order, which
lights it owns (individually, by role, or by room) and every parameter with
its range. **+ Effect** adds one to that scene; **✕** takes one away;
**＋ Library** keeps an effect as a saved effect. The
preview follows every change immediately, because the panel previews the
show *as currently edited* rather than as last saved. If a change would
flood a bulb, you find out there and then, next to the effect you changed,
instead of several presses later.

Nothing is written until you press **Save & compile**, which goes through
exactly the same door the director's own output goes through: validated,
compiled, and checked against the per-bulb message budget before anything is
kept. A script that would flood a bulb is refused with the reason and the
show you had is untouched.

**Code** opens the same show as text — scenes with their palettes,
brightness and effects, and moments pinned to the drops. This is still the
entire show, and the two are one document: type in either and the other
follows. It is there for the edits a form is clumsy at, and for the copy you
keep.

Every compile also writes the script to
`/config/.bright/shows/<track>-<hash>.json`, where the Home Assistant file
editor can open it. Edit it there and press **Reload from file** (or call
`bright.import_show`). The mirror
is a copy, not the record — editing it changes nothing until you import it,
which is deliberate: a half-typed JSON file being picked up by a party at
11pm is not a feature. Broken JSON is reported with the parser's own
complaint, line and all.

**Show the cue list** prints the compiled timeline: when, which light, and
which effect asked for it. Every cue carries the name of the effect that
produced it, which is what makes a two-thousand-cue timeline readable.

A hand-written script is a first-class show. The minimum is a scene with a
window, a palette and a list of effects:

```json
{
  "version": 2,
  "palette_name": "club",
  "scenes": [
    {
      "start": 0, "end": 48, "mood": "roll", "kind": "mid",
      "palette": [[200, 0.9], [300, 0.8]],
      "brightness": 0.5,
      "effects": [
        {"type": "pulse", "name": "beat", "select": {"roles": ["lamp"]},
         "params": {"every_beats": 1, "depth": 0.35}},
        {"type": "chase", "name": "kitchen runner", "order": "x",
         "select": {"zones": ["kitchen"]},
         "params": {"step_beats": 0.5, "width": 2, "bounce": true}}
      ]
    }
  ],
  "moments": [
    {"t": 48, "effect": {"type": "stab", "name": "drop",
                         "select": {"roles": ["lamp", "laser"]},
                         "params": {"strength": 0.9}}}
  ]
}
```

Parameters are forgiving on purpose: anything you leave out takes its
default, and anything out of range is clamped rather than rejected. A show
that refused to compile over `depth: 1.2` would be a worse tool than one that
reads it as `1`. Set `"base": false` on a scene to stop it washing every
light at its start — that is how a scene is written to leave the room where
the last one left it.

### Calibrate — how long your speaker takes

Every speaker adds latency between "play" and audible sound — AirPlay around
two seconds — and no API reports it. There are three ways to fill it in:

1. **Test playback** first. It sends the click track and follows it the whole
   way: whether the file is on disk, whether Home Assistant can resolve it,
   what address Core will hand your speaker, whether the speaker accepted the
   command, and whether it actually started playing. It names the step that
   broke and what to do about it.
2. **Play clicks & listen** — the real measurement. Open the panel *on your
   phone*, in the room with the speaker. BRight plays a 13-second click track;
   the page records it through the microphone; the offset comes out of a
   cross-correlation. The clicks are unevenly spaced on purpose: the pattern
   lines up exactly one way, so the answer cannot be out by a beat.
3. **Play clicks & tap** — for setups where the browser refuses microphone
   access (plain HTTP). You tap along with each click. Coarser, because your
   reaction time rides in (~100 ms), but workable.

**Or type the delay in.** A show will not start without a calibration
profile, so one speaker that refuses to play the click track would otherwise
take the whole add-on with it. The typed profile is stored as *manual* — it
never claims to have been measured. 0 is right for a wired speaker; around
2000 ms is a reasonable guess for AirPlay. It replaces what was measured
before, trim included, until you measure again.

Run the measurement once per speaker, and again if a show ever feels
consistently early or late — speakers renegotiate their buffers between
sessions. The stored profile keeps a median across runs plus a fine-tune
nudge you can set per player.

The click track is written to `/media/bright/calibration.wav`, because your
speaker fetches it from Home Assistant rather than from the add-on: a
Chromecast has no route to BRight's panel and would not be allowed through it
if it did. BRight creates that folder at startup.

### Manual — play the lights yourself

The other kind of evening: you are the director, live, from your phone.
The whole tab is **one screen** — the transport, the room, your loops,
both pads and the effect rack, with nothing to scroll past to reach any
of them, because scrolling to find DROP is the same as not having DROP.

Start a **session** from the row at the top — pick a song and a
calibrated player, or pick nothing and perform to whatever is already
playing — and BRight snapshots every mapped bulb so **Stop** puts the
room back exactly as it found it. Once it is running that row collapses
to a ■ and one line saying what is playing.

**The transport is the top row, and everything else hangs off it.** It
reads the tempo, the bar and the beat you are on, and a dot that strikes
on every beat and harder on the *one* — which is the answer, at a
glance, to "is this actually locked to the music". Two grids can be
under it, and the chip says which:

- **♪ track** — you started the session on an analysed song, so the
  grid is the song's own beats and downbeats. It cannot be argued with,
  which is why no tempo controls appear beside it, and it *breathes*:
  a track that pushes and pulls carries the bars with it.
- **✋ tapped** — external music, or none. Press **TAP** on four or more
  beats to set the tempo, and **⤓ 1** on a downbeat when the speed is
  right and the phase is half a beat out. That is the one thing a tempo
  tap cannot fix, because every tempo tap also moves the tempo.

Your phone runs its own playhead off that grid rather than waiting to be
told where the beat is — the server sends the tempo and a phase, not a
message per beat — so the pulse, the bar count, every loop's sweep and
every flash on the map are drawn locally at frame rate. Which is why a
pattern is visibly playing on the map **even when the bulb is off,
unreachable, or the room is dark**.

**The map is the instrument.** The middle of the screen is your light
map, and the lights are where you put them: tap a bulb and *that bulb*
plays, right there, under your finger. It lights up the instant you
touch it — the room's own answer travels over the network and arrives
after your hand has gone, and a control that waits for it feels broken.

**Loops are clips, and you choose their length before you play them.**

1. Pick a length — **1, 2, 4 or 8 bars** — and what notes should snap
   to: **¼**, **⅛**, **16**ths, or **—** for nothing straightened at
   all, which is what a swung or hand-placed figure wants.
2. Press **● REC**. It arms, and counts you in to the next downbeat —
   `ARMED · in 3 … 2 … 1` — so recording starts on a bar line rather
   than wherever your thumb landed.
3. Play the figure on the bulbs. The button says `REC bar 2/4` and fills
   as it goes, so how much of the loop is left is never a guess.
4. At the end of the last bar it closes itself and starts looping.

That is the whole difference from the first version of this tab, and it
is the difference between a loop that stays with the song and one that
does not: a length **inferred** from when somebody stopped tapping can
only ever be approximately a bar, and approximately a bar is a loop that
walks away from the music over a minute. Every repetition is re-derived
from the song's own bar lines rather than counted off a stopwatch, so a
tempo that moves takes the loop with it.

Each clip gets a **tile** under the map, in its own colour: a ring
sweeping its cycle, its length, and its pattern drawn out as ticks with
the playhead crossing them. The bulbs it drives wear a ring in the same
colour on the map, so the picture and the rail agree about what is
playing.

- **Tap a tile** to mute or unmute it.
- **Hold a tile** for the two endings — **Clear** empties it and keeps
  the loop, **Delete** takes it away — and **⏺ Dub**, which points the
  next taps into that clip so you can overdub onto a loop that is
  already running. Record-enable is exclusive: one clip takes the taps,
  because a tap recorded into two places is a tap you cannot see happen.
- Pressing **REC** while a clip is waiting to start cancels it.

Then the two things you press without looking:

- **DROP** takes every light to black, right now. **FLASH** pulses every
  light to full white and back — the bulb itself does the returning, so
  a flash can never strand the room bright. Both always take the whole
  room, because a drop that misses the lamps you forgot to pick is not a
  drop, and both are the biggest targets on the panel.
- The **rack** along the bottom scrolls sideways: one-shot effects, then
  your saved effects (★), then a switch per kind of party light. An
  effect fires on **the bulbs you tapped most recently** — tap two lamps,
  hit Sparkle, and it sparkles on those two — and on the whole room when
  you have not tapped anything. It fires at the transport's tempo, 120
  BPM until there is one.

Gestures ride a **live socket**, not one web request each. v1 opened an
HTTP round trip per tap — through ingress, from a phone, over wifi — so
somebody tapping sixteenths opened requests faster than they finished and
the room fell behind the hand. Nothing on this tab ever waits for a
reply. If the socket cannot be opened, tapping, the pads and the rack
still work at one request per gesture, which is the old speed rather than
nothing; the transport controls say so out loud instead of doing nothing,
because they are a conversation with a running grid and there is no
web request that is one.

Semi-manual, semi-automated: you decide *what* and *when*, the bulbs run
the envelopes in between. Starting a show or party — or pressing any
Stop — ends the session, stops every clip, and restores the room.

### Party — the sentence the add-on was built for

One screen: tick the shows you want, pick the speaker, press **🎉 Play**.
Nothing ticked plays every song BRight has analyzed, leaving out the short
clips listed last. A long list is folded, and the button under it says how many
songs and short clips it holds back. The songs run in the
order you ticked them (each shows its place, `#1`, `#2`), and **Shuffle**
is off unless you ask for it — an order you just chose is a request, not a
default to override.

Switch the lights on first. A show sets colours and brightness and never
switches a LIFX bulb on, so a bulb that is off stays dark for the whole party.

A song with no show yet gets one written while the party runs, so a set can
mix tracks you have already directed with ones you have not. Without brAIn, or
with `director_mode: algorithmic`, the built-in director writes it and it is
kept like any other show. When Claude is the director, a show takes longer
than the gap between two songs, so the first song, and any song whose show is
not ready in time, plays the built-in director's version for that night only.

The Stop button is not there when nothing is running: a button that is
always present is a button nobody trusts, so it renders only while the
add-on says a run is actually in progress, and the line beside it says what
is playing and how far through the queue it is.

While a party runs, the live view is the transport: **⏮ Prev / ⏭ Next**
move through the queue (previous on the first track replays it), the
**±25ms** buttons trim the sync by ear, and **🎤 Sync by ear** does the same
trim measured — the phone records the room for four seconds, BRight matches
what it heard against the playing track itself, and the lights shift by
exactly the difference. **Keep this trim** folds either kind into the
speaker's calibration so every future show starts in tune.

Each song in the set can also name **which of its shows to play**. The
default is whatever is live — so the newest is what plays without anyone
choosing it — and the picker beside a song is there for the evening you
want last month's version of one track. On a phone it is behind the song's
**⋯**, and a song set to another show has that show's name under its own.

**Saved sets** are a name on exactly what is on that screen — the speaker,
the songs, which lights may join in, and what the room should look like when
it stops. **Save as a set** names what you have picked; **Load** puts a saved
one back on screen so you can see what Play would do before pressing it.
Start one from the list, from an automation with `bright.start_party`, or by
voice. Anything given at the time still wins over what the set saved, so
"the usual thing, but on the kitchen speaker" works.

There is no "vibe" here any more, and its absence is deliberate. A vibe
steers the **director**, which is a compile-time decision — and on the Party
tab it only ever reached a track that had no show yet. On a library you had
already built shows for it did nothing at all; on a fresh one it silently
decided what got written to disk, permanently, without saying so; and two
sets naming different vibes over one song gave whichever ran first. It lives
on the **Shows** tab now, in the mood box under the song list, where it applies
to the next Claude compile and you can see the show it produced.

The **end scene** is the part that is not obvious. Stopping normally restores
every light, and every party light or laser on a switch, to what it was
before the show started, which is right when the show interrupted an evening
and wrong at 1am — what people want then is "everything off" or "night
lights", which is a Home Assistant scene they already have. Name one and
stopping switches the party's switches off and calls it *instead* of
restoring. A scene that fails to run, or that Home Assistant no longer has,
falls back to restoring, so the room never keeps the party colours.

Stopping, restarting or updating BRight in the middle of a party ends the
party as well: the lights and switches go back and the music stops, without
the end scene.

So does pausing or stopping the music at the speaker, from its own app, a
remote or by voice: within about ten seconds the lights go back, and the party
does not start its next song over the pause. This needs a speaker that tells
Home Assistant it is playing. With one that never does, stop from BRight.

**Lights**, under the speaker, is which lights may join in: tick a zone or
single lights, and everything else on the map is left alone for the night.
Nothing ticked uses them all. The choice is saved with the set, so
`bright.start_party` keeps to it too.

Each song plays with its own show and its own clock anchor — playlist sync
never depends on predicting
a track boundary through an AirPlay buffer. While one track plays, the next
one's choreography compiles in the background, so a designed show is ready
the moment it is needed; a track whose compile fails plays the built-in
director's show, and a track that fails outright skips to the next. One bad
file must not end the night. A speaker that refuses three songs in a row ends
the party, and the line beside Stop says what it answered.

---

## Configuration options

### `music_folder`

*Default: `/media/music`.* Where your music lives, under Home Assistant's
`/media` folder. Scanned all the way down, so subfolders are already
included.

### `additional_music_folders`

*Default: empty.* More folders to scan, one per line, e.g. `/media/parties`.
Overlapping folders are fine: a track two folders both reach is listed and
analyzed once, because tracks are identified by content. Folders ticked in
the Library tab's browser are added to these — neither replaces the other.

They must be under `/media`, and that is not an arbitrary restriction. A show
plays its track by handing your media player a media-source link, and Home
Assistant only serves those for files inside its media folder — so a folder
anywhere else would analyze perfectly and then never play a note. If your
music lives elsewhere on the machine, point Home Assistant's own `media_dirs`
at it (and keep a `local:` entry for `/media`, which is what BRight builds its
links from).

### `director_mode`

*Default: `auto`.* Who choreographs each track:

- `auto` — Claude designs the show when **brAIn** is installed (BRight
  delegates through brAIn's task interface, so there is no second login);
  the built-in algorithmic choreographer is the fallback *and* the floor, so
  a show always compiles.
- `algorithmic` — never call Claude.
- `claude` — Claude only; compiling fails with the reason rather than
  silently downgrading.

**What Claude is told.** The whole light map, per light: its id, its name,
its role, its zone, where you put it on the floor plan, and whether it is a
LIFX bulb or a switch. Plus the travel orders already worked out — the
actual left-to-right order of your lights, the front-to-back order, and a
walk around the room from each light to its nearest neighbour — because
sorting a dozen coordinates is exactly the kind of arithmetic a language
model does badly and confidently. It designs for the room you drew, and it
can name a light rather than only a kind of light. It also gets the song's
measured accents — the strongest hits that sit exactly on the beat — and a
`"snap": "beat"` it can put on any moment, so a stab lands where the ear
expects it rather than only at section changes. The algorithmic
choreographer reads the same accents and places up to six of its own.

**Writing a single effect.** The Effects tab has a **Describe it** box:
say what you want in a sentence ("bounce a warm pulse between the two
window lamps"), press **Write it**, and Claude writes the effect into the
form, for this room. It lands unsaved — preview it, change anything, then
**Keep** it or put it in a show. **Or suggest some** asks Claude for effects
that suit your light map. Both need brAIn; everything else in the tab works
without it.

### `director_model`

*Default: `opus`.* Which Claude model writes and revises shows and effects
(any tier alias or model id brAIn's login can run — `opus`, `sonnet`, or a
full model id). Choreography is the one place BRight spends a big model on
purpose: a show is written once and watched many times. This rides into
brAIn's task as its `model` field; everything else brAIn does for you keeps
its own settings.

### `enable_ha_integration`

*Default: on.* Deploys the companion `bright` integration and runs the bridge
that carries service calls: `bright.party_mode`, `bright.start_party`,
`bright.start_show`, `bright.stop_show`, `bright.get_status` and
`bright.import_show`, and the show-status sensor. Turn it off and the panel
still works; nothing in Home Assistant can drive it.

### `log_level`

*Default: `info`.* Verbosity of the add-on's own logging. Use `debug` when
diagnosing a problem.

---

## Services

### `bright.party_mode`

Every analyzed track, shuffled, each with its own show.

| Field | Required | Meaning |
|---|---|---|
| `media_player` | no | Defaults to the most recently calibrated speaker |
| `folder` | no | One folder under `/media` for this party; defaults to every scanned folder |
| `party` | no | The name of a saved set; its settings fill in anything not given here |
| `end_scene` | no | A scene to call when it stops, instead of restoring the lights |
| `shuffle` | no | Play the folder in order instead, with `false` |

### `bright.start_party`

Run a saved set by name. The name is **required** here, which is what makes
an automation fail loudly on a typo instead of quietly playing the default
folder.

| Field | Required | Meaning |
|---|---|---|
| `party` | yes | The saved set's name, as it appears in the Party tab |
| `media_player` | no | Override the speaker this set normally plays on |
| `end_scene` | no | Override the scene called when it stops |

### `bright.start_show`

| Field | Required | Meaning |
|---|---|---|
| `track` | yes | Path under `/media` (the panel can also pass a track hash) |
| `media_player` | no | Defaults to the most recently calibrated speaker |

### `bright.stop_show`

Stops the show and puts the room back.

| Field | Required | Meaning |
|---|---|---|
| `scene` | no | Call this scene instead of restoring the lights |

With no `scene`, every light and switch goes back to the state it was in
beforehand — unless the running party named a scene, which is then used. The
answer's `scene` names the one that was called, and is empty when the lights
were restored.

### `bright.get_status`

What is playing (`state.title` is the song), whether there is a speaker to
play on (`can_play`, `cannot_play_reason`, `missing_speaker` and `replacement`,
the same as on the [sensor](#entities)), the saved sets and the tracks with a
show ready, as response data. Changes nothing.

| Field | Required | Meaning |
|---|---|---|
| `parties_only` | no | `true` answers with what is playing and the saved sets (each with its speaker and how many songs it names) and skips scanning the music library, which is most of what the full answer costs |

### `bright.import_show`

Makes an edited file in `/config/.bright/shows/` the show BRight plays for
that track — the same as **Reload from file** in the panel. The previous show
is kept as a version.

| Field | Required | Meaning |
|---|---|---|
| `track` | yes | The file's name in `/config/.bright/shows/`, or the track's hash |

A file that is not valid JSON is refused with the line it broke on, and a
script that will not compile is refused with the reason; the show that was
playing stays. A `README.md` and an `EFFECTS.md` (every effect type and its
parameters) sit beside the show files for whoever edits them.

A service that cannot do what you asked **fails with the reason** — "no
analyzed tracks in /media/music — run the Library tab first" appears in the
automation trace, rather than a green tick and a dark room.

```yaml
automation:
  - alias: "Start party mode"
    triggers:
      - trigger: conversation
        command: "start party mode"
    actions:
      - action: bright.party_mode
        data:
          media_player: media_player.living_room
```

```yaml
automation:
  - alias: "Saturday night, and lights out afterwards"
    triggers:
      - trigger: conversation
        command: "start saturday night"
    actions:
      - action: bright.start_party
        data:
          party: "Saturday Night"
```

### Entities

The integration adds a show-status sensor. Its state says what BRight is
doing:

| State | Meaning |
|---|---|
| `idle` | Nothing is running |
| `starting` | The speaker was told to play and has not said it is playing yet |
| `playing` | One track's show is running |
| `party` | A party is running |
| `preview` | An effect is being tried on the real lights |
| `manual` | A Manual session is running |
| `error` | The last start failed; the `error` attribute says why |
| `stopped` | The BRight app has not answered for a minute |

Its attributes carry the rest: the track, the media player and the position
within the track, `party` (the running party's name), `queue_left` (the songs
still to play, the one playing included), `cues_sent`/`cues_total`, and
`parties` (every saved party's name). `active` is true while a run is in
progress and `lights_busy` while cues are still going out, which is what a
template should read.

`can_play` is false when a show started without naming a speaker has none to
play on, and `cannot_play_reason` says why in the words the Shows and Party
tabs use. If the speaker BRight was calibrated on has left Home Assistant,
`missing_speaker` is its entity id and `replacement` the speaker that looks
like the same one, when there is one. `can_play` is empty while BRight cannot
tell. After the speaker has been gone for five minutes, a message under
**Settings > System > Repairs** says so too; it goes away by itself once BRight
has a speaker to play on.

This button shows only while something is running:

```yaml
type: button
name: Stop the party
tap_action:
  action: perform-action
  perform_action: bright.stop_show
  data:
    scene: scene.good_night
visibility:
  - condition: state
    entity: sensor.bright_show_status
    state:
      - starting
      - playing
      - party
      - preview
      - manual
```

---

## When nothing plays

This is the most common problem, it is almost never BRight, and there is one
setting behind most of it.

**Press Test playback on the Calibrate tab first.** It walks the whole chain
and names the step that broke. The rest of this section is what those steps
mean.

### The host step: Chromecast, Google and Nest speakers

Home Assistant does not hand your speaker a file. It hands it a **URL**, and
the speaker fetches it over the network by itself. The address in that URL
comes from **Settings → System → Network → Internal URL**, and:

> Chromecast, Google Home and Nest speakers resolve names using **Google's
> public DNS (8.8.8.8)**, not your router's.

So an internal URL of `http://homeassistant.local:8123` — which a great many
installs have — is a name the speaker asks Google about and is told does not
exist. Nothing plays. Nothing errors. Home Assistant accepted the command and
the speaker quietly failed to fetch anything.

**The fix:** set the internal URL to an IP address —
`http://192.168.1.50:8123` — under Settings → System → Network. Leaving it
*empty* also works: Home Assistant then uses the machine's own IP, which
speakers can fetch.

HTTPS with a certificate the speaker cannot verify (a self-signed one, or one
issued for a name the speaker cannot resolve) fails the same silent way.

### The media step: "Home Assistant will not resolve…"

BRight plays a file by handing Home Assistant a media id built from where
the file sits under `/media` — `media-source://media_source/<source>/<path>`.
That `<source>` is the name Core gives the media directory, and it is
`local` **by default**. Set `media_dirs` in `configuration.yaml` and the
default is *replaced*: the source is called whatever your key says, and
every id built with `local` comes back `Unknown source directory`. Nothing
plays at all — not the click track, not a single song.

BRight works the name out for itself. It writes the click track (a file it
knows is there), then asks Core to resolve it under each media source Core
reports until one answers, and remembers which. Core does not publish the
filesystem path behind a source, so which one is your `/media` is not
something that can be read — only tried.

So on nearly every install this needs nothing from you. Two cases do:

- **You changed `media_dirs` while the add-on was running.** Calibrate → Test
  playback picks the new name up on the next try; **Look again** under the
  result forces it immediately. No restart.
- **None of Core's media directories is the folder BRight writes to.** Then
  the message names the ones Core does have, and one of them has to point
  at the same folder the add-on sees as `/media`:

  ```yaml
  homeassistant:
    media_dirs:
      local: /media      # BRight writes here; Core has to serve from here
      nas: /mnt/nas
  ```

  The names do not matter — `local` is not required — but one entry has to
  be that folder, or Home Assistant has no way to serve what BRight writes.

### The file step: "could not write the click track"

`/media` belongs to root and the panel runs as a non-root user, so BRight
creates `/media/bright` for itself at startup. If that failed, the message
names the folder. Check that Home Assistant's media folder exists (Settings →
System → Storage, or just look for a **media** folder in the file editor) and
restart the add-on.

### The player step: "does not accept play_media"

Some entities look like media players and cannot be sent media — group
members, some remotes and TV inputs. Pick a different entity.

### It plays, but the lights are early or late

That is calibration, not playback. Re-run **Play clicks & listen**, or use
the per-speaker fine-tune nudge under **Stored profiles** (negative moves the
whole show earlier).

---

## Other things that go wrong

**No bulbs discovered.** LIFX discovery is a UDP broadcast; the bulbs must be
on the same subnet as Home Assistant, and some managed switches and mesh
systems drop broadcast traffic between bands or VLANs. BRight sets
`host_network: true` precisely so the broadcast leaves the machine properly.

**The show plays and a light stays dark.** A show never switches a LIFX bulb
on, so switch the lights on first. (A Manual session does switch its bulbs
on.) If one bulb no longer joins in although it is on, it may have a new
address, which happens after a router restart: press **Discover bulbs** in the
Lab to find it again. A fixed address for each bulb in the router stops it
from happening.

**"no reachable fixtures — run Lab discovery, then place your lights on the
Light Map"**. A compiled show needs to know which lights exist. Press
**Discover bulbs** in the Lab, add the bulbs on the Light Map, and build the
show again.

**"track not analyzed — run the Library tab first".** Press **Analyze new
tracks** in the Library; shows compile from the analysis, not from the
audio.

**Claude never writes the show.** Press **Check Claude** on the Shows tab.
brAIn must be installed and running. With `director_mode: auto`, BRight uses
the built-in director instead, without an error.

**A track fails to analyze.** The reason is reported per file and the folder
carries on. Corrupt files, zero-length files and formats ffmpeg cannot decode
are the usual causes.

**The add-on will not start: `address in use`.** Fixed in 0.8.1 — the
Supervisor now assigns BRight's panel port. If you are on an older version,
update.

**It will not install: `'AddonManager.install' blocked from execution, no host
internet connection`.** This is not BRight — it is the Supervisor refusing the
install *job* before it reaches the add-on at all. Every install carries an
`internet_host` condition, and when the Supervisor's own connectivity probe
says the host is offline the job is blocked, whether or not the machine really
is. It is a common false negative: people hit it while `ping` and `curl` work
fine from the same box.

DNS is the usual cause — most often when the DNS server is itself an add-on
(Pi-hole, AdGuard) that is down or filtering the check. From the Terminal or
SSH add-on:

```bash
ha network info          # host connectivity
ha supervisor info       # look for  connectivity: false
ha resolution info       # the reasons, named

ha dns reset && ha dns restart          # usual fix
ha supervisor reload                    # re-run the check, then retry
```

If the probe is simply wrong and you want to get on with it, the condition can
be waived for the install and then put back:

```bash
ha jobs options --ignore-conditions internet_host
# install BRight, then restore the protection:
ha jobs reset
```

Since 0.9.1 the install pulls a prebuilt image rather than building the
container on your machine, so once the job is allowed to run it is a download
rather than a long `apk`/`pip` build. That makes the install far less likely
to die partway on a slow or flaky connection — but it does not affect the
block above, which happens first.

---

## Networking, and why the panel is locked down

BRight runs with `host_network: true` — LIFX discovery is a UDP broadcast on
port 56700 whose replies come back to the sender's own address, and a bridged
container never hears them. Cue latency is the product, and host networking
is also what keeps cue packets off a NAT path.

That puts the panel on a real port on your machine, reachable from every
device on the LAN. So the panel **refuses every caller except Home Assistant
itself** — the Supervisor's own networks and loopback, matched on the
connection's real peer address rather than on any header a caller can set.
There is no public endpoint at all. Open the panel from the Home Assistant
sidebar.

The panel's port is assigned by the Supervisor rather than fixed, because a
port written into a manifest is a port something else on your machine may
already own. The startup log names the one it got:

```
Starting BRight panel on 0.0.0.0:8124
```

---

## Where BRight keeps things

| Path | What |
|---|---|
| `/media/<your folders>` | Your music. BRight only ever reads it. |
| `/media/bright/calibration.wav` | The click track, regenerated when missing |
| `/config/.bright/` | The shared folder the integration talks through, plus the mirrored show state |
| `/config/custom_components/bright/` | The companion integration, deployed at startup |
| `/data/shows/<hash>/` | Per-track analysis, script and compiled show |
| `/data/calibration/` | One profile per speaker |
| `/data/light-map.json` | The lights, their roles, zones and positions |
| `/data/music-folders.json` | Folders ticked in the Library tab |
| `/data/effect-presets.json` | Effects saved in the Effects tab |
| `/data/parties.json` | Saved parties |
| `/config/.bright/shows/` | Every show script, mirrored where you can edit it |

`/data/shows` and `/data/cache` are left out of Home Assistant backups, to
keep them small. The analysis can be made again. Shows you edited, had Claude
write or named cannot, so know what is where: a backup that includes the Home
Assistant configuration holds the current script of each show, in
`/config/.bright/shows/`, and no backup holds the older versions. After a
restore, analyze the music, then open each of those songs on **Shows** and
press **Reload from file** before you build or play its show, because building
one writes over the file.

Nothing BRight does is destructive to your Home Assistant configuration, and
restarting the add-on is always safe.
