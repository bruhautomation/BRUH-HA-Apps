# BRight specifics

Ports, playback checks, analysis, effects, the choreographer, show editor, parties, director jobs.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing what it covers; add a rule here, in two or three sentences, not in `CLAUDE.md`. A rule that ends in […] has more behind it: search for its first words in `docs/notes/detail/bright.md` before changing what it holds.

What each rule cost to learn is in `docs/notes/history/bright.md`. Tests named here were removed in November 2026 with the old suite; the rules they held still hold. The `measure-*` scripts are the hand tools in `tests/manual/`, not gates.

## The port and the panel

- **A host-network add-on does not get to choose its port.** `host_network: true` is required (LIFX discovery is a UDP broadcast and the replies come back to the sender's own address, which a bridged container never sees), and it makes the panel's port a **real port on the host**. **A guard that refuses has to change the next attempt, and a number in a manifest cannot change anything.** […]
- **The port is bound before anything claims it is listening.** `panel_port.bind` takes the socket first and `web.run_app(..., sock=sock)` serves on it; a busy port ends in one sentence naming the port instead of an aiohttp traceback, after a short retry whose only real case is a previous panel that has not finished dying.
- **A dynamic port costs the `watchdog:` URL, so the watch moved inside.** The Supervisor's placeholder needs a port number written into `config.yaml`, and a watchdog pinned to a fixed port would poll whatever stranger holds it and restart BRight on its behalf. `run.sh` polls `/api/health` on loopback instead — four consecutive misses, thirty seconds apart, then it kills the panel so the container exits and the Supervisor's restart-on-stop brings it back. Every add-on is watched by *something*, and no add-on that gave its port away names one in a watchdog URL.
- **The state file is a heartbeat.** `ha-bridge.py` rewrites `/config/.bright/state.json` every five seconds whatever is happening, so the integration reads one more than a minute old as `stopped` (`coordinator._answering`): an app that died in a show leaves "playing" behind. Do not make the mirror write only on a change.
- **A first install is announced while Home Assistant is down** (`run.sh`, `announce_when_findable`, kept word for word the same in every BRUH app). The reason is in `docs/notes/boxes.md`, under the bullet of the same name.
- **Nothing on the BRight panel is public.** The health poll runs inside the container over loopback, which `_lan_gate` already trusts, so no prefix needs an exemption. Everything else about the gate is Minecraft's, for Minecraft's reason — the peer address, never `X-Forwarded-For`; only the Supervisor's own address (172.30.32.2) and loopback may write, and the other apps on its network may read, except the pads' socket.

## Playback and the library

- **A service call that was accepted is not a speaker making a sound, and every layer of this add-on used to report the first as the second.** `media_player.play_media` returns when Core has *taken* the command; Core then resolves the media, signs a path, puts a host in front of it (`get_url`) and hands the URL to a speaker that fetches it afterwards, on its own, over the network. […]
- **Media sources are WebSocket-only, which is why `panel/ha_ws.py` exists.** […]
- **Two sources of folders, one list, and neither is a second answer.** `music_folder` + `additional_music_folders` are configuration (they survive a reinstall, they are what an automation-minded person edits); `stores/folders.py` is what somebody ticked in the Library tab without editing YAML. […]
- **An answer that is dropped is a success nobody earned.** The integration's three services raise `HomeAssistantError` on a refusal, which is what puts a sentence in the automation trace (`bright.party_mode` with nothing analyzed must not give an automation a green tick and a dark room). The bridge reads the panel's own body on an error status, and `h_ha_entities` uses `states_or_error`, because `get_states` answers `[]` for an unreachable Core and for a home with no speakers, and "I could not ask" is not "you have none".
- **A player's position report says when it changed, not where it is, and drift is a change, not a difference** (`ha_client.position_now`, `playback/drift.py`). `media_position` is the position at `media_position_updated_at`, so the age is added, and whole-second positions are thrown away. […]
- **Nothing in the cue loop may wait for anything but the next cue.** Home Assistant calls have a worker per switch, a scene's second copy goes out beside the loop (and is flushed before the next packet to that bulb, or it would undo it), and progress is written to disk about once a second in a thread, behind a revision check so it can never land on top of the "idle" that followed. With those three inline, a drop with a laser on a slow plug hit 0.6 s after the beat.

## Analysis

- **A version that nothing compares against is not a version, it is a comment.** `ANALYSIS_VERSION` lives in `library.py` (the module that owns the files, and the one whose `scan` has to read it), `is_stale` compares it, and `analyze_folders` re-runs anything older without being asked twice. Bump it whenever the analyzer gains a field a consumer reads. […]
- **Rhythm says when a song hits; `analyzer/music.py` says what it is playing.** Sections and drops are a skeleton — a show built on them alone changes when the arrangement changes and sits still through everything in between, which is most of the record. […]
- **Accents are thresholded in the units of the thing being thresholded** (`detect_hits`, `_band_scales`, `KICK_TONE`). `band_flux` scales both bands by the **full-band** flux peak while `punch` sums only the two bands under 2kHz, about a hundred of a thousand bins, so punch is structurally a small fraction of 1 and an absolute bar never fires on a real mix. […]
- **Beats are chained one to the next, never laid out with a ruler** (`beat_grid`, `ANALYSIS_VERSION` 7). A constant tempo known to half a percent is a second and a half out by the end of a five-minute song: on eleven real sequenced tracks seven grids were no better than chance (30 to 36% of beats within 70 ms). […]
- **A drop is the bass arriving, not only the mix getting louder** (`find_drops`, `ANALYSIS_VERSION` 6). The detector asked the whole mix to jump 0.25 of the track's loudest instant over 2 s, and a mastered electronic build (risers, snare roll) is as loud as the drop it leads to, so a 128 BPM track with nine sections had no drops. […]

## Effects

- **An effect is the unit, and the map is what it travels through** (`panel/director/effects.py`). […]
- **One rendering, two consumers.** Every effect renders to *actions* ("this fixture, at this moment, becomes this colour over this fade" / "runs this waveform for this many cycles"); `compiler.render_actions` turns actions into packets and `effects.simulate` turns the same actions into preview frames. […]
- **A LIFX waveform runs between the bulb's CURRENT colour and the packet's, which is why the beat pulse peaked on the off-beat.** A sine anchored on the beat is at the bulb's existing level *there* and brightest at half the period. […]
- **A LIFX bulb runs exactly ONE waveform at a time**, which is how `halt_waveform` stops a show. So two of `BULB_ROUTINES` overlapping on one fixture is the later cancelling the earlier, and from a sofa that reads as an effect that mysteriously does nothing. […]
- **The brief's list of bulb-side effects is generated from `BULB_ROUTINES`** (`_routine_names`), because a hand-written copy drifts, and a model following a stale list exactly could write a show whose kick silently cancelled its snare. `schema_contract()` is the one place the contract is formatted; `_EFFECT_CONTRACT` takes the same `%(catalog)s` key and is a different template.
- **A swell is not a strike, and every rhythmic effect BRight had was a swell.** `pulse`/`breathe`/`sweep`/`colour_drift`/`saturate` travel smoothly up to a level and smoothly back; that is what "just a bunch of fading lights" describes. […]
- **Every effect BRight had was a brightness effect, because `SetWaveform` carries a whole colour and moves all of it.** `SetWaveformOptional` (message 119) is the same bulb-side engine with a per-channel mask, and it buys `colour_drift` (hue travels, brightness frozen) and `saturate`. `level` is the other half: brightness follows the analyzer's own 20Hz loudness envelope — the song's real shape. Its `gamma` is what makes it a lighting choice rather than a VU meter.
- **`melody` and `harmony` are the effects that consume it, and their silence has to say why.** Both render to nothing when the analysis carries no music — correct, and pixel-identical to a broken effect — so `effects.NEEDS_MUSIC` plus `Grid.has_music` let the compiler put the reason on that effect's own row in the editor (`entry["note"]`) rather than leaving a silent zero. […]
- **An effect whose selection matches no light is the one silence with nothing to do with the music.** It compiles, it saves, it plays, and the room stays exactly as it was. `script_actions` checks `resolve_fixtures` **first**, before the music/energy/hits reasons, because an empty cast explains the zero better than any of them. And `resolve_fixtures` matches roles and zones through `_key` (trimmed, case-folded) while ids stay exact: a zone is a name typed into the map and typed again from memory into a script, so "Inner Kitchen" and "inner kitchen" are one room.

## The script and the automatic show

- **The script language is version 2, and version 1 still compiles.** A scene carries `effects`; `moments` pin an effect to an instant. `motifs` and `features` are translated into their effect equivalents at compile time (`_from_motif`, `_from_feature`) rather than kept as a second rendering path — a vocabulary that grows must not invalidate what was written against it, and shows are artifacts people keep. `SECTION_LEVELS`, `ROLE_RULES` and the palettes are shared by both.
- **Automatic is the same file as hand-written.** The choreographer emits ordinary effect instances — there is no private vocabulary the automatic show can use and a person cannot, which is what makes "automatic but completely editable" true rather than aspirational. […]
- **The automatic show is four layers on different lights, not a texture per section** (`choreographer.LAYER_PLAN` / `LAYER_ROLES` / `plan_layers`). One look per section, run end to end, changes about eight times in a four-minute track and does nothing in between. […]

## Shows, versions and the show file

- **A track has many shows and one of them plays** (`library.list_versions` / `save_show` / `activate_version`). A compile never overwrites the show somebody spent an evening editing. […]
- **The show file is the show, and it is openable** (`GET/PUT /api/show/{hash}/script`). Editing it goes through the same validator, compiler and per-bulb budget the director's own output does; a refusal names what to change (`raise an effect's step_beats, narrow its selection`) and leaves the show that was there untouched. […]

## The show editor

- **The show editor is a picture, and the picture is served by the compiler's own walk.** `compiler.script_actions` is the single route from a script to actions — `compile_show` renders those to packets, `director/preview.py` simulates the same list into frames. […]
- **The panel draws what the song is PLAYING, or the musical analysis is invisible** (`preview.music_lanes` + `paintLanes`). […]
- **A strip column is one instant across the room, never an average and never a per-light peak.** Averaging invents a colour the show does not contain. Per-fixture peaks **measured worse**: a strobe alternates bright and dark, and taking each light's brightest sample throws the dark half away. Effects layer and the last one to name a light at a moment wins, so an effect placed on the same instant as a stab that owns those lights changes nothing there, and the strip is right to show that.
- **An editor may not quietly rewrite what it opens.** The effect dialog edits ids, roles and rooms, carries `exclude` it has no control for, ships `DEFAULT_ORDER`/`DEFAULT_ALIGN` **from the catalog** rather than keeping a second copy of them, and omits a key it did not change. Ticking boxes must not turn a **role** selection ("every candle") into a list of ids, which is wrong the moment a candle is added. `measure-showeditor.mjs` asserts a no-op edit is byte-identical.
- **A row that misreads a selection is a row you edit by mistake.** `edDescribeSelect` renders what is actually there (roles, zones, ids), never a count of `select.ids` alone.

## Parties and stopping

- **The Party tab is one screen and the vibe is not on it.** A vibe steers the **director**, which is a compile-time decision, so it sits above the track list on the Shows tab, sent only on a **Claude** compile; in a party it could only ever reach a track with no show yet. […]
- **A Stop button that is always there is a button nobody trusts.** All three (Party, Shows, the Lab's sync proof) render only while `state.active` says a run is in progress — the conductor's own answer, written beside the status in `_write_state` so "idle" can never arrive still claiming to be running, rather than a string comparison against the words that happen to mean running today. […]
- **Stopping puts the room back, and "back" is not always where it was.** Restoring the pre-show snapshot is right when the show interrupted an evening and wrong at 1am — what people want then is a scene they already have. A party (or a `bright.stop_show` call) may name one, and it is called *instead of* restoring, because two answers to "put the room back" would fight and the configured one wins. […]
- **The room is remembered once per run, not once per song** (`Conductor._snapshot`, `_asked`, `_aux_before`). A bulb asked at the second song answers with the first song's colours, and that answer used to become "how the room was". […]
- **Nothing on this LAN is confirmed, so what puts the room back is sent more than once**: the halt twice, the colour three times, and `GetColor` is asked until it is answered. And Home Assistant answers `scene.turn_on` for a scene it does not have with an empty **success**, so the scene's state is read first.
- **Every start and stop holds `Conductor._lock`; the unlocked bodies are `_start`, `_start_party`, `_run_cues`, `_start_manual`, `_stop`.** Two starts that interleaved made two runs and Stop only knew the second. A refusal is answered before anything is stopped, and a run that is *replaced* never calls its end scene.
- **What the room looked like is only in the panel's memory, so the panel ends the show before it exits** (`server._on_shutdown`, `SHUTDOWN_S` < the wait in `run.sh` < `S6_KILL_GRACETIME` in the Dockerfile < the Supervisor's ten seconds). A power cut still leaves the room as the last cue left it.
- **A speaker paused by hand ends the show** (`Conductor._poll_player`, `_end_with_speaker`). Only one the poller has seen playing this song counts, two polls in a row, and not in the last 30 seconds, because some players never say they play, some go idle between two songs, and a file can be longer than its music. The speaker is left alone: a pause is theirs to end.
- **A song with no show plays the built-in director's, never the beat pulses** (`server._show_to_play`). It is saved only where Claude writes no shows: saved with Claude around, the song would count as choreographed and Claude would never get to it. The pulses remain for the sync test and for a song the director cannot score, over mapped bulbs only.

## Director jobs

- **Asking Claude for something is a job, never a request** (`server._claude_job`). A show script takes minutes to write and ingress cuts a long request, so what reaches the browser is not the panel's error but the *absence* of a reply (`load failed`, `Failed to fetch`) about a director that is still working. […]
- **`available()` answers one of six questions, and the folder outlives the listener that made it** (`panel/director_check.py`). `/config/.brain/tasks` is created by brAIn's automation listener at startup and left behind when that listener stops, so the folder existing says nothing about brAIn running. […]

## The Light Map

- **A dot has to say which light it is.** Names ride on the map (a hover tooltip does not exist on a phone); a tap selects, and the dot, its row and a bar above the floor all agree on which light that is, with the role picker and Remove on the selection. […]
- **A bulb on the map plays in every show, so nothing joins it unticked**. Add lights lists the found bulbs that are not on the map by their Home Assistant room (`GET /api/map/candidates` carries each one's `area`, read through the device registry by serial, best effort), one closed fold per room with a tick for the room, with Test mode's bulbs through the same `drawBulbGroups`; nothing is ticked to start. […]
- **Panel rows say plain words, and a pile of lights is one dot.** The Light Map's label carries its own dark halo and light ink in both colour schemes. […]
- **A name that fits nowhere is not drawn, and the CSS must agree.** `placeLabels` sets `hidden` on a name that would cover another dot, and `.map-dot.cluster .dot-name:has(.pile-more)`'s `display: flex` outranked `.dot-name[hidden]`, so a pile's name stayed on top of the next light's dot; the flex rule carries `:not([hidden])`. […]
- **The map's state is said once.** Every light's line is "14 lights on the map · none in a zone yet" (plus "N still to place" only while some are on the import spot); the suggestion box above is only the way out (shown when rooms or names offer zones) and never restates the count, and a list that is one group has no group heading. The Lab lists every bulb that answered, not the map's, so its line says how many of them are on the Light Map and that the rest play in no show until added.
- **A control that answers on `pointerdown` moves the page under its own tap.** A pile opens on `click`; a dot still selects and drags from `pointerdown`. Drawing the pick list on `pointerdown` pushed the floor down and let the tap's `click` land on one of the list's own buttons.
- **Every light's row carries its zone as a picker** (`zoneSelect`: No zone, the map's zones, New zone…, which selects the light and focuses the zone field on the selection bar) and its role with the mark the map draws; a tap elsewhere on the row selects the light on the map, said once in the list's intro and by a ›. The help under "What are roles and zones?" lists the marks from `ROLE_GLYPH` (`renderRoleMarks`).

## Panel lists and controls

- **An error is a sentence, never a status code.** `api()` is the panel's one `fetch` (DELETEs too): the server's own `error` wins, a bare status becomes words (`statusWords`: a crash's 500 says something went wrong inside BRight and that the app's Log tab says what), and a fetch that never reached the panel says so. […]

- **The Lab's aux-light picker fills itself** (`loadHaEntities`, as the Lab opens, keeping the choice): a separate Load button nothing said to press left Measure latency live beside an empty "pick an entity". Measure latency is off until a switch or light is chosen; a failed load says so under the picker with Try again.
- **The Lab's Latency report draws itself** (`renderLabReport`): from `/api/lab/report` as the tab loads, as the Lab tab opens and after every Check, Check all, Discover and Measure latency, with each checked bulb's typical and slowest echo and loss, and each switch light timed through Home Assistant. With nothing of a kind measured it names the check that fills it in, never a generic "run some probes" under bulbs already checked. A timed switch light that is not on the Light Map says so on its row, with Add to the Light Map opening the map's switch-light form already set to it (`openAuxForm`); when the map cannot be read the rows say nothing about it.
- **The Lab's bulk check is two choices** (`probeLabels`): the Light Map's unchecked lights first, as the card's one blue button, then the rest of the house. The line above the list counts the map's lights first (one not found on the network is said), and the map is read again each time the Lab opens (`loadOnMap`). When the map cannot be read there is one button for every unchecked bulb.
- **A list says its verdict first, and a control appears where there is a choice.** A list opens with one line that answers "is anything wrong?" and does not repeat the same words on every row. […]
- **The Shows list folds and says its verdict once; a tap goes where it opened.** The list opens with one line ("21 of 23 songs have a show ready · 1 played so far"); a row says only what sets it apart ("played 3 d ago" from `last-played.json`, written by the conductor where a show starts, not for the beat test), and the build facts ("Written by Claude · N cues") sit in its ⋯ menu. […]
- **A ⋯ menu is a row of the list, never a floating box.** The menu is a sibling line under its row (`moreToggle`/`.more-menu`, hidden until the ⋯ button opens it) and takes the full row width; an absolutely placed menu draws over the next rows' buttons on a phone. The commonest action stays on the row and the rest go behind the one ⋯.
- **A pair has to read as two different rows, and a default is a choice made for somebody.** […]
- **A fold that does not look like one, and a default one tab has and its neighbour does not.** `.info-toggle > summary` is `display: flex`, which drops the browser's disclosure triangle, so the summary draws its own ▸/▾ in azure (not on folds that name themselves with `.fold-label`). […]

## Speakers

- **A speaker picker holds the speaker's name and nothing else.** `speakerName` falls back to the entity id read as words when HA gave no friendly name. […]

## Songs and clips

- **Shows and Party list songs A to Z by the name shown, upper and lower case alike** (`songsThenClips(..., true)`), clips last; the Library keeps the scan's folder order because its rows say the folder, and those two pages do not.
- **Nothing ticked on Party plays the songs, not the short clips** (`partyEverything`); the count line and the Play button say how many songs and that the clips are left out. What a track is (its name, its clips, the counts, `olderWords`) is `panel/songs.js`, which reads track rows and never the page. […]
- **A song not analyzed yet is named on Shows and Party** (`waitingLine`), because it has no row there: one song in the line with a button to its Analyze in the Library (`openInLibrary`), several behind a count that opens their names. The count lines do not repeat it, and Party never says "everything plays" while one waits.
- **Party's fold never hides a song in silence** (`pagePartySet`): up to 24 songs all show and the fold falls before the clips; the button says what is hidden, songs and clips apart.
- **An older analysis is said where somebody presses Play too** (`olderLine`): one line on Shows and on Party (`partyOlder`, only what this party would play), with a button to the Library, never on a row and never a gate. Split the affected tracks with the whole library's `clips`: `countSongs` on those tracks alone calls clips songs.
- **A Party song's name keeps the row's width.** Tick, title, the show slot, tick order. The slot holds a picker only for a song with more than one show (or a pin), "No show yet" in small words for a song with none, and nothing for a song with one show; there is no column header, and the set's intro says what the picker is for; no picker is shown switched off. On a phone the picker is behind the row's ⋯ unless the song is set to another show (`syncPick`). […]
- **Loading a saved set redraws the rows and drops nothing** (`drawPartySet`). Only opening the tab takes out songs that have left the library (`loadPartySet`): done to a set just loaded, it hid what was skipped, and a set of nothing but gone songs became "play everything".
- **A clip of a song is found from what the analysis heard** (`findClipSources`): shorter, same tempo within 1%, same key, and the clip's chord run (less first and last chord) is a stretch of the full song's chord run, four chords or more. `library.scan` carries `key` and `progression` in the summary for it. A clip found this way is listed under Short clips and its note names the song ("Likely a clip of ...").
- **A drop cut named by the song's title is a clip of that song** (`findNamedCuts`): "animals" in a drops folder beside "Artist - Animals". […]

## The Effects tab

- **Put it in a show is Song, then Scene, then Add**: the two pickers come first with captions, the scene picker is off until a song is chosen and names each scene by its mood and its times ("roll, 0:30–1:10"), and Add sits under them, off until both are chosen (`fxAddReady`).
- **The Effects form says one sentence first and keeps the numbers behind Adjust.** Order is Describe, What it does (type and blurb, the rest in the `Adjust` fold), Preview (with Keep, the name and the save), then Which lights; Preview and Keep are on screen at 390px without scrolling. […]
- **The Effects preview says what it needs before it draws** (`fxEmptyState`): with no light on the map it says so with a button to the Light Map and Preview is off; with lights it says what Preview does. The floor, strip and the time slider (with its "0.7 s of 12.1 s" readout) appear with the first preview. Run it on the lights is the one button that reaches bulbs, so it sits apart under a rule, in the warning colour, with a line saying the lights go back after.

## Measures

- **`tests/manual/bright_demo_panel.py` + `measure-effects.mjs`.** […]
