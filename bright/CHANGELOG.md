# Changelog

All notable changes to the **BRUH BRight** add-on are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## 0.25.6

### Changed

- The Lab checks the lights on the Light Map first: **Check the 12 on the Light Map** is its own button, and the rest of the house is a second one. The line above the list says how many of the map's lights are checked. (#3105)

### Fixed

- Party and Shows name a song that is not analyzed yet, with a button that goes to it in Library. When there are several, **Show names** lists them. Party's help no longer says every song plays when some do not. (#3104)
- Party shows up to 24 songs before the list folds, and the button says what is hidden, such as "Show 9 short clips". (#3106)

## 0.25.5

### Changed

- The header says BRUH BRight, with the version number beside it. Select it to read the changelog. It was at the bottom of the page before.

## 0.25.4

### Added

- Select the version number at the bottom of the page to read the changelog.

## 0.25.3

### Changed

- Party and Shows list songs A to Z by the name shown, upper and lower case alike; short clips still come last. (#3029)

### Fixed

- In the Lab's Latency report, a switch light that is not on the Light Map says so, with a button that opens the Light Map with that light ready to add. (#3031)

## 0.25.2

### Added

- Party and Shows now say when songs were analyzed by an earlier version and their lights can lose the beat, with a button to the Library. (#2929)

### Changed

- On a phone, the list of songs on Party is much shorter: choosing another show for a song is behind its ⋯, and a song set to another show says which one. (#2928)

### Fixed

- In dark mode, empty tick boxes are dark with an outline instead of solid white squares. (#2930)
- On a phone, a button whose label takes two lines grows and keeps the same space around its words. (#2931)

## 0.25.1

### Added

- When Play is off, the BRight sensor and status action now give the same reason as the page, with the missing speaker and its likely replacement. (#2655)
- Each analyzed song in the Library can be analyzed again by itself, and its show is built again to match. (#2654)

### Changed

- The BRight sensor says stopped when the app is not running. An automation that waits for idle does not see it while the app is off. (#2794)

### Fixed

- The buttons beside a heading, such as the two in the Library, no longer touch each other on a phone. (#2839)
- The BRight sensor no longer goes on saying playing after the app has stopped, and Home Assistant shows a repair when BRight's calibrated speaker is gone. (#2794)
- On a first install, Home Assistant no longer logs that the BRight integration was not found. It is offered for setup after the restart. (#2797)

## 0.25.0

### Added

- **Choose which lights join a party.** The Party tab has a **Lights** list: tick a zone or single lights and the rest are left alone. It is saved with the set.
- **Pausing the music at the speaker ends the show.** The lights go back within about ten seconds and a party no longer starts its next song over the pause.
- **The panel says why a show ended by itself**, such as a speaker that refused to play.

### Changed

- **BRight asks for Home Assistant 2024.11 or newer.** It said 2023.6, but its integration cannot load on anything older than 2024.11.

### Fixed

- **The lights go back to how they were, however a show ends.** Skipping a song, starting a second show, a lost network packet or pressing Next on the last song could leave bulbs in party colours, and Stop then restored those colours. BRight now remembers the room once per party and sends the commands that put it back more than once.
- **Party lights and lasers on plugs are switched off when you press Stop.** Only a song played to its end switched them off; Stop, Next and `bright.stop_show` left them on. A switch that was already on before the show is put back on.
- **An end scene that no longer exists does not leave the room in party colours.** BRight took the failed call for a success. It now puts the lights back itself.
- **Manual switches off the bulbs it switched on.** After Stop, lamps that had been off stayed on in every room on the Light Map.
- **Lamps switched off at the wall no longer hold up the music.** Each one added a second of silence before every song.
- **Updating, restarting or stopping BRight in the middle of a show ends the show first.** The lights and switches go back and the music stops. Before, bulbs stayed in show colours and the speaker played on.
- **Pressing Play twice no longer starts a show that Stop cannot end.**
- **A show that cannot start leaves the running one alone.** It used to stop it, and its good-night scene then went off when the next show began.
- **A party in which nothing can play says why.** It ended as idle with no message. If the speaker refuses three songs in a row, the party ends with that error instead of running through the whole queue.
- **The show sensor no longer stays on playing after a crash.**
- **BRight tells you when the speaker would not stop.** The warning was erased as soon as it was written.
- **A party without brAIn plays real shows.** A song with no show yet got a plain beat test. The built-in director now writes its show and keeps it.
- **A song with no show no longer flashes lights that are not on the Light Map.** It used every LIFX bulb on the network, bedrooms included.
- **The lights stay in time on speakers that report their position now and then.** Correction used an old position as if it were current, so the lights slid up to a second behind within the first minute.
- **The 25 ms trim and Sync by ear hold.** Correction pulled them back out within seconds, Keep this trim then saved the wrong number, and quick presses were partly lost.
- **A party light on a slow plug no longer delays the bulbs.** At a drop everything could hit up to half a second late, one bulb after another.
- **The `director_model` and `log_level` options work.** Claude always ran as Opus, whatever you chose.
- **Typing a speaker's delay in takes effect on a speaker that was measured before.** The page said it was saved and nothing changed. The typed number now replaces the measurements until you measure again.
- **Songs play after a restart in homes that renamed their media folder.** They failed until somebody opened Calibrate.
- **`bright.get_status` says which song is playing.**
- **Loading a set and saving it again keeps the lights and the speaker it had.** The limit was dropped, so a set that left a bedroom alone played there, and the speaker became whichever was calibrated last.
- **Two sets can no longer have the same name in different letters.** Only one of them could be started by name.
- **Save this effect to the library works from the show editor.**
- **The lights stay on the beat to the end of the song.** The beat was a fixed tempo laid over the whole track, so in most songs of three minutes or more the lights slid off it within the first minute. Press **Analyze older tracks again** on the Library tab once: BRight hears those songs again and builds their shows again with the same scenes.
- **Accents decay and stay down.** A light struck on a drum hit faded and then jumped back to full brightness until the next hit, on tapped lights in Manual too.
- **A bulb called a party light, or a switch called a lamp, no longer makes every show fail to build.** Each light is only offered the roles that fit it.
- **Colours stay inside the show's palette.** The tune and a gradient wash passed through colours that are not in it, such as green in a red and pink show, and chords and tunes lit candles above their 45% limit.
- **A show Claude wrote is no longer thrown away because one effect had no name.**
- **A folder given with a saved set is the folder that plays.** `bright.party_mode` with both `party` and `folder` played the set's own songs when the set names any, and reported success.
- **A speaker or scene id that is not one is refused.** `living_room` instead of `media_player.living_room` played the party on the best calibrated speaker, and a mistyped `end_scene` was dropped, both without an error.
- **Starting a party over a large library no longer fails while the music starts.** The actions gave up after ten seconds, which reading new files can take longer than. They now wait up to 50 seconds, and an app that is stopped is still reported after 15.
- **Test playback no longer says it failed when the speaker played.** An internal URL ending in `.local` was reported as the failure even on speakers that can use it. It is now shown as advice.
- **Speakers have their room names right after a restart of the machine.** They were missing for the first five minutes, and so was the suggestion for a speaker that was replaced.
- **A bad answer from the lyrics service no longer fails a song's analysis.**
- **The DROP button in Manual can be read in the light theme.**
- **Changing an effect in the show editor keeps the rest of it.** Pressing Apply threw away when the effect starts and ends, its own palette, what it locks to and its role manners, so a four-second effect ran for the whole scene.
- **A song whose show was just built has its Play button at once.** It went on saying Build show until you pressed Refresh.
- **Save & compile and Reload from file show the new version in the list.**
- **An effect put into a show from the Effects tab stays there.** With that song open on the Shows tab, the editor did not show it, and its next save took it out.
- **A saved effect for every light stays one for every light.** Loading and keeping it again tied it to the lights you have today.
- **A party light's button in Manual starts at off in a new session.** Stop put the switch back, but the button still said on, so the first press did nothing.
- **Long scenes and songs with many chords are followed to the end.** A chase on half beats stopped moving two minutes into its scene, and colours that follow the chords stood still near the end of a long song.

## 0.24.24

### Security

- **The panel takes a change only from Home Assistant's sidebar.** Another app on the same machine could do that too; now it may at most look at the panel. Nothing changes for you: the sidebar, the dashboard card, the actions and brAIn work as before.

## 0.24.23

### Changed

- The app is called BRUH BRight in the app store, on its page in Settings and in the list of integrations. The sidebar still says BRight, and nothing about an existing install changes: same slug, entities, services and data.

## 0.24.22

### Fixed

- Light Map: every name sits on the same side of its light, so on a phone each name is plainly attached to one circle. Only a light picked out of a pile may have its name on the other side. (#2545)

## 0.24.21

### Changed

- Library: a track not analyzed yet has its own Analyze button, and tracks heard by an older analyzer get one note above the list saying what analyzing them again adds, instead of a marker on every row (#2544).
- Effects: the Run button says how many lights it will drive and points to Which lights; Play is labelled as playing the preview and shows only once there is one (#2546).

### Fixed

- Lab › Aux lights: the switch and light picker fills itself when the Lab opens, and Measure latency stays greyed until something is picked (#2543).
- On Party, Shows and the Lab, the notice for a calibrated speaker that has gone names that speaker and offers Calibrate another speaker beside any likely replacement (#2547).

## 0.24.20

### Changed

- Party: on a phone, the show picker sits under the song name, so names use the full width of the row (#2431).
- Library: the Analyze button says what it will do (analyze new tracks, analyze older ones again, or both), and is highlighted only while some track has not been analyzed yet (#2432).

### Fixed

- Library: tracks analyzed by an older BRight count as playing, so the Library gives the same song count as Shows and Party; it says once that analyzing them again is optional, and those rows carry only a short "⟳ older analysis" mark (#2432).
- Party: the show picker is wide enough that "Latest show" is not cut off (#2431).

## 0.24.19

### Changed

- Redone and checked again after 0.24.18 took it out: Party on a phone, the show picker shares the song's row and reads "Latest show" (#2357); Rooms' bulk button reads "Check all N unchecked" (#2356).

### Fixed

- Redone: Light Map short names keep their last word that is not a number, per family (#2353); drops are found in mastered electronic music and placed on the boundary, with the library analyzed again once (#2354); Shows' song names read as links and clip notes as plain notes (#2355).

## 0.24.18

### Removed

- Reverted the changes of #1096 for now: the development loop's own monitor found that the run which made them used a test-runner flag its rules forbid. They are being redone and checked again (#2353, #2354, #2355, #2356, #2357).

## 0.24.17

### Changed

- Party on a phone: the show picker shares the song's row and reads "Latest show", so a one-line song's row is about half as tall (#2357).
- Rooms: the bulk button uses the rows' verb and count, "Check all 61 unchecked" (#2356).

### Fixed

- Light Map on a phone: a light's short name keeps its last word that is not a number ("Kit 3", never a bare "3"), and lights of one family are shortened together (#2353).
- Drops are found in mastered electronic music, where the build is as loud as the drop and the bass is what arrives, and each drop is placed on the boundary; the library is analyzed again once to find them. A track with none says "no drops found" rather than "0 drops" (#2354).
- Shows: the song name you tap reads as a link and the clip note is a plain secondary line, as on Party (#2355).

## 0.24.16

### Fixed

- Light Map on a phone frames the floor to the placed lights and grows taller when it needs to, so each light shows as its own named dot instead of piles (#2272).
- When the calibrated speaker is gone, the banner says so in plain words and names the speaker that looks like it, with no claim about ids and no name made from an id (#2273).
- Party › The set on a phone puts the version picker under the song's name, so names no longer wrap to five lines (#2274).
- Test mode shows the same explanation and "Use its calibration on …" button as Party and Shows when the calibrated speaker is gone (#2275).
- Test mode's bulb picker offers the lights on the map first, then each room, like Light Map's Add lights, instead of one flat list with All and None (#2276).

## 0.24.15

### Changed

- The app's page link in the Home Assistant app store and the integration's Documentation link now open its overview on bruhautomation.com (https://www.bruhautomation.com/bright/) instead of its folder on GitHub.

## 0.24.14

### Fixed

- When the saved speaker is gone, Party and Shows say beside Play that Play is off until a speaker is picked, with one action to fix it (use the old speaker's calibration on its likely replacement, or calibrate one), and Play comes back as soon as a speaker is picked (#2162).
- Light Map › Add lights no longer fails on a device whose registry identifier has an unusual shape, and an error anywhere in the panel is said in words with a Try again, never as a bare status code (#2163).
- Light Map › Every light says its state on one line ("14 lights on the map · none in a zone yet"), the zone prompt appears once, and the Lab explains bulbs that answered on the network but are not on the map (#2164).
- Light names on the room grid no longer cover other lights on a phone, and the grid can be zoomed in and panned (#2165).

## 0.24.13

### Fixed

- A track analysed by an older version now says to press **Analyze new tracks**, the button that redoes it. It said **Analyze**, which is not a button.
- The Documentation tab now describes the panel as it is: bulbs are added to the Light Map by ticking them under Add lights and pressing **Add to the map**, folders are added in the Library with **Scan this**, effects are saved with **Keep**, and a song's row has **Build show** or **▶ Play** with the rest under **⋯**. It also covers Test mode in the Lab, the `hit` and `accent` effects, the `-y` order and the `bar` lock, and the real error messages.
- Install steps say **Settings → Apps** (Settings → Add-ons before Home Assistant 2026.2) and include the one restart of Home Assistant the integration needs.

## 0.24.12

### Added

- When the calibrated speaker is gone from Home Assistant and another speaker looks like the same one (same entry, same device, same name or same integration), Party and Shows name it and offer one tap to use the old calibration on it; with no match they say plainly which speaker needs calibrating again (#2070).

### Fixed

- Library rows say "1 drop" and give the tempo as a whole number of BPM; the show editor counts sections and chord changes the same way (#2068).
- The Light Map's Every light list and Effects' Which lights list sort by zone and then by name, with numbers in number order (#2069).
- The speaker picker no longer says to choose another speaker when it has none to offer (#2070).

## 0.24.11

### Changed

- Found bulbs that are not on the Light Map are now listed by room to tick and add, joining the map in their room; the screen says they will play in every show, and there is no longer an "Add all" button (#1974).
- Effects › Put it in a show now asks for the song, then the scene, with the Add button underneath and off until both are chosen (#1975).
- The Light Map now opens zoomed to your lights, with a button to show the whole home, and each light is its own tappable dot instead of a numbered pile (#1977).

### Fixed

- The Lab's Latency report shows the bulbs and switch lights already measured as soon as the tab opens, and says which check to run when nothing has been measured yet (#1973).
- A short cut named by a song's title is now listed as a clip of that song even when the full track's name carries "Artist ft. Someone - " or a bracketed mix name, so a party plays it once (#1976).
- Party and Shows no longer preselect a calibrated speaker that has left Home Assistant; they say it is gone and ask for another speaker or a new calibration (#1978).

## 0.24.10

### Changed

- BRight opens on Party instead of Lab; Lab, with its probe and latency tools, is the last tab, and a link to a tab by name still opens it (1869).
- On a phone the tab row shows the first three tabs and a More button that opens the rest, instead of a strip that scrolled sideways and cut labels in half (1809).
- Each Party set row is one line, and the show choice appears only for a song with more than one show (1810).

### Fixed

- A short cut in the drops folder that matches a full song by name, length and tempo is listed as a clip of that song, so Library, Shows and Party no longer count it as a second song (1806).
- The speaker picker names a speaker the way the house does, by its own name, its Music Assistant entity or its room, instead of a model and serial number (1807).
- An empty Effects preview says what to press, or that the Light Map is empty with a link to it; the time slider says what it is with a readout; Run it on the lights stands apart from the preview buttons (1808).
- Every light on the Light Map's list shows its role and a zone picker, and the help explains the map marks (1811).

## 0.24.9

### Changed

- Library, Shows and Party count songs and short clips the same way: the Library splits its tracks into songs and clips, Shows counts songs against that and names the clips and the songs not analyzed yet, and Party says which songs will not play (1730).
- Light Map: a role is said only where it tells lights apart (once for the whole map, on a zone's heading, or on the one light that differs), the role picker lives on the selection bar beside Remove, and a numbered dot says it opens to show the lights stacked on it (1729).
- Party › The set: a song with nothing to choose says "One show" or "No show yet" instead of showing no picker at all, so every row says which show plays (1728).

### Fixed

- The open tab stays fully in view when the tab strip narrows without the window resizing, and the Light Map's zone field placeholder is no longer cut off on a phone (1727).

## 0.24.8

### Changed

- Party › The set: on a phone, the show picker sits under the song's title, so a long title takes two or three lines instead of one word per line; a song with only one show has no picker there (1630).
- Party and Shows count short clips apart, as Library does: with nothing ticked, a party plays the full songs and leaves the short clips out, and the totals and the button say which they count (1631).
- The speaker picker on Shows and Party shows the speaker's name only, so it fits on a phone, with why it was chosen on a small line under it; a saved set names its speaker the same way (1632).

## 0.24.7

### Removed

- 0.24.6's change (#845) is taken back out: after the house installed it, the error it fixed was seen again, so the house's canary marked the release as regressed. Suggesting zones from rooms goes back to how it was in 0.24.5 (1606, 1607).

## 0.24.6

### Fixed

- Suggesting zones from Home Assistant rooms no longer fails when a device lists a connection with more than two parts; one malformed device entry no longer costs the others (1607).

## 0.24.5

### Added

- Light Map leads with "Suggest zones" when lights have no zone, from your Home Assistant rooms first and light names second (a numbered series like "Light 1, Light 2" is never offered as a zone), and Effects can pick lights by zone (1556).

### Changed

- Effects shows the sentence and the effect type first, keeps the numbers under "Adjust", puts Preview and Keep near the top, and fades hint text so it cannot be mistaken for a value (1555).
- A clip cut from a song that is also in the library is recognised from the music itself (shorter, same tempo and key, its chords a stretch of the song's) and labelled "clip of …" on Library, Shows and Party when exactly one song matches (1554).

### Fixed

- On a phone, the ‹ › tab arrows sit beside the tabs instead of over them, only when the tabs do not all fit, and the open tab is always fully in view (1557).
- The speaker picker on Shows and Party shows the speaker's name followed by "best calibrated" and fits a phone screen (1553).

## 0.24.4

### Changed

- Light Map: a pile of lights is named by its shared zone or "first name +N", the count of found bulbs not on the map has its own "Add all N to the map" button, and a map where most lights have no zone says so above "Suggest zones from names"; suggestions drop a number run onto a word and never offer a zone that would hold every light (1454).
- Shows picks the same best calibrated speaker as Party (or the one you last played a show on), and Play explains what is missing when nothing is calibrated (1453).
- Library, Shows and Party list full songs first, then short clips under their own heading; a clip is a track under 90 seconds or in a folder of mostly such tracks (1452).
- Party › The set: one "Which show" control on every row, switched off where there is no choice, with a line saying what it picks; the Shuffle tick box sits beside its word (1451).
- On a phone the tab strip shows ‹ and › buttons where more tabs are past the edge, and the open tab is always fully in view (1450).
- Lab: the "What do these…?" explainers show that they open, BPM and Seconds say which demo they set, and Start in Test mode waits for a track, a speaker and a bulb, naming what is missing (1449).

## 0.24.3

### Changed

- Party: each song's version picker says "Latest" in full, a song with one show says the same, and the saved-set line says what to use in plain words instead of a service name (1369).
- Test mode groups bulbs by zone in closed folds with a tick for the whole zone and a count, its explanation is three short lines, and the "not checked yet" bulbs open from the latency card (1370).
- On a phone the tab strip fades at an edge that has more tabs past it, and the open tab is scrolled into view (1371).
- Light Map: "Suggest zones from names" proposes zones from a shared word in the lights' names and saves them only when you press Use these zones; tapping a stacked pin lists its lights instead of picking one; a line says how many found bulbs are not on the map (1372).
- Shows: with no song open, the show card says "Pick a song above to open its show" and hides the editor; Save & compile waits until there is something to compile (1373).
- Library says how many tracks are ready and how many are not analyzed, highlights Analyze new tracks while any wait, and counts folders from the tracks; Shows counts against the same total (1374).

## 0.24.2

### Fixed

- Every row of the Party set list has the same layout: a song with several shows has the picker, one with a single show says "one show", one without says "no show yet" (1289).
- The Shows page opens with one summary line instead of "Ready · never played" on every row, lists eight songs with "Show all", and tapping a song scrolls to its show. It says what Play and ⋯ do, and the Claude controls sit under the list with one plain line about what they are for ("Mood", "Check Claude") (1290).

## 0.24.1

### Fixed

- Library, Shows and Party show each song's length, and a short clip and the full song it was cut from are marked as a pair ("Likely a clip of the full song in music"), even without tags. Nothing is moved or deleted (1285).
- The music folder line warns about a missing folder only while no folder has music, explains the folder BRight made under its earlier name, keeps its calibration sound out of the song lists, and says "Show folders" instead of a bare ▾ (1286).
- The Light Map list says what a zone does, counts the lights not yet placed, groups lights by zone with the unplaced first, and has a search box. Remove is on the selection bar, where it asks twice, instead of on every row (1287).
- Test mode starts with the bulbs this browser last tested with, or none, instead of every light in the house (1288).

## 0.24.0

### Changed

- The panel follows the shared look every BRUH panel now uses: one centred page column, with the header and the content starting and ending on the same edges, and body text at 14 pixels instead of 15.
- Buttons now have a hierarchy. Every button used to wear the blue outline and tint; now a button is plain, and the one main action of each card or form (Discover bulbs, Write it, Save & compile, Start, Play and so on) is filled blue.
- The Effects "What it does" form is one grid with every label above its box, instead of some labels beside their boxes and some above, and tick boxes line up with the boxes beside them.
- Sub-sections inside a card (the folds and the "Add lights" part of the Light Map) look the same: a thin line above and a heading in one size. Cards no longer end in a blank strip, and the line of text at the top of a card no longer leaves the right half of the card empty above wide fields.
- On a phone the tabs are one row you scroll sideways, instead of two wrapped rows, so the header takes far less of the screen. On the Manual tab the effect rack fades at the right edge to show it scrolls, and the controls on every tab share one height (40 pixels, 44 on a touch screen).

## 0.23.12

### Fixed

- Every card title on the Calibrate tab starts at the same distance from the top of its card as on the other tabs.
- On Shows, the buttons next to Tracks (Refresh and Test the Claude director) are all the same height and sit on one line.

## 0.23.11

### Changed

- Light Map opens on the map: the roles-and-zones explanation is one short paragraph behind a link, the add controls are one group under the map, each light shows its zone, and Remove is set apart and asks for a second tap (#1175).
- A room's bulb list starts with one line such as "2 of 24 checked, all fast", lists checked bulbs first and folds the rest; every "⋯" button has a tooltip (#1176).
- The party set lists each song on one line; the show picker appears only when a song has more than one show, and the expand button gives the right count, e.g. "Show 10 more (22 total)" (#1177).
- Effects › Write it: the describe box is full width with its whole example visible, every setting is named in plain words with its unit, and an empty lights list says what happens with nothing ticked (#1179).

### Fixed

- Library › Music folders: the warning names the missing folder and says where to fix it, Remove appears only on that folder, and empty or old-name folders share one plain line (#1178).

## 0.23.10

### Fixed

- Song titles written in any alphabet are compared by their own letters, so two different songs with titles in Japanese, Cyrillic or Greek (or titles of only symbols) are no longer marked "Same song as" each other (#1139).

## 0.23.9

### Fixed

- With no calibrated speaker, the speaker picker on Shows and Party says so and offers "Calibrate a speaker first", and Play stays off until there is one (#1105).
- Every text box on a phone uses 16px text, so iPhone no longer zooms the page when you tap the show script or the revise box (#1106).
- The Library summary says in plain words whether anything needs doing; folders with no music sit under a quiet "Not used" line, and Remove is not offered for the folder that holds your music (#1107).
- The party set shows 12 songs with "Show more" instead of a scrolling box, so the set's name and "Save as a set" never sit under hidden rows at any width (#1108).
- Songs show their own title and artist when the file has them; two files that are the same song are marked "Same song as …"; the folder tag reads "Folder: …"; and the calibration click track is left out of the library, the party list and the show pickers (#1109).

## 0.23.8

### Changed

- Shows rows say whether a show is ready and when it was last played ("Ready · played 3 d ago", "Ready · never played"), with the author, cue count and build age moved behind ⋯. BRight now remembers when each show last played, in its own data. Shows from before this release read "never played" until they next play (#1035).
- Library folds its folders into one line ("4 tracks in 1 folder, 3 not in use") with the details behind a tap. Each track says which folder it is in, and a track that looks like a copy of another is marked (#1031).
- Tapping a group on the Light Map lists the lights in it (#1034).

### Fixed

- The ⋯ menus on Shows and on bulb rows open on their own line under the row instead of floating over Play, Check and ⋯. "All" and "None" are at least 56px wide, and every text box is 16px (#1032, #1033).
- Party's set name and Save as a set sit on separate lines, and the set says how many songs are ticked (#1030).
- The Light Map's group badges are white on dark blue (about 7:1), and labels no longer overlap: a light whose label fits neither under nor over its dot joins a wider group (#1034).

## 0.23.7

### Fixed

- Shows, Party, Calibrate and the bulb checks no longer wait up to 15 seconds on a slow Home Assistant for speaker names: the lookup gives up after 2 seconds and uses the names it last saw, or the entity ids (#1004).
- Tapping ⋯ on a track opens only its menu, no longer the track in the show editor, and a tap outside closes any open ⋯ menu (#1004).
- "Probe all unprobed" becomes Stop while it runs, and does not start while a show is playing (#1004).

## 0.23.6

### Changed

- Shows: each track reads in plain words ("Written by Claude · 2032 cues · 3 min ago") with one visible action and the rest behind ⋯, and the speaker picker names speakers instead of entity ids (#943, #944).
- The bulb checks list each bulb in one compact row ("Fast, 42 ms, no loss" or "Not checked yet") with a "Probe all unprobed" action, and the explanation sits behind an info toggle (#942).
- Library's music folders each say Found with a track count or Missing with a one-line fix, a folder picked in the panel can be removed, and the old "brigt" folder is named as the add-on's earlier one (#941).

### Fixed

- Light Map names are readable on the map in both themes, and lights that share a spot show as one dot with a count that opens a list to pick from (#946).
- On a phone the Shows page no longer scrolls sideways, and Party's set list, name field and Save as a set sit in their own rows with 44px All and None buttons (#944, #945).

## 0.23.5

### Fixed

- The Party tab fits a phone's width, long speaker and scene names no longer push the page sideways or put controls on top of each other, and the panel follows the light colour scheme (#656).

## 0.23.4

### Changed

- **The add-on says when Home Assistant needs a restart, and only then.** It compares the integration code Home Assistant loaded with what was just installed and says so in its log only when they differ. The first update with this change still asks once.

## 0.23.3

### Changed

- BRight is marked **experimental** in the add-on store. Nothing about how it works changed; the label says it is still settling.

## 0.23.2

### Added

- **`bright.import_show`** — makes an edited show file in `/config/.bright/shows` the show that plays, the same as **Reload from file** in the panel. `track` is the file name or the track's hash; broken JSON is refused with the line it broke on and a script that will not compile with the reason, and the previous show is kept as a version. This is how an edit brAIn makes to a show file takes effect.
- A `README.md` beside the mirrored show files saying what they are, that editing one changes nothing until it is imported, and how to import it — and an `EFFECTS.md` listing every effect type with its parameters. Both are rewritten only when they change.
- **`parties_only`** on `bright.get_status`: what is playing and the saved sets, each with its speaker and how many songs it names, without scanning the music library for tracks.

### Changed

- The show director's answer is checked against a JSON schema (sent with the request, so the CLI validates it before it comes back). An install that cannot pass a schema on still works: the answer is read from the text as before.
- What the director is told: the host's vibe now comes first and says it outranks the default shape of a show; the section names the analysis uses (`intro`, `quiet`, `mid`, `peak`, `outro`) are explained, with what `energy` measures; how many scenes, effects and moments to aim for; that scenes cover the track with no gaps, and that an effect's name is what the host sees on every cue. The parts that contradicted each other are gone, the shape of an effect is described once for every kind of request, and the message budget and the one-routine-per-bulb rule are each stated once.
- A revision is told the show's vibe and the lyrics, and carries only the effect types the show uses in full (the rest by name), which makes it a shorter request. Asking for one effect from a sentence does the same for the types the sentence names.
- Inventing a single effect no longer asks for one quiet idea and one big one.
- The add-on's bridge serves each request from Home Assistant on its own, so a long import does not hold up a stop.

### Fixed

- A saved effect named with `use` in a director's show or in an edited show file is expanded before the show is checked. It was checked first, read as an unknown effect type, and the show fell back to the automatic director (or the edit was refused).
- Starting a party, a track's show or party mode, and stopping a show, from brAIn now works. brAIn asks every add-on service for its answer, and these four were registered without one, so Home Assistant refused the call before BRight was asked. They now answer with what BRight said; an automation calling them is unaffected.

### Security

- The show director's requests to brAIn ask for read-only tools. With no scope named they ran with brAIn's full grant (shell commands, file edits and every Home Assistant action), which writing a show needs none of.

## 0.23.1

Security fixes from a code-scanning pass. Nothing you see changes.

- A track path from a request is normalised and checked to be under
  `/media` a second time, in the form a code scanner recognises. Symlinks
  under `/media` are still followed exactly as before.
- The LIFX socket and the panel port carry a CodeQL suppression comment
  explaining why they listen on every interface.

## 0.23.0

### Added

- **`bright.get_status`** — what BRight is doing, the saved sets by name and the
  tracks with a show ready, as response data. brAIn reads it before starting a
  party or a track, so "start the Friday party" names a set that exists; it is
  also how an automation or a dashboard can ask.

## 0.22.2

### Fixed

- A module-level logger that nothing logged through, removed. Not a bug — a module that arrived carrying another one's boilerplate, from before there was anything to say — and it is here because `tests/test_code_scanning.py` now fails on the shape. It had shipped three times, always the same way, and a sweep is a moment where a rule is a test. This module reports its failures to its caller rather than logging them, so the honest fix was no logger rather than a log line.

## 0.22.1

### Fixed

- **A code-scanning sweep; nothing user-visible changed.** `load_show`'s
  handler for a version that is not there was a silent `pass` — a pruned
  version reads exactly like one that never existed, and both fall through
  to the live show, which is now written down where the handler is. The
  musical-map brief's "not available for this track" line was an implicit
  string concatenation inside a list, which is the shape a missing comma
  makes; it is an explicit concatenation now.

## 0.22.0

Manual mode has a transport. It is an instrument you can keep time with.

### Changed

- **The song's own grid is the clock.** Manual mode used to loop from
  wherever a button was pressed, at a tempo guessed from tap gaps — so
  it drifted against the music within a few bars, and nothing on screen
  ever said where the bar was. The analyzer has always produced every
  beat and downbeat of a track, and the show clock has always mapped
  those onto real time against the speaker's measured latency; the new
  `playback/transport.py` is what finally reads them. In a session with
  an analyzed track the transport IS the song: bars and beats come from
  its downbeats, and **every loop repetition is re-derived from that
  grid rather than accumulated from a period**, so a loop cannot drift
  even on a record whose tempo breathes. With no track (someone else's
  music in the room) tap tempo sets the grid and one press re-phases
  the downbeat.
- **Loops are clips, recorded the way a DAW records them.** You choose
  the length in **bars** (1/2/4/8) and a **quantize** (¼, ⅛, 1/16, off)
  *before* you play, press ● REC, and recording starts on the **next
  downbeat** with a count-in — not on the press, which is what made
  "press it exactly on the repeat" an impossible ask. Taps land on the
  grid, the clip closes itself after N bars and loops from then on, and
  more taps overdub into it. Clips mute, clear and delete
  independently, and each shows its own pattern and playhead.
- **The screen says what it is doing.** A transport bar with BPM, the
  bar and beat, and a dot that pulses on the beat and harder on the
  one; per-clip rings sweeping their cycle; ARMED counting in, then
  `REC bar 2/4`. **The phone animates all of it locally** from the
  transport's parameters rather than from a message per strike — so the
  dots on the map play the pattern in time even when a bulb is off,
  unreachable, or the room is dark.

### Fixed

- **Nothing in BRight ever turned a bulb ON.** `set_light_power` has
  existed in the LIFX packet library since the first release with zero
  callers anywhere in the add-on. A powered-off bulb accepts every
  colour and waveform packet and displays none of them — so starting a
  manual session in a dark room did exactly nothing, which is
  indistinguishable from an add-on that is broken. A session now powers
  the room on and lays down a dim base before anything else.
- **Live gestures no longer wait in the rate limiter.** Every send went
  through `send_governed`, which sleeps for whatever the per-bulb token
  bucket asks — and that bucket drives its token count negative on
  purpose, so rapid presses were told 50, 100, 150ms and those sleeps
  queued in order and landed late. Right for a compiled show, exactly
  wrong for a finger. Live sends take a token or **drop** (`try_acquire`
  never deepens the debt a dropped packet did not spend), pads bypass
  the bucket outright, and nothing on the gesture path can sleep.

## 0.21.0

Manual mode is an instrument now.

### Changed

- **The map is the instrument.** The Manual tab is one phone screen: the
  room's floor plan fills it, and tapping a bulb strikes it — instantly,
  with the dot flashing before the network is even consulted. Tap a
  rhythm across whichever bulbs you like and press **⟳ Loop**: exactly
  that — which bulb, when — repeats. There is no pulse/chase switch any
  more, because you tap the path you mean; there is no light-picker,
  because the map is the picker; and the loop's length **snaps** to the
  beat you tapped, so ⟳ pressed roughly on the repeat is enough. A
  looping bulb glows on screen; hold it to stop its loop. Effect chips
  aim at the bulbs you just tapped (tap two lamps, hit Sparkle) or the
  whole room when the buffer is empty.
- **Gestures ride one WebSocket, and nothing queues.** v0.20 sent one
  HTTP request per gesture through ingress — auth, proxy hop and fetch
  overhead per tap, which is what "it loses responsiveness" was. Taps,
  pads and loops are fire-and-forget frames on a persistent socket now,
  state is pushed rather than polled, and the HTTP routes remain as the
  automatic fallback.
- **Late work is dropped, never queued.** The engine's per-bulb rate
  bucket runs debt on purpose — right for a compiled show, and exactly
  how a burst of loop strikes made a DROP press wait in line. A loop
  strike that is already late is now skipped (a late strike lands off
  the beat and taxes the pads), and a mashed pad coalesces to one
  press, so DROP and FLASH are instant no matter what the loops are
  doing.

## 0.20.0

The Manual tab: you are the director, live.

### Added

- **Manual — play the lights yourself.** A new tab between Shows and
  Party: start a session (with a song on a calibrated player, or with no
  music at all, to whatever is already playing) and every mapped bulb is
  snapshotted so Stop puts the room back. While it runs:
  - **DROP** and **FLASH** pads — everything to black, or a full-white
    pulse the bulb itself undoes — always the whole room, sized for a
    thumb in a dark room.
  - **Tapped loops**: tap a beat and *♩ Loop beat* keeps it striking on
    the lights you ticked; tap a repeating figure and *𝄆 Loop pattern*
    replays exactly that rhythm — press it on the next repeat's first
    beat, which is how it learns the length. *Chase* walks the taps
    across the lights left to right (a tapped melody travelling through
    the room); *Pulse* lands every tap on all of them. Loops run on the
    server, so they hold time when the phone's browser naps; a new loop
    replaces any loop sharing a light, because a bulb runs one waveform
    at a time; and a rhythm faster than the bulbs can follow is refused
    with the reason, not sent.
  - **One-shot effects**: the catalog's looks, fired once for eight
    beats at the tapped tempo on the ticked lights — and saved effects
    fire with the lights they were saved with. Switch lights get plain
    on/off buttons.
  - Everything renders through the compiler's own packet builder — the
    same strike shape the compiled `hit` uses — and every stop path
    (the tab's own, any Stop button, a show or party starting) ends the
    loops, halts the waveforms and restores the room.
  - `tests/manual/measure-manual.mjs` measures the tab the way it is
    used: pad sizes, the touch floor, the tap pad counting, and a
    gesture before a session exists coming back with its reason. It
    runs in CI with the other layout measures.

## 0.19.0

Test mode, and a show that never loses the beat.

### Added

- **🧪 Test mode — beats & drops.** The Lab's sync proof grew the other
  half of the question: alongside the beat pulses, every selected bulb
  now goes dark just before each drop the analyzer heard and lands
  full-blast on the drop itself, then returns to the base. One run
  answers both "do the lights ride the beat" and "did the analyzer hear
  the drops where the music has them" — pulses late everywhere means
  nudge the calibration; a flash where the music does nothing means
  re-analyze the track. The Shows tab's per-track button is now labelled
  **🧪 Test** and plays the same thing.

### Changed

- **There is always a beat on some light.** Intros, quiet sections and
  outros now run the pulse layer too, and `plan_layers` guarantees a
  rhythmic layer lands in *every* section: when the taste plan strands
  the pulse (a candles-only room, a one-lamp room whose lamp the ground
  claimed), it shares the roomiest bulb role — or in a room too small to
  share, takes one outright, because if only one thing can happen it
  should be the beat.
- **A drop is the whole room.** The drop's stab used to pick a few roles
  at the drop's own detected strength, which read as one more accent. It
  now selects every bulb, with role manners off (the candles come too)
  and a strength floor of 0.85 — the room goes dark in the last breath
  before the drop and lands together, full on.
- **Shows and Party say which is which.** The Party tab's play card has
  a head like every other card, its Stop matches the Shows tab's
  wording, and both tab intros say what belongs where: build and test on
  Shows, press Play on an evening on Party.

### Fixed

- **The sync proof itself pulsed on the off-beat.** A LIFX sine waveform
  starts at the bulb's current level and peaks half a period in; the
  metronome anchored it ON the beat, so the one show whose job was the
  beat flashed between the beats — the same inversion the compiled
  `pulse` effect was cured of, now cured with the same `peak_shift`.
- **Discover no longer wipes the test's picks.** Rebuilding the Lab's
  lists kept the bulb ticks and forgot the chosen track and player, so
  "pick, pick, Discover, Start" answered "pick an analyzed track".
- **Revisiting the Party tab no longer drops the chosen speaker.** The
  player list rebuilt from scratch on every visit, and a lost pick fell
  back silently to whichever player calibrated best — a different room.
- **A dipped stab no longer strands its lights at 2%.** The stab's wave
  is transient — the bulb returns to its "current" colour when it ends,
  and the pre-stab dip *was* that colour — so every light a drop
  touched sat near-dark until something else happened to name it. The
  stab now hands each light back to the scene's palette at the scene's
  base level after its hold.
- **A candles-only room's peak carries a beat again.** The pulse layer
  picked a chase or theater alternation by fixture *count*, both of
  which the harsh-effect filter keeps candles out of — so the compiled
  beat drove zero lights. A role that does not pulse now takes the
  `hit` form, which candles are allowed to run.
- **A party's end scene fired between every two songs.** `_restore()`
  used the run's end scene on every track's natural completion, so the
  good-night scene was called after song one of the evening it was
  configured to close. A track ending inside a party restores the
  snapshot only; the scene fires once, when the run actually ends —
  and it is consumed on use, so a stale scene can no longer refire on
  a later bare stop of a show that never asked for one.
- **The run state collapsed to idle between party tracks.** Every Stop
  button, the trim readout and the live picture vanished for the
  seconds between songs, while nudge/skip/auto-sync all refused
  against `active: false` — and the accumulated trim readout never
  came back for the rest of the evening. `_run` no longer writes the
  idle base mid-party; the party loop ends the evening.
- **A show is stoppable from the first second, and a failed one says
  so.** `start()` wrote `active: false` until after the snapshot round
  and the play command — seconds, with a slow bulb — so the panel hid
  Stop exactly when someone most wants it. It now reports
  `starting`/active immediately; a show that dies also drops `active`
  with its error instead of leaving a Stop button over a dead run, and
  its restore task is held so a quick restart cannot be hit by the old
  snapshot's colours.
- **A Stop racing the play command left the music playing.** The
  player was only recorded as "ours to silence" after `play_media`
  returned, and a stop in that window cancelled the coroutine while
  the command still reached the speaker. The claim now precedes the
  command.
- **Every scene compiled two full-room washes, and the second ran the
  dynamics backwards.** The choreographer's own wash silently overrode
  the scene brightness the compiler had just set — with constants that
  grounded quiet sections out *brighter* than choruses — and doubled
  the packet burst at every section boundary. The wash now carries
  SECTION_LEVELS' base and the scene says `"base": false`.
- **A verse with drums under the accent's threshold had no rhythm at
  all.** The accent-or-grid choice was made once per track, so a
  section whose window held no qualifying hits ran an accent that
  rendered zero actions, with no note anywhere. The choice is
  per-section now, and a hand-written accent that renders nothing in
  its window says why on its own row.
- **The grid-fallback snare played beats 1 and 3.** With no ranked
  hits, the snare layer anchored on the section's first beat in unison
  with the kick. `hit` grew `offset_beats`, and the fallback snare
  sits on the backbeat.
- **Bar and downbeat alignment counted bars, not beats.** `Grid.ticks`
  strode the downbeat list by `every_beats`, so an every-8-beats hit
  anchored every 32 beats — each 8-beat packet followed by 24 beats of
  silence. Alignment now picks where the stepping *starts*; the
  spacing stays in beats, which is what every caller's period
  arithmetic assumes.
- **Party lights never turned off until the track ended.** Each
  mid/peak section said "on" and nothing ever said "off", so a switch
  lit in the first chorus burned through every breakdown. Every
  section now states which way its switches should be.
- **The editor's live playhead snapped backwards through quiet
  stretches.** The conductor stamps position only as cues dispatch, so
  the same stamp arrived on every poll and the playhead lurched back
  2.5 seconds, over and over, exactly where the show goes still. The
  editor now re-anchors only when the stamp moves — the guard the
  party view already had.

## 0.18.1

The drum detector was returning nothing, on everything.

### Fixed

- **`detect_hits` found ZERO accents in ordinary music.** The peak-picking
  test was `punch > local + 0.10` — an absolute constant — but
  `band_flux` scales both bands by the FULL-band flux peak while `punch`
  sums only the two bands under 2kHz, about a hundred of a thousand FFT
  bins. So punch is structurally a small fraction of 1: measured on a
  clean, loud, isolated kick-and-snare loop it peaks at **0.0795**, and
  the bar it had to clear was 0.10. Not "few hits on quiet music" —
  none, on everything, since ranked accents shipped. Every effect built
  on them rendered nothing, which from a sofa is indistinguishable from
  a feature that does nothing. The threshold is now a percentile spread
  of the track's own punch, which cannot be wrong by a factor nobody
  notices.
- **`band` was decided by the band edges, not by the drum.** Under 250Hz
  is about a dozen FFT bins and 250–2000Hz is nearly a hundred, so
  comparing the raw sums said "mid" for almost every hit whatever it
  was, and `band: "low"` — the kick layer — selected nothing. The bands
  are scaled to each other now. Measured on three synthetic mixes (a
  bare loop, the same over a pad and a bassline, and one with the kick
  replaced by a second snare) every on-beat drum is classified correctly
  in all three.
- **An effect whose selection matched no light said nothing at all.** It
  compiled, it saved, it played, and the room stayed exactly as it was —
  the only trace anywhere was `0 lights` on a list nobody reads. The
  compiler names it on that effect's own row now. Roles and zones are
  also matched trimmed and case-insensitively, because "Inner Kitchen"
  and "inner kitchen" are one room and a capital letter is not a reason
  for a show to do nothing.

### Added

- **The tune runs across the room.** `melody` places each note by its
  PITCH within the track's own range rather than stepping to the next
  light, so a run up the scale is a run of light across the room and
  coming back down runs back — and a repeated note stays where it is
  instead of marching. `follow: "step"` keeps the old behaviour.
- **A party can pin which version of a show each song plays.** The
  default is whatever is live, so the newest is what plays without
  anyone choosing it; the picker on each row of the set is for the
  evening you want last month's version of one track.

### Changed

- **"What it compiled to" is gone.** It listed every effect in the show
  with its fixture and move counts — forty rows of numbers on a real
  show, pushing everything below it off the page. The effect lanes in
  the editor draw the same walk against the song, which is the form that
  answers a question. What is left is the exceptions: an effect that
  drives no lights, one whose analysis is too old, one whose waveform
  another effect cancels. When the show is fine, that block is empty.
- `ANALYSIS_VERSION` is **5**. Every library has to be re-heard — the
  hits in every analysis ever written are empty or near-empty, and the
  band field added in 0.18.0 was decided by a comparison that could not
  see the drum.

## 0.18.0

Lights with an attack, four layers, and the song on screen.

### Fixed

- **The beat pulse peaked on the OFF-beat, in every show BRight has ever
  compiled.** A LIFX waveform runs from the bulb's *current* colour to the
  one in the packet and back, so a sine anchored on the beat is at its
  dimmest exactly where the kick is and brightest halfway to the next one.
  The one effect whose entire job was "the beat" was inverted. Every shape
  now knows where in its cycle it is brightest (`PEAK_PHASE`) and the cue
  goes out that far early, so the room answers the beat on the beat.

### Added

- **`hit` and `accent`: lights with an attack.** Every rhythmic effect
  BRight had was a *swell* — smoothly up to a level and smoothly back —
  which is what "just a bunch of fading lights" describes. A `hit` is full
  brightness the instant the beat lands and decays before the next one.
  `saw` is the only one of LIFX's five shapes that is monotone across a
  cycle, so it is not a parameter here; the others come back up inside the
  cycle and duck rather than decay. Still one packet for eight beats.
- **`accent` follows the record, not the grid.** It lands on the drums the
  analyzer actually heard, at the strength it heard them, so it catches
  the fills a beat grid knows nothing about — and the analyzer now records
  **which band won each hit**, so the kick and the snare are different
  instruments and can drive different lights (`band: "low"` / `"mid"`).
- **The song is drawn.** Three lanes under the waveform, on the same
  ruler: chord changes as labelled blocks, the melody as a pitch contour
  against the track's own range, and the drums with the kick low and
  everything above it high. Until now the panel drew an envelope and the
  sentence `128 bpm · 7 sections · 2 drops`, so a melody layer that
  rendered zero notes looked exactly like one that worked.
- **One named row per effect**, under the strip, drawn from what the
  compiler rendered rather than from the script — an effect that produced
  nothing has a visibly empty row saying so. Plus a line saying what is
  running at the playhead and what starts next.
- **Show versions.** Every compile, revision and hand edit is kept, with
  who wrote it and how big it is; one pointer says which plays. Naming a
  version keeps it for good. A track that predates this is migrated on
  first read, by moving its files rather than copying them.

### Changed

- **The automatic director builds four layers on different lights**
  instead of giving each section a texture and running it end to end — a
  four-minute track used to change about eight times and do nothing in
  between. Ground (the harmony), pulse (the beat), hits (kick and snare)
  and voice (the melody — **in the chorus too**, which the previous rule
  explicitly forbade). A fixture belongs to one layer, which is a
  correctness rule as much as a taste one, and where a room has fewer
  kinds of light than there are layers a role is **split**: the left lamps
  are the kick, the right ones the snare. A layer *arriving* now gets a
  stab of its own, because that is what actually makes a chorus land.
- **Claude's brief teaches the same model**, and its list of bulb-side
  effects is generated from the set the compiler enforces — the
  hand-written copy had already drifted by two, so a model following the
  brief exactly could write a show whose kick cancelled its snare.
- **One party mode.** Tick the shows you want, press Play; nothing ticked
  plays everything. The songs run in the order you ticked them and each
  shows its place. Saved parties are now saved **sets** — a name on
  exactly what is on that screen — and **Load** puts one back so you can
  see what Play would do before pressing it.
- **The vibe field is gone from the Party tab and lives beside Compile.**
  It steers the *director*, which is a compile-time decision, and there it
  only ever reached a track with no show yet: on a library with shows
  already built it did nothing at all, on a fresh one it silently decided
  what went to disk forever, and two parties naming different vibes over
  one song gave whichever ran first.
- `ANALYSIS_VERSION` is **4** — hits carry their band. Existing libraries
  re-analyse themselves on the next **Analyze** pass.

## 0.17.0

Colour that moves without flickering, and lights that follow the audio.

### Added

- **BRight speaks `SetWaveformOptional`** (LIFX message 119), and it
  matters more than a protocol line sounds. Every effect BRight had ran on
  `SetWaveform`, which carries a whole colour and moves all of it — so a
  measured audit of the catalog found **only two of seventeen effects
  moving brightness through more than two levels**, and not one able to
  move colour while leaving the level alone. The vocabulary was "which
  light is bright, and when". This message is the same engine with a
  per-channel mask, and it still runs on the bulb for one packet however
  long it lasts.
- **`colour_drift`** — the bulb walks its hue around the wheel and the
  brightness never moves. Measured on the simulator: 356° of travel with
  the level frozen to three decimal places. The only motion a candle can
  join, and the ground a whole quiet section can sit on.
- **`saturate`** — saturation breathes, washing the room out toward white
  and back with the level untouched. A chorus lifting without getting
  brighter.
- **`level`** — brightness follows how loud the song actually *is*,
  moment to moment. It reads the analyzer's own 20Hz loudness envelope,
  which until now was used only to find where the sections and drops are:
  the song's real shape, instant by instant, and nothing was following it.
  Pick a band and the lights breathe with the kick, the vocal or the
  shimmer; `gamma` decides whether the quiet parts stay alive or fall
  away, which is what turns a meter into a lighting choice.
- **The automatic show uses all three**: colour drift through the intros
  and outros (where nothing else is running a bulb routine to cancel), and
  the strip breathing with the bass through the verses and choruses when
  something else is keeping time.

### Changed

- **The director's brief was audited as a document rather than added to,
  and it was hiding four capabilities and one hard limit.** An effect has
  always been able to carry its own `start`/`end` inside a scene — the
  compiler has supported it from the beginning and the brief never said
  so, which meant every scene the director wrote was one texture from end
  to end. `"base": false` (a scene that layers over the one before rather
  than washing the room) and `"respect_roles": false` were equally
  invisible. And the per-bulb rate budget — 18 messages a second, past
  which BRight **refuses the whole show** and falls back to the
  algorithmic director — was never mentioned at all, so the one constraint
  that can throw the work away was the one thing the model could not see.
  All five are in the contract now, with which effects actually spend
  messages and which cost one however long they run.
- **The brief carries a worked example and a list of anti-patterns.** One
  scene written well — four effects owning four different sets of lights,
  a windowed build in its last eight seconds, `base: false` so it grows
  out of the section before — followed by what the example is doing and
  why. `test_the_worked_example_actually_compiles` pulls that scene back
  out of the live prompt, validates it and compiles it inside the rate
  budget, because a broken example teaches the model to write broken
  scripts and does it convincingly.

### Fixed

- **Two bulb routines on one light silently cancelled each other.** A LIFX
  bulb runs exactly one waveform at a time — sending a second is how you
  end the first, which is precisely how BRight's own "stop the lights"
  works. Stacking `pulse` under `breathe` on the same fixture was
  therefore never a layered effect, and from a sofa it reads as an effect
  that does nothing. The compiler now says so on that effect's row,
  naming what it is replacing, and the Claude director is told the rule in
  its brief. It is reported rather than refused: a stab interrupting a
  pulse on the drop is a real technique.

## 0.16.2

Why it still failed, and a button that answers the question.

### Fixed

- **A stopped brAIn looked exactly like a working one.** `available()` —
  the only thing BRight checked — tests whether `/config/.brain/tasks` is
  a directory, and that directory is created by brAIn's automation
  listener at startup and then **outlives it**. A brAIn that is not
  running, or running with its Automation integration switched off,
  leaves the folder behind, so every Claude compile sailed past the check
  and then sat in silence until the wait expired: ten minutes of spinner
  and a message blaming a timeout, which sends you to look at the slowest
  thing in the system when the truth is that nobody was listening at all.
  The listener CLAIMS a task by renaming it before it does any work, so
  an un-renamed file is proof rather than a guess — that is caught in
  **30 seconds** now and the message names the switch to turn on. A task
  that *was* claimed and never answered is a different sentence pointing
  at brAIn's own log, because it is a different problem.
- **A candle could be asked to follow the melody.** `melody` lands a note
  every few hundred milliseconds with a 90ms fade, which is flickering
  however musical its reason, and a candle is documented as "glows and
  drifts, never strobes". It joins the harsh set that `respect_roles`
  keeps off candles. `harmony` deliberately does not: a crossfade over a
  bar or two is exactly what a candle should do, which is why the
  automatic director gives it the candles on purpose.

### Added

- **"Test the Claude director"** on the Shows tab (`director_check.py`,
  `POST /api/director/check`). The Claude director is a file handed to a
  different add-on, picked up by a shell listener, run through a CLI with
  its own login — six things have to be true and BRight could see one of
  them. This walks the links (brAIn → its task folder → BRight can write
  there → something claims a task → something answers it → there are
  lights to write a show for) and stops at the first one that is broken,
  the same shape `playback_check` uses for audio. It runs a real trivial
  round trip rather than describing one, because a test of the actual
  path is the only kind worth trusting.
- **"Or suggest some" on the Effects tab.** Claude proposing effects
  built for your light map has been implemented, tested and reachable by
  API since it shipped — and had no button anywhere, which is a feature
  nobody can use.

## 0.16.1

Asking Claude for a show is a job, not a request.

### Fixed

- **"failed: load failed" when compiling a show with Claude.** A
  Claude-tier compile was awaited *inside* the HTTP request that asked
  for it, and a show script takes minutes to write — so ingress cut the
  connection first and what reached the browser was not the panel's error
  but the absence of a reply, which Safari renders as `load failed`. The
  director carried on working and saved a show nobody was told about.
  All four routes that ask Claude for something (compile a show, revise
  one, write an effect, invent effects) now start a **job** and hand back
  its id, and the panel polls it — the move `jobs.py` exists for and says
  so in its own docstring, and the one the Library's Analyze pass has
  always used. The spinner counts the seconds while it waits, a second
  press follows the run already going instead of starting another, and a
  refusal still arrives as its own sentence rather than as silence.
  Nothing about the director changed: this was always a latent limit, and
  it became a bug when the brief grew and the model moved to Opus, with
  no line of the code that broke being touched.
- **The director's own budget was 240s because a request had to survive
  it**, which is not a reason about writing a show. Now that the wait
  belongs to a job, a script gets 600s and an effect 180s. brAIn passes
  the number through as the CLI's own process limit, so it is the real
  ceiling on an answer rather than a proxy's patience.

## 0.16.0

The analyzer learns to hear the music, and the reason you could not tell
that it had.

### Fixed

- **An upgraded analyzer never re-heard a library that had already been
  scanned.** `ANALYSIS_VERSION` sat at 1 through every change to the
  analyzer, and `scan` called a track analysed if an analysis file
  existed at all — so 0.15.0's ranked accents shipped, passed their
  tests, and reached **nobody** who had used BRight before: their shows
  had no accents to place because their analyses had no accents in them,
  which from the outside is identical to a feature that does nothing.
  The version is now bumped with every field, `library.is_stale` reads
  it, and the Analyze pass re-runs anything older without being asked
  twice. `analyzed` deliberately stays true for a stale track (it still
  has beats and a duration, and the party queue is built from that flag);
  `stale` is the separate, narrower claim, shown on the track's own row.
- **The show editor pushed a phone 7px sideways.** The mirrored script
  path is one unbreakable token longer than a 390px screen. It was
  invisible to the measure that exists to catch exactly this, because at
  390px the measure had been clicking the row's *middle* — which is a
  button once a row has four of them — so the editor never opened and
  the overflow check passed on a page with no editor on it. The measure
  clicks the track name now, the way a person does.
- **The Lab's beat test ran on every bulb in the house.** Its picker was
  built once when the tab opened, and discovery is the first thing
  anybody does *on* that tab — so the list was usually still empty, an
  empty list sent no selection, and no selection means every bulb. The
  picker reloads after a discovery, remembers what was ticked, and an
  empty selection out of a populated list is now refused rather than
  quietly meaning "all of them".

### Added

- **BRight hears harmony, melody, phrases and repetition**
  (`analyzer/music.py`). Rhythm says when a song hits; this says what it
  is *playing*, which is what the lights had no way to follow:
  - **chords** — a beat-synchronous chromagram against 24 triad
    templates, reported as *changes* only. Harmony turns over every bar
    or two, on its own clock, almost never where the energy changes,
    which is why a palette that follows it moves through the long
    stretches where the structure is doing nothing.
  - **melody** — the dominant pitch in the melodic register, segmented
    into note events with pitch class, octave and strength. Harmonic
    summing picks fundamentals over partials, and a sub-octave penalty
    stops the tracker following the bass up into the melodic range
    whenever the tune rests (measured: without it, a phantom note filled
    every silence).
  - **phrases** — notes grouped into breaths, each with the direction of
    its line, so a gesture that travels can start and end with one.
  - **repeats** — beat-chroma self-similarity, finding the passages that
    come back and what they come back from.
  - Also the track's **key**. All of it pure numpy, from one extra STFT
    pass over audio that is already decoded, and every extractor has a
    floor below which it says nothing rather than guessing.
- **Two effects that follow it**: `melody` (each note lands on the next
  light along, its pitch class picking the colour out of the scene's own
  palette, so a rising phrase climbs across the room) and `harmony` (the
  selection crossfades on every chord change, minor chords shifted
  around the wheel). Both render to nothing on a track with no musical
  analysis — correct, and indistinguishable from broken, so the compiler
  puts the reason on that effect's own row in the editor.
- **The automatic show uses them**: a harmony ground on whatever is not
  carrying the beat, and the tune on one kind of light through the
  verses and quiet sections. Not in the peaks, on purpose — a chorus
  already has a chase across every mover and a stab on every accent, and
  a third thing competing for the same bulbs is not more musical.
- **Claude's brief is rebuilt around all of it.** It now opens with the
  difference between a show that is *synchronized* (marks the structure,
  correct, boring by the second chorus) and one that is *musical*, and
  carries the musical map: the chord changes, the melody's range, the
  phrases, and what repeats — with the instruction to give a repeated
  passage the look its original had. A track whose analysis predates all
  this says so in the brief and tells the model not to reach for the two
  effects that would render to nothing.
- **Select All / None on the Lab's bulb picker**, with a live count of
  how many bulbs the test will actually drive.

## 0.15.0

Stabs on the beat, notes to the director, and a party you can steer.

### Added

- **The analyzer ranks the song's hits.** A new low+mid band "punch"
  measure finds the track's accents, scores each against the loudest one,
  and marks which sit exactly on the beat (±70ms). The Claude director's
  brief lists the strongest on-beat hits; the algorithmic choreographer
  places up to six accent stabs of its own on them — only in the loud
  sections, clear of the drops, never closer than eight beats. Shows
  answer the song's punches now, not only its section changes.
- **`"snap": "beat"` on a moment.** The compiler moves the moment onto
  the nearest analyzed beat, so a rounded time in a script cannot smear a
  hit that was meant to land on one.
- **Notes to the director.** The show editor grew a feedback box: say
  what you noticed watching the show ("the chorus needs more movement")
  and **✍ Revise with Claude** hands the whole script back to the
  director with your words (`POST /api/show/{hash}/revise`). Nothing is
  written unless the revision validates and compiles — a failed revision
  costs an error message, never the show.
- **`director_model` option (default `opus`).** Which Claude writes and
  revises shows and effects. Rides brAIn's task `model` field;
  choreography is the one place BRight spends a big model on purpose.
- **Party transport.** ⏮ Prev / ⏭ Next on the party live view
  (`POST /api/party/skip`). A skip ends the track — cue task, its music,
  any waveform still running on a bulb — and never the evening; previous
  on the first track replays it. A stop that races a skip still wins,
  told apart by the party task's own pending cancellation.
- **🎤 Sync by ear, measured.** The phone records the room for four
  seconds and BRight matches what it heard against the playing track
  itself (`POST /api/show/autosync`) — same onset-envelope correlation
  as calibration, with the song as the reference. The measured error is
  applied whole: small corrections slew invisibly, large ones step
  (`ShowClock.step_drift`), because at 8ms/s an 800ms fix would spend
  100 seconds being wrong on purpose. Confidence floor measured against
  synthesized ground truth; a quiet room answers "try again", not a
  wrong number.
- **Lab sync proof picks its lights.** Tick which bulbs join the
  metronome test instead of strobing the whole house; the Shows tab
  splits **▶ Show** (compiled choreography) from **♪ Beat sync** (the
  metronome) per track, with the same ±25ms nudge available while either
  runs.

### Fixed

- **`band_flux` normalized each band to its own peak**, which amplified
  an empty band's noise floor to full scale — a track with no bass grew
  phantom punch out of silence. Both bands now share one scale (the
  full-band envelope's peak), which is also what makes weighting them
  against each other meaningful.

## 0.14.1

The prose diet.

### Changed

- Every tab opened with a heading repeating the tab strip and an essay
  before its first control — six lines on Party before the Start button,
  a whole first phone screen of words on Effects. Each tab opens with one
  sentence now; the essays live in DOCS, where somebody who wants them is
  somebody who went looking. No control changed and no id changed.

## 0.14.0

Stop means silence, the party shows its work, and a field-test batch of
fixes.

### Fixed

- **Stop stops the music.** The speaker fetches the track and plays it on
  its own, so it outlives every task the conductor cancels — exactly like
  a bulb's waveform outlives the cue that sent it. Stopping a party or a
  show now silences the player it started (only when interrupted: a track
  that ended by itself is not re-stopped), and a failed stop is a warning
  on the run state rather than silence about the silence that didn't
  happen.
- **The calibration sound can be stopped** (■ Stop the sound, on the
  Calibrate tab). Thirteen seconds of clicks is a long time at midnight
  with no way to end it.
- **The 26-minute four-minute songs.** mutagen reads duration from the
  file header, and a VBR file without a proper Xing header lies by whole
  multiples — and that estimate used to win over the length of the PCM
  BRight had just decoded. The measured length is authoritative now, old
  analyses are healed using the beat grid as a witness (the tracker
  walked the whole file, so a claimed duration far past the last beat is
  a lie, not a quiet outro), and already-compiled shows have their baked
  duration checked against the heal — that phantom tail is also what
  parked the party queue for twenty minutes between songs.
- **The sync-proof button plays the sync proof.** It used to start the
  full compiled show the moment one existed — a party out of a button
  labelled as a demo, with no way back short of deleting the show.
- **The live playhead actually follows.** No show start ever carried its
  track identity into the run state, so the editor's follow-the-room mode
  never matched. Both branches carry `track_hash` now.

### Added

- **Party mode shows what it is doing.** While a party runs, the Party
  tab carries the song (waveform, sections, drops) with the room's live
  position on it, the floor plan animating with the colours actually
  being sent (the compiler's own outline, filtered to the lights this
  party is allowed to drive), the queue — now playing, up next — and the
  trim.
- **Live sync trim.** −25ms / +25ms while anything plays, slewed in so
  nothing stutters; the trim carries across a party's tracks so an
  evening stays dialed; **Keep this trim** folds it into the player's
  calibration so every future show starts in tune.
- **Playlists.** A saved party can name its exact songs in an exact
  order, built in the party form from the analyzed library. A playlist
  turns Shuffle off as you start one (order is the request); tracks that
  have lost their analysis are skipped and named, never silently dropped.
- **Calibrated players can be deleted** — a departed speaker was not
  clutter, it was a candidate for every show that names no speaker.

### Changed

- Tabs load their own data: the calibrate players and profiles, the Lab's
  sync choices, and the party pickers appear on open. Four "Load…"
  buttons and the party tab's raw JSON state dump are gone.

## 0.13.1

Find the media source that actually holds the file, and let Home Assistant
say why it refused.

### Fixed

- **A source that could NAME the file was taken for one that HAS it.**
  Discovery probed each of Core's media sources with
  `media_source/resolve_media` and treated a signed URL as proof — but
  Core resolves for any source that exists, whether or not the path under
  it does. On an install whose only media source was
  `media: /config/media`, Core happily signed a URL for
  `media-source://media_source/media/bright/calibration.wav` while the
  click track sat under `/media` and nothing of the sort existed at
  `/config/media/bright/`. BRight took that as the answer, built every
  media id that way, and Core refused the eventual play with an HTTP 500
  about a file that was never there. The resolved URL is now **fetched**:
  a 200 is proof, a 404 is proof of absence, and a fetch that cannot run
  at all is neither — it falls back to the resolve, because a probe that
  cannot run must not veto the only candidate.

### Fixed

- **A failed Core request reported its status code and threw away the
  reason.** `Test playback` walked every link, reached the last one, and
  said `HTTP 500 from /services/media_player/play_media` — which is what
  the red cross beside it had already said. Core puts the reason in the
  response body, and `urllib`'s `HTTPError` **is** that response, so the
  single most useful sentence available was being read and discarded.
  Every Core call BRight makes now carries Home Assistant's own words:
  for a failed service call that is the exception Core raised, by name.
  An empty body stays empty rather than becoming a note about the absence
  of a message, a body that cannot be read leaves the status code alone,
  and a traceback is flattened to one bounded line because it lands in a
  panel row beside five other steps.

## 0.13.0

The effect library is a shared, growing thing that Claude reads and adds to.

### Added

- **Saved effects are in every brief Claude gets.** The library existed and
  was invisible to the one thing most able to use it: BRight held effects
  somebody spent an evening getting right, and then asked Claude to write a
  show from a blank page. Every show started from nothing, so no show could
  be better than the last one — the opposite of what a library is for. The
  show director, the effect writer and the effect inventor are all told
  what is saved, described rather than just named: `"kitchen chase"` is not
  something a model can reason about, but "a chase across the kitchen zone,
  half a beat a step, notes: looks great at 120bpm" is.
- **A script can name a saved effect.** `{"use": "kitchen chase"}` works
  anywhere an effect goes, in a hand-written script and in one Claude
  writes. Override anything alongside it —
  `{"use": "kitchen chase", "params": {"step_beats": 1}}` keeps the
  selection and changes the speed — and parameters *merge*, so changing one
  does not silently drop the rest.
- **＋ Library on every effect in a show.** An effect that turned out well
  is kept with one press, and is then available by name to every future
  show. Before this the only way back to it was finding the show it was in
  and copying the JSON out by hand.

### Notes

Names are resolved once, before a script is compiled or saved, so what
lands on disk is the effect in full. A show that stored the *name* would be
a show that changes when somebody edits the library — silently, and usually
the night after they edited it. The library is a place to copy from, not a
layer a saved show hangs off. Expansion happens on a copy, so a refused
compile leaves the editor holding exactly what was typed.

## 0.12.0

Ask Claude to write one show, read what it was told, and see the song it
is hung off.

### Added

- **"✨ Claude" on every track.** The director tier was a global option, so
  "write this one with Claude" meant a trip to Settings and back. It is a
  button per show now, in both directions — asking for the algorithmic
  director explicitly is the same button, for a show you want rebuilt
  without spending a Claude run. The option stays the default, because it
  is the answer for every show nobody has an opinion about.
- **Every show records who wrote it**, saved beside the show and readable
  later (`GET /api/show/{hash}/director`). A fallback carries the reason it
  fell back, and pressing a button called Claude on an install with no
  brAIn is refused by name rather than quietly downgraded. This is the
  record whose absence let a fortnight of silent fallbacks go unnoticed: a
  show tagged `algorithmic` looked exactly like one nobody had asked
  Claude for.
- **The brief is readable** (`GET /api/show/{hash}/prompt`, and a
  disclosure under the show editor). It is built by the same function a
  real run uses rather than described, so it cannot drift into being a
  nicer story than the truth — and it shows, in the model's own words,
  that the director knows your light ids, roles, zones, positions and the
  travel orders worked out from them. Reading it runs nothing and costs
  nothing, which is the point: it is the cheapest way to find out whether
  a Claude run is worth a couple of minutes.
- **The song, drawn.** Nothing in the panel showed the music at all — a
  show is a list of times, and the only way to know whether the drop
  landed on the drop was to play it in a dark room and watch. The show
  editor now draws the waveform above the timeline, tinted by section,
  with the analyser's drops marked in red and bar lines you can count
  against. It shares a wrapper (and therefore a time axis and a playhead)
  with the light strip, because two pictures of one song that do not line
  up are worse than one. Clicking or dragging it scrubs.
- **The playhead follows a real show.** While a show is actually playing,
  the editor stops animating its own preview and follows the room instead,
  interpolating between the conductor's position stamps so the head moves
  smoothly through a quiet stretch where no cues are dispatched.
- Waveforms are computed once during analysis, beside the decode that has
  already happened. A track analysed before this release has one computed
  on demand from its file, so nobody has to re-analyse a library to get a
  picture — and if that file has since moved, it says so rather than
  drawing a flat line that reads as silence.

## 0.11.1

Stop actually stops the lights, Claude's shows stop falling back, and the
Library tab stops asking to be told to show you your music.

### Fixed

- **Stopping a show left the bulbs running it.** A `SetWaveform` hands the
  bulb a routine it executes on its own — that is the sync trick, and it is
  also why Stop did not work: BRight stops sending, and a bulb three
  seconds into a forty-cycle strobe carries on to the end. Nothing we stop
  *doing* can reach it. Stop now sends a one-cycle, 20ms, transient
  waveform to every bulb the show drove, which replaces the running routine
  and returns the light to the colour it held before. Three separate gaps
  are closed: `SetColor` (what stop used to send) does not end a routine,
  it just moves the light while the routine keeps running underneath; a
  bulb that never answered `GetColor` had no snapshot entry and so was
  never spoken to at all; and a party with an end scene returned before
  sending a single LIFX packet, so the room strobed through the scene and
  past it. Halting is unconditional — `restore=False` means "leave the room
  as it is", not "keep going".
- **Every Claude-written show was silently falling back to the algorithmic
  director.** The schema contract annotates each field with a `//` note, so
  the model wrote those notes back into its answer — and JSON has no
  comments, so `json.loads` stopped at the first one with `Expecting ','
  delimiter`. The prompt now says the annotations are not part of the
  answer, the parser strips comments and trailing commas (string-aware, so
  a mood called `pop // rock` and a URL in a label both survive), and a
  parse failure quotes the text around the break instead of reporting a
  column number about a document that has already been discarded.
- **The Library tab opened empty every time.** `scanLibrary` was bound to
  the Scan button and to nothing else, so every visit started by pressing
  a button to be shown the library you already had — and after an add-on
  restart that is indistinguishable from having lost it. Nothing ever was:
  the analysis lives in `/data` and has always survived. The tab loads
  itself on open now, and re-opening refreshes, so a track added while the
  add-on was running turns up without a restart.

### Changed

- **A library scan is a stat per file, not a megabyte read per file.**
  Track identity is a hash of the first megabyte, and the library is
  scanned far more often than the Library tab suggests — the Shows tab,
  the effect builder and the sync proof all list it, and now so does
  opening the Library tab. Hashes are remembered in
  `/data/track-hashes.json`, keyed on size and mtime, so a rescan re-reads
  only what changed: measured at **48× faster** warm over 60 tracks on a
  local disk, and the saving is larger on a Pi reading a network share,
  which is where this was felt. A track that is touched but not edited is
  read again and keeps its identity, because the hash is of the content.
  Deleted tracks are pruned, and only a scan of *every* folder may prune —
  a single-folder scan has no idea what the others were about to claim.

## 0.11.0

Claude knows what room it is lighting, zones are a thing you can set,
and the LIFX socket no longer trusts a guessable id.

### Added

- **Describe an effect and Claude writes it.** The Effects tab has a
  **Describe it** box: a sentence ("bounce a warm pulse between the two
  window lamps") comes back as a real effect in the builder, for this room,
  with every light named. It lands **unsaved** — an effect you have not
  looked at is not an effect you want — and previews immediately. Validated
  by the same `clean_effect` a hand-typed effect goes through: a generated
  effect gets no privileges, and an unusable one is caught here rather than
  at compile time in the middle of an evening. Needs brAIn, like the show
  director; everything else in the tab works without it.
- **A zone can be set on any light, at any time.** It was settable only
  while *adding* a bulb, so the answer to "these four are the kitchen" was
  to remove them and add them again. The field sits beside the role picker
  on the map's selection bar, offers the zones you already have, and takes
  a new name.
- DOCS.md explains what a role is and what a zone is, because they are two
  different questions and only one of them changes how a light is driven.

### Changed

- **The Claude director is told what room it is designing for.** It used to
  get roles and x positions — no ids, so `select.ids` was in the schema and
  unusable; no names, so one lamp could not be told from another; no y,
  though four travel orders key on it; and no zones, though `select.zones`
  and `order: "zone"` both do. Every generated script selected by role,
  because role was the only thing it had. It now gets a row per light, the
  zones that exist, what each role is *for*, and the travel orders already
  worked out.
- The zones in use ride down with the map, derived on read rather than
  stored — a zone exists exactly as long as a light is in it.
- The effect builder no longer flattens a selection to ids. An effect that
  says "every candle" stays "every candle" until you tick a box; flattening
  it to the candles that exist today is wrong the moment a fifth is added.

## 0.10.1

Nothing played on an install that sets `media_dirs`.

### Fixed

- **BRight now works out what Home Assistant calls its media folder, instead
  of assuming.** Every file BRight plays is handed to Core as
  `media-source://media_source/<source>/<path>`, and `<source>` was written
  as `local` — which is Core's *default* name for its local media source and
  nothing more. An install that sets `media_dirs` in `configuration.yaml`
  renames it, and then every id BRight builds comes back `Unknown source
  directory`: no click track, no calibration, and so no music either. The
  name is discovered now — BRight writes the click track, then asks Core to
  resolve it under each media source Core reports until one answers, and
  remembers which. Core does not publish the path behind a source, so which
  one is our `/media` cannot be read, only tried.
- A media id that fails to resolve **drops the remembered name and goes
  looking again**, so editing `media_dirs` costs one failed play rather than
  a restart — and the Lab's playback test reports what it found. Naming the
  problem and then building the next id the same wrong way was a diagnosis
  that fixed nothing.
- The failure, when BRight genuinely cannot find a match, now names the media
  directories Core *does* have — the person has to be able to recognise
  their own `configuration.yaml` in the answer.

### Changed

- **The Claude director is told what room it is designing for.** It used to
  get roles and x positions (`lamp: 3 at x=[0.10, 0.50, 0.90]`) — no ids, so
  `select.ids` was in the schema and unusable; no names, so one lamp could
  not be told from another; no y, while half the travel orders key on it;
  and no zones, though `select.zones` and `order: "zone"` both need them.
  Every generated script selected by role because role was all it had. It
  now gets every light as a row — id, name, role, zone, x/y, and how it is
  driven — the zones that exist, and the travel orders **already worked
  out**, because sorting a dozen floats by hand is exactly what a language
  model does badly and confidently.

### The LIFX source id is this connection's, and it is unguessable

Two problems met in one field. The engine's socket is bound to every
interface — LIFX discovery is a broadcast and the replies come back to the
sender's own address, which is the whole reason this add-on runs
`host_network` — so anything on the LAN can send to it, and the only thing
separating a bulb's reply from a stranger's datagram is the source id in
the header. That id was `(pid & 0xFFFF) | 0x42420000`: a fixed prefix over
a container pid that is usually a small number. Guessing it bought a
forged `StateService`, which is a phantom device in the registry pointed
at whatever address the sender chose. It is 31 bits from `secrets` now.

Making it unpredictable exposed the second problem: the compiler baked the
id it was handed into every cue packet, and shows are *saved* — so a show
compiled in one process was replayed in the next still carrying the old
id. That was invisible only because a pid-derived id usually survived a
restart. The id is stamped at dispatch now (`packets.with_source`, in
`Engine.send`, the one place every outbound packet passes through), so a
compiled show is portable between runs and between installs, and the id
is free to be drawn fresh each time.

## 0.10.0

The show editor is a picture you can scrub, and editing it is the primary
way to change a show.

### Added

- **A visual show editor.** The Shows tab opens a show as what it is: the
  room on a floor plan, the whole song as a strip with one row per light,
  the scenes as blocks over it, and the effects as rows you press. A scrub
  bar under the picture moves the playhead; ▶ plays the show through at
  real speed without touching a bulb. Pressing a scene block jumps there.
- **Live preview of unsaved edits.** Every preview request carries the
  script currently being edited, so what you are looking at is the show as
  it stands, not the show as last saved. The compiler's own refusals — a
  flooded bulb, an impossible selection — arrive while you are still
  looking at the effect you changed, rather than several presses later at
  save time.
- **An effect dialog built from the catalog**, the same source the Effects
  tab builds its form from, so a new effect type reaches both by existing.
  It edits selection by light, by role and by room, because the automatic
  director selects by role for nearly everything it writes.
- `POST /api/show/{hash}/preview` (a window of frames, for scrubbing) and
  `POST /api/show/{hash}/outline` (the strip, plus the scenes, sections,
  moments and bar lines behind it). Neither writes anything.

### Changed

- **The Code view is a view, not the interface.** The show is still a file
  and still editable as text — it moved behind a `Code` disclosure, and the
  forms and the text are two renderings of one document: type in either and
  the other follows.
- An effect row now says what the effect actually owns. Rows read
  `candles · breathe · candle` where they used to read `all lights`, which
  was wrong for nearly every effect the director writes.
- `compiler.script_actions` is the single walk from a script to actions.
  `compile_show` renders those to packets and the preview simulates the
  same list — the same "one rendering, two consumers" contract effects have
  had, now at the scale of a show. Verified against the old compiler on a
  real generated show: 898 cues, byte-identical.
- The compiler's own defaults (`DEFAULT_ORDER`, `DEFAULT_ALIGN`) ship in
  the effect catalog, so the editor opens an effect at the value the
  compiler would have used. Opening one and pressing Apply leaves the show
  byte-identical, which the editor measure checks at three widths.

### Fixed

- The end-of-show switch-off is an ordinary action rather than a cue
  written straight to the timeline, so the preview shows a laser going out
  at the end of the show — it really does, and the picture used to leave it
  lit.

## 0.9.1

Installs by pulling a prebuilt image instead of building one on your box.

### Changed

- **BRight installs from the registry now.** `config.yaml` gained
  `image: ghcr.io/bruhautomation/{arch}-bright`, which is the second half of
  the two-step cutover 0.9.0 set up: the images were published first, made
  Public, and only now is anything told to pull them. Doing it in the other
  order points every install at a tag that does not exist, and the add-on
  stops installing entirely rather than merely installing slowly.

  What it changes for you: the Supervisor downloads a finished image instead
  of running the whole Dockerfile — the base image, `apk add ffmpeg numpy
  …`, and `pip install`. On a Raspberry Pi that was a long, SD-card-punishing
  build that could fail on any transient network hiccup, and it left every
  install subtly different depending on what each machine resolved that day.

  It does not change the add-on's behaviour, and it does not fix
  `'AddonManager.install' blocked from execution, no host internet
  connection` — that is the Supervisor refusing the install job before it
  reaches any of this, on its own connectivity check. See DOCS.md.

### Added

- A test that an add-on declaring `image:` is actually built and published
  under that name (`tests/test_config_validation.py`). The failure this
  guards against is silent in CI and total on a user's machine: nothing
  before now connected the key that redirects an install to the workflow
  matrix that has to produce what it points at.

## 0.9.0

The add-on's own name, spelled right — and the thing a light show is
actually made of, opened up: effects you build, watch, and edit.

### Changed
- **BRigt is BRight.** The name was misspelled from the first commit. This
  is a new slug, a new integration domain and a new `/data`, because Home
  Assistant identifies an add-on by its slug and there is no renaming an
  installed one: **remove BRigt, install BRight, and set the integration up
  again from its discovery card.** Music and calibration survive (they live
  under `/media` and are re-measured per speaker in a minute); analysis and
  compiled shows are regenerable build output and will rebuild on the next
  scan. On first start BRight removes the old add-on's deployed
  `custom_components/brigt`, which cannot work once BRigt is gone, and
  leaves everything else in `/config` alone.
- **The mark was redrawn, not retitled.** The lockup is the BRUH ligature,
  the family gable, and the app's own small caps — and those caps read
  `IGT`. They are `IGHT` now, drawn to the same rule and laid across the
  same span, so the roof still sits over its word.

### Added
- **An effect builder** (`director/effects.py`, the new Effects tab).
  Fifteen effect types — wash, fade, build, pulse, strobe, chase, sweep,
  breathe, sparkle, colour cycle, rainbow, theater chase, stab, blackout and
  aux — each with typed parameters, a fixture selection, a travel order and
  a beat alignment. **Everything an effect does not select is left exactly
  as the rest of the show left it**, which is the whole reason for building
  effects rather than scenes: most of the room is usually meant to stay
  still.
- **The map is what an effect travels through.** Order comes from the light
  map — left to right, out from the middle, reading-order through the zones,
  or a seeded shuffle that is the same every night. The automatic director
  reads it too: three or more moving lights get a chase, two get alternation,
  because a chase across two bulbs is a flicker.
- **A preview, drawn from the same render as the packets.** The room
  animated on the floor plan you placed the lights on, plus the whole effect
  as a strip — one row per light, time left to right — which is the view
  that says whether a chase actually chases. Both come from ONE render of
  the effect; a preview built from a second implementation of what an effect
  does is a preview of the second implementation. Underneath: the cue count
  and the busiest bulb's messages per second against the budget, before
  anything reaches a bulb. **Run it on the lights** does exactly that, with
  no music, and restores the room afterwards.
- **The show file, opened.** Every show is a script — scenes with palettes
  and effects, moments pinned to the drops — and the Shows tab now opens the
  whole thing as text. Edit and **Save & compile** and it goes through the
  same validator, compiler and per-bulb budget the director's own output
  does; a script that would flood a bulb is refused with the reason and the
  show you had is untouched. Every compile also mirrors the script to
  `/config/.bright/shows/<track>-<hash>.json` for the Home Assistant file
  editor, and **Reload from file** reads it back. Broken JSON is reported
  with the parser's own line number.
- **Every cue names the effect that made it.** `Show the cue list` prints
  when, which light, and which effect asked for it — the only thread from a
  packet in a two-thousand-cue timeline back to the line in the script a
  person wrote.
- **Saved effects and saved parties.** A preset keeps its *lights* as well as
  its settings, because "kitchen chase" is the chase and the three lights it
  runs across. A party keeps the speaker, the folder, the vibe, which lights
  may join in and what the room looks like afterwards — startable from the
  panel, from `bright.start_party`, or by voice.
- **An end scene.** Stopping restores every light to how it was, which is
  right when the show interrupted an evening and wrong at 1am. A party (or a
  `bright.stop_show` call) may name a Home Assistant scene to call instead. A
  scene that fails to run falls back to restoring, so the room never keeps
  the party colours.
- **Bulbs added one at a time.** The Light Map has a picker of every
  discovered bulb that is not on the map yet, with a role and a room chosen
  as it goes on. "Add discovered bulbs" is still there and is still the right
  button exactly once — six lamps dropped on the middle of the floor plan
  named after their serials is not a map.
- `bright.start_party` (a saved party by name, required, so a typo fails
  loudly instead of quietly playing the default folder), and `party`,
  `end_scene` and `shuffle` on `bright.party_mode`. The status sensor now
  carries `active`, `lights_busy`, `party`, `queue_left`, `cues_sent`/
  `cues_total` and the list of saved parties, so a dashboard can key on the
  add-on's own answer rather than on a state string.

### Fixed
- **The Stop button is gone when nothing is running.** All three of them —
  Party, Shows and the Lab's sync proof — used to sit there whatever the
  lights were doing, and a button that is always present is a button nobody
  trusts. They follow `active` in the conductor's own state now, and the
  line beside them says what is playing and how far through the queue it is.

### Internal
- The script language is version 2: scenes carry `effects`, and `moments`
  pin an effect to an instant. Version 1 scripts still compile — `motifs`
  and `features` are translated into their effect equivalents on the way in,
  because scripts are files people keep.
- One rendering, two consumers: every effect renders to *actions*, the
  compiler turns actions into packets and `simulate()` turns the same
  actions into preview frames. Adding an effect type is a catalog entry and
  one render function; it touches neither the compiler nor the UI, which
  builds its whole form from the catalog.
- `tests/manual/bright_demo_panel.py` boots the real panel against a seeded
  house, and `tests/manual/measure-effects.mjs` drives it in a browser —
  the preview is a canvas, and "the timeline painted" is not something a
  server can answer.

## 0.8.4

Why nothing plays, said out loud — plus folders you can pick, a light map
where a dot is a light rather than a circle, and documentation somebody
could actually set the add-on up from.

### Added
- **Test playback** (Calibrate tab). "Nothing plays" has half a dozen causes
  living in different machines, and `media_player.play_media` answers
  "accepted", never "playing": Core resolves the media, signs a path, puts a
  *host* in front of it and hands the result to a speaker that fetches it
  afterwards, on its own, over the network. This walks the chain — the file
  on disk, whether Core resolves the media id, what address it will hand the
  speaker, whether the player accepts media at all, whether the command was
  taken, and whether the player ever actually started — and names the step
  that broke with what to do about it.
- **The host step is the one that took research.** Chromecast, Google and
  Nest speakers resolve names through Google's public DNS rather than your
  router's, so an Internal URL of `http://homeassistant.local:8123` — which
  a great many installs have — is a name the speaker is told does not exist.
  Nothing plays, nothing errors. BRight reads Core's own configuration and
  says so, with the fix.
- **An HA WebSocket client** (`panel/ha_ws.py`), because media sources are
  WebSocket-only and `media_source/resolve_media` is the same call the cast
  integration makes before it hands a URL to a speaker. It also catches the
  case a hardcoded `local` cannot: an install that set `media_dirs` and
  renamed the local source out from under every media id BRight builds.
- **Browse and tick folders** in the Library tab. Everything under Home
  Assistant's media folder, openable, with the tracks in each; ticking one
  scans it, all the way down, with no restart and no YAML. Merged with the
  `additional_music_folders` option rather than competing with it.
- **Type the delay in** (Calibrate tab). A show refuses to start without a
  calibration profile, which is right — and it meant one speaker that would
  not play the click track took the whole add-on with it. A typed profile is
  stored as `manual`, so the record never claims to have been measured.

### Fixed
- **The Light Map's dots say which light they are.** A dot was a role glyph
  with the name in a `title` attribute — a hover tooltip, on the device most
  likely to be dragging lights around a floor plan, which has no hover. Every
  dot carries its name now; tapping one selects it, and the dot, its row in
  the list and a bar above the map all agree on which light that is. The
  selected light can be re-roled and removed from the map itself, instead of
  from a list that had no visible connection to the picture above it.
- A tap is no longer a one-pixel drag: a press that never travels selects and
  saves nothing, so tapping a light to see what it is cannot nudge it.
- A light at the very edge of the room is fully on the map. A 44px dot hangs
  half outside its own coordinate, so a light at x=0 drew half off the floor,
  clipped and hard to grab — which is exactly where people put lights.
- **Every text control is a 44px touch target.** The floor this panel claims
  was set inside one CSS block, so the role picker on each light — a bare
  `<select>` — rendered at the browser's default 19px.
- **A service call that could not do what you asked now fails with the
  reason.** `bright.party_mode` awaited the bridge and dropped what came back,
  so an automation with nothing analyzed got a green tick and a dark room
  while "no analyzed tracks in /media/music — run the Library tab first"
  was thrown away one line from the person who needed it.
- **The bridge relays the panel's sentence rather than its status code.**
  Same failure, one layer out: an automation got "panel answered HTTP 409".
- **A show that could not start says so** rather than reporting "Running:
  412 cues" over a dark room, and the lights are put back.
- **"You have no media players" and "I could not ask Home Assistant" are
  different sentences now.** The entity picker answered both with an empty
  list.
- The calibration wizard no longer says "move the phone closer" when the
  speaker never made a sound — the position poll ran through the same
  seconds and knows which of the two happened.
- A number off the wire that is not a number (`{"count": "lots"}`) is
  clamped rather than answered with a bare HTTP 500.
- The `/media` confinement is one implementation rather than two: the show
  route had its own copy of the string arithmetic.

- **A browse walks real directory entries.** Turning something typed into a
  directory to open is the exact shape a path traversal is written for, and
  checking the string and hoping is the answer everybody writes. Each
  component is matched against what the filesystem actually reports, so the
  path that comes out is built from directory entries rather than from the
  request — and a folder that is not there answers "no such folder" instead
  of listing nothing.
- **The playback check no longer turns a media id into a path.** It statted
  the file behind whatever media id it was handed; Home Assistant's own
  resolve step answers "is the file there" better than a stat does, and a
  media id is not always a local file. The one path it does stat is the
  click track, whose path is the add-on's own.

### Changed
- **The documentation is a rewrite.** DOCS.md now covers what you need,
  install, the order things want to happen in, every tab, every option with
  its default and what it changes, the services with their fields, a
  troubleshooting section built around *when nothing plays*, and where BRight
  keeps its files. BRight is in the repository README and SECURITY.md for the
  first time.
- `tests/manual/measure-lightmap.mjs` measures the map at four widths — names
  present, nothing hanging off the floor, selection agreeing in three places,
  every control a real target — and runs in CI beside the other four.

## 0.8.3

No behaviour change. Two code-scanning findings from 0.8.2, closed rather
than left open — an alert nobody intends to act on is what teaches people
to stop reading the list.

### Changed
- `reference.ensure`'s `except OSError: pass` says what it is passing on:
  no file, or nothing readable where one should be, both of which mean
  "write it" — the same answer as a wrong length. A folder that cannot be
  written still raises, from the write below, where the caller expects it.
- The playback test that awaited a deliberately doomed show asserts the
  refusal it was swallowing (`assertRaises`) instead of passing on it.

## 0.8.2

Casting the click track answered `HTTP 500` and played nothing — and music
could only ever live in one folder.

### Fixed
- **The calibration click track can be written again.** `/media` belongs to
  root on a Home Assistant install and BRight's panel runs as the `bright`
  user, so creating `/media/bright` raised a permission error the moment
  anyone pressed **Play clicks & listen**. aiohttp turned that into a bare
  `500 Internal Server Error` with no body, which is all the wizard could
  report — a number, about a folder it never named, for a file that was
  therefore never there to stream. run.sh creates the folder as root at
  startup and hands it to the panel.
- **A click track that still cannot be written says so in a sentence** that
  names the folder and what to do, instead of a traceback. So does a refusal
  from Home Assistant: it now quotes the media id it was asked to play,
  because Core answers an unresolvable media with *its own* HTTP 500, and
  that number arriving as our error message is what made a missing file look
  like a panel crash.
- **The click track is rendered once, not on every press.** It is half a
  million samples through a Python loop — 1.6s on a laptop and several times
  that on a Pi, paid inside the request every time — and the file is a pure
  function of the pattern, so a file that is already the right length is
  already the right file. A short one (a write cut off by a restart) is
  rewritten rather than played. Packing it through `array` instead of
  per-sample `struct.pack` cuts the render itself to a quarter, byte for
  identical byte.

- **A show that cannot start says so.** `start()` answers the request the
  moment the task exists — a show runs for minutes and a request cannot — so
  a play command the speaker refuses raised out of sight, and the panel went
  on reporting "Running: 412 cues" over a dark room. The only trace was
  asyncio's "Task exception was never retrieved" when the dead task was
  collected. The error now lands in the show state the panel polls and the
  HA sensor reads, and the lights are put back: the snapshot was taken
  before the play command, and restoring is the other half of an ending
  nobody watched.

### Added
- **`additional_music_folders`** — more folders to scan for music beside
  `music_folder`, listed one per line. Overlapping folders cost nothing: a
  track two folders both reach is listed and analyzed once, because tracks
  are identified by content rather than by path. Subfolders never needed an
  entry — each folder is scanned all the way down — and the Library tab now
  lists the folders it is scanning, saying which of them are missing.
- Every folder is confined to `/media`, and the docs say why rather than
  just that: a show plays its track by handing the media player a
  media-source link, which Home Assistant only serves for files under its
  media folder. A folder outside it would analyze perfectly and never play.

## 0.8.1

The add-on could not start on a machine where something else already had
port 8095 — and nothing about the failure said so in a sentence.

### Fixed
- **The panel no longer pins a host port.** `host_network: true` means the
  panel binds a *real* port on the machine, not one inside a container, so
  the 8095 written into config.yaml was a number some other service could
  already own. On a machine where one did, every boot ended the same way:
  `[Errno 98] address in use`, the panel dead, the container exited, the
  Supervisor restarting it, and the next attempt asking the same host for
  the same taken port — a refusal that could not change the next attempt.
  `ingress_port: 0` now asks the Supervisor to assign a free port, which is
  what Home Assistant documents for add-ons on the host network, and the
  panel reads the assigned port back from `/addons/self/info` at startup.
- **One port, resolved once** (`panel/panel_port.py`). run.sh logs and
  announces it, the panel binds it, and the HA bridge posts show commands to
  it — a second copy of that lookup is a bridge posting into nothing, so
  there is one, and run.sh exports the answer into `/data/.bright_env` where a
  `with-contenv` child can still read it.
- **A port that cannot be taken now ends in a sentence naming it**, not an
  aiohttp traceback underneath a log line that had already claimed the panel
  was listening on it. The bind is attempted *before* that line is written,
  and retried a few times first — the one holder worth waiting out is a
  previous panel that has not finished dying.

### Changed
- **No `watchdog:` URL** — the Supervisor's placeholder needs a port number
  written into config.yaml, and a watchdog still pinned to 8095 would poll
  whatever service actually holds 8095 and restart BRight on its behalf.
  run.sh polls `/api/health` on loopback instead, where it knows the real
  port: four consecutive misses, thirty seconds apart, and the panel is
  taken down so the Supervisor's restart-on-stop brings it back. A hung
  panel is still caught; nothing else is.
- **Nothing on the panel is public any more.** `/api/health` was reachable
  without Home Assistant because the Supervisor watchdog polled it from
  off-network. Its replacement runs inside the container, over loopback,
  which the LAN gate already trusts — so the exemption lost its only caller
  and went with it.

## 0.8.0

Party mode — the sentence the whole add-on was built for: "start party
mode", and the house takes it from there.

### Added
- **`bright.party_mode`, end to end**: every analyzed track in the folder
  (or a given one), shuffled, each played with its own show and its own
  clock anchor — playlist sync never depends on predicting a track
  boundary through an AirPlay buffer. While one track plays, the NEXT
  one's choreography compiles in the background (Claude tier when brAIn
  is there), so a designed show is ready the moment it's needed; a track
  whose compile fails simply plays its floor show. A failed track skips
  to the next — one bad file must not end the night. Optional `vibe`
  ("chill", "rave", "halloween") steers the Claude director.
- **Party tab**: pick a calibrated player, type a vibe, one button — plus
  live show state while it runs. Stop restores every light.
- An example automation in DOCS ("start party mode" as a conversation
  trigger) and "the order things want to happen in" — Lab → Calibrate →
  Library → Map → Shows → Party.

## 0.7.0

The Claude director — creative choreography per track, with the
algorithmic tier as the ever-present floor.

### Added
- **Claude-designed shows through brAIn.** BRight carries no Claude CLI
  and asks for no second login: when brAIn is installed on the same Home
  Assistant, its automation-task surface is already a signed-in Claude,
  so BRight hands it the track's digest — sections, drops, BPM, the
  fixture roster with roles and positions, and up to 60 synced lyric
  lines — plus the exact script schema, and gets choreography back.
  The model writes a *script* (scenes, motifs, lyric moments); the wire
  budget stays the compiler's, and every answer passes the same schema
  validator or that track falls back to the algorithmic tier, logged.
- `director_mode` now does what it says: `auto` uses Claude when brAIn is
  there and the floor otherwise (per track — one bad answer never blocks
  a playlist); `claude` is strict and fails with the reason instead of
  downgrading; `algorithmic` never calls anyone.
- Lyric-aware moments: the director is asked to pick up to four
  `lyric_moment` features at lines that deserve a visual answer.

### Fixed
- The light-map loader's silent fallback carries its explanation
  (CodeQL).

## 0.6.0

The director, first tier: a real choreographed show per track, compiled
from the light map.

### Added
- **Light Map tab**: drag each light where it lives (left↔right is what
  sweeps travel across), set its role — candle, downlight, lamp, strip,
  party, laser. Discovered bulbs import with one press and never overwrite
  a placement you've made; switch-driven lights (party light, laser) join
  as HA entities.
- **The algorithmic choreographer**: sections become scenes (palette from
  the track's own brightness, intensity from the section's energy tier),
  beats become on-bulb pulses, peaks earn sweeps across the room and the
  party lights, drops get a blackout-then-hit with the lasers — and it is
  deterministic: the show someone liked on Friday is the show they get on
  Saturday.
- **THE compiler** (one for every future tier): scripts become
  pre-serialized cue timelines — waveforms carry the beats (a pulsing
  scene is ~2 packets a minute per bulb), LIFX leads are half the probed
  RTT, aux leads are the Lab's measured service latency per entity, and
  the 20 msgs/s ceiling is enforced at compile time: a script that asks
  for more motion than the wire carries fails loudly, never at the party.
- **Role rules with taste**: candles cap at 45% and never strobe; lasers
  and party lights only fire for peaks and drops.
- **Shows tab**: compile per track, see tier/palette/cue stats, play on a
  calibrated speaker, stop-and-restore.
- The script schema validator that every future Claude-authored show must
  pass — anything malformed lands on the algorithmic floor per-track
  (or fails honestly in strict `director_mode: claude`).

## 0.5.0

The playback engine, proven with a metronome. Sync is demonstrated end to
end — calibrated speaker, anchored clock, cues on the wire — before any
choreography exists to blame or credit.

### Added
- **The show clock**: track time 0 = play command + the speaker's measured
  offset, on a monotonic clock. Drift corrections *slew* (max 8ms per
  second) and never step — a step is every light stuttering at once.
- **Drift correction**, gated three ways: only players the calibration
  wizard proved report a usable position, never on a single report, never
  inside a 60ms deadband, and a wildly implausible report is treated as a
  lie (paused player, stale attribute) rather than a drift.
- **The conductor**: one show at a time from a compiled cue list — sleeps
  to each cue's send moment (its `t` minus its own lead time), stamps a
  live sequence number into the pre-built packet, sends fire-and-forget
  (idempotent scene cues go twice, 30ms apart, to survive UDP loss).
  Snapshots every fixture before the show and restores it on stop or end.
- **The metronome show** (Lab → "Sync proof"): every discovered bulb
  pulses on the analyzed beat grid of a real track — one `SetWaveform`
  per 8 beats, so the network carries ~2 packets a minute per bulb while
  the bulb keeps the time. This is the moment to stand in the room and
  judge the whole chain.
- `bright.start_show` and `bright.stop_show` are now LIVE end to end (HA
  service → file bridge → panel → lights): `start_show` plays a track's
  show (the metronome until the director lands), `stop_show` stops and
  restores. `party_mode` still answers honestly that it needs the
  director.

## 0.4.0

The analyzer — everything the director will choreograph from, computed
once per track and cached, so a show compiles from answers instead of
listening on the fly.

### Added
- **Beat tracking** (pure numpy — no librosa/numba on musl): spectral-flux
  onset envelope, autocorrelation tempo with octave correction, an
  exhaustive phase/tempo grid fit, and each grid beat snapped onto the
  actual onset under it. The envelope is aligned to audio time at the
  source (spectral flux answers FRAME/HOP bins early — measured, exactly
  2 bins — and every consumer reads the corrected timeline). Verified
  against synthesized drum tracks: tempo within 3%, beats within 40ms.
- **Features**: energy + low/mid/high band envelopes on one shared 20Hz
  grid, and a whole-track brightness hint for palette selection.
- **Sections & drops**: novelty-based boundaries labelled by honest energy
  tier (intro/quiet/mid/peak/outro — not guessed verse/chorus names), and
  drop detection (a sharp sustained jump out of a quieter stretch, led by
  bass).
- **Synced lyrics** from LRCLIB (free, keyless) by artist/title/duration;
  absence is an answer, never an error — instrumentals choreograph from
  the music alone.
- **Library tab**: scan the music folder (content-hashed identity, so a
  renamed file keeps its analysis), analyze new tracks as a background job
  with live per-track progress, per-track summaries (BPM, sections,
  drops, lyrics).
- ffmpeg + mutagen in the image (decode anything, read tags).

### Security
- Entity ids and track hashes are validated at every API boundary before
  they ever shape a filename (CodeQL path-injection findings addressed
  with strict patterns plus containment checks, not best-effort
  sanitizing).

## 0.3.0

Speaker calibration — the number no API reports, measured instead of
guessed. AirPlay buffers roughly two seconds before sound comes out;
every show is anchored at "play command + this measurement".

### Added
- **Calibration reference track**: eight sharp clicks at deliberately
  irregular offsets (a regular train correlates at every multiple of its
  period — the uneven pattern lines up exactly one way), written
  deterministically to `/media/bright/calibration.wav`.
- **Phone-microphone wizard** on the Calibrate tab: the page syncs its
  clock to the add-on over a few pings, records raw PCM through WebAudio
  while the reference plays on the chosen media player, and uploads a WAV
  it builds itself (no codecs involved). The add-on cross-correlates the
  recording's onset envelope against the click pattern and stores the
  measured offset — with a z-score confidence gate, so a recording that
  didn't actually hear the clicks is refused rather than stored.
- **Tap-along fallback** for browsers that won't share a microphone over
  plain HTTP: tap on each click; the median tap error is the offset
  (reaction time rides along, and the stored run says which method made it).
- **Per-player profiles**: runs accumulate with median + spread, a
  fine-tune nudge rides on top of (never instead of) the measurement, and
  the same run checks whether the player reports a usable `media_position`
  — the drift corrector will only ever trust players that proved it here.
- A prominent **under-active-development notice** at the top of README
  and DOCS.

## 0.2.0

The Lab — real latency numbers from the real house, before anything is
built on top of them.

### Added
- **LIFX direct LAN control**, hand-serialized packets pinned byte-for-byte
  against the protocol documentation's own example, plus a discovery
  engine (broadcast `GetService`, then label/product/state per bulb).
- **RTT probe** per bulb: invisible `EchoRequest`s, p50/p95/loss — the
  numbers cue lead-times will be compiled from.
- **Sustained-rate ramp**: what each bulb actually sustains, found by
  stepping echo rates until loss appears (LIFX documents 20 msgs/s).
- **Waveform demo**: one `SetWaveform` packet makes a bulb pulse at a
  chosen BPM entirely on its own — the on-bulb effect mechanism the whole
  sync design rides on, made visible.
- **HA service-call latency probe**: toggles a chosen switch/light a few
  times (and puts it back), measuring call-to-state-change — how early an
  aux light's cues must be sent. Results persist into the Lab report.
- Per-device **rate governor** (token bucket at the documented ceiling)
  that every non-probe send goes through.
- A **Latency report** view assembling everything measured so far.

### Fixed
- CodeQL findings on the panel: the LAN gate's refusal log line now
  flattens line breaks with the same named `replace` chain the Minecraft
  panel uses, and the options reader's silent fallback carries its
  explanation.

## 0.1.0

The installable skeleton — the frame everything else bolts onto.

### Added
- The add-on itself: ingress panel on port 8095 (not 8099 — BRUH Minecraft
  already binds that host port, and both add-ons run `host_network: true`),
  Supervisor watchdog on `/api/health`, AppArmor profile, 6/6 security
  rating.
- `host_network: true` for direct LIFX LAN control (UDP 56700 broadcast
  discovery), with the panel gated to Supervisor networks and loopback —
  the LAN can see the port and may not drive it.
- Panel shell with the six tabs the product grows into: Lab, Light Map,
  Library, Shows, Calibrate, Party.
- Companion `bright` custom integration (deployed automatically): the
  `bright.party_mode`, `bright.start_show` and `bright.stop_show` services and
  a show-status sensor, over file IPC in `/config/.bright/`. The services
  answer honestly that this build does not run shows yet.
- Options: `music_folder`, `director_mode` (auto / algorithmic / claude),
  `enable_ha_integration`, `log_level`.
- The BRight brand set: the family's BR ligature under BRight's own roof — a
  straight-plane gable with two light-beam knockouts — over IGT light-tube
  caps.
