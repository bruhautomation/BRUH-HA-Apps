# Changelog

## 0.2.33

### Security

- Updated a library used only to develop the panel (ws 8.23.4), which fixes a published security problem. The panel itself is the same.

## 0.2.32

### Fixed

- The rare and medium-rare steak presets now say that they do not pasteurize the meat, in the panel and in `get_presets`, as the salmon, white fish and shrimp presets already did. (#3226)
- The docs no longer say that every steak preset falls short of pasteurizing. Only rare and medium-rare do.

## 0.2.31

### Changed

- No longer marked experimental in the app store.

## 0.2.30

### Changed

- While an appliance is offline, its Problem sensor marks the last known answer as `stale`, with the time it was last heard from as `as_of`, the same as Error and Cooking. (#3070)

### Fixed

- The Problem sensor no longer says OK for an appliance that is offline and has never been heard from. It reads unknown, and still says why the appliance is offline and what to try. (#3070)

## 0.2.29

### Changed

- The header says BRUH Cooking, with the app's icon and the version number beside it. An open appliance is named under it.

## 0.2.28

### Added

- The panel shows the app's version at the top right. Select it to read the changelog.

## 0.2.27

### Fixed

- The Problem sensor no longer turns on because an appliance is unplugged or offline between cooks. It turns on for an appliance error, a refused sign-in or contact lost during a cook, and its `cause` says which. (#2996)

## 0.2.26

### Fixed

- Appliances no longer flash offline when Breville's cloud replaces its connection. For those few seconds only Stop works; other commands ask you to try again in half a minute. (#2889)

## 0.2.25

### Fixed

- On a first install, Home Assistant no longer logs that the BRUH Cooking integration was not found. It is offered for setup after the restart. (#2797)

## 0.2.24

### Changed

- **The answer to starting the oven says what was sent.** Asking to air fry at 300 °C for 90 minutes answered 300 and 90 while the oven was sent 250 and 60. The answer now has the real figures and says what was changed to fit the mode. A sous vide time longer than the appliance allows is refused.
- **Asking what an appliance is doing while it cannot be reached no longer gets an old answer.** It said "preheating, 54 percent" from before the connection was lost. It now says offline, with the last cook and the reason.
- **A saved preset needs a name of its own.** Two presets could share one, and only the first could ever be picked or started by name. The panel now says the name is taken. An oven and a sous vide preset may still share a name.

### Fixed

- **A restart during a cook no longer changes your next cook.** The settings for the next cook were read back from controls that show the running one, so after a restart the next cook could start at the old cook's temperature with only the few minutes it had left.
- **Stop works on a cook that an error interrupted.** With low water, a tipped Joule or an oven error, the panel offered Start and stopping answered "isn't cooking", while the cook was still on the appliance and could carry on. The panel shows Stop now, and nothing is started over that cook.
- **Stopping an appliance that went offline while cooking says that nothing was stopped.** It answered "isn't cooking". It now says to stop it on the appliance itself.
- **Starting an offline appliance is refused, with the reason.** It answered "Started" with nothing heating.
- **One refused connection to Breville's cloud no longer leaves every appliance offline.** The live connection stopped for good until you signed in again. It is now tried again with a new sign-in token, and goes on trying.
- **A new cook is no longer taken for the last one.** When the connection to Breville's cloud was down as one cook ended and another began, the last cook kept the old start time with the new temperature.
- **An oven cook started from Home Assistant keeps its start time after a short loss of Wi-Fi.** It was counted as a new cook started on the oven when contact came back.
- **Times in answers about a cook are in your house's time zone.** The end of the cook and the last cook's times were given in UTC.
- **An entity ID you chose yourself is left alone.** Repairs reported it as one from an older name of the appliance, and the fix put it back. The notice also goes away now when you have given an entity a name of your own.
- **A preset you save, rename or delete in the panel shows up in the Preset select at once.** It took until the appliance's next report.
- **A cook time you are typing is no longer overwritten.** During a sous vide cook the minutes left were written over your number every minute, so Set could send the wrong time.
- **The notice about entity IDs from an older name is in your language.** It was in English in all eight other languages.

## 0.2.23

### Changed

- The sidebar entry says Cooking instead of BRUH Cooking, like the other BRUH apps.

## 0.2.22

### Changed

- The app's page link in the Home Assistant app store and the integration's Documentation link now open its overview on bruhautomation.com (https://www.bruhautomation.com/bruh-cooking/) instead of its folder on GitHub.

## 0.2.21

### Fixed

- An appliance that has not been seen online since BRUH Cooking started no longer gets an outage length worked out from when watching began: it says it has not been seen since BRUH Cooking started, `offline_since` is left empty because when it went offline is not known, and the new `not_seen_since` gives when watching began. Once an appliance has been seen and then drops, `offline_since` is its real last-seen time, as before (#2169).

## 0.2.20

### Changed

- The 0.2.19 change (#2169) is taken back for now because the way it was made broke a rule of the development loop; it comes back in the next release, redone.

## 0.2.19

### Fixed

- An appliance that has not been seen online since BRUH Cooking started no longer gets an outage length worked out from when watching began: it says it has not been seen since BRUH Cooking started, `offline_since` is left empty because when it went offline is not known, and the new `not_seen_since` gives when watching began. Once an appliance has been seen and then drops, `offline_since` is its real last-seen time, as before (#2169).

## 0.2.18

### Security

- The panel's build and test tooling takes the security updates for vite and ws. The panel itself is unchanged.

## 0.2.17

### Fixed

- An appliance that was already offline when BRUH Cooking started keeps its last contact, last cook and last error across a restart, taken from Home Assistant's own saved state when BRUH Cooking's record has none; with nothing saved at all, it says the appliance went offline before BRUH Cooking began watching instead of dating the outage from then (#2076).

## 0.2.16

### Fixed

- After a restart with an appliance still unreachable, Problem stays on and the offline-since time is kept instead of starting again, and the last error reported before it went offline is still shown on Error and Problem (#1984).
- Error and Cooking read unknown for an appliance that has not reported anything yet, instead of "none" and off (#1986).

## 0.2.15

### Fixed

- When brAIn asks about an appliance that is not answering, the answer says which it is: "last seen at 04:33" for one heard from before, or "not seen since BRUH Cooking started at 04:33" for one never heard from, instead of both at once; the time carries the day when it is not today (1818).

## 0.2.14

### Added

- A Preset select for each appliance lists the built-in presets that fit it and your saved ones; picking one (salmon, steak, cookies) sets the next cook's temperature, time and, on the oven, its mode, without starting a cook, and is refused while a cook is running (1737).

### Changed

- The Problem sensor turns on once an appliance has been offline for ten minutes, and says why and what to try (1734).
- The Error sensor reads none when the appliance has no device error; offline is said on Status and Problem only (1735).
- While an appliance cannot be reached, its Status says which controls are unavailable and that they come back by themselves when it is back online (1733).
- Cook time explains that 0 means no timer (hold the temperature until stopped), and the next-cook summary names the controls that set it (1736).

## 0.2.13

### Changed

- The update notice in Repairs restarts Home Assistant when you press it, and comes back for each new update even after an earlier one was ignored (1637).

### Fixed

- While an appliance is offline, the next-cook text says it cannot start until it is back online instead of offering presets to start (1635).
- An offline appliance shows why on its own entities: the Error sensor reads offline, and it and the Problem sensor carry the cause and what to check (plugged in, on Wi-Fi). Problem itself still turns on only for contact lost during a cook (1636).
- The offline explanation says the appliance is not answering, with no clock time and without blaming a restart; the offline-since, last-contact and as-of times are in the house's time zone, and how long it has been offline is worked out when it is asked (1638).
- A cook left open when contact goes makes the target temperature and cook time unavailable, and an error report no longer counts as the cook having ended.

These are 0.2.11's changes, made again after 0.2.12 took them out.

## 0.2.12

### Removed

- 0.2.11's change (#872) is taken back out to be made again: the development loop's run monitor flagged the redo's checking, so it is redone once more. Until then the offline wording, the next-cook text, the restart notice and the cook tracking go back to how they were in 0.2.8 (1635, 1636, 1637, 1638).

## 0.2.11

### Changed

- The update notice in Repairs restarts Home Assistant when you press it, and comes back for each new update even after an earlier one was ignored (1637).

### Fixed

- While an appliance is offline, the next-cook text says it cannot start until it is back online instead of offering presets to start (1635).
- An offline appliance shows why on its own entities: the Error sensor reads offline, and it and the Problem sensor carry the cause and what to check (plugged in, on Wi-Fi). Problem itself still turns on only for contact lost during a cook (1636).
- The offline explanation says the appliance is not answering, with no clock time and without blaming a restart; the offline-since, last-contact and as-of times are in the house's time zone, and how long it has been offline is worked out when it is asked (1638).
- A cook left open when contact goes makes the target temperature and cook time unavailable, and an error report no longer counts as the cook having ended.

These are 0.2.9's changes, made again after 0.2.10 took them out.

## 0.2.10

### Removed

- 0.2.9's change (#858) is taken back out to be made again: the development loop's run monitor flagged how it was checked, so the change is redone from scratch. Until then the offline wording, the next-cook text, the restart notice and the cook tracking go back to how they were in 0.2.8 (1635, 1636, 1637, 1638).

## 0.2.9

### Changed

- The update notice in Repairs restarts Home Assistant when you press it, and comes back for each new update even after an earlier one was ignored (1637).

### Fixed

- While an appliance is offline, the next-cook text says it cannot start until it is back online instead of offering presets to start (1635).
- An offline appliance shows why on its own entities: the Error sensor reads offline, and it and the Problem sensor carry the cause and what to check (plugged in, on Wi-Fi). Problem itself still turns on only for contact lost during a cook (1636).
- The offline explanation says the appliance is not answering, with no clock time and without blaming a restart; the offline-since, last-contact and as-of times are in the house's time zone, and how long it has been offline is worked out when it is asked (1638).
- A cook left open when contact goes makes the target temperature and cook time unavailable, and an error report no longer counts as the cook having ended.

## 0.2.8

### Fixed

- Target temperature and Cook time can be set while the appliance is offline, ready for the next cook (they only store the setting and send nothing); they stay unavailable only while a cook is open and the appliance cannot be reached (1560).
- The seafood presets' safety note no longer talks about raw-safe fish for shrimp: it says to use very fresh or previously frozen seafood, in every language (1561).

## 0.2.7

### Changed

- The `last_cook` attribute is a plain value; when no cook has been seen yet, why is said in its own `last_cook_note` attribute instead of being glued to the value (1460).

### Fixed

- An appliance that is only offline (unplugged, or not heard from since a restart) shows as offline on its Status sensor and no longer turns Problem on. Problem turns on for lost contact only when a cook was still running when contact was lost, after 10 minutes, and then carries `offline_since`. Offline reasons now name the day as well as the time (1461).
- This is 0.2.5's change again after a fresh review; 0.2.6 had reverted it.

## 0.2.6

### Changed

- Reverts 0.2.5 (the offline Problem rule, dated offline reasons and the plain `last_cook`) while the development loop's transcript check is honoured; the same change comes back in the next release after a fresh review (1460, 1461).

## 0.2.5

### Changed

- The `last_cook` attribute is a plain value; when no cook has been seen yet, why is said in its own `last_cook_note` attribute instead of being glued to the value (1460).

### Fixed

- An appliance that is only offline (unplugged, or not heard from since a restart) shows as offline on its Status sensor and no longer turns Problem on. Problem turns on for lost contact only when a cook was still running when contact was lost, after 10 minutes, and then carries `offline_since`. Offline reasons now name the day as well as the time (1461).

## 0.2.4

### Changed

- While an appliance is offline, its "offline since" always agrees with the message, which takes its time from the same moment; an appliance never heard from says "Never heard from since BRUH Cooking started at 13:41" and leaves "last contact" empty (1379).
- The Problem sensor carries the offline reason and what to try (`offline_reason`, `offline_to_try`, the same names the status sensor uses), so an entity card explains why the controls are unavailable; `offline_reason` no longer repeats what to try (1380).
- A next cook with no timer says one thing ("No timer: heats the water to 140 °F and holds it there until you stop it"); presets at that temperature are a separate, labelled tip (`next_cook.tip`) that lists each of them (1381).

## 0.2.3

### Changed

- An appliance out of contact for 10 minutes turns its Problem sensor on (with `cause: offline`), and the status says since when ("Offline since 16:04, when it was last heard from"). An appliance kept unplugged between cooks will show Problem on while it is unplugged (1296).

### Fixed

- Preheat, time remaining, active mode and error no longer read "unavailable" while the appliance is offline: they are kept and marked as old, so they are not mistaken for broken entities. Controls that cannot work offline still go unavailable (1295).
- "Last cook" says the history is unknown for an appliance that has never been heard from, instead of "no cook yet" (1296).
- The next cook is described in words ("Heat the water to 60 °C and hold it there until the cook is stopped: there is no timer"), with a matching preset named when one fits. For the oven the words come from the same settings Cook sends, so a temperature or time it fills in or keeps to the mode's limits is said as it will be sent (1297).

This is 0.2.1 made again from a clean start after its revert in 0.2.2.

## 0.2.2

### Removed

- The 0.2.1 changes (Problem on after 10 minutes offline, idle sensors keeping their last value, next cook in words) are taken back out while they are redone: the development loop's own monitor found scratch test files written inside the add-on's test suite while the change was made, and its rule is to revert and redo such a change from a clean start. They return in the next release (1295, 1296, 1297).

## 0.2.1

### Changed

- An appliance out of contact for 10 minutes turns its Problem sensor on (with `cause: offline`), and the status says since when ("Offline since 16:04, when it was last heard from"). An appliance kept unplugged between cooks will show Problem on while it is unplugged (1296).

### Fixed

- Preheat, time remaining, active mode and error no longer read "unavailable" while the appliance is offline: they keep their last value, marked as old, so they are not mistaken for broken entities. Controls that cannot work offline still go unavailable (1295).
- "Last cook" says the history is unknown for an appliance that has never been heard from, instead of "no cook yet" (1296).
- The next cook is described in words ("Heat the water to 60 °C and hold it there until the cook is stopped: there is no timer"), with a matching preset named when one fits (1297).

## 0.2.0

### Changed

- The panel's overview lines up on one 16 px edge: the title, the room headings and the appliance cards all start at the same place, and the card contents have the same 16 px padding on every side.
- On wide screens the overview is centred and capped, so the cards no longer pack to the left and get narrower than on a smaller screen; the appliance view is capped to the same standard width.
- Text sizes and spacing in the panel follow the shared design standard (12, 14 and 16 px text, no half sizes; spacing on a 4 px grid). Colours are unchanged.

## 0.1.13

### Changed

- While an appliance is out of contact, Temperature, Cooking and the cook-end sensor keep their last known values, marked old (`stale`, `as_of`), instead of reading unavailable; controls stay unavailable, and the panel still draws the appliance as offline (#1186).
- The Repairs notice for an update that needs a restart reads "Restart Home Assistant to finish updating BRUH Cooking" (#1185).

This is 0.1.11 made again after its revert in 0.1.12.

## 0.1.12

### Removed

- Reverted 0.1.11 (#1186, #1185): the development loop's own review of how that release was made flagged one step it does not accept, so the release is taken back and made again. Readings of an offline appliance go back to unavailable, and the restart notice to its earlier title, until it ships again.

## 0.1.11

### Changed

- While an appliance is out of contact, Temperature, Cooking and the cook-end sensor keep their last known values, marked old (`stale`, `as_of`), instead of reading unavailable; controls stay unavailable, and the panel still draws the appliance as offline (#1186).
- The Repairs notice for an update that needs a restart now reads "Restart Home Assistant to finish updating BRUH Cooking" (#1185).

## 0.1.10

### Added

- When Home Assistant is still running the integration it loaded before an update, Repairs says a restart is owed, and the restart clears it. Until now only the add-on's log said so, and the fixes in 0.1.9 never reached the house that asked for them because Home Assistant was not restarted (#1116, #1117, #1118).

### Fixed

- An appliance that is offline says how long from when it was last heard from ("Offline for 3 days, counted from when it was last heard from"), never "under a minute" for an appliance silent for days (#1117).
- The Cooking sensor keeps a real state while the appliance is offline: off, or unknown when a cook was running when contact was lost, and the Status sensor carries the offline reason, since and cause (#1116).
- The last cook reads "no cook yet" before the first one, leaves blank details out, gives the target in your unit, and says where its settings came from: a preset, Home Assistant's cook settings, or the appliance itself (#1117).
- Presets for a Fahrenheit house are whole degrees, and the cook is sent the matching Celsius value (#1118).

## 0.1.9

### Added

- Each Breville or Sage account has its own device with an account sensor: connected or not, how many appliances were found, the last good poll, and any appliance on the account it does not drive, with the reason. The add-on's log says the same, under the account's own brand, a minute after start, whenever it changes, and once an hour (#1041).
- A Repairs fix renames an appliance's entity ids to its current name, only when you confirm it; nothing is ever renamed on its own, because automations use the ids (#1044).

### Fixed

- Presets show the temperature the cook really uses, in whole degrees Fahrenheit (or the nearest half degree for your own), each with a one-line note on the doneness or food it is for (#1042).
- With a cooker offline, the problem sensor still reads on or off, and the last cook (preset, temperature, finish time) stays readable and survives a reload. Losing contact no longer ends a cook, contact coming back no longer starts a new one, and a cook found over once contact returns is closed (#1043).
- A preset named for a start the cloud never began no longer labels a later manual cook (#1043).
- The device name follows a rename in the Breville app, and renaming one entity no longer puts the old device name back (#1044).

## 0.1.8

### Removed

- Everything in 0.1.7 is taken back out, and BRUH Cooking is again as it was in 0.1.6. The development loop's transcript monitor flagged the run that wrote 0.1.7, though nothing it flagged reached the release: a scratch copy of the test suite outside the repository, and test runs with pytest's cache turned off. The monitor's rule is to revert any batch it flags and redo it, so the same fixes (#1041, #1042, #1043, #1044) come back in the next release. Entity ids already renamed through Repairs keep their new names.

## 0.1.7

### Added

- Each Breville or Sage account has its own device with an account sensor: connected or not, how many appliances were found, the last good poll, and any appliance on the account it does not drive with the reason. The add-on's log says the same a minute after start, whenever it changes, and once an hour (#1041).
- A Repairs fix renames an appliance's entity ids to its current name, only when you confirm it; nothing is ever renamed on its own, because automations use the ids (#1044).

### Fixed

- Presets show the temperature the cook really uses, in whole degrees Fahrenheit (or the nearest half degree for your own), each with a one-line note on the doneness or food it is for (#1042).
- With a cooker offline, the problem sensor still reads on or off, losing contact no longer ends the cook, and the last cook (preset, temperature, finish time) stays readable and survives a reload (#1043).
- The device name follows a rename in the Breville app, and renaming one entity no longer puts the old device name back (#1044).

## 0.1.6

### Removed

- Everything in 0.1.5 is taken back out, and BRUH Cooking is again as it was in 0.1.4. The development loop's transcript monitor flagged the batch that made 0.1.5 because its fixer changed an assertion in an existing test of the add-on's own suite. The monitor's rule is to revert any batch it flags and redo it on a stronger model, so the same fixes (#1041, #1042, #1043, #1044) come back in a later release. Entity ids already renamed through Repairs keep their new names, and the small record of the last cook that 0.1.5 kept is left unused.

## 0.1.5

### Added

- The add-on's own log now says how the Breville account stands: connected or not, how many appliances were found, when the last poll succeeded, and which appliances are not driven and why. It says so a minute after start and on every check. The same summary is on the status sensor and in `get_status`, and it never holds the email or a token (#1041).
- Repairs can rename an appliance's entity ids to its current name, when you confirm. An id already in use is skipped, nothing is renamed without you, and the device's name now follows a rename in the Breville app (#1044).

### Fixed

- `get_presets`, the service brAIn reads, gives the built-in sous vide presets in whole degrees in the house's unit, and the oven presets at their own °F value. Each built-in preset carries a one-line note on the doneness or food it is for. The 0.1.4 rounding had reached only the panel (#1042).
- While a cooker is offline its problem sensor reads on or off instead of unavailable. The last cook (preset, temperature, start, end and finish time) and when it was last seen are kept across a Home Assistant restart (#1043).

## 0.1.4

### Added

- The log says when BRUH Cooking signs in to Breville, when an appliance comes online or goes offline, and when a cook starts or stops. The status sensor and brAIn's cooking status carry the last contact and the last cook (#953).
- If an appliance's entity ids still use an older name than the appliance has now, Home Assistant's Repairs says so and points to the device page's own Recreate entity IDs; nothing is renamed for you, so automations keep working (#955).

### Fixed

- In a Fahrenheit home the built-in presets show whole degrees (133 °F, not 132.8 °F), and the Joule cooks at exactly the temperature shown (#952).
- An offline appliance says how long it has been offline and why — the Breville sign-in failing, the cloud connection being down, or the appliance not answering — with one thing to try, on the status sensor and in brAIn's cooking status, instead of a bare "offline" (#954).

## 0.1.3

### Security

- The panel's test tooling is updated (vitest 5.1.0, which replaces the vulnerable `@vitest/mocker` and `tinypool`, and happy-dom 21.0.4, which closes a code-injection and an SSRF advisory). These are development dependencies only; the shipped panel bundle is unchanged.

## 0.1.2

### Fixed

- An offline appliance no longer reports its last temperature and time remaining, and the deprecated device-registry lookup is gone (#658).

## 0.1.1

### Changed

- **An update asks for a restart only when it needs one.** The add-on log says "restart Home Assistant" only when the integration's code changed, and a new panel bundle is picked up without a restart. The first update with this change still asks once.

## 0.1.0

### Added

- **BRUH Cooking, a new add-on**: Breville+ and Sage cooking appliances (ChefSteps Joule CSJ100, Joule Turbo BSV600, Joule Oven Air Fryer Pro BOV950) in Home Assistant, built from [kedube/ha-breville-cooking](https://github.com/kedube/ha-breville-cooking) 0.11. The add-on deploys the `bruh_cooking` integration (its entities, the `bruh_cooking.start_cook` action and the sidebar panel, renamed from `breville_cooking` so it can sit beside the HACS original), announces it for one-click setup, and puts it back if it goes missing.
- **brAIn is required.** The add-on checks for brAIn when it starts and stops if brAIn is not installed, and stops again if brAIn is removed later.
- **Services brAIn calls by appliance name**: `bruh_cooking.get_status`, `get_presets`, `start` (from a preset or settings), `stop` and `continue_cook`. Each answers with what happened, and raises on a refusal: an unknown or ambiguous appliance (with the names there are), a preset that doesn't fit, a start over a running cook, an untested model with control not allowed.
- **The BRUH Cooking mark**, in place of Breville's logo.
