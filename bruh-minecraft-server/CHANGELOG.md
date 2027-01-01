# Changelog

All notable changes to the **BRUH Minecraft Server** add-on are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## 1.22.10

### Changed

- BRUH Sight is built with Gradle 9.9.4. The plugin itself is the same.

## 1.22.9

### Changed

- On the Properties tab, yes/no settings read On and Off. Game mode, difficulty and world type are named as on the Worlds tab (Creative, Normal, Large biomes). What is saved to `server.properties` is the same as before. (#3244)
- World type lists each kind of world once, instead of once per spelling. (#3244)

### Fixed

- A setting edited by hand to a value the Properties tab does not know is shown as it is written in the file. Before, it was shown as a different value. (#3244)

## 1.22.8

### Changed

- No longer marked experimental in the app store.

## 1.22.7

### Added

- Players: with the whitelist off, one button adds everyone who has played here and is not on the list, then turns it on. If a name cannot be added, the whitelist stays off and the panel says which. (#3107)
- Add-ons: every line an add-on wrote in the server's log can be opened and read, not only the first. (#3108)

### Changed

- Add-ons: the update card names each add-on with its old and new version, or the build it changes to, and says whether the server needs a restart. (#3111)
- Add-ons: when a plugin warns that it is the wrong build for your server, its row says so in one sentence, with a button to use the right one. (#3108)
- Add-ons: a plugin that could not save its records says so in plain words. For StellarProtect it names CoreProtect, which does the same job. (#3069)

### Fixed

- Dashboard: the companion's greetings are grouped by day, so nobody is shown beside a day they were not greeted. (#3109)
- Worlds: a world's summary no longer reads "Normal world". (#3110)

## 1.22.6

### Changed

- The version number sits beside BRUH Minecraft in the header, the same as in every BRUH app. The server's version and status are on the line under it.

## 1.22.5

### Added

- A "Started" sensor says when the server started and changes only when it restarts, so Home Assistant shows "3 hours ago" without writing a new value every few seconds. The old Uptime seconds sensor stays for installs that have it and is off on new ones. (#3035)

### Changed

- Backups taken before a companion build name the build and say which of that job's snapshots they are (for example "2 of 3"), and no two Restore buttons on the page read the same. (#3034)

### Fixed

- The memory warning no longer says the setting is more than fits when the server already runs at that size with memory to spare. Swap counts only while memory is actually moving through it, and memory is shown in GB on Status and Performance, Tune for my hardware included. (#3032)
- The bottom bar no longer shows a stray dot in the middle. (#3033)

## 1.22.4

### Fixed

- When the Geyser or Floodgate download site is down, the installed copy stays, and the log and Add-ons tab say whether tablets, phones and consoles can still join. (#2961)

## 1.22.3

### Changed

- The Dashboard now says how much memory the server holds on this machine, and no longer reads "healthy" while more memory is set than fits. (#2937)

### Fixed

- Players no longer shows an empty "Waiting for their next join", and Create in the new-world walkthrough appears only on its last step. (#2932)
- Every section that opens on Add-ons and Worlds now has the same arrow as the days on Backups, turning down when it is open. (#2933)
- A button whose label takes two lines now grows and keeps clear space above and below the words. (#2934)
- An add-on that only has another build of the version you already run is no longer called an update; its row says which build suits your server better, and its menu puts that build in. (#2935)
- When one of two plugins that do the same job has failed to save its records, the Add-ons notice says so and offers to turn that one off. (#2936)

## 1.22.2

### Fixed

- Dates on every BRUH Minecraft screen now read day then month, like "3 Oct", whatever language your browser uses, with the year when it is not this one. (#2881)
- BRUH Sight is listed as made by BRUH Minecraft and can no longer be turned off or removed by mistake, and a warning about missing chat appears once on the Dashboard. (#2883)

## 1.22.1

### Added

- Backups now hold plugin settings, scripts, characters and the build log beside the world, and Restore brings them back too. They can hold passwords you put in a plugin's settings. (#2742)
- The Add-ons list shows data packs turned off in the game, plugins with a lot of data, and what a plugin complained about in the server log. (#2732)
- A game mode, item, message or skin can wait for a player who is off: it is done once when they next join, and the Players tab can cancel it. (#2784)

### Changed

- Old snapshots now thin out: everything from two days, one a day for 30 days, then one a week. The first backup after updating removes many older ones, and the whole history stays recoverable for about a week. (#2730)
- The world's name on Properties is now plain text with a button to Worlds, where Rename is, so it can no longer open an empty world by mistake. (#2661)
- Featured worlds now starts with three short sentences, with the details behind a fold, so the first world is in view right away. (#2658)
- **A broadcast sent while the server is off now fails with the reason** instead of being skipped. An automation that sends one stops there unless that step has Continue on error on. (#2731)

### Fixed

- Tune for my hardware and the memory warning now go by what is free and in swap at the moment, and the warning updates while the server runs. (#2733)
- Paper servers now get a plugin's Paper build when it also has a Spigot one, and the reported server status and version are the real ones. (#2793)
- Geyser, Floodgate, ViaVersion and ViaBackwards each say when they were last checked for a newer build and what came of it. (#2659)
- A brief hiccup in the server's answers no longer adds a second join, repeats a greeting or cuts anybody's play time short. (#2741)
- World time, day and weather show again on the newest Minecraft versions, with or without players on, and keep the last known value with the reason when they cannot be read. (#2660)
- Many commands in a row no longer hold up everything else, and a command that finds nobody answers in about a second. (#2677)
- Questions now reach a player anywhere: with no room for pads, the choices open on their screen as pictures to pick from. (#2740)
- Restart, Stop, Backup and Save that the server does not take now fail in Home Assistant with the reason, instead of seeming to work. (#2731)
- On a first install, Home Assistant no longer logs that the BRUH Minecraft integration was not found. It is offered for setup after the restart. (#2797)

## 1.22.0

### Changed
- **Needs Home Assistant 2024.11 or newer.** The integration never loaded on older versions, though the app said it would.
- **The mcMMO and Spark switches say what to do instead.** They never installed anything: neither has a Bukkit build on Modrinth. For mcMMO, put the address of its jar in `plugins:`; Paper and Purpur have spark built in from Minecraft 1.21 on.
- **The EssentialsX switch no longer promises `/spawn`.** That command is in a plugin of its own, EssentialsX Spawn, which you can add on the Add-ons tab.
- **The wizards name the tabs that exist and say how a whitelist starts.** With the whitelist on, add the names on the Players tab before anyone joins, your own too. They told you to join first, which the whitelist refuses.

### Fixed
- **Stopping, updating or restarting the app no longer cuts the world's save short.** Java was killed about three seconds after the stop, in the middle of saving, so what was built since the last autosave could be lost and region files damaged. The app now saves and stops the server and waits up to 100 seconds for it. This also covers switching worlds and a restart of Home Assistant OS.
- **The panel's Restart applies what was changed on the Configuration tab**, such as `memory_mb` and the JVM options. It started the server with the options read when the app started. The world, the server type and the Minecraft version still need a restart of the app.
- **Restore puts the world back exactly as it was in the backup, or changes nothing and says why.** It copied the backup into the world while the server was still saving, so the server's last save could overwrite it; it left everything newer in place; and it answered that it had worked even when nothing had been copied. It now unpacks the backup first, waits for the server to stop, and swaps the folders. A restore that a power cut ends half way is put right at the next start.
- **Backups from before a world was renamed can be restored.** They restored nothing and were reported as restored.
- **A restore or a rename that does not go through brings the server back.** With `auto_restart_on_crash` off, the server had been stopped for it and stayed down.
- **Backups no longer stop for good after an interrupted one.** A lock file left behind by a stop or a power cut in the middle of a backup made every later one fail.
- **Two backups at the same time no longer break each other.** The second waits for the first, and a restore or rename waits for a running backup.
- **Backups on a slow disk wait for the world to be saved** (up to 40 seconds) before copying it, and an archive that was cut off half way is no longer listed as a backup.
- **Download on the Worlds tab holds the world.** For every world made by the wizard or Create new world it held a settings file and nothing else. It now saves the world first, takes the Nether and the End along, and says so when there is no world to download yet.
- **Import brings in the whole world.** From a zip with the Nether and the End as folders of their own, which is what Download makes, it kept one of the three and dropped the settings. A cut-off import no longer leaves half a world in the list.
- **World zips and resource packs over 16 MB can be uploaded in the sidebar**, up to the 2 GB the page promises. Home Assistant refused them, and the page stayed on Uploading.
- **A backslash in a property survives saving it again.** It was taken out.
- **A server name on two lines survives saving another setting.** Its second line was lost and turned into a stray setting.
- **Vanilla, Fabric and Forge servers show who is online, and teleport and the companion work on them.** Every one of those commands was sent in a form only Paper and its relatives know, so Home Assistant said the server was not reachable with nobody on.
- **Vanilla, Fabric and Forge worlds stay on their Minecraft version until you press Upgrade this world.** They were moved to a new version at the first start after it came out, without a backup, which cannot be undone. The button and the backup before it now exist for them too.
- **Forge is updated, and the version shown is the one that runs.** The installer ran once and never again, while the panel named the newest Forge.
- **Turning on EssentialsX Chat installs EssentialsX too.** Only the chat module was installed, and it does nothing on its own.
- **Popular plugins are brought up to date at every start, as their switches promise.** They stayed at the build of their first install, so ViaVersion could not let newer clients in. A jar from `plugins:` or the Add-ons tab, or one you turned off, is left as it is.
- **The `name` of an entry in `plugins:` is used.** The jar was always saved under the name at the end of its address, every named entry logged a failed install, and two addresses with the same ending overwrote each other.
- **The app's log says how many of the plugins in `plugins:` could not be installed.** That closing line never came, so only the single warnings further up showed it.
- **A Fabric world with Bedrock support on starts, and Bedrock players can join it.** The app installed the newest Geyser whatever the world's Minecraft version, without the Fabric API it needs and without Floodgate, so the server did not start or turned Bedrock players away. All three now come in the build for the world's version. If Geyser has none yet, the server starts without it and the log says so.
- **Switching Bedrock cross-play off turns it off.** Geyser and Floodgate stayed installed and Bedrock players could still join. They are now removed at the next start; a Geyser you added yourself is left alone.
- **The header's Restart applies the Bedrock options and `online-mode`.** Geyser's sign-in mode kept the old value until the whole app was restarted.
- **World backups give their disk space back.** Snapshots past `backup_keep_count` left the list, but their files stayed in the backup folder for ever, so it grew by whole region files every hour. What no snapshot uses is now removed once a day and the history is packed once a week. The first packing can take a while on a large world; it stops as soon as a backup is due or you ask for a restore, and goes on another day.
- **Restarting the app no longer skips backups.** The wait for the next backup began again at every start, so with a daily interval and a daily restart none was made.
- **Stop, Restart and the scheduled restart work when saving takes a while.** They gave up after 5 or 10 seconds, so on a busy server or a slow card nothing was stopped or restarted. A save now gets 40 seconds, and the server is stopped either way.
- **A Stop that did not work no longer ends the server at the next restart.** It left a note not to start again behind. The panel's Stop and Restart buttons, and a chat message that was not sent, now say so.
- **One long request from Home Assistant no longer blocks the rest.** While a backup, a map or an add-on install ran, every other action and button failed with "did not answer".
- **A request from last week no longer runs when the app starts.** A kick, a stop or a message sent while the app was off stayed in a folder and was carried out at the next start. What is older than five minutes is now dropped.
- **A full disk no longer cuts the app off from Home Assistant for good.** After one failed write every action answered "did not answer" until the app was restarted.
- **The Broadcast notify entity follows "Let automations chat in-game" and says when a message was not sent.** It posted in the chat with the option off, and a message that never arrived counted as sent. While the server is off the entity is now unavailable, and Home Assistant leaves it out.
- **Uptime is the server's own.** It counted from the start of the app, so after a crash or the nightly restart it still said days. It is empty while the server is off.
- **Visit on the device page opens the app.** It led to an error page.
- **Home Assistant's Backup, Restart, Stop and Save buttons fail when the server refused.** They showed success whatever the answer was.
- **Setting the weather, and everybody's game mode, works with EssentialsX installed.** Both did nothing and were reported as done. A plugin's error now makes the action fail.
- **A stopped app no longer shows old TPS, uptime, weather and companion values.** These sensors kept their last value for as long as the app was off.
- **Removing a resource pack asks first when another world uses it.** Packs are shared by all worlds, but the list said Not in use, and the other world then turned players away because its pack was gone.
- **A data pack that needs a resource pack can be added.** It was refused with a message that made no sense. The pack now comes along; when the world already offers another one, the page says which button switches.
- **A featured world is installed whole or not at all.** On a full disk it was reported as installed with parts of the map missing. The message now says that the disk is full, and a download that arrived damaged is fetched again the next time.
- **A featured world's resource pack downloads even when you installed it from away.** The world kept the address your browser used, such as a Nabu Casa one, and players could not get the pack. If a world has the wrong address already, select **Use in this world** on the pack again.
- **Switching back from a featured world starts your own world on its own version.** The server type, the old Minecraft version and the Bedrock option of the featured world stayed set, and your world did not start on them. They now go back to what they were, except one you changed yourself.
- **Turning the whitelist on or off keeps your other changes.** Properties saved but still waiting for a restart were thrown away.
- **The companion's Undo stays until every block is back.** An undo pressed while the server was restarting was marked done with nothing put back, and a change that failed half way had no Undo at all. The line now says how many blocks were not reached, and you can select Undo again.
- **The companion can build a large hall in one go.** A hollow box or cylinder was counted as if it were solid and refused with a wrong number of blocks.
- **The backup taken before a large companion change is marked as such and is kept.** It was filed as a scheduled one, so it had no label, could be folded away among the quiet hours, and could be removed after a while.
- **The setup and new-world wizards no longer leave a third of a phone's screen empty** above each step.
- **Spawn protection can be set to 0 in the setup and new-world wizards.** It was saved as 16, so players without op could not build near the spawn.
- **The index of the world's builds finishes after a restart.** When the panel restarted while it was still reading the world, everything it had queued was taken for read, so most of a large world stayed unknown to the companion. An index with such gaps is completed after this update.
- **A very large world no longer fills the machine's memory.** The panel kept what it knew of every part of the world in memory, which for a featured world came to half a gigabyte and more next to the game. It now keeps what is near and reads the rest from disk.

### Security
- **A downloaded world no longer has your server's RCON password in it.** The zip is made for sharing. If you have shared one, set a new `rcon_password` on the Configuration tab.
- **World snapshots no longer hold the RCON password.** The copy of the world's settings in `/config/minecraft-backups` had it. It is still in each world's `server.properties`, where Minecraft reads it.

## 1.21.8

### Security

- **The panel's console, settings and worlds answer only Home Assistant's sidebar.** Another app on the same machine could do that too; now it may at most look at the panel. Nothing changes for you: the sidebar, the actions, brAIn and players' resource packs work as before.

## 1.21.7

### Changed

- Backups begins with what Restore does (the world goes back to that time, and the world as it is now is saved first so later changes can be brought back), without the talk of git and folding, so the first day's snapshots sit higher on a phone (#2550).

### Fixed

- Every editable row in Properties says when its change takes effect: Game mode, Difficulty and Whitelist now say they apply straight away, and Save says "Saved ✓" only when the running server took the change (#2548).
- The Add-ons tab names the active world and its software ("Fun_world, on Paper 26.3") instead of "the active world on paper" (#2549).
- The companion's "What it did" says "asked by brAIn" for a change brAIn asked for, matching the server's feed; "on its own" is only for what nobody asked for (#2551).

## 1.21.6

### Changed

- When there is no room for the picture pads beside a child (a wall, water, a protected place), the companion puts them at the nearest safe spot within 10 blocks and shows the child the way in chat and with sparkles; the question card says where the pads went (#2433).
- The companion card's "What it did" and "What it said" say plainly what was built, changed or said, who asked or that it did it on its own, use the panel's short date and time, and no longer show "(done)" (#2436).

### Fixed

- Questions that could not be asked are one short line per child (with the reason) that opens to each question and its choices (#2434).
- Quick chat's box and Send button are greyed out while nobody is online and come back when someone joins (#2435).

## 1.21.5

### Changed

- The header labels its number as the add-on's ("Add-on 1.21.4 · changelog"), so it no longer reads as a second game version (#2359).
- Backups: a stretch of hours with nobody on is one row a day, the newest snapshot and the ones beside a visit included, and the sentence above the list says what is folded (#2360).

### Fixed

- Players: while the whitelist is off, the card and the confirm name the known players who are not on it and would be locked out by turning it on (#2358).
- Backups: a day or range with a recorded join is never described as "Nobody played"; with no snapshots it says who played and that their changes are not in the earlier snapshot, quiet rows never fold across a visit, and day headings name who played (#2361).

## 1.21.4

### Fixed

- Backups no longer lose whole quiet days: pruning keeps the last snapshot of every day, the list shows a plain line where days have no snapshot, and Last backup reads the newest snapshot rather than the last time the branch moved (#2277).
- Players: the buttons say Make operator and Remove operator, and one line says what an operator can do in the game (#2278).
- Add-ons on a phone: names no longer break mid-word, and every plugin, data pack and resource pack row shows whether it is on, as on a laptop (#2279).

## 1.21.3

### Changed

- The sidebar entry says Minecraft instead of BRUH Minecraft, like the other BRUH apps.

## 1.21.2

### Changed

- The app's page link in the Home Assistant app store and the integration's Documentation link now open its overview on bruhautomation.com (https://www.bruhautomation.com/bruh-minecraft/) instead of its folder on GitHub.

## 1.21.1

### Fixed

- On a phone, the active world's card keeps its name, settings and sizes in one full-width column, shows an Active badge instead of a faded Switch to, and spaces its buttons (#2166).
- Add-on rows (plugins, mods, data packs and resource packs) are at most two lines on a phone: Turn off or Turn on sits beside the name, and Remove is in the row's "…" menu (#2167).
- Player rows say Make op or Deop on one line, keep Kick and Ban apart in More with Ban in red, and while the whitelist is off the per-player Whitelist press waits in More (#2168).

## 1.21.0

### Added

- **`auto_restart_schedule` now restarts the server.** The option (and the first-run wizard's *Nightly restart at 4 AM*) was saved but nothing acted on it. A cron expression such as `0 4 * * *`, in Home Assistant's time zone, now warns players in chat a minute and ten seconds ahead, saves the world and restarts the server the way the panel's Restart does; a plain `04:00` also means daily. An expression it cannot read is logged and ignored.

### Changed

- **Turning off `announce_ha_events` now stops Home Assistant posting in chat.** The option did nothing; off, the `bruh_minecraft.say` service is refused with an error that says why, and the sensors and other services keep working.
- **The panel's Restart and the `restart_server` service bring the server back even with `auto_restart_on_crash` off.** That option governed every exit, so a Restart with it off stopped the add-on.
- **The Stop button and the `stop_server` service say what they do: the add-on stops too.** They said the add-on stays running; start the add-on again to bring the server back.

### Fixed

- **A restore no longer races the relaunch, and brings the server back.** The server could start again while the world was still being copied in, and with `auto_restart_on_crash` off a restore left the add-on stopped. The relaunch now waits for the restore to finish.
- **The first-run wizard has its nine steps again.** It counted the new-world wizard's five steps as its own, showed "Step 1 of 14" and walked through five extra pages.
- **The crash-restart limit is described as it works:** backoff from 10 seconds to 5 minutes and more than ten crashes in an hour gives up, not five in five minutes.

### Security

- **RCON listens only on `127.0.0.1` on Paper, Purpur and Folia.** With `host_network` it listened on every interface of the HA host while the docs said loopback; the add-on now sets Paper's `rcon.ip`. Vanilla, Fabric and Forge have no way to bind RCON to one address, so there it stays on the LAN behind its 32-character random password, and the docs now say so: never forward port 25575.

## 1.20.12

### Changed

- On a phone, an add-on's state, Turn off and Remove share one line under its name, with Turn off first and Remove set apart at the end (#2073).
- The companion's card leads with what it did, the questions and what it said; the add-a-place and ask-a-question forms and older history are folded until opened, and repeated greetings are one line (#2074).
- Protected places no longer end in "nothing is built here": the section says once that the companion never builds within them (#2075).

### Fixed

- A world's "Last played" is the last time a player was on it, from its player files, instead of the last autosave; a world nobody has joined says "Not played yet" (#2071).
- A question whose answer pads could not be placed reads "Not asked" with the reason, repeated failures fold into one line, and "no answer" is kept for a question a child could see (#2072).

## 1.20.11

### Fixed

- Snapshot pruning no longer resets the world's backup history to its first snapshot. It keeps the newest snapshots, every snapshot taken during or around play, and every snapshot taken by hand, before a restore or before a world change, whatever the backup repository's branch is called. Only quiet hours with nobody online are thinned, the history before each prune is kept until the next one, and a backup taken before a restore never prunes (#2002).

## 1.20.10

### Added

- Every enabled plugin, mod and data pack has Turn off beside Remove; a data pack turned off is set aside without being deleted and comes back with Turn on (#1980).
- Players says at the top whether the whitelist is on, with one button to turn it on or off (#1983).

### Changed

- Data packs say who made them and what they do (for example "Made by brAIn · runs arena and themed areas"); the add-on's own companion pack says why it stays; and Remove names what will stop working (#1979).
- Backups reaches back about seven weeks: hours with nobody on fold into one row a day, and snapshots taken during play, just before it and just after it are tagged, with who was on. Nothing in the history is deleted (#1981).

### Fixed

- Worlds shows the world's own size, the same figure as Backups, with the total including the server and its plugins under it (#1982).

## 1.20.9

### Added

- A plugin that clashes with another can be turned off and back on from Add-ons, without removing it; a turned-off plugin stays off across restarts (1812).
- Restoring a backup first saves the current world as a backup, and refuses to restore if that save fails (1813).

### Changed

- A plugin clash is one short notice at the top of Add-ons naming both plugins, with Turn off and Keep both; removing one is behind Other choices and still asks first. Plugins, Data packs and Resource packs fold and can be jumped to (1812).
- Every backup row shows its time, size and who was online (or says they were not recorded) with its own Restore, which names the time it goes back to (1813).
- Each player has Whitelist and Op buttons and a More menu for Kick and Ban, says what happened, and shows when the player was last on (1814).
- Every world card has the same buttons, with Delete in a menu that asks first, and shows when it was last played (1815).
- Quick chat fits on one line at phone width with Send beside it, and says when nobody is online (1816).

## 1.20.8

### Changed

- Add-ons: Remove is a full-size button at the end of each row, set apart from Enabled and Use in this world, and asks first, naming the add-on (1731).
- Backups: Restore asks first in the panel, naming the snapshot's time and saying that everything built since is lost and the server restarts; manual backups and backups taken before a world change are marked in the list (1732).

## 1.20.7

### Fixed

- BRUH Sight runs at most two console commands at once, on threads of their own, so a plugin's slow answer never stalls the live view the panel reads every second; a third command at the same moment goes over RCON instead, sent once (1701).

## 1.20.6

### Changed

- On a phone the tabs wrap onto two rows, so every tab shows at once and the open one is never cut off; the ‹ › arrows are gone (1633).
- Add-ons: each plugin, data pack and resource pack row has a small Remove text action, and only a conflict keeps the red Remove button, so it stands out; the list is shorter (1634).

### Fixed

- A console command answers with what was said to it, not whatever the console printed in the same seconds: on Paper and Purpur, BRUH Sight runs the command and hands back only its own replies, including a plugin's late answer (a skin set or a player's skin info), and a command that was sent is never sent twice. Without BRUH Sight, the console fallback leaves out chat, server announcements, joins, leaves and advancements (1677).

## 1.20.5

### Fixed

- Setting a player's skin answers from what SkinsRestorer saved for them, says plainly when SkinsRestorer is not installed, and a second skin or a status request no longer times out behind the first; other SkinsRestorer commands are waited for and say so when the plugin stayed silent (1591).
- A finished build's picture shows the buildings and the land around them, read from the running server and saved first, even for a large build just finished on Paper (1581).
- On a phone, the ‹ › tab arrows sit beside the tabs instead of over them, and the open tab is always fully in view (1559).
- On a phone, resource pack names in Add-ons show on one line instead of one letter per line (1558).

## 1.20.4

### Changed

- Backups: a folded run says "17 similar snapshots, latest 6:00 PM", every opened snapshot shows its time, and every Restore button names the time it restores to (1459).
- Dashboard: Status shows players online and, on Paper and Purpur with BRUH Sight, memory in use of what is allocated ("2.1 of 4 GB in use"); the duplicate Type row is gone, the header names the server once, and TPS is one line (1458).
- On a phone the header is one row with a Server menu (Backup, Update, Restart, Stop), the tabs are one row that scrolls inside itself with the open tab kept in view, and the footer is no longer pinned (1457).
- Add-ons: a conflicting pair gets one notice that names both and recommends which to remove, with Remove only on that one; rows are one line each; pending updates are one "Update N" action (1456).
- Properties: each setting has a plain name with its key under it, says when a change takes effect (after a restart, or only for a new world), and shows Save only once it is changed (1455).

## 1.20.3

### Changed

- Players: names sit on the left, each row says Online or Offline, a player on no list is tagged "Player" or "Not whitelisted", and a line explains that a name starting with "." is a Bedrock player (the add-by-name field says to include the dot) (1375).
- Backups: every snapshot row has one layout, and a folded run has a "Show N" button that lists each snapshot with its own Restore (1376).
- Worlds: the line under each world names what each value is ("Survival · Normal difficulty · Normal world"), and the buttons sit in an even grid with Delete set apart (1377).
- Add-ons: each add-on says "Up to date" or "Update to X available", and Update appears only when there is one; the check runs when you open the Add-ons pane (1378).

## 1.20.2

### Fixed

- WorldEdit and FastAsyncWorldEdit installed together are both marked on the Add-ons tab with a plain warning that they conflict and which one to remove. Nothing is removed for you, and the warning goes once one of them is gone (1291).
- Backups are grouped by day with older days folded, runs of identical hourly snapshots fold into one line, and the list says how many there are and the oldest date. Every snapshot can still be restored, and Restore asks first, naming the snapshot's time (1292).
- The tab bar wraps on a phone instead of scrolling sideways, and the header's Update button says what it updates ("Update Paper") (1293).
- The "update ready" note and the other warning text meet the contrast floor, and the note says what to press (1294, 1254).

## 1.20.1

### Fixed

- Add-on browser: a plugin, data pack or resource pack that was put on the server by hand can now be removed, from the panel and by brAIn (by the name the list shows). The Remove button only appears where it will work, and a file the browser installed is still removed with its dependency check (1222).

## 1.20.0

### Changed

- The panel follows the shared look every BRUH panel now uses: the page is one centred column, and the header, the tabs and the content start and end on the same edges at every width.
- Every section on Players, Add-ons, Backups and Worlds is a heading with its content in a card, 24 pixels apart, and the dashboard cards use the same heading size instead of small grey capitals.
- Buttons, text boxes and menus share one height and corner, text is one of four sizes, and the dashboard's big player count is the page's title size.
- On a phone the Worlds buttons (Switch, Rename, Download, Delete) stay together as one group, and each player's menu is the same width so the column lines up.

## 1.19.15

### Fixed

- Headings outside a card (on Players, Add-ons, Backups and Worlds) are sized and spaced like the rest of the panel instead of at the browser's large default.
- On the dashboard, the three status cards fill the row on a wide screen, with no empty columns beside them.

## 1.19.14

### Fixed

- brAIn's look at the world no longer sees an empty box when the server is busy: block reads keep their own back-off, the save they fall back on is waited for, and when the save does not finish the answer says so instead of reading an old save. An edit that removes a block now reports it and its undo puts it back. Looking a build up by name finds the builds brAIn has made and the places it knows (#1159).
- Players lists people who have actually played here, not names a server command looked up, so a row called "list" no longer appears (#1180).
- A Bedrock player's join is matched to the player list without its prefix, so a normal Bedrock join no longer raises the "feed may miss chat" notice; when it does show, it is one plain sentence in readable contrast (#1182).
- World rows share one layout with whole button labels, and Delete sits apart from Download (#1183).

## 1.19.13

### Fixed

- On a phone every tab fits or visibly scrolls: "Server Properties" is now "Properties" (#1110).
- Add-ons without their own picture show a small icon for their kind instead of a blank box, the status pill reads "Enabled" on a solid background, and Remove is a quieter outlined button (#1111).
- The dashboard's memory says what it is: "4 GB allocated" (#1112).
- "Tune for my hardware" has room above it and a line saying what it does: it suggests memory and view distance, and you confirm first (#1113).
- Backups taken within half an hour of each other fold into one line, each says whether the world changed and how many players were on, and the list says what Restore replaces (#1114).
- The Players tab lists only names the server knows, from its own player files and join log, so a word from a command reply such as "list" no longer appears as a player (#1115).

## 1.19.12

### Changed

- Players lists everyone who has joined, is whitelisted, is an operator or is banned, each with their roles and a menu offering only the changes that fit them. Making someone an operator, banning and kicking ask first. The by-name form starts on "Choose…", never on Op, and explains the "." in front of Bedrock names (#1036).
- Backups say what each snapshot is (scheduled, manual, or before a world change), and older snapshots fold under their day. Restore is a quieter button whose question names the time it goes back to and says newer changes are lost. Snapshots made before this release still read "Backup" (#1038).
- The header shows Update only when a newer server build is waiting, and Stop sits apart from Restart (#1040).

### Fixed

- The pack upload on Add-ons and the world import on Worlds are 44px buttons with 16px text, so a phone no longer zooms in on them (#1037).
- The "update available" badge is readable in light and dark, and says which version it updates to (#1039).

## 1.19.11

### Added

- Talk to the companion in parts when a request is longer than one chat message: start with "1 …", carry on with "2 …", "3 …", and say "end" to send it all as one request ("cancel" drops it). Each part is acknowledged quietly above your head, nothing is acted on before "end", an unfinished message is let go after five minutes, and an ordinary message that happens to start with a number ("10 creepers") is treated as usual (#982).

### Fixed

- Making maps (`render_maps`) works on Minecraft 26.1 and later, which keep a world's maps under `data/minecraft/maps/` with a new counter file; older worlds are unchanged (#981).
- Blue buttons, the status dot, the active-world marker and name, and the world-gen badge are readable in light and dark (#951).
- Players says "No one is online right now" instead of empty headers, and empty reply boxes are hidden (#950).
- Worlds opens on the world list, with the explanation folded under "How worlds work", and the tab row shows when there are more tabs (#949).
- Each backup is one compact row in local time with Restore inside the card (#948).
- Server Properties fits a phone, with full-size 16px fields (#947).

## 1.19.10

### Added

- Finished maps of your builds, straight into a player's inventory: the new `bruh_minecraft.render_maps` service draws filled maps from the saved world (the same colours and shading an explored map shows), at the scale you choose, for your named builds or an area, and gives them to an online player without anyone flying over it. Each map is named by its row and column (A1, A2, B1…) so they line up edge to edge in item frames, and the answer says how to hang them. At most 36 maps per call (#815).

### Fixed

- A companion job's progress bar no longer stays on screen after the job ends, whatever its last percent: a late progress update is dropped, a removal the server missed during a restart is retried, a bar with no update for three hours is removed, and a leftover bar saved in the world is cleared when someone next joins (#858).

## 1.19.9

### Removed

- Reverted 1.19.8 (#631), together with brAIn 5.1.28: a greeting goes back to its earlier handling of a lost summon answer. The house's check after the release found an earlier problem back, so the whole change is taken back until the cause is known (#817, #809).

## 1.19.8

### Fixed

- A companion greeting no longer fails with "The server did not answer." when one RCON answer is lost. The add-on now checks whether the companion appeared, and summons again only when the server says it is definitely not there, so a lost answer never makes a second companion. If it can't tell, it removes any half-made companion and says the server did not answer (#809).

## 1.19.7

### Added

- A command block can signal Home Assistant with no Skript: `say bruh:signal <name> [data]` fires the `bruh_minecraft_signal` event, so a button or lever in the world can drive real lights. Only an unrenamed command block can fire it (#777).
- A skin can be set or cleared and the result confirmed: the `set_skin` service and `skin set`/`skin clear` wait for SkinsRestorer's own answer, and a picture link is accepted (#760, #762).

### Fixed

- Looking and editing by coordinates work in the End and the Nether: the dimension is taken from the request, the job or the nearest player, and cancelling a job undoes its edits in its own dimension (#782, #779, #780, #781).
- Edits clear blocks with air, work far from any player by loading the chunks they need and releasing them after, and a cell that already holds the block no longer fails the whole edit; looks read a fresh save (#776).
- Block checks during a build no longer put "[Rcon] ok" in every player's chat (#761).
- An edit that flips a lever, button or other power source updates the redstone it drives (#778).

## 1.19.6

### Added

- A boss bar for a companion job, which Bedrock players see through Geyser: the job's title, its last step and how far it has got, shown to the player who asked and removed when the job ends (`companion_bar`). Only the companion's own bars can be changed (#671).

## 1.19.5

### Added

- brAIn can write a Skript script or a data pack function into the running world, load it without a restart and hear back any errors in it, then list or remove what it wrote (`write_script`, `remove_script`, `list_scripts`). A file it did not write is never touched (#667).

### Fixed

- A plugin command run through `rcon_command` or the panel's console (SkinsRestorer's `skin set`, for example) now answers with what the plugin printed, so success and failure can be told apart (#669).

## 1.19.4

### Changed

- The BRUH Sight plugin is built with Gradle 9.8.2 (checked: it builds the same plugin jar).

## 1.19.3

### Fixed

- The atlas searches names and signs across the whole world when given only a query (#647).
- `minecraft_status` names the running world (#650).
- The add-on keeps one RCON connection instead of opening one every 15 seconds, and command-block output is switched off once per world, so the server log is no longer flooded (#648).
- Edits that fail now say why: renamed blocks suggest the new id, a dropped answer is retried and explained, and shape errors show a valid example (#649).
- The atlas no longer reads a chunk it cannot understand as empty (#620).

## 1.19.2

### Changed

- **The companion goes to what it is building, however it builds it.** Before, only the companion's own undoable edits said where the work was. A build by any other route, such as the companion placing blocks itself or a fill command, left its allay hovering beside you. Now BRUH Sight reads the companion's own block commands as they reach the server. When the companion looks at a room before changing it, it goes there too.
- **No more corner of the screen.** While it is only thinking and has no work site yet, the allay floats in a slow circle around the player it works for, out in the world. It used to stay pinned to the top right of their view.
- **Everybody sees everybody's companion.** The thought bubble is no longer private, so the whole family can see what each companion is doing for whom, over its allay.

## 1.19.1

### Changed

- **The companion stays while it works, by what it is building.** While it thinks or works for someone, its allay is there: it hovers beside the build, slowly circling it and facing it, with the thought bubble over it. When it is only thinking, it stays beside the player. It leaves a few seconds after the work ends. Before, the allay came only for a short hello and then disappeared, so there was nothing for the thoughts to float over. Everyone can see the allay; the bubble is still only for the person it is working for.

### Fixed

- **The thought bubble shows reliably.** It is now shown to its player after it is in the world, not before.
- **When the bubble cannot show, the log says why.** If BRUH Sight is not answering (a server that is not Paper or Purpur, or a plugin that did not load), the add-on's log says so, at most every ten minutes.

## 1.19.0

### Added

- **BRUH Sight: the companion sees the live world.** A small plugin the add-on now builds and installs on Paper and Purpur servers. It answers the panel from the running server, over a private local connection, instead of from RCON polls and the saved world files. Where everybody is now updates every second instead of every five. Each player also shows the block and the creature under their crosshair, what they hold and carry, what is around them, and the blocks they just placed or broke. Looking at blocks, the undo snapshot of an edit and the spyglass all read the world as it is now, including builds the server has not saved yet. On vanilla, Fabric, Forge and Folia the panel reads the world the old way.
- **What the companion is thinking, shown where it is not in the way.** A new `companion_thought` service shows one step of the companion's work to the player it is working for. It appears in a small bubble only that player can see, floating over the companion's allay when the allay is near, and otherwise up and to the side. The bubble has one line for the current step and one for each job, with its progress. A finished line goes after a few seconds. A short "thinking" never shows at all, so a quick answer doesn't flash anything. Nothing goes in chat. Without BRUH Sight, steps of real work show on the action bar.
- **The companion's journal.** A new `give_journal` service gives a player a book named after the companion. Using it opens the companion's whole stream of thought: what it is doing now, every job, and its recent steps, newest first.

### Fixed

- **A saved chunk this panel cannot understand is said, not read as empty** (#620). Looking at blocks returned nothing everywhere, even beside builds. A chunk with no block sections where every known layout keeps them is now reported as unreadable, with what it holds, instead of all air. With BRUH Sight installed, blocks are read from the running server and the saved files are not needed.

## 1.18.1

### Fixed

- **A chat line the server cannot tie to a player no longer says its account is unchecked.** The event carries no verdict, and brAIn 4.1.2 gives such a line the game's own scope instead of an "untrusted" refusal.

## 1.18.0

### Added

- **The world atlas.** The add-on reads the saved world in the background and knows its buildings, the rooms inside them (floor, free floor space, doors, windows, light, furniture, the blocks they are made of, and a guess at what each room is), the roads between them, and names from signs and from what people tell it. It only re-reads the parts that changed. New services: `atlas` (what is near a player or a point, which building and room they are in, and a search by name), `room` (one room in full) and `label_place` ("this is Ben's room").
- **Shapes for building.** `companion_edit` takes `shapes`: tapering lines for trunks and branches, ellipsoids, seeded blobs for foliage and rock, cylinders and boxes, solid or hollow. They are written as fills rather than block by block, one edit can change up to 131,072 blocks, and all of it is undoable as before.
- **Jobs.** An edit can carry a `job`, and `undo_action` with that job undoes every edit made for it, newest first.
- **A progress line** (`companion_progress`) on a player's screen, above the hotbar.
- **Three-way choice pads**, each pad able to show an item as its picture; the answer says which one was picked and which were not.
- **The spyglass.** A small data pack (`bruh_companion`) is put in the world: using any spyglass points at something, and the add-on works out which block the player looked at and fires `bruh_minecraft_point` with the block, the building and the room. It works for Bedrock players too. `give_spyglass` hands a player a named spyglass unless they already have one.
- **Which way players face.** The world snapshot carries each player's `yaw` and `pitch` and the building and room they are in.

### Fixed

- **Looking at blocks and undoable edits work on Minecraft 26.1 and later** (#606, #607). Minecraft 26.1 moved every dimension's files to `world/dimensions/minecraft/…`, and the add-on still looked in the old place, so every area read as "not saved on disk yet", even at a player's feet after a save. Both layouts are read now, chunks saved with LZ4 compression are read too, and when an area really cannot be read the answer says why: no files for that dimension, not generated yet, or stored in a way that cannot be read.

## 1.17.9

### Added

- **A trusted edit (`bruh_minecraft.companion_edit`).** For a person the companion's caller trusts to ask for anything (brAIn's "Can ask for anything"): any block anywhere — placed, replaced, removed or filled in boxes, over what is there, inside or next to a build, in a protected place. Every block's state is saved before it changes (and the other half of a bed or door beside one), so Undo puts it all back. A change of 64 blocks or more is backed up first; if the backup fails the answer says so instead of refusing.
- **A look at the blocks (`bruh_minecraft.look_blocks`).** The blocks in a box around a player or a point (up to 32 × 16 × 32), with their states, read from the saved world, so a room's walls, doors and beds can be understood before it is changed.

### Changed

- **The companion's own building keeps its rules.** Its own builds still go only into empty space on natural ground, never in a protected place or next to a build; the trusted edit is the only way past them.

## 1.17.8

This release turns the add-on's own game companion into a plain set of game events and actions that brAIn (or your own automations) drives. With brAIn installed, the companion is now part of brAIn: it goes by the name you gave brAIn, answers in its words, and is set up in brAIn's ⚙ › Minecraft. Without brAIn, BRUH Minecraft is simply a server again, with no companion and nothing about one in the log.

### Added

- **Game events for Home Assistant.** Every chat line, join, leave, death, advancement and walk into a named place now fires an event (`bruh_minecraft_chat`, `_join`, `_leave`, `_death`, `_advancement`, `_place`), plus `bruh_minecraft_answer` when a choice pad is answered. Chat and join events say whether the server checks the account behind the name. There are no daily caps and nothing is filtered: every line arrives.
- **Companion actions anyone can call:** `companion_say` (words in chat under a name and colour you choose), `companion_appear` (the companion beside a player for a moment), `ask_choice` (the two-picture pads), `companion_build`, `undo_action`, `set_zone`, `set_companion` and `get_companion`. They are documented in DOCS, under "The companion contract".
- **The version and a changelog link in the panel's header**, at every screen size. It opens these notes in the panel, newest first, and says "Updated since you last looked" after an update until you open them.
- **A warning when the feed goes deaf.** If players are on but the server's log is not showing their joins (for example a script changed the join messages), the Dashboard says so at the top, and the World feed sensor carries `listening: false` with the reason.

### Changed

- **The companion belongs to brAIn.** The family list, bedtime, daily limits, the model, what it remembers and when it says hello are all brAIn's now. The panel's card is called after brAIn's name for its assistant, shows everything the companion did with Undo, and keeps the protected places and the choice-pad question. Without brAIn the card is replaced by one line: "Install brAIn to have a companion play in the world."
- **Chat with nicknames and ranks is read.** Lines like `[Not Secure] Dad: hi`, `[Admin] ~Dad » hi` and `System chat: …` are understood, and a nickname is matched back to the player. Someone who joins without the usual join line still shows up in the feed.
- **The World time and World day sensors read newer servers.** The time is read from the newer replies (Paper 26.x), from the plain command when the namespaced one is refused, and from the world's save as a last resort.
- **Geyser's settings go into Geyser's own config file** (`java.auth-type` and `advanced.bedrock.mtu` on Geyser 2.9 and later, the older keys on older files), so the Bedrock sign-in mode and MTU you chose take effect.
- **Sensors renamed:** "Vesper" is now **Companion** and "Vesper building" is now **Building**. Update any dashboard or automation that used the old entities.

### Removed

- **Breaking: the old companion services are gone**, with no aliases: `get_vesper`, `vesper_engine`, `set_family`, `vesper_ask`, `vesper_undo`, `vesper_say` and `vesper_build`. Use `get_companion`, brAIn's ⚙ › Minecraft, brAIn's family list, `ask_choice`, `undo_action`, `companion_say` and `companion_build`.
- **The `bruh_minecraft_moment` event is gone.** Listen for the game events above instead. An automation that answered it (sending chat to a conversation agent) is no longer needed with brAIn 4.0.29.
- **The fixed 40-a-day event limit and the one-question-per-session limit are gone**, with the rest of the add-on's own decisions.

### Fixed

- **Geyser no longer warns** "Environment variable GEYSER_AUTH_TYPE (or GEYSER_MTU) does not match any config option" on every start.
- **A chat format or join message changed by a server script no longer leaves the companion deaf.**
- **The Stop button and the green "healthy" and TPS figures are easier to read** (contrast now at least 4.5:1 in both themes).

### Security

- **Everything the add-on does in the world is still held in code, whoever asks:** only its own allay, quiet chimes to one player, its own entities removed, blocks only into empty space on natural ground and never in a protected place or next to a build, a backup before anything large, and Undo for every action. Entities left by the old companion are cleared out of the world.

## 1.17.7

### Changed

- **The companion card is a setup you can follow.**
  - At the top, one line says what the companion is doing and why it is waiting: switched off, nobody on the family list, bedtime, or today's limit reached.
  - **Family:** add people by name, choose Child or Grown-up, and type their in-game names, or tap a player who has been in the game to add them.
  - **Bedtime:** pick a switch from a list and choose whether bedtime is when it is on or off.
  - **Daily limit:** shows how much of today's limit is used.
  - **Protected places:** add one from where someone is standing.
  - **Ask a question:** choose who to ask and the two answers, each with a picture.
  - Every field is labelled, and every save says whether it worked.

## 1.17.6

### Added

- **A companion in the game.** A companion can now play in the world with the family. It is off until you switch it on in the panel's card (or with a service), and it is set per world.
  - **A greeting.** When a child on the family list joins, the companion appears beside them as a named allay, chimes, sparkles and waves, then goes after a little while.
  - **Questions without reading.** brAIn or a parent can ask a child a yes-or-no question. Two coloured pads with a picture behind each appear beside them; standing on one for two seconds is the answer, confirmed with a chime and sparkles, and it is remembered for that child.
  - **The family list.** Each player name, including Bedrock names with a leading dot, is mapped to a person and marked as a child, a reader or a guest. Named places can be protected so nothing is built there.
  - **Moments.** Joining, standing still for a while, dying, an advancement, returning to a favourite place, a parent saying the companion's name in chat and an answer each fire a `bruh_minecraft_moment` event for automations and brAIn.
  - **A sensor** says what the companion is doing, and new services ask a question, undo an action, set the family and places, switch the companion on or off, and rename the world.
- **Rename the running world from brAIn or a service.** "Our World" becomes the folder `Our_World`, with "Our World" as the name in the server list.

### Security

- **The companion's limits are enforced in code**:
  - It only ever summons its own allay and only plays gentle sounds, quietly, to one player.
  - It never places a block over anything, never builds in a protected place or next to a build, and backs up the world before anything large.
  - Every action it takes is logged and can be undone from the panel; an undo leaves anything a child has changed since.
  - A child is never told about another child.
  - It does nothing while nobody is online, stops with a goodnight when a bedtime switch you choose turns on, and has a daily limit.

## 1.17.5

### Added

- **What is going on in the world.** New sensors for the world's time of day, day count and weather, a feed of joins, leaves, deaths, advancements, chat and builds, and when the world was last saved and backed up. Players online now lists, per player, the dimension, where they are (near a named place, or rough coordinates), game mode, health and food. A daily journal of who played and for how long is kept with the world.
- **The build log.** A list of what the companion is building: the current job with its part and progress, the queue, and finished builds with a top-down picture of each one, drawn from the world's own files when a build is marked done. The new services `get_world`, `list_builds`, `save_build` and `delete_build` read and write it. Build pictures are saved under `/local/minecraft`, which Home Assistant serves without a login.
- **A Minecraft world card for the Morph dashboard** (`custom:morph-minecraft-world`): the clock, day and weather, who is on and where, what is being built and has been built, the feed, and when the world was last saved. It is installed automatically when the dashboard is present; an existing hand-made card keeps its type until it is switched.

### Fixed

- **Players online and Online read the server as down once the add-on has stopped**, instead of repeating the last figures it wrote.

## 1.17.4

### Added

- **Rename a world.** The panel's world list has Rename: it moves the world, its level folder and name, its backups and the active-world setting together, and restarts the server if it was the one running. A name that is unsafe or already taken is refused.
- **A warning when the server's memory would starve the host.** At start the add-on compares the memory setting with the machine's memory and, when less than about 2 GB would be left for everything else, says so in the log and on the panel with a suggested value. The setting itself is not changed.

### Fixed

- **Backups contain the world again.** The image was missing the copy tool backups use, so a backup saved only the server's settings and still said it had finished. It is installed now, every copy step is checked, a backup that could not copy the world says so (to the panel and to brAIn), and the add-on checks the tool at start (#570).
- **A failed update check no longer stops the add-on.** With the version set to latest, a failed check or download now logs a warning and starts the server that is already installed; it tries again at the next start. Only a missing server is fatal (#575).
- **A server killed from outside comes back.** When the system ends the server (most often because the host ran out of memory) and restart-on-crash is on, it is started again after a short, growing wait, with a limit per hour; the log says what happened. The Online sensor now turns off while the server is down (#585).

## 1.17.3

### Changed

- **The add-on says when Home Assistant needs a restart, and only then.** It compares the integration code Home Assistant loaded with what was just installed and says so in its log only when they differ. The first update with this change still asks once.

## 1.17.2

### Changed

- BRUH Minecraft is marked **experimental** in the add-on store. Nothing about how it works changed; the label says it is still settling.

## 1.17.1

### Fixed

- Restarting and stopping the server from brAIn now works: both services answer, as every other action here does.
- A command the server refuses ("Unknown item", "No player was found", a command it cannot parse) is now an error carrying the server's own sentence. It used to come back as a success with the refusal as its reply.
- `get_status` says whether the server answered, so a server that is down is not read as one with nobody on it.

## 1.17.0

### Changed

- **One screen for everything in the world.** The Plugins and Resource Packs
  tabs are gone; the **Add-ons** tab lists every plugin, data pack, server mod
  and resource pack the active world has — whether it came from the browser,
  by hand, by link or from the `plugins:` option. A plugin added outside the
  browser shows the name and version its own `plugin.yml` declares. Resource
  packs that used to sit in a separate tab are listed here, with **Use in this
  world** for one the world does not offer yet.
- **It says whether you need to restart.** Every row reads *Working*, *Restart
  the server to turn it on*, *Turns on when the server starts* or *Not in use*,
  and when anything is waiting a banner names it (*Added VeinMiner, removed
  Chairs*) with a **Restart now** button. A newly added card says the same
  thing instead of a bare "Added". The list refreshes itself while the tab is
  open, so it changes back to *Working* once the restart is done.
- **One search.** The browser searches plugins, data packs, server mods and
  resource packs together (one result from each kind in turn), with chips to
  narrow it to one kind. A plugin link and a resource-pack upload are under
  **Add your own file or link** on the same tab.

### Added

- **Server software**, on the Add-ons tab: the server (Paper, Purpur, …) with
  its Minecraft version and build, whether a newer build or Minecraft version is
  out, and Geyser, Floodgate, ViaVersion and ViaBackwards with their versions.
  **Update everything now** restarts the add-on, which is when those download
  their newest builds. **Upgrade this world to 26.2** takes a backup first,
  then moves the world to the newer Minecraft.

### Fixed

- **`LATEST` was stuck on Minecraft 1.21.11.** Minecraft numbers its releases
  26.1, 26.2 … since 2026, and the version picker only accepted `1.x`, so a
  server on `LATEST` stayed four releases behind and Paper warned about it on
  every boot. Year-based versions count now, and for Paper and Folia `LATEST`
  means the newest version that has a *stable* build (26.3 has only betas).
  **An existing world is not moved on its own**: it keeps its version (and keeps
  getting newer builds of it) until you press **Upgrade this world**, because
  the upgrade rewrites the world and cannot be undone. A new world starts on
  the newest stable version.
- Applying a resource pack from the panel used the address the panel was
  opened through, which through Home Assistant's ingress is an internal
  address no player's game can reach. It uses the server's LAN address now,
  as the browser's own installs already did.

## 1.16.1

### Fixed

- **"VeinMiner is a mod, not a datapack."** The add-on browser refused to install
  most of what it had just offered. Modrinth's search knows a project is a data
  pack or a plugin, but its project record reports a single type — and that type
  is `mod` for every plugin and for anything published as a mod *and* a data pack
  (VeinMiner ships as all three). The install read that one field, so it refused
  VeinMiner as a data pack and every plugin as a plugin. It now reads what a
  project is actually published for (its loaders), and VeinMiner installs as a
  data pack, or as a plugin on Paper.

### Added

- **Add several at once.** Every result card has a **Select** button; pick as many
  as you like across searches and kinds, then press **Add all to world** in the
  tray at the bottom. They install in one go, one after another, and you get one
  answer: what was added, anything that could not be (the rest still go in), and
  a single reload or restart note instead of one per add-on. Up to 25 at a time.

## 1.16.0

### Added

- **An add-on browser** (the new **Add-ons** tab). Search Modrinth for plugins,
  data packs, server-side mods and resource packs this server can actually run —
  the server type and Minecraft version decide what is offered — and add one to
  the active world with one press. Everything it offers runs on the server, so
  **every player gets it, iPads and consoles through Geyser included, with
  nothing to install on a device** — the closest a Java server gets to Realms
  add-ons (a Realms add-on is a Bedrock behavior pack, which no Java server can
  run). Each card says what the iPad will see; resource packs are offered to Java
  players on join and pushed to Bedrock players as a converted copy (flat
  textures only). Required dependencies come with what you pick and are recorded
  as such, a download must come from Modrinth's CDN and match the SHA-512 it
  published, data packs reload live, and the list is per world.
- **Services that say what happened.** `rcon_command`, `say`, `give`, the weather,
  time and every player action now return the server's reply as response data,
  and a refusal or an add-on that did not answer is an error with the add-on's
  sentence rather than a green tick. New: `teleport` (to a player or to x/y/z,
  relative coordinates included), `set_gamemode`, `pardon_player`, `get_status`
  (who is online right now), and `list_addons`/`search_addons`/`install_addon`/
  `remove_addon` for the browser. brAIn uses all of them — "teleport Emma to Dad"
  works from a brAIn voice assistant.

### Fixed

- The integration's shipped translation (`translations/en.json`) had drifted
  from `strings.json` to the point of carrying no entity or service names at
  all, so Home Assistant showed raw keys. It is the strings file now, and a test
  holds them together.
- A player name with a newline in it can no longer reach the console as a second
  command, and `give` sends one item id rather than whatever followed a space.
- Applying a resource pack wrote `server.properties` through a fixed scratch
  name, which two writers can collide on; it uses a unique one now.

## 1.15.3

### Changed

- **The add-on installs from a prebuilt image instead of building on your
  machine.** `config.yaml` now carries an `image:` key pointing at
  `ghcr.io/bruhautomation/{arch}-bruh-minecraft-server`, published for both
  architectures by CI. Installs and updates become a download rather than a
  container build, which on a Raspberry Pi is the difference between minutes
  of SD-card writes and a pull. No action needed.

## 1.15.2

### Security

- **The LAN-refusal log line took a percent-decoded request path.** aiohttp
  hands `request.path` over already decoded, so `%0a` in a URL arrived as a real
  newline and anything on the LAN could write its own lines into the add-on log
  — under a message about being refused. The method, path and peer are flattened
  to one line and capped before they are formatted in.
- **Path containment is now proved where the path is built.** World names, pack
  names and backup refs were already behind anchored allowlists that cannot
  express a separator, so nothing was reachable. `_under()` makes containment a
  property of the path being used rather than of a pattern four hundred lines
  away — worth having in a panel that runs with `host_network: true` and hands
  out world delete, restore and upload.
- **The restore-ref pattern is bounded.** `world-[\w-]+\.tar\.gz` on a URL
  segment a caller picks is an unbounded run of word characters in front of a
  literal suffix, which is what makes a failed match cost more than the string
  is long. No archive this writes comes near 64 characters.

### Changed

- Every deliberately silent exception handler now says what is lost when the
  exception is ignored.

## 1.15.1

### Fixed

- **The integration page showed no logo.** Home Assistant had no artwork for the
  `bruh_minecraft` domain and fell back to printing the raw domain beside the
  name. The artwork was staged for a submission to home-assistant/brands that
  can no longer be made — since Home Assistant 2026.3.0 that repository closes
  any pull request adding a new custom integration automatically.

  The integration now ships a `brand/` folder beside its manifest, which Home
  Assistant serves itself and prefers over the CDN. The icon and wide lockup
  appear with nothing to submit and nobody to wait for.

## 1.15.0

### The management panel answered your whole network

This add-on sets `host_network: true` so Bedrock clients can discover the
server on the LAN, and the panel binds `0.0.0.0:8099`. Together that put the
management API on your network with nothing in front of it. Ingress is a
proxy, not a gate: it authenticates the people who arrive through Home
Assistant and has no say over anyone who types the IP.

So `http://homeassistant.local:8099` reached, without any login,
`POST /api/command` (arbitrary RCON — `/op`, `/ban`, `/stop`), world delete,
backup restore, plugin install and the server.properties editor. This is the
exposure Home Assistant documented in
[GHSA-gh5m-4m97-c95h](https://github.com/home-assistant/core/security/advisories/GHSA-gh5m-4m97-c95h).

The panel now refuses any request that did not arrive through the
Supervisor, judged by the connection's own peer address — not by
`X-Forwarded-For`, which a direct caller sets themselves. Two paths stay
public because they have to be: `/pack/{name}`, which Minecraft clients
fetch the resource pack from, and `/api/health`, which reports liveness and
nothing else. Refusals are logged, so "the panel does nothing when I open it
by IP" has an answer in the add-on log.

**Nothing changes if you open the panel from Home Assistant**, which is how
the sidebar, the Worlds tab and every button already work.

### AppArmor is on

`apparmor: false` was set in `config.yaml`, which disabled the Supervisor's
sandbox and cost a point of security rating. It matters more here than on
most add-ons: this one loads third-party plugin jars that run with the
server's full authority. The profile that replaced it lets the JVM do JVM
things — fork and exec, executable memory for the JIT, the four game ports —
and denies the host-escape set: mounting, kernel modules, raw sockets,
kernel tunables, the Docker socket. **The add-on now rates 6/6 in the
store.**

### Added

- **Every option has a name and an explanation in the UI.** All ~50 of them
  were documented in `config.yaml` comments and none of it reached the
  configuration page, which showed raw keys like `geyser_mtu` with no
  description. `translations/en.yaml` moves that writing to where it is read.
- **A watchdog** on the new `/api/health`, so a hung panel restarts instead
  of sitting there reading as "started".
- A minimum `homeassistant` version, declared rather than assumed.

### Changed

- The generated RCON password and the console log are excluded from Home
  Assistant backups. Your worlds and world backups are still included —
  those are the point of backing this add-on up.

## 1.14.6

### Changed

- **The roof is blocky now too.** The mark had `MC` on a 16u block grid sitting
  under the parent's smooth gable — two drawings in one lockup. The roof is
  stepped onto the same grid, keeping the apex, the 45° slopes and the knockout
  window, so the whole mark is built to one rule. brAIn keeps the smooth roof;
  a test now fails if either app is caught wearing the other's.

## 1.14.5

### Changed

- **A real BRUH mark, at last.** The add-on's icon, its panel favicon and its
  panel header were a gradient plate with an isometric cube on it — no `BR`
  ligature, no gable, not even the brand palette. It now carries the same lockup
  as brAIn and the parent logo, with `MC` set on a 16u block grid as the thing
  that tells the two apps apart. The header's pickaxe emoji on a green gradient
  square goes with it.
- **The full set of store artwork.** `logo.png` is rendered at the right ratio
  instead of being a stretched leftover, and the home-assistant/brands submission
  gains the `icon@2x`, `logo` and `logo@2x` files it never had.

## 1.14.4

### Fixed

- **Plugin auto-install is now version-aware.** The Modrinth resolver
  picked the newest Paper-family build regardless of the server's
  Minecraft version, so e.g. a 1.20.1 server got WorldEdit built for
  1.21.4 — which Paper refuses to load ("Unsupported API version") on
  every boot. Resolution now filters by the installed server version
  (from `.server-meta.json`), prefers release-channel builds over
  alpha/beta, and skips with a clear warning when a plugin has no build
  for your server version instead of installing a jar that can't load.
- **`install_essentialsx_chat` works again.** The resolver looked up the
  Modrinth slug `essentialsxchat`, which does not exist (HTTP 404 on
  every boot). The correct slug is `essentialsx-chat-module`.
- **Plugins built for a newer Minecraft are quarantined.** The boot-time
  plugin cleanup now also moves jars whose `api-version` targets a newer
  MC than the server runs into `plugins/.quarantine/` — they can never
  load, and the quarantine manifest tells you to install a build for
  your server version (or upgrade the server) instead of Paper printing
  a stack trace every start. Restore by moving the jar back, as with
  duplicate quarantines. Disabled together with
  `auto_quarantine_duplicates: false`.
- **Console log noise cut sharply.** The stats collector now polls with
  `minecraft:list` instead of `/list`, so Essentials no longer logs
  "Rcon issued server command" every 15 seconds into console.log; and
  the server brand (`/version`) is fetched once per server run instead
  of every poll — each `/version` made Paper re-run its update check,
  which now dumps a `FileNotFoundException` stack trace every few
  minutes for MC versions the retired `api.papermc.io` v2 API no longer
  serves.

## 1.14.3

- **Sidebar naming**: the ingress panel is now titled "BRUH Minecraft"
  (was "Minecraft") to match the BRUH family branding.

## 1.14.2

- Renamed the add-on to **BRUH Minecraft** as part of the unified BRUH Apps branding;
  new "Solid Blocks" icon, logo, and panel favicon from the BRUH Automation brand
  system. No functional changes.

## 1.14.1

Compatibility with the latest Home Assistant (Supervisor 2026.04+).

### Fixed

- **The add-on can be built and updated again on current Home Assistant.**
  Supervisor 2026.04.0 retired the legacy add-on builder: `build.yaml` is
  ignored and the `BUILD_FROM` build argument is no longer passed, so the
  Dockerfile's `FROM ${BUILD_FROM}` resolved to an empty base image and the
  build failed before it started. The Dockerfile now carries its own default
  (`ARG BUILD_FROM=ghcr.io/home-assistant/base:3.24`, the official
  multi-arch base); older Supervisors keep overriding it per-architecture
  through `build.yaml`. The startup banner's version fallback already
  covered `ADDON_VERSION` no longer arriving from build.yaml args.

### Changed

- **Base image: Alpine 3.19 → 3.24.** Java still comes bundled from Eclipse
  Temurin, so the server runtime is unchanged.
- **The volume map uses the current `homeassistant_config` type** instead of
  the legacy `config` alias (dropped from the Supervisor docs), with an
  explicit `path: /config` so worlds, backups, and the panel keep their
  long-standing mount point. Requires Supervisor 2023.09 or newer.

## 1.14.0

Featured worlds — one-click, fully server-side installs of big community
worlds, starting with **Drehmal: APOTHEOSIS**.

### Added: Featured worlds (Drehmal: APOTHEOSIS)

The Worlds tab now has a **Featured worlds** section. Click **Install** and
the add-on downloads a complete community world (the save plus its bundled
datapacks) straight onto the server and stages it as a new switchable world —
your current world is untouched until you **Switch** to it. Switching pins the
server to the software + Minecraft version the world needs (Drehmal needs
**Paper 1.20.1**) and turns Bedrock support on automatically.

Because the world and its datapacks live entirely **server-side**, anyone can
join and explore with **zero local installs** — including **iPad / iPhone
players over Geyser**. Notes for Bedrock:

* The world is fully playable/explorable on Bedrock through Geyser.
* Drehmal's optional Fabric mods are **client-side only** (shaders, ambience,
  performance) and aren't required to play. Bedrock can't load Java/Fabric
  mods at all, so they're simply skipped.
* The Java resource pack is hosted for Java players, and **auto-converted to a
  Bedrock pack** that Geyser pushes to phones/tablets on join — so iPads get
  the custom textures with no manual step (best-effort: custom 3D models and
  animated textures don't convert).

New pieces: `scripts/curated-worlds.json` (catalog), `install-curated-world.sh`
(downloader/stager, Google-Drive-aware), `convert-java-pack-to-bedrock.py`
(best-effort pack converter), and panel endpoints under `/api/curated-worlds`.

## 1.13.0

A round of "the panel says X but the server is doing Y" fixes plus a
new-world wizard.

### Added: new-world setup wizard

The Worlds tab's "Create a new world" form is now a multi-step wizard
(name + seed → gameplay → rules → players & access → review) that
stages every per-world setting in one go — gamemode, force-gamemode,
difficulty, terrain, PVP, hardcore, max-players, whitelist, spawn
protection. On submit, asks "Switch to it now?" so you don't end up
editing the OLD active world's settings under the impression you're
tuning the new one.

### Fixed: "creative doesn't stick" trap for returning players

Editing `gamemode` in the panel now also auto-sets `force-gamemode=true`
so the change applies to returning players, not just brand-new ones.
Pre-1.13.0 the panel would update the file and live-apply via RCON, but
the next time a player reconnected they'd be back in their saved mode
(usually survival) because `force-gamemode` was false on older worlds.
The auto-set is surfaced in the save response and you can flip
force-gamemode back off explicitly if you want.

### Fixed: world name ≠ level-name confusion

When you created a world named "WORLD_3", its save folder was actually
called `world` (the vanilla default level-name), so the on-disk path
was `WORLD_3/world/`. The Worlds tab showed "WORLD_3" but Server
Properties showed level-name=world. The wizards now set
`level-name=<profile name>` on creation so you see ONE name everywhere
(Worlds tab, Server Properties, Minecraft's F3 debug). Existing worlds
aren't changed — only new ones created via either wizard.

### Fixed: Tune dialog said "memory: unset" when memory was set

HA Supervisor only stores user-overridden values in `options.json` —
default values come from the schema, not the file. So `memory_mb: 2048`
(the default) wasn't in the file and we reported "unset" in the Tune
dialog even though the server was running fine on the default. Now
falls back to the schema default when the key is absent.

### Added: "world-generation only" badge for keys that don't migrate

`level-seed`, `level-type`, `level-name`, `initial-enabled-packs`, and
`initial-disabled-packs` are baked into a world at generation time —
editing them on an existing world has no effect. The Server Properties
tab now shows an inline `world-gen only` badge on those rows with a
hover explanation pointing users at the Worlds tab to create a fresh
world.

### Added: "Editing world X" context above Server Properties

The Server Properties tab now shows which world you're configuring, so
edits never feel like they applied to "the wrong world." Per-world
settings are clearly per-world.

### Added: headline gameplay keys pulled to the top

`level-name`, `motd`, `gamemode`, `force-gamemode`, `difficulty`,
`max-players`, `pvp`, `hardcore`, `online-mode`, `white-list`, view /
sim distance, `level-type`, `level-seed` now appear in a priority block
at the top of the Server Properties table — no more scrolling past
infra keys to find the headline gameplay settings.

### Tests

+8 new (auto force-gamemode, no-op on already-true, explicit edit
respected; extended worlds-create body; memory default fallback; world-
gen-only metadata; level-name sync; priority-order metadata). 687 pass.

## 1.12.0

A wizard expansion + a sweep of UX bugs the previous wizard exposed.

### Added: 9-step setup wizard, properly comprehensive

Previously 7 steps focused on EULA / server software / world basics.
Expanded to 9 with two new steps and a proper performance preview:

1. EULA
2. Server software (with TPS-vs-vanilla details — ~30-40% perf gap)
3. **Connectivity** (audience + Bedrock cross-play question — was implicit)
4. First world — basics (now includes `force-gamemode`, the "creative
   actually stays creative" toggle)
5. **Players & access** (max-players, whitelist, spawn protection)
6. **Performance** with live capacity preview + sanity warnings (heap-vs-host,
   sim>view, etc.)
7. Plugins
8. **Maintenance** (backup interval, keep count, optional nightly restart)
9. Review

### Added: world export (download as zip)

`GET /api/worlds/{name}/export` streams a zip of any world's save data
plus its `server.properties`. *Download* button on every row of the
Worlds tab. Works on the active world too (point-in-time read of region
files; for a fully consistent snapshot use the Backups tab).

### Added: Worlds tab shows each world's gameplay settings inline

Helps with the "my settings don't appear to move when I switch worlds"
confusion — each row now lists that world's gamemode / difficulty /
terrain / online-mode / whitelist so you can see at a glance which
world is which.

### Added: Tune for my hardware now shows the delta

Reads your current `memory_mb` / view-distance / simulation-distance and
compares to the recommendation. Shows only what would change, marked
clearly with arrows; short-circuits with "already optimal" when nothing
needs to change.

### Fixed: OP / kick / ban rejected Bedrock players (`.Ben13765`)

Floodgate prefixes Bedrock usernames with `.` by default. The Players-
tab regex was `^[A-Za-z0-9_]{1,16}$` and rejected the leading dot — so
every action on a Bedrock player returned 400 and the operator had to
fall back to the console. Now accepts `.`, `*`, and `_` anywhere; still
tightly bounded against quoting/injection.

### Fixed: Server Properties showed `minecraft\:normal` literally

Minecraft re-saves `server.properties` with Java's `Properties.store()`
which escapes `:` as `\:`. The panel was rendering the raw escaped form
and users didn't know what to put in the field. `_read_properties` now
unescapes Java values (handles `\:`, `\=`, `\#`, `\!`, `\\`, `\n`, `\t`,
`\r`, and `\uXXXX`).

### Fixed: Server Properties text fields were guess-the-shape

Editable keys all rendered as plain text inputs — including enums like
`gamemode` where the user had to type the value. `/api/properties` now
surfaces type metadata; the panel renders `<select>` for enums and
bools, `<input type="number">` with schema bounds for ints, plain text
for strings. No more guessing.

### Internal

- 15 new tests covering Floodgate-prefix names, Java unescape, properties
  metadata, recommend delta, worlds-list settings, world export, and the
  expanded wizard body. 721 deterministic tests pass.

## 1.11.0

### Fixed: the wizard's CSS overrode `[hidden]`, so it appeared on every page load

The setup overlay's `display: flex` rule beat the browser's default
`[hidden] { display: none }` (without `!important`), so flipping the
`hidden` attribute didn't actually hide it. The wizard showed up after
every update even when the server was already running and there was no
"Dismiss" path. Added explicit `.setup-overlay[hidden] { display: none
!important; }` (and matching rules for the inner steps).

### Fixed: dark-text-on-dark wizard in light mode

The previous wizard CSS referenced a non-existent `--bg-elev` variable and
several fallback literals that didn't match the panel's theme tokens —
so in light mode the card was a dark literal background, and headings /
selects / inputs inherited dark `--fg` (`#16202a`) for an invisible result.
Every rule now uses the real theme tokens (`--bg-card`, `--bg`,
`--bg-raise`, `--fg`, `--muted`, `--accent`, `--border`) and explicitly
sets `color` on text-bearing elements (cards, picks, fields, code spans,
the review block). Tested across the dark and light prefers-color-scheme
breakpoints.

### Changed: the wizard is now a real 7-step walkthrough

Previously a single screen with three controls. Now:

1. **EULA** — with a link and a one-line explanation.
2. **Server software** — Paper / Purpur / Folia / Vanilla / Fabric / Forge,
   each as a radio card with a real explanation of *what* and *why*: TPS
   performance vs vanilla (Paper is ~30–40% faster on busy worlds), plugin
   support, Bedrock-cross-play compatibility, and the niche cases
   (Folia / Fabric / Forge).
3. **Audience** — Internet/public (online mode) vs LAN/family (offline
   mode), with the implications spelled out.
4. **First world** — name, gamemode (each described), difficulty (each
   described), terrain (normal/flat/large-biomes/amplified), optional
   seed, PVP toggle, hardcore toggle.
5. **Performance** — auto-detects host RAM and CPU count (via
   `/api/recommend`), proposes memory + view-distance + simulation-
   distance with rationale, or lets the user enter values manually.
6. **Plugins** — checkboxes for every curated popular plugin
   (EssentialsX, EssentialsX Chat, LuckPerms, WorldEdit, CoreProtect,
   GriefPrevention, mcMMO, ChestSort, VeinMiner, Spark), each with a
   one-line explanation. Auto-hides on non-Bukkit server types.
7. **Review & start** — a summary of every choice; *Start the server*
   writes everything and restarts.

The wizard now drives the whole first-run shape from one place — gameplay
settings, plugins, memory — instead of leaving most of it for the user to
hunt down post-install.

### Changed: `/api/setup` accepts the full wizard body

Now writes: `eula`, `server_type`, `active_world`, `memory_mb`, and any
`install_*` toggles via the Supervisor (global); `gamemode`, `difficulty`,
`level-type`, `level-seed`, `pvp`, `hardcore`, `online-mode`, `view-
distance`, `simulation-distance` into the *named* world's
`server.properties` (per-world). Stages the world's skeleton (`plugins/`,
`mods/`, backup dir) if the directory doesn't exist yet, so the wizard
can name a world that didn't previously exist on disk.

### Hardened: how "is this a first run?" is detected

Previously the wizard appeared whenever `options.json`'s `eula` field was
`false` — which is correct for upgrades (the file persists across them)
but fragile against a manually-edited config, a half-failed Supervisor
write, or an upgrade from a pre-wizard release where the user accepted
EULA via YAML. The wizard now gates on **two** signals:

1. A `/data/panel/.setup-completed` marker file. Lives under `/data/`, so
   it persists across add-on updates and is cleared only on uninstall —
   exactly the lifecycle we want.
2. The EULA being unset in `options.json`.

The wizard shows only when **both** "no marker" and "EULA false" are true.
On wizard submit we drop the marker, so any subsequent state weirdness
can't make the wizard reappear. We also drop the marker opportunistically
the first time the panel sees `eula: true` without a marker (covers the
upgrade-from-pre-wizard case so existing users don't suddenly get
prompted).

### Tests

+8 new (4 wizard-validation paths, 1 world-skeleton creation, 3 marker
behaviour: marker dominates, eula-true writes the marker, submit writes
the marker). 707 pass.

## 1.10.0

A polish release focused on the new-user experience and the
"something went wrong, what do I do" moments.

### Added: first-run wizard

Install, start, open the panel — a welcome overlay walks you through:

1. Accept the Minecraft EULA.
2. Choose **Internet / public** (online-mode on, Mojang auth) or
   **LAN / family / kids without Xbox accounts** (online-mode off; Geyser
   auto-switches to offline auth so Bedrock kids can join too).
3. Pick a server type (Paper is the default for ~99% of users).

Click *Start the server* and that's it — no more "edit the YAML, accept the
EULA, restart the add-on, hunt for the right server type" first-time fuss.
The add-on now idles cleanly when EULA is unset (instead of hard-exiting),
so the panel can run the wizard.

### Added: crash banner on the dashboard

When the JVM exits unexpectedly the dashboard surfaces the last few error /
exception lines from the console log in a red banner — so you can see
*what* broke without leaving the panel for the Console tab. Suppresses
itself when you click *Stop* (that's not a crash) and reappears for any
new crash signature.

### Added: import an existing world

The **Worlds** tab now takes a `.zip` of a Minecraft world (up to 2 GB) and
stages it as a new switchable world. Finds the directory containing
`level.dat` automatically — works whether it's at the zip root, one level
deep, or a re-zipped backup. Switch to the imported world and it boots
exactly as if you'd had it the whole time.

### Added: resource-pack hosting

New **Resource Packs** tab. Upload a `.zip` (≤ 250 MB), the add-on stores
it under `/config/resource-packs/` and serves it at
`http://<HA-host>:8099/pack/<filename>` on your LAN. *Apply to active
world* writes the URL + SHA-1 directly into the active world's
`server.properties` — no copy-pasting hashes.

### Added: smart performance hints

When the 5-minute TPS slips, the Performance card now suggests the most
useful knob to turn first (drop `simulation-distance`, or use *Tune for
my hardware* to size memory). Reach-for-the-fix in one line instead of
"figure it out yourself."

### Internal

- Documentation refreshed across `README.md`, `DOCS.md`, and `config.yaml`
  comments for the per-world model and the new features. Java version
  reference updated to Temurin 25 (was stale at 21).
- `run.sh`: the panel now starts BEFORE the EULA gate, so the wizard can
  accept the EULA from the UI. `check_eula()` removed (dead code).
- Resource packs and world imports are covered by 14 new tests; 700 pass
  overall.

## 1.9.0

### Added: "Tune for my hardware" + TPS health badge

The Dashboard's **Performance** card now does two new things:

- **Health badge.** Each TPS value (1m/5m/15m) is colored — green at 19.5+,
  yellow at 17–19.5, red below 17 — and the card header shows an at-a-glance
  *healthy / degraded / struggling* badge driven by the 5-minute average. No
  more squinting at the numbers to tell if something's off.
- **Tune for my hardware button.** Inspects the host's RAM (via
  `/proc/meminfo`) and CPU count, then proposes sensible values for
  `memory_mb` (global add-on option), `view-distance`, and
  `simulation-distance` (per-world `server.properties`). One click applies
  them — `memory_mb` writes back to the add-on Configuration via the
  Supervisor API (since it's global, one JVM at a time); the distances
  write to the **active world's** `server.properties`. A confirm dialog
  shows the proposed values and the rationale before anything is changed.

New endpoints: `GET /api/recommend` (preview) and
`POST /api/recommend/apply` (apply).

### Changed: popular-plugin tidy-up

- **Removed `install_worldguard` and `install_multiverse_core`.** WorldGuard
  overlapped confusingly with GriefPrevention (both protect land, different
  models); Multiverse-Core overlapped with the add-on's built-in Worlds
  feature in ways that confused most users. Both still installable by hand
  via the `plugins:` URL list if you specifically want them. Their sections
  in `PLUGINS.md` are gone too.
- **Auto-enable plugin dependencies.** Enabling EssentialsX Chat now also
  enables EssentialsX (it's dead without it); enabling ViaBackwards now also
  enables ViaVersion. Logged so it's not silent.
- **Proactive de-dupe.** If a popular toggle's plugin is *also* in your
  `plugins:` URL list, the popular installer detects the matching jar on
  disk and skips the download — no more two-copy waste cleaned up after the
  fact by the quarantine.
- **Visible quarantine.** The duplicate-jar quarantine now names which
  plugins it cleaned up in the boot log (`Quarantined N duplicate jar(s)
  for: <names>`), so you can see what's happening instead of just a count.
- **Better in-config docs.** Each popular-plugin toggle's inline comment
  now explains what the plugin actually does, and a section header notes
  that the toggles are global (applied to whichever world is active on
  boot) with a pointer to `PLUGINS.md` for the full command reference.

## 1.8.0

### Changed: per-world settings — every world is now independent

The biggest simplification yet. **Gameplay settings are no longer global
add-on options** — each world owns its own `server.properties`, so you can
have a creative world and a survival world side by side and switching
between them loads each world's real settings. No more "I set creative but
it loads survival because the global option overrides the world."

- The HA **Configuration tab now holds only install/container-level
  options**: EULA, active world, server type/version, RAM + JVM flags,
  RCON password, auto-update, backups, crash-restart, HA integration,
  Bedrock/Geyser, the ghost-session kicker, duplicate-plugin quarantine,
  the plugin list, and log level. That's it.
- **Everything gameplay/world** — gamemode, force-gamemode, difficulty,
  PVP, hardcore, allow-flight, whitelist, spawn protection, view/sim
  distance, world-gen (level name/seed/type, packs, structures, mobs),
  online-mode, secure-profile, resource pack, command blocks, op level,
  connection throttle, idle timeout — is edited from the ingress panel's
  **Server Properties** tab and saved into that world's
  `server.properties`. It persists and is per-world.
- On boot the add-on only enforces the infra keys (RCON/query/ports) and
  **seeds gameplay defaults once**; it never overwrites a world's existing
  values again.
- **Migration is seamless:** your current world keeps its exact settings —
  they're already in its `server.properties`, which the add-on now
  preserves instead of overwriting.

### Removed

- The `allow_cheats` and `initial_ops` options (and the per-boot OP helper).
  Toggle command blocks / op level per-world in the panel, and op players
  from the panel's Players tab — ops persist per-world in `ops.json`.
- The panel's short-lived "write settings back to add-on options" path
  (1.7.0) — no longer needed now that `server.properties` is the per-world
  source of truth.

### Internal

- Geyser "auto" auth-type and the bedrock MOTD now read the active world's
  `server.properties` (not a global env var); backup/restore read its
  `level-name` the same way.
- Tests reworked for the per-world model.

## 1.7.0

A reliability + simplification release focused on the three things that
felt broken: settings that didn't stick, the panel's non-persistent
options, and world switching.

### Fixed: creative (and other gamemodes) finally stick

Setting `gamemode: creative` used to keep loading as survival for anyone
who had already joined — you had to run `/gamemode creative <name>` by
hand every time. Minecraft only applies the `gamemode` property to
*brand-new* players; returning players keep the mode saved in their
player data. The add-on now writes **`force-gamemode`** (new
`force_gamemode` option, default `true`), which puts every player into
the configured gamemode on join. Set `force_gamemode: false` if you want
players to keep whatever mode they last switched to. The panel's live
gamemode change also now runs `gamemode <mode> @a` so everyone online
flips immediately, not just future joiners.

### Fixed: the panel's Server Properties tab is now permanent

Previously every edit in the panel's **Server Properties** tab wrote only
to `server.properties`, which the add-on re-rendered from your
Configuration options on the next restart — so **every panel edit
silently reverted**. Edits now write straight back to the add-on
Configuration options (the single source of truth) via the Supervisor
API, so they persist across restarts *and* apply live. The tab's copy
was updated to say so.

### Fixed: world switching

- **One restart, not three.** Clicking *Switch* used to fire an options
  write, a Supervisor add-on restart, *and* a racing RCON stop — the
  extra restart fought the container teardown and made switching feel
  flaky. It now does exactly one clean Supervisor restart.
- **Correct active-world detection.** `world-manager.sh active` now reads
  the add-on option (what the server actually boots from) before falling
  back to the symlink, fixing a legacy-install case where it always
  reported `default` even after you switched.
- **Per-world create seed honoured.** The seed you type into *Create a
  new world* is no longer discarded on first boot when the global
  `level_seed` option is blank.

### Changed: PaperMC downloads use the new v3 API

PaperMC deprecated its v2 download API in favour of the v3 "fill" API.
Paper/Folia now resolve through `fill.papermc.io/v3` (with sha256
verification and a descriptive User-Agent), falling back to v2 only if v3
is unreachable so downloads can't break during the transition.

### Fixed: clean save on add-on stop

The graceful-shutdown handler looked for a PID file the JVM launcher
never wrote (`server.pid` vs `launcher.pid`), so stopping the add-on
never RCON-saved the world. It now finds the JVM and saves + stops it
cleanly before exit.

### Internal

- CI now shellchecks the `scripts/` directory (previously excluded).
- New tests cover force-gamemode, seed preservation, panel option
  persistence, v3 download resolution, and option-based active-world
  detection.

## 1.6.0

### Added: enable experiments for the latest game rule options

Mojang gates experimental content — and the newest experimental game
rules that come with it — behind named *feature packs* the server has to
enable when a world is first generated. The add-on now exposes this via
two new options that map straight onto the vanilla
`initial-enabled-packs` / `initial-disabled-packs` server properties:

- **`initial_enabled_packs`** (default `vanilla`): comma-separated list of
  feature packs to enable at world creation, e.g.
  `vanilla,minecart_improvements,redstone_experiments`. Always keep
  `vanilla` in the list or the base game pack is disabled.
- **`initial_disabled_packs`** (default empty): packs to force-disable.

Both keys are also editable from the panel's **Server Properties** tab.

> Experiments are baked into a world at **creation** time, so enabling one
> only affects newly generated worlds. To use an experiment on an existing
> save, create a fresh world from the **Worlds** tab with the pack enabled.

## 1.5.8

### Fixed: 1.5.7's nav fix was invisible to users with cached CSS

1.5.7 landed the correct inner-scroll-wrapper layout that solves the
nav-bar-disappears-on-scroll bug — but in the field, users reported
the fix didn't work even after updating. Root cause: `panel/index.html`
referenced `style.css` and `app.js` without any cache-busting query
string, so HA's ingress proxy + the browser's default heuristic kept
serving the **1.5.6** stylesheet (with the still-broken sticky
positioning) until a manual hard refresh.

**Fix:** template the running add-on version into the asset links
on every request:

```html
<link rel="stylesheet" href="style.css?v=1.5.8" />
<script src="app.js?v=1.5.8"></script>
```

`panel/server.py::index` reads `index.html` per request and substitutes
`__VERSION__` placeholders for the live `ADDON_VERSION`. The index
itself is served with `Cache-Control: no-store` so the page can never
be cached with last release's version string baked in. Every future
release now bursts the browser cache automatically — users no longer
need to know to hard-refresh.

### Added: version badge in the footer

The footer now shows `v<version>` (e.g. `v1.5.8`) so users can confirm
at a glance which build they're actually running. If the badge says
1.5.6 after updating to 1.5.8, hit Ctrl/Cmd-Shift-R to force a refresh
(should only be needed once — the cache-buster handles future
upgrades).

### Migration

Restart the add-on. If the footer doesn't show **v1.5.8** after the
restart, hard-refresh the panel once:

- **Desktop:** Ctrl-Shift-R (Win/Linux) or Cmd-Shift-R (Mac).
- **HA Companion (iOS / Android):** pull down to refresh inside the
  panel; if that doesn't help, force-quit the app and reopen.

After this single refresh the cache-buster takes over and every
future update is picked up automatically.

## 1.5.7

### Fixed: nav bar STILL disappeared on Plugins / Server Properties tabs

1.5.6 reinforced `position: sticky` with `flex-shrink: 0` /
`isolation: isolate` / `-webkit-sticky` / `z-index: 100`. Users on HA
Companion **still** reported the nav vanishing when they scrolled into
the **Plugins** and **Server Properties** tabs specifically. After
research into HA's ingress iframe + WKWebView behaviour, the root cause
is a combination of three browser bugs:

- **WebKit bug 154399** — `position: sticky` gets confused when a
  descendant has its own scroll container (`overflow: auto`). Plugins
  and Server Properties have tables that on mobile become
  `display: block; overflow-x: auto`; Console has a `<pre>` with
  `overflow: auto`. The tabs without inner scrollers (Dashboard,
  Players, Backups, Worlds) didn't trigger the bug — that's why this
  was tab-specific.
- **WebKit bug 297779** — iOS 26 broke `position: fixed` inside iframes;
  Safari 26.1 fixed it but **WKWebView (which HA Companion uses) is
  still affected**. Switching to `position: fixed` would have made
  things actively worse.
- **WKWebView's `vh` resolution against the outer window**, not the
  iframe — `body { min-height: 100vh }` desynchronises on tab switches
  / orientation changes, leaving sticky elements computing stale
  thresholds.

**Fix:** abandon both `sticky` and `fixed`. Adopt the "inner scroll
wrapper" pattern instead — `<body>` itself never scrolls, and `<main>`
becomes the single vertical scroll container. The header is then
**statically** placed at the top of a non-scrolling body and literally
cannot scroll off-screen. This side-steps every WebKit positioning bug
class at once.

```css
html, body { height: 100%; overflow: hidden; }
body { display: flex; flex-direction: column; }
.page-header { flex: 0 0 auto; /* static */ }
main {
  flex: 1 1 auto;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  min-height: 0;  /* required so the flex child can shrink */
}
footer { flex: 0 0 auto; }
```

Additional defensive changes:

- `.console` `max-height` now uses `min(70vh, 600px)` instead of `70vh`
  alone — defends against WKWebView's stale-`vh` resolution after
  orientation / URL-bar animations.
- `panel/app.js` resets `main.scrollTop = 0` when switching tabs so
  users land at the top of new tab content (a plain `window.scrollTo`
  wouldn't work under this layout because `<body>` doesn't scroll).

### Migration

Restart the add-on. No config changes. The nav bar stays pinned at
the top regardless of which tab is open or how far it's scrolled —
including on iOS HA Companion and the iOS 26 / WKWebView family of
bugs the previous two attempts couldn't work around.

### References

- [WebKit Bug 154399](https://bugs.webkit.org/show_bug.cgi?id=154399)
  — `position: fixed`/`sticky` buggy with `overflow: auto` inside iframes.
- [WebKit Bug 297779](https://bugs.webkit.org/show_bug.cgi?id=297779)
  — iOS 26 fixed-positioning regression (WKWebView still affected).
- [PierBover/ios-iframe-fix](https://github.com/PierBover/ios-iframe-fix)
  — the wrapper-scrolls pattern this layout adopts.
- [HA frontend #779](https://github.com/home-assistant/frontend/issues/779) /
  [HA core #10772](https://github.com/home-assistant/core/issues/10772)
  — historic context on `panel_iframe` scrolling on iOS.

## 1.5.6

### Fixed: live console drowning in RCON polling noise

`scripts/stats-collector.py` polls the running Paper server via RCON
every 15 seconds for `/list` (and, when supported, `/tps` and
`/version`) so the Dashboard tab and the HA sensors can show live
player counts + TPS. Each round-trip writes **three** lines into
`console.log`:

```
[hh:mm:ss INFO]: Thread RCON Client /127.0.0.1 started
[hh:mm:ss INFO]: [Essentials] Rcon issued server command: /list
[hh:mm:ss INFO]: Thread RCON Client /127.0.0.1 shutting down
```

So every minute the live Console tab pulled in **12 noise lines**,
drowning out actual server events (joins, deaths, chat, plugin
warnings). Backup runs added three more lines per snapshot via
`save-off` / `save-all flush` / `save-on`.

**Fix:** strip these specific patterns at the SSE boundary in
`panel/server.py::api_logs_sse`. The `/data/panel/console.log` file
on disk still contains the full history for offline debugging — only
the live `/api/logs/tail` stream is filtered. The filter covers the
two `Thread RCON Client /127.0.0.1` lifecycle lines and the Essentials
handler's `Rcon issued server command:` lines for `list`, `tps`,
`version`, `save-all`, `save-off`, and `save-on` only. User commands
typed into the panel's Console tab are still echoed normally.

### Fixed: nav bar disappeared on Plugins / Console tabs

After 1.5.5 wrapped the topbar + tabs in a sticky `.page-header`,
users on HA Companion (iOS WKWebView) still reported the nav
vanishing when they scrolled into the Plugins and Console tabs
specifically — these tabs have the longest scrollable content
(plugin list, live console) and the sticky element was collapsing to
zero height inside the flex column body.

**Fix:** harden `.page-header` against the flex-shrink edge case:

- `flex-shrink: 0` so the header keeps its content height regardless
  of how tall the flex container grows.
- `isolation: isolate` so the sticky element gets its own stacking
  context (the horizontally-scrolling tab row's `mask-image` already
  creates one inside the header, which on long pages could otherwise
  paint scrolled content above the header).
- `position: -webkit-sticky` prefix added for older iOS WebKit.
- `z-index` bumped from `10` to `100` so a future overlay can't
  accidentally hide the nav.

(See 1.5.7 — this didn't fully fix it on Plugins / Server Properties;
the whole sticky-vs-fixed approach was wrong and was replaced with
the inner-scroll-wrapper pattern.)

### Fixed: misleading "Refusing to overwrite" backup-symlink error every boot

Every 1.5.5 boot logged:

```
ERROR: /config/minecraft-backups is not a symlink but should be after
migration. Refusing to overwrite.
```

`ensure_worlds_layout` tried to make `/config/minecraft-backups` a
symlink pointing at its own `<active>/` subdirectory — but a symlink
that points inside its own tree is a circular loop the kernel won't
follow, so the install-time `ln -s` failed and the error fired on
every restart. More importantly: downstream consumers
(`panel/server.py::api_backups_list`, `scripts/backup.sh`) read
`MC_BACKUP_DIR` from the env, which still pointed at the parent
directory — so the panel's Backups tab came up empty and the auto-
backup watcher re-created a fresh `git/` repo at the *parent* level
instead of writing under the active profile.

**Fix:**

- Stop trying to make `/config/minecraft-backups` a symlink. It is
  the legitimate parent directory of every per-profile backup tree
  (`<name>/git/`, `<name>/archives/`).
- Re-export `MC_BACKUP_DIR=<MC_BACKUPS_ROOT>/<active>` from
  `ensure_worlds_layout` so the panel + backup scripts find the
  active profile's `git/` and `archives/` in the right place.
- `panel/server.py` gained a defensive fallback: if `MC_BACKUP_DIR`
  still points at the parent dir (older deployments that haven't yet
  rebooted onto 1.5.6), it auto-descends into `<ACTIVE_WORLD>/` when
  that subdir contains `git/` or `archives/`.

### Migration

Restart the add-on. No config changes.

**Heads-up for users coming from 1.5.5:** if your auto-backup watcher
ran while the symlink was broken (it almost certainly did), some
snapshots may have been written to the *parent* directory instead of
under the active profile. After restarting onto 1.5.6 you may see:

```
/config/minecraft-backups/git/          ← orphan snapshots from 1.5.5
/config/minecraft-backups/<active>/git/ ← visible in the panel
```

To merge the orphans into the visible history, stop the add-on, copy
`/config/minecraft-backups/git/.git/refs/heads/main`-worth of commits
into the `<active>/git/` repo via `git fetch ../git refs/heads/main`,
then restart. If you don't care about pre-1.5.6 snapshots, just delete
`/config/minecraft-backups/git/` and the matching `archives/` folder.
1.5.6 onwards always writes to the right place.

## 1.5.5

### Fixed: Configuration tab edits never applied via panel's Restart button

Two cooperating bugs meant that changes made in the HA add-on's
**Configuration** tab silently failed to take effect when users clicked
the panel's header **Restart** button. The Server Properties tab in the
panel kept showing the old values, and the running Minecraft server
kept running with the old settings — the only way to actually apply the
change was a full Supervisor-level container restart from the HA add-on
page, which users (reasonably) didn't realise they needed.

**Root cause #1 — `run_server_loop` never re-rendered `server.properties`.**
The panel's Restart button RCON-stops the JVM with `save-all flush; stop`,
which is a clean exit. `run_server_loop` saw `rc=0` and immediately
relaunched the JVM via `server-launcher.sh`. But `setup-server-properties.sh`
only ran *once*, in `main()` before the loop started — so on the second,
third, … JVM start, the server kept reading whatever `server.properties`
was written at original container boot. Likewise the panel's `/api/properties`
endpoint reads that same on-disk file, so the Server Properties tab
mirrored the stale content.

**Root cause #2 — env vars were frozen at container start.**
`load_config` (the `bashio::config` reads) only ran once, in `main()`.
Re-rendering `server.properties` from the same stale env vars wouldn't
have helped — we needed fresh values from `/data/options.json`.

**Fix:** at the top of every iteration of `run_server_loop` *after the first*,
re-run `load_config` + `ensure_rcon_password` + `render_server_properties`.
The first iteration skips the re-run because `main()` already did the work
right before entering the loop (avoiding duplicate boot-time noise). Now
every JVM restart picks up the latest `/data/options.json`, regenerates
`server.properties`, and propagates the new values to both the running
server and the panel's Server Properties tab.

The panel's RCON password file is also refreshed each iteration, so a
user who rotates `rcon_password` via the Configuration tab + panel
Restart now sees the panel and server stay in sync.

### Fixed: panel tabs became dead ends when scrolled

On long tabs (Console, Backups, Worlds) the topbar and tab navigation
scrolled out of view as soon as the user scrolled down into the
content, with no way back to other tabs except scrolling all the way
up. On phones — where the viewport is short and the Console tab is
already 60vh tall — every tab effectively turned into a dead end the
moment the user interacted with anything below the fold.

**Fix:** wrap the topbar + nav in a `.page-header` container with
`position: sticky; top: 0; z-index: 10;` so they stay pinned to the
top of the viewport while the tab content scrolls underneath. The
horizontal-scroll behavior of the tab row on narrow viewports is
preserved.

## 1.5.4

### Added: auto-quarantine for duplicate plugin jars

A new boot step scans `plugins/`, reads each jar's `paper-plugin.yml` /
`plugin.yml` metadata, groups jars by **plugin name**, and moves any
duplicates into `plugins/.quarantine/`. The kept copy is the one with
the highest semver, preferring stable releases over pre-releases /
snapshots / RCs (and using filename mtime as the final tiebreaker).

**Why:** plugin folders accumulate stale jars over time. The most
common cause is that the popular-plugin auto-installer briefly served
a `-pre` build (e.g. `multiverse-core-5.6.2-pre.jar`), then later the
stable `5.6.2.jar`, leaving both files in the folder. Paper logged
`Ambiguous plugin name 'Multiverse-Core'` on every boot and one of
the copies got disabled randomly. The same pattern hit the user
during the Mojang 26.1 transition with `ViaVersion-5.9.2-SNAPSHOT.jar`
sitting next to a stable build.

**Behaviour:**

- Runs **after** all the install steps, so a jar we just downloaded
  is always present and never accidentally quarantined.
- Jars are **never deleted** — only moved into `plugins/.quarantine/`.
  Restore a jar by moving it back to `plugins/` and restarting; free
  the disk by deleting the whole `.quarantine/` folder.
- A `plugins/.quarantine/QUARANTINE.md` log records every move with
  timestamps, the plugin name, the kept version, and the moved
  filename.
- Library jars (no `plugin.yml` inside) and corrupt jars are ignored
  — they never get touched.

**New option:**

```yaml
auto_quarantine_duplicates: true   # default
```

Set to `false` if you intentionally want multiple copies of a plugin
in the folder (rare; Bukkit can only run one at a time anyway).

### Migration

Restart the add-on. On the first boot you'll see one or two
`[plugin-cleanup]` log lines per duplicate, e.g.:

```
[plugin-cleanup] Multiverse-Core: keeping multiverse-core-5.6.2.jar v5.6.2;
                 quarantining multiverse-core-5.6.2-pre.jar v5.6.2-pre
```

`Ambiguous plugin name` errors should disappear from your logs after
this. Stale-but-not-duplicated jars (e.g. a leftover Dynmap from
before it was removed from the curated set) are NOT auto-removed —
delete those manually from the panel's Plugins tab.

## 1.5.3

### Fixed: ViaVersion silently dropped on boot — Bedrock clients still kicked

1.5.2 installed `ViaVersion-5.9.2-SNAPSHOT.jar` into the plugins folder
on every restart, but Paper silently skipped it at load time. Logs
showed only ViaBackwards initialising, followed by:

> [ModernPluginLoadingStrategy] Could not load 'plugins/ViaBackwards-…jar'
> Unknown/missing dependency plugins: [ViaVersion]

…and Geyser:

> Your server software does not support the Java version that Geyser
> requires (26.1). Please install ViaVersion …

**Root cause:** the ViaVersion build that supports MC 26.1 is compiled
against Java 25 (class file version 69). The container shipped Alpine's
`openjdk21-jre-headless`, which can only load class file version up to
65, so the JVM threw `UnsupportedClassVersionError` and Paper dropped
the plugin without surfacing it as an ERROR. The same failure mode
killed the latest VeinMiner build (which logged the exception loudly:
`de/miraculixx/veinminer/VeinminerLoader has been compiled by a more
recent version of the Java Runtime (class file version 69.0)`).

**Fix:** swap Alpine's `openjdk21-jre-headless` for **Eclipse Temurin
JRE 25** (LTS), pulled directly from the Adoptium Alpine-musl release.
Both `amd64` and `aarch64` are covered; the URL is selected at build
time from `uname -m`. Java 25 runs Paper 1.21.11 and every earlier
version unchanged — class files are backwards-compatible — so existing
worlds and plugins keep working.

After this update, ViaVersion loads, ViaBackwards finds its dependency,
Geyser stops complaining, and 26.1 Bedrock/Java clients can join the
1.21.11 server cleanly.

### Migration

Restart the add-on. The container image grows by ~80 MB (full Temurin
JRE vs. Alpine's split package set). No config or world changes.

If you have stale plugin jars sitting in
`/config/minecraft-worlds/<world>/plugins/` from before — for example
the old `Dynmap-3.7-beta-8-spigot.jar` (from when Dynmap was in the
curated list pre-1.5.0) or a duplicate `multiverse-core-5.6.2-pre.jar`
— delete them via the panel's **Plugins** tab. They're harmless on
Java 25 but the duplicate Multiverse-Core jars trigger an "Ambiguous
plugin name" error on every boot.

## 1.5.2

### Fixed: `Outdated server!` / `This server does not support Java Edition 26.1`

Mojang shipped Minecraft **26.1** (the new year-based versioning) and
Paper hasn't published a 26.1 build yet — `LATEST` correctly resolves
to `1.21.11`, but Java *and* Bedrock clients on the new release get
kicked with:

> This server does not support Java Edition 26.1, which is required for
> Geyser to connect. The server needs to update or have the ViaVersion
> plugin installed.
> Original disconnect message: Outdated server! I'm still on 1.21.11

The fix is the **ViaVersion** + **ViaBackwards** protocol bridges,
which let an older Paper server speak the newer client's protocol
(and vice-versa). Two new one-click checkboxes ship enabled:

- `install_viaversion: true` — newer client → older server
- `install_viabackwards: true` — older client → newer server

Both auto-resolve the latest Modrinth build on every restart, so as
soon as ViaVersion publishes support for the next MC release the
server picks it up the next time you restart.

### Migration

Restart the add-on. The two jars install automatically into
`/config/minecraft-worlds/<world>/plugins/`. Bedrock clients on
26.1 should now join the 1.21.11 server cleanly.

If you specifically don't want the bridges (e.g. you're running a
strict-version server for competitive play), flip both toggles off
in the Configuration tab and delete the jars from the **Plugins** tab.

## 1.5.1

### Fixed: `LATEST` resolved to a bogus `26.1.2` jar on Purpur

Purpur's API now appends a non-Minecraft `26.1.2` rebuild marker AFTER the
latest stable release in `versions[]`. The 1.5.0 LATEST resolver took the
last filtered entry, handed back `26.1.2`, and the Purpur download URL
404'd — leaving the server stuck on the previously-cached jar. After your
own Minecraft client auto-updated to the newest stable, joining failed
with **"Outdated server!"** / "server is not up to date" because the
add-on was never actually pulling the new build.

The resolver is now numerically semver-sorted with a `^1\.` prefix
filter, so non-MC rebuild markers can never win — even if the API ever
ships them out of chronological order.

`auto_update_server: true` (the default) was already wired up; together
with this fix it now reliably pulls the newest Paper/Purpur/Folia/Vanilla/
Fabric/Forge build on every add-on restart. Plugins (the `plugins:` URL
list, the `install_*` checkboxes, and Geyser/Floodgate) continue to
re-resolve the latest jar on every boot via Modrinth / GeyserMC's
`versions/latest/builds/latest` endpoints — `If-Modified-Since` keeps
unchanged plugins from re-downloading.

### Added: clearer auto-update logging

`download-server.sh` now logs the previously-installed version on entry
and the resolved version on exit, with a one-liner like
`Updated: 1.21.10 build 145 -> 1.21.11 build 12` whenever an update
actually changes the active jar. Easier to confirm at a glance that a
restart actually pulled the newest build.

### Migration

Restart the add-on. No config changes required. If your client is on
the newest Minecraft release and the server still kicks you with
"Outdated server!", check the add-on log for the
`[download-server] Updated: ... -> ...` line — the version after `->`
is what will be live after the boot completes.

## 1.5.0

### Changed: revised the popular-plugin checkbox set

Tightened the curated set to focus on **in-game-useful, no-extra-port**
plugins. Web-map plugins were removed because their default ports
(Dynmap on `8123`, BlueMap on `8100`) collide with Home Assistant's
defaults often enough to surprise users. Voice Chat was removed because
it requires every player to install a matching client mod and exposes
an extra UDP port — the kind of friction the curated list shouldn't push.

**Removed checkboxes (3):**

- `install_dynmap` — Dynmap (web 2D live map)
- `install_bluemap` — BlueMap (web 3D live map)
- `install_simple_voice_chat` — Simple Voice Chat (proximity voice)

**Added checkboxes (4):**

- `install_griefprevention` — GriefPrevention (golden-shovel claim
  protection — players right-click ground with a golden shovel to
  claim a square; only they can build inside)
- `install_mcmmo` — mcMMO (RPG-style skills — Mining/Woodcutting/
  Swords/etc. level up with use)
- `install_chestsort` — ChestSort (left-click outside an open chest
  with an empty hand → instantly sorted)
- `install_veinminer` — VeinMiner (sneak + break one ore = the whole
  vein breaks)

**Migrating from 1.4.0:**

If you had `install_dynmap`, `install_bluemap`, or `install_simple_voice_chat`
set to `true`, the option will silently drop on update — the corresponding
jars will stay on disk. Delete them from the panel's **Plugins** tab if
you don't want them anymore. Anything else can be installed manually via
the existing `plugins:` URL list (browse [modrinth.com/plugins](https://modrinth.com/plugins),
[hangar.papermc.io](https://hangar.papermc.io), or [SpigotMC](https://www.spigotmc.org/resources/categories/spigot.4/)).

**Heads-up about "in-game biome maps":** these are fundamentally
client-side mods (Xaero's Minimap, JourneyMap, etc.) — a server plugin
can't draw on a player's client. The vanilla `/locate biome <id>`
command (1.18+) does what most server admins actually want: points at
the nearest desert / jungle / mushroom-field.

## 1.4.0

### Added

- **One-click popular plugins.** 11 new `install_<name>` checkboxes in the
  Configuration tab let you tick on a curated set of well-known free
  plugins — the add-on resolves the latest Paper-compatible jar via the
  Modrinth API on every boot and installs it just like the existing
  `plugins:` URL list. Curated set:

    - `install_essentialsx` — EssentialsX (homes, warps, kits, /tpa, /repair)
    - `install_essentialsx_chat` — EssentialsXChat (chat formatting companion)
    - `install_luckperms` — LuckPerms (modern permissions)
    - `install_worldedit` — WorldEdit (in-game block editing)
    - `install_worldguard` — WorldGuard (region protection)
    - `install_coreprotect` — CoreProtect (anti-grief logging / rollback)
    - `install_multiverse_core` — Multiverse-Core (multi-world)
    - `install_dynmap` — Dynmap (web-based 2D live map)
    - `install_bluemap` — BlueMap (3D web live map)
    - `install_spark` — Spark (server profiler)
    - `install_simple_voice_chat` — Simple Voice Chat (proximity voice)

  Bukkit-API only (Paper / Purpur / Folia). All resolution goes through
  `scripts/popular-plugins.sh`, which falls back gracefully when a plugin
  isn't on Modrinth or the lookup fails (logs a warning and continues so
  one bad lookup can't tank the add-on).

  Browse for anything not in this list at <https://modrinth.com/plugins>,
  <https://hangar.papermc.io>, or <https://www.spigotmc.org/resources/categories/spigot.4/>
  and add it to the `plugins:` URL list.

## 1.3.1

### Reverted

- **Reverts the offline-first boot behaviour shipped in 1.3.0.** That change
  caused the add-on to fail to start with an empty log on some installs.
  Behaviour is now identical to 1.2.9. Offline-first boot will return in a
  later release once the regression is understood and fixed.

## 1.3.0

### Reverted

- See 1.3.1. Do not install this version.

## 1.2.9

### Fixed

- **World switcher kept loading the same world.** Clicking **Switch**
  updated the `active_world` add-on option correctly, but the symlink
  that actually points at the active profile (`/config/minecraft ->
  /config/minecraft-worlds/<name>`) is re-created inside
  `ensure_worlds_layout` which only runs when the add-on CONTAINER
  starts. The panel's header **Restart** button merely RCON-stops the
  JVM, letting `run_server_loop` relaunch it inside the same container
  — so the symlink never moved and the server kept loading the old
  profile (users reported "it always goes back to the default
  server"). The Switch button now issues `POST /addons/self/restart`
  against the Supervisor immediately after updating `active_world`, so
  the add-on container restarts, `ensure_worlds_layout` re-points the
  symlink, and the new world loads on first boot — no second click
  required. If the Supervisor restart call fails (e.g. the add-on was
  granted reduced permissions), the panel reports the exact failure
  and falls back to the old "click Restart on the HA add-on page"
  instruction.

## 1.2.8

### Fixed

- **Worlds tab "Switch" button failed with `HTTP 400: Missing option
  'allow_nether'`.** `world-manager.sh switch` posted
  `{"options": {"active_world": "<name>"}}` as the entire payload, but
  the Supervisor's `POST /addons/self/options` endpoint **replaces**
  the options object and re-validates against the full add-on schema —
  so every other required field appeared missing. The script now
  `GET`s `/addons/self/info`, merges the new `active_world` into the
  existing options with `jq`, and POSTs the merged object. All of your
  other settings survive the round-trip unchanged.
- **Panel's Players tab showed nobody online even when players were
  connected.** The ingress panel reads player names from `stats.json`,
  which was populated solely by parsing Paper's `/list` RCON reply
  against a strict regex. Paper rephrases that string between minor
  versions, so the regex silently returned an empty name list and
  (worse) overwrote mcstatus's valid online/max counts with zeros
  during the merge. The collector now:
    - Pulls player names from mcstatus's status-ping `players.sample`
      in addition to RCON — the sample is a structured field that
      doesn't suffer from text-format drift.
    - Uses the sample as a fallback whenever RCON parsing returns no
      names, so the panel stays populated even if Paper changes the
      `/list` wording again.
    - Guards the merge so a regex miss can no longer clobber the
      mcstatus counts — "1/20 online" no longer decays to "0/0".

## 1.2.7

### Fixed

- **"Outdated server! I'm still on X.Y.Z" when connecting from Java
  Edition.** `LATEST` was resolving to whichever version ended up last
  in PaperMC's `versions[]` array — which includes pre-releases
  (`1.21.11-pre5`) and release candidates (`1.21.11-rc3`) mixed in
  chronologically with stable releases. During Paper's rolling
  pre-release window the add-on would download an RC jar whose
  network protocol differs from the stable client, so vanilla clients
  rejected the server with the "Outdated server!" kick even though
  the version string matched. `resolve_paper_version` now filters the
  array to stable-shaped entries (`X.Y` / `X.Y.Z`) before picking
  `[-1]`, so `LATEST` always resolves to the newest *released* Paper
  build. Users who explicitly want pre-release jars can still opt in
  via `minecraft_version: SNAPSHOT`. The same filter is applied to
  Purpur, where the upstream `versions[]` array contains out-of-order
  and non-MC-shaped entries that could likewise produce a bogus
  download.
- **`jq: Cannot index string with string "url"` crash-logged on every
  plugin with a shorthand URL entry.** `install_plugins` assumed every
  element of the `plugins:` list was an object of shape
  `{url: "...", name: "..."}`, but users commonly paste a plain URL
  string (`plugins: ["https://.../NickNamer.jar"]`). The mismatch
  logged a jq type error per entry and the plugin was silently skipped
  with "Skipping plugin entry with empty URL", making it look like the
  add-on had forgotten the plugin. The parser now accepts both shapes:
  a JSON string is treated as `{url: <string>}`, so shorthand works
  out of the box.
- **Startup banner printed `v{{ version }}` instead of the real
  version.** `build.yaml` passes `ADDON_VERSION: "{{ version }}"` as
  a Docker ARG expecting the HA Supervisor to render the Jinja
  template to the actual add-on version, but several Supervisor build
  paths (and every local podman build) skip that rendering and leave
  the literal string in place. The add-on now bakes `config.yaml`
  into the image at build time and `run.sh` parses the authoritative
  version at startup, falling back to the ARG only when the parse
  fails. "Am I actually running the new build?" is answerable again
  from the log banner.

## 1.2.6

### Changed

- **Mobile panel is now first-class.** Multiple users reported tabs
  they couldn't reach on phones and forms that overflowed the HA
  Companion viewport. Full responsive pass on `panel/style.css`:
    - Tab row scrolls horizontally with iOS momentum + a right-edge
      fade so you can tell there's more to the right.
    - 40–44 px touch targets on every `.btn` and `.tab`.
    - Tables collapse to horizontal-scroll on narrow viewports
      instead of forcing the page wider than the screen.
    - Input fields use 16 px font to suppress iOS Safari's auto-zoom
      on focus.
    - Single-column grid + compact padding under 720 px; even
      tighter under 400 px (iPhone SE class).
    - `prefers-reduced-motion` honoured for accessibility.
- **Complete DOCS overhaul.** New feature overview + quick-start +
  mobile-access sections at the top of `DOCS.md`; new
  **Complete service reference** with copy-paste payloads for every
  HA service; new **Automation examples** (low-TPS alert, idle
  auto-stop, safe-fill wrapper); new **Security considerations**
  section covering RCON isolation, offline-mode caveats, and the
  plugin-URL threat model. README gains a feature row for the new
  offline-mode / cheats / mobile-friendly work shipped in 1.2.0
  through 1.2.5.
- `viewport-fit=cover` on the panel `<meta>` so the layout respects
  iOS safe-area insets on notched devices.

## 1.2.5

### Fixed

- **Bad plugin URL would kill the whole add-on mid-startup.** If a
  URL in the `plugins:` list 404'd, timed out, or served an HTML
  rate-limit page (looking at you, GitHub), `install-plugin.sh`
  exited 1 and bashio's implicit `set -e` in `run.sh` killed the
  entire startup sequence. Users saw the add-on exit silently right
  after `Installing configured plugins` with no Minecraft server
  launch and no explanation. Now:
  - `install_plugins` isolates the loop in a subshell with
    `set +o pipefail` and a top-level `|| log.warning`, so per-
    plugin failures can't propagate.
  - Each plugin is announced *before* download (`Plugin: X -> URL`)
    so you can see which one misbehaved.
  - Per-plugin failures are tallied and summarised at the end:
    `N plugin(s) failed; see logs above. Server will start anyway.`
- **`install-plugin.sh` now validates downloads.** `curl` now has
  `--max-time 60` so a dead host can't hang startup, and the
  downloaded file is rejected if it doesn't start with the ZIP magic
  bytes `PK` — GitHub / Spigot rate-limit HTML bodies will no longer
  be written to `plugins/X.jar` as a corrupt jar.
- Empty / `null` / non-http(s) URLs are rejected up front with a
  clear message.

### Tests (6 new, 200 total)

- `test_minecraft_install_plugin.py`:
  - 5 edge-case tests for `install-plugin.sh` (empty URL, literal
    `"null"`, `file://` URLs, HTML-body rate-limit pages served as
    200 OK, and a valid PK-header jar download round-trip against
    an in-process HTTP server).
  - 1 static-analysis test locking in the `install_plugins`
    isolation pattern in `run.sh` (`set +o pipefail`, per-plugin
    warning, and the top-level `|| bashio::log.warning` fallback).

## 1.2.4

### Fixed

- **iOS "Connecting multiplayer server…" hang + "You are already
  connected" ghost-session loop.** After a Bedrock handshake stalls
  mid-login (very common on iOS over Wi-Fi), Paper keeps the stale
  session counted as online for ~60–90 s until Geyser's RakNet
  keepalive fires. Every retry during that window is rejected with
  `You are already connected to this server!`, and the user has no
  obvious way to break out short of waiting.
- New **`auto_kick_ghost_sessions`** option (default `true`). A
  lightweight Python daemon (`scripts/ghost-session-watcher.py`) tails
  the Minecraft console log, detects the duplicate-login rejection
  regex, extracts the player name, and fires `/kick <name>` over RCON
  with a per-name 10 s cooldown. Ghost clears in under a second; the
  next retry succeeds.

### Added

- **`geyser_mtu`** option (default `1400`, range 576–1492). Writes
  `advanced.mtu` into the Geyser config. Lowering to `1200` is the
  canonical fix for iOS handshake hangs on home Wi-Fi that fragments
  UDP at 1400 — the Geyser installer now patches this on every boot
  (fresh install + existing config).
- **`connection_throttle_ms`** option (default `4000`). Directly maps
  to Paper's `connection-throttle` in `server.properties`. Setting to
  `0` lets rapid iOS retries through instead of hitting "Slow down,
  you're connecting too fast!"
- **`player_idle_timeout_minutes`** option (default `0` = disabled).
  Paper's built-in idle-kick; a low value (e.g. `5`) is a belt-and-
  suspenders cleanup for stuck sessions on top of the auto-kick
  watcher.

### Tests (13 new, 194 total)

- `test_minecraft_ghost_watcher.py` — 10 tests on the duplicate-login
  regex (matches both Paper variants incl. Floodgate-prefix names;
  rejects unrelated "lost connection" reasons so we never kick an
  innocent player) plus rate-limit and disabled-flag early-exit.
- `test_minecraft_properties.py` gained 2 tests covering the new
  `connection-throttle` / `player-idle-timeout` pass-through.
- `test_minecraft_validate_bedrock_login.py` gained 1 test locking
  in the `advanced.mtu` patch from `GEYSER_MTU`.

## 1.2.3

### Fixed

- **The real root cause of `Please log into Xbox to join this server.`**
  — different from what 1.2.1 and 1.2.2 chased. Setting
  `remote.auth-type: offline` and removing Floodgate wasn't enough;
  Bedrock clients were **still** kicked. The actual gate is Geyser's
  `advanced.bedrock.validate-bedrock-login` (default `true`), which
  validates the Bedrock client's signed Xbox Live JWT chain in
  `LoginEncryptionUtils.encryptConnectionWithCert()` *before* any
  `auth-type` / Floodgate logic even runs. Unsigned chains (LAN-only
  Bedrock devices, non-Xbox-signed clients) get disconnected with the
  exact message we've been chasing. The installer now flips this key
  based on the resolved Geyser auth-type:
  - `offline` → `validate-bedrock-login: false` (Bedrock joins with no
    Xbox sign-in).
  - `floodgate` / `online` → `validate-bedrock-login: true` (secure
    default; Floodgate provides a trusted chain).
- Added `scripts/patch-geyser-config.py` — a comment-preserving YAML
  patcher that handles the three cases cleanly: flip an existing
  nested key, insert a missing key under an existing section, or
  append a fresh `advanced.bedrock` block when neither exists.
- Fresh-install Geyser config also carries the key at the right value
  from the very first boot.

### Tests (11 new, 174 total)

- `test_minecraft_validate_bedrock_login.py`:
  - 7 unit tests on `patch-geyser-config.py` covering flip-in-place,
    comment preservation, insertion-under-existing-section,
    append-full-section, idempotence, restore-secure-default, and a
    realistic full Geyser config round-trip.
  - 4 installer integration tests locking in offline + floodgate
    fresh installs, real-sized-config patching, and offline → floodgate
    restoration of the secure default.

## 1.2.2

### Fixed

- **`Please log into Xbox to join this server.` still fired in 1.2.1
  even with `geyser_auth_type: offline`.** Root cause: Geyser delegates
  Bedrock authentication to Floodgate whenever Floodgate is loaded,
  regardless of the `auth-type` value in Geyser's own config. So even
  after 1.2.1 correctly wrote `auth-type: offline`, Floodgate was still
  demanding an Xbox XUID from every connecting client and kicking them.
- The installer now treats offline as a first-class mode:
  - **Skips the Floodgate install** when the resolved auth-type is
    `offline` (auto → offline path included).
  - **Removes any existing `floodgate-*.jar`** from `plugins/` on
    boot, so switching from `floodgate`/`auto-online` to `offline`
    stops kicking players on the very next restart instead of
    requiring a manual delete.
- `configure_geyser` (renamed from `configure_geyser_for_floodgate`
  since it's not Floodgate-specific) runs unconditionally, so the
  Geyser config still gets `auth-type: offline` written even when
  we skip Floodgate.

### Tests (5 new, 163 total)

- `TestFloodgateSkipWhenOffline` in `test_minecraft_geyser_auth.py`:
  5 behaviour tests locking in the skip, the stale-jar removal,
  that `floodgate`/`auto-online` still installs Floodgate, and that
  the Geyser config still lands correctly in offline mode.

## 1.2.1

### Fixed

- **Bedrock still hit "Please log into Xbox to join this server." after
  setting `online_mode: false`.** The Java side was correct (offline
  mode accepted the first join), but the Geyser config was pinned to
  `auth-type: floodgate`, which *still* requires the Bedrock client to
  be signed in to Xbox Live (Floodgate uses the XUID). Subsequent
  connections without a live Xbox session were kicked by Geyser.
- Added a new `geyser_auth_type` option with values
  `auto | floodgate | online | offline`. The default `auto` resolves to
  **`offline` whenever `online_mode` is `false`** (so Bedrock clients
  can join with zero sign-in alongside cracked Java clients) and
  `floodgate` when `online_mode` is on (preserves GeyserMC's
  recommended default for public servers).

### Tests (4 new, 158 total)

- `TestGeyserAuthPatch` gained 4 tests covering auto → offline in
  offline-mode, auto → floodgate in online-mode, explicit `offline`
  winning over online-mode, and explicit `online` patching over a
  floodgate config.

## 1.2.0

### Fixed

- **`signal only works in main thread of the main interpreter`** when
  sending console commands from the ingress panel's sidebar or via
  `bruh_minecraft.rcon_command`. The `mcrcon` PyPI package uses
  `signal.SIGALRM` for its handshake timeout, which isn't allowed in
  aiohttp / `asyncio.to_thread` worker threads. The add-on now ships
  a thread-safe RCON client at `scripts/rcon_client.py` that uses only
  `socket.settimeout()`, and the `mcrcon` dependency has been dropped
  from the Dockerfile. Panel, HA bridge, stats collector, and the
  `rcon.py` CLI all switch over.
- **"Please log into Xbox to join this server" even after setting
  `online_mode: false`.** MC 1.19+ requires a Mojang-signed chat profile
  unless `enforce-secure-profile=false`, and there was no way to turn
  that off from the add-on UI. Added a new `enforce_secure_profile`
  option (default `false`), exposed as an editable property in the
  panel's Server Properties tab, and auto-forced to `false` whenever
  `online_mode` is off so offline clients can't be bounced by this.

### Added

- **Offline / cracked-login mode just works.** Set `online_mode: false`
  in the add-on options and the server now accepts any Java username
  without an Xbox / Microsoft account — Bedrock clients keep working
  via Floodgate as before. Safe for LAN-only / family servers.
- **`allow_cheats` convenience toggle.** One click flips on
  `enable-command-block` and ensures `op-permission-level >= 2` so
  `/gamemode`, `/give`, `/tp`, `/summon`, `/fill` etc. all work once a
  player is OP'd.
- **`initial_ops` list.** Auto-OP the listed Minecraft usernames on
  startup via RCON (handles UUID lookup in both online and offline
  mode) — no more "how do I OP myself after a fresh install?"
- **Many more server.properties toggles exposed as add-on options:**
  `allow_nether`, `generate_structures`, `spawn_monsters`,
  `spawn_animals`, `spawn_npcs`, `prevent_proxy_connections`,
  `hide_online_players`, `resource_pack`, `resource_pack_sha1`,
  `require_resource_pack`, `max_world_size`,
  `network_compression_threshold`, `entity_broadcast_range_percentage`.
- **More editable keys in the panel's Server Properties tab,**
  including everything added above, `op-permission-level`, and the
  world-gen keys (`level-name`, `level-seed`, `level-type`).

### Tests (14 new, 154 total)

- `test_minecraft_rcon_client.py` — 4 tests: auth round-trip,
  multi-packet reply reassembly, bad-password ``RconAuthError``, and
  the key **regression guard** that the RCON client still works when
  invoked from a worker thread (the exact path that used to trip
  `signal only works in main thread`).
- `test_minecraft_properties.py` — 6 new tests covering
  `enforce-secure-profile` defaults / opt-in / offline-mode auto-force,
  `allow_cheats` coercion of command block + op level, the
  `resource-pack` triplet pass-through, and that all new managed keys
  actually render.

## 1.1.0

### Added

- **Bedrock MOTD matches your add-on MOTD.** No more "Another Geyser
  server." — Geyser's `motd1` / `motd2` are now rewritten to your add-on
  `motd` option (plus a "Powered by BRUH HA Apps" subtitle) every boot.
- **One-click HA integration setup.** The add-on now POSTs to the
  Supervisor's `/discovery` endpoint on startup, so a "Discovered: BRUH
  Minecraft" tile appears on Settings → Devices & Services. A single
  click adds all the sensors, buttons, and services.
- **Notify platform.** New `notify.bruh_minecraft_broadcast` entity that
  works with HA's standard `notify.send_message` service:
    - Plain message -> `/say` broadcast.
    - `message` + `title` -> `/tellraw @a <json>` with a bold gold title.
    - Newlines stripped, 256-char safety cap.
  Drop it into any automation like any other notify target.
- **Version stamp in the log.** `ADDON_VERSION` is baked into the image
  at build time and printed in the startup banner, so "am I running the
  latest build?" is answerable in one line.
- **Louder Geyser-patch logs.** The install-bedrock-support.sh now prints
  the config file's size/owner/mode, the before/after auth-type values,
  and a loud warning if the patch didn't produce `auth-type: floodgate`.

### Tests (12 new, 140 total)

- `TestHaDiscoveryAnnouncement` — 4 tests for the `/discovery` POST.
- `test_minecraft_notify.py` — 6 tests covering plain/say, title/tellraw,
  newline stripping, 256-char cap, empty-message no-op, TITLE feature.
- `TestGeyserAuthPatch` gained 2 tests covering motd1/motd2 patching.

## 1.0.6

### Fixed

- **"Please log into Xbox to join this server."** Geyser's default
  `auth-type` is `online`, which forces every Bedrock client to
  authenticate against Xbox Live — defeating the whole point of bundling
  Floodgate. The installer now patches `plugins/Geyser-Spigot/config.yml`
  to `auth-type: floodgate` on every boot:
    - Fresh install → stages a minimal config so Geyser uses Floodgate
      the first time it starts.
    - Existing `auth-type: online` / `auth-type: offline` → patched in
      place (indentation preserved, other keys untouched).
    - Already `floodgate` → no-op (idempotent).
- This is the final missing piece for painless iOS / iPadOS / Switch /
  Xbox / PS / Android LAN play.

### Added

- `tests/test_minecraft_geyser_auth.py` — 5 behaviour tests covering
  fresh install, default online config, already-patched config,
  missing-auth-type append, and indent preservation.

## 1.0.5

### Fixed

- **Bedrock LAN discovery now works.** The server started and Geyser bound
  to UDP 19132 correctly, but the world didn't appear in the **Friends**
  tab of Minecraft Bedrock (iOS, Android, Switch, Xbox, PS, Win10/11).
  Bedrock clients find local servers by listening for UDP multicast /
  broadcast pings on 19132, and Docker's bridge network drops those
  packets. Flipped `host_network: true` so the container shares the HA
  host's network stack directly and the pings reach LAN devices.
- This matches the upstream convention for Bedrock HA add-ons (e.g.
  `ha-spawn-point-bedrock`) and is the "obvious thing" I missed in 1.0.3 /
  1.0.4.

### Unchanged

- Ingress (management panel) still works because the Supervisor proxies
  it over a unix socket, not TCP.
- Manual "Add Server" connect-by-IP always worked, but now LAN auto-
  discovery does too.

### Added

- `test_host_network_enabled` regression guard.

## 1.0.4

### Fixed

- **Geyser + Floodgate downloads were 404ing** in 1.0.3 because the
  GeyserMC v2 API calls the Paper/Purpur/Folia build `spigot`, not
  `paper`. The installer now uses the correct slug and the downloads
  succeed. Bedrock clients (iOS, Android, consoles, Win10/11) can finally
  connect to the Java server on UDP:19132.
- **Fabric:** Floodgate has no `fabric` variant (Geyser-Fabric bundles
  Floodgate support natively), so we now install Geyser only on Fabric
  and log a clear "Floodgate skipped" message.

### Added

- New `test_installer_uses_spigot_not_paper_slug` keyword test.
- New `test_geyser_download_urls_resolve` live HEAD test that probes
  `download.geysermc.org` and fails loudly if a URL slug changes. Skipped
  automatically when the test host has no internet.

## 1.0.3

### Added

- **Bedrock cross-play is on by default.** New `enable_bedrock_support`
  option (default `true`) auto-installs Geyser + Floodgate so iOS, Android,
  Windows 10/11, Xbox, Switch and PlayStation players can join the same
  Java Edition world on UDP:19132 — no manual plugin install needed.
- Geyser + Floodgate are downloaded from GeyserMC's v2 API on every start;
  `If-Modified-Since` prevents needless re-downloads.
- Supported on Paper / Purpur / Folia (plugin mode) and Fabric (mod mode).
  Vanilla / Forge log a friendly warning and skip (use Geyser-Standalone
  separately, or set `enable_bedrock_support: false`).
- Six new tests in `tests/test_minecraft_scripts.py::TestBedrockSupport`
  lock in the default, the toggle behaviour, and per-server-type dispatch.

### Docs

- README and DOCS updated with a dedicated "Bedrock cross-play" section.

## 1.0.2

### Fixed

- **Crash-loop on first start.** `bashio` sources `set -e` + `set -u` +
  `pipefail`, and `load_config()` was attempting to write the RCON password
  to `/data/panel/rcon.secret` before `prepare_filesystem()` created that
  directory. The redirection failed silently, `set -e` killed the script,
  and s6 restarted the add-on over and over with nothing after
  `Loading add-on configuration` in the logs.
- Moved all RCON password IO into a new `ensure_rcon_password()` step that
  runs after `prepare_filesystem()` so the target dir is guaranteed to exist.
- Added `${SUPERVISOR_TOKEN:-}` so `set -u` can't abort if the Supervisor
  token isn't injected for some reason.

### Added

- `log_level` option now actually controls bashio verbosity: `load_config()`
  exports `BASHIO_LOG_LEVEL` based on the option, so `debug`/`trace` really
  produce extra output.
- Four regression tests in `tests/test_minecraft_scripts.py` that would
  have caught this:
    - `test_load_config_does_not_write_to_panel_state`
    - `test_ensure_rcon_password_runs_after_prepare_filesystem`
    - `test_supervisor_token_has_default`
    - `test_log_level_propagated_to_bashio`

## 1.0.1

### Fixed

- **Add-on would not start** with `s6-envdir: fatal: unable to envdir
  /run/s6/container_environment: No such file or directory`. The Dockerfile
  set a custom `ENTRYPOINT` (tini), which bypassed the HA base image's
  s6-overlay init. Without s6-overlay, the `#!/usr/bin/with-contenv bashio`
  shebang on `run.sh` had nothing to read, so the script exited before
  executing a single line.
- Drop the custom `ENTRYPOINT` so s6-overlay runs as PID 1 and signals +
  zombie reaping continue to work correctly.
- Remove the now-unused `tini` package from the image.

### Added

- 110-test suite under `tests/test_minecraft_*.py` covering config /
  Dockerfile / script quality, server.properties rendering, RCON parsers,
  the ingress panel API (aiohttp test client), the file-IPC bridge
  (round-trip + timeout cleanup), and the HA custom integration.
- Regression guard: `test_no_entrypoint_override` will fail loudly if a
  future Dockerfile edit reintroduces the s6 bypass.

### Changed

- Replaced two lambda GET handlers in `panel/server.py` with async
  functions to silence the aiohttp 3.13 `DeprecationWarning`.

## 1.0.0 — Initial release

### Added

- **Server types:** Paper, Purpur, Folia, Vanilla, Fabric, Forge — all resolved
  from upstream APIs, with `LATEST` / `SNAPSHOT` / explicit version support.
- **Jar caching** under `/data/server-cache` so repeat starts don't re-download.
- **Aikar-flagged JVM** tuning (toggleable), Java 21 runtime.
- **Ingress panel** with dashboard, live console (SSE), player management,
  editable server properties, plugin install/delete, and a backup browser.
- **Git-based world version control** with rsync-backed snapshots and UI restore.
- **tar.gz archive backups** as an alternative mode.
- **Crash auto-restart** with rolling rate-limit (5 restarts / 5 minutes).
- **Graceful shutdown** — RCON `save-all flush` + `stop`, 60 s grace, then SIGTERM.
- **HA custom integration** auto-deployed to `/config/custom_components/`:
    - 12 sensors (players, TPS, latency, uptime, version, MOTD, …)
    - 2 binary sensors (reachable, RCON reachable)
    - 4 buttons (Backup, Restart, Stop, Save)
    - 13 services (rcon_command, say, give, set_weather, set_time, backup_now,
      restart_server, stop_server, op_player, deop_player, kick_player,
      ban_player, whitelist_add, whitelist_remove)
- **Supervisor discovery** registers `bruh_minecraft` so HA auto-prompts setup.
- **RCON hardened:** loopback-only binding, auto-generated 32-char password.
- **Ingress auth awareness:** all panel paths are relative so HA's ingress
  proxy works seamlessly.
