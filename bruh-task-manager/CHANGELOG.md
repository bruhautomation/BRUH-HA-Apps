# Changelog

## 0.2.16

### Changed

- The advice about swap names the app using the most memory, with its size, and says at what level the machine needs attention. The app, the Machine swap used sensor and brAIn all say the same. (#3237)

### Fixed

- Busiest app and Busiest app CPU always come from the same reading, so one no longer says nothing is busy while the other shows an app over 5%. Both refresh at least every five minutes and say when the reading was taken (`checked_at`). (#3236)

## 0.2.15

### Changed

- No longer marked experimental in the app store.

## 0.2.14

### Fixed

- The Runaway app sensor's count for each app includes the oldest episode in its list, which an update from 0.2.8 or older had left out. An episode that is listed but began before the count now says so in its reason. (#3090)

## 0.2.13

### Fixed

- The icon in the header and the browser tab is the app's own BRUH icon, the one the app store shows. It was a plain blue square with a pulse line.

## 0.2.12

### Changed

- The header says BRUH Task Manager, with the app's icon and the version number beside it.

## 0.2.11

### Added

- Select the version number beside the title to read the changelog.

## 0.2.10

### Added

- The machine's swap sensor carries `swap_state` and `swap_says`, the same plain verdict the app and brAIn give. (#3014)

### Fixed

- Runaway counts match how often the Runaway app sensor turned on, and say the date they start from. (#3015)

## 0.2.9

### Added

- The Runaway app sensor and the Settings tab now show which apps ran away in the last week and how often, even after a restart. (#2911)
- Swap now comes with a plain sentence saying whether anything needs doing, and names the apps to stop or restart when the machine is short of memory. (#2913)

## 0.2.8

### Added

- The Runaway app sensor now states its rule in words, and names any app with a high average that does not count, and why. (#2632)
- Swap is shown beside Memory at the top of the page, and there is a new Machine swap used sensor. (#2799)

### Fixed

- brAIn can read Task Manager's figures again; before, it was refused permission to open them. (#2634)
- A runaway app's reason now says how much of the machine it used at its most and for how long, instead of only "one CPU core". (#2633)
- On a first install, Home Assistant no longer logs that the BRUH Task Manager integration was not found. It is offered for setup after the restart. (#2797)

## 0.2.7

### Changed

- **Needs Home Assistant 2024.4 or newer.** It said 2023.6, where the app installed but its integration could not be added.

### Fixed

- **Level 2 names your apps again, and End works.** The Supervisor moved where it keeps app data in June 2026. Since then every app was listed as an "Unknown container" and ending any process was refused.
- **An app you stop because it is running away is no longer "running away" while it is stopped.** The banner and the Runaway app sensor stayed on for as long as the app was off, so an automation on that sensor missed the next one too.
- **A backup or a Supervisor restart no longer resets a runaway.** One failed answer ended every episode and started the clock again.
- **"Open the add-on's Info page" opens it.** The button led to "404: Not Found" on current Home Assistant versions.
- **The numbers you save on the Settings tab stay on screen.** They jumped back to the old ones after "Saved.", though the new ones had been kept.
- **End is never offered on the program that shuts an app down.** Two of the programs that keep an app running were missed, because Linux shortens their names.
- **Settings keep what you typed.** Saving one part put the old values back in the other, and a save the Supervisor refused threw your list away. A refusal now says why.
- **An empty or impossible number is not saved.** Clearing a field on Settings by accident set it to 10%, 1 minute or 2 seconds, and said "Saved."
- **You can use the page with a keyboard.** Every reading sent you back to the top of the list, and could swallow a click.
- **Groups opened by a search close again when you clear it.**
- **A Supervisor restart that was refused says so.** During a backup it said "The Supervisor is restarting."
- **The question before Stop says when the app comes back:** when the machine restarts, not Home Assistant.
- **The words on the blue buttons are easy to read in both themes.**

### Security

- **A switch you turned off stays off while the Supervisor is not answering.** During a backup, ending processes could be on again and your Never end these list empty, because the app went back to the settings it started with.
- **Other apps can no longer read the process list.** With Level 2 on, any app on the machine could ask for every process's command line, which can hold a password.

## 0.2.6

### Security

- **The page restarts, stops or starts an app, ends a process or changes a setting only from Home Assistant's sidebar.** Another app on the same machine could reach the panel directly; now it may at most look at it. Nothing changes for you.

## 0.2.5

### Changed

- The CPU and memory sensors are now named "Machine CPU" and "Machine memory used", so under the BRUH Task Manager device they no longer read as the add-on's own usage. Entity ids are unchanged (#2500).

### Fixed

- The log now says how each Restart, Stop or Start ended, not only that it was asked for, so a refused Stop no longer reads like one that happened (#2501).

## 0.2.4

### Fixed

- Busiest app, its CPU figure and its top ten now use each app's CPU averaged over five minutes, so short spikes just over 5% no longer keep a mostly idle app named for hours (#2416).
- The add-on's log now says when it starts (version and what it watches), when an app starts or stops running away, and when the Supervisor stops or resumes listing the apps (#2417).
- Most memory gets the same `sensor.bruh_task_manager_…` style id as the other entities; an install that got a generic `sensor.sensor_…` id is moved to it, unless you renamed it yourself (#2418).
- Most memory and Busiest app refresh their figures and top lists at least every five minutes instead of keeping their first reading (#2419).

## 0.2.3

### Added

- A Most memory sensor names the app using the most memory, with its size and a top ten by memory, so the biggest memory user no longer hides inside Busiest app's details (#2339).

### Fixed

- Busiest app and Busiest app CPU read unknown with a plain reason while any running app could not be measured, instead of showing a small number with no app beside it; Busiest app CPU now names whose figure it is (#2336).
- The CPU and busiest-app sensors write to history at most once a minute, and only on a move of a point or more or a change of app, instead of at once on every big swing between samples (#2337).
- Busiest app no longer keeps naming an app that has fallen below Home Assistant or below the busy floor; while the name is briefly held, a note says which app is higher right now and why the name has not changed yet (#2338).

## 0.2.2

### Fixed

- Busiest app no longer flips between two nearly idle apps: another app takes over only after leading clearly for three minutes, and below 5% of the machine it reads "Nothing notably busy" (#2247).
- Runaway app now catches an app holding one CPU core busy on a machine with several cores, which the whole-machine threshold alone could never reach; each runaway says why it counted (#2248).
- The sensors write to history about once a minute at idle instead of every 15 seconds, and the top list is kept out of the recorder (#2249).
- Runaway app keeps the last episode (app, peak, start and end) after it clears, or says none since when, and says when it last checked (#2250).

## 0.2.1

### Changed

- The app's page link in the Home Assistant app store and the integration's Documentation link now open its overview on bruhautomation.com (https://www.bruhautomation.com/bruh-task-manager/) instead of its folder on GitHub.

## 0.2.0

### Changed

- The header lines up with the page: the title, the CPU, Memory, Load and Up meters and the tabs sit on the same edges as the lists under them, instead of stretching across a wide screen on their own.
- On a phone the title and the meters scroll away with the page and only the tabs stay at the top, so a quarter of the screen is no longer taken up by a sticky header.
- On a phone an app is three short rows (name and labels, CPU beside memory, then its buttons) instead of a tall card, and a long name wraps instead of being cut off.
- In Settings, Level 2 is split into three clear parts: Level 2: show every process, End processes, and Runaway apps. The Never end these list and its Save button now sit together in one block.
- In the Processes tab the kind of group (App, Operating system...) and its explanation line up with the group's name.
- Spacing, text sizes and rounded corners follow the shared BRUH standard: nothing is smaller than 12px, buttons and fields are one height, and the small buttons are really smaller on a computer screen.

## 0.1.4

### Fixed

- On the Processes tab, the CPU and memory numbers line up on every row, including rows that have no End button.
- The CPU, Memory, Load and Up labels at the top now sit at the same height.

## 0.1.3

### Changed

- **The add-on says when Home Assistant needs a restart, and only then.** It compares the integration code Home Assistant loaded with what was just installed and says so in its log only when they differ. The first update with this change still asks once.

## 0.1.2

### Security

- **A name sent to the panel cannot forge a line in the add-on's log.** The app name and action a Restart or Stop request carries are written to the log with line breaks and other control characters replaced.

## 0.1.1

### Fixed

- **Level 2 could not start.** With Protection mode off, the add-on stopped
  at boot with `s6-overlay-suexec: fatal: can only run as pid 1`. Level 2
  shares the machine's process list, so the add-on is no longer process 1,
  and the base image's start-up program (s6-overlay) refuses to run
  anywhere else. The add-on now starts its own script directly.
- The Protection mode check uses bashio's new name, so the log no longer
  warns that `bashio::addon.protected` is deprecated.
- Start-up warnings no longer have doubled spaces where the text wrapped.

## 0.1.0

### Added

- **Level 1, apps.** CPU, memory, network and disk for every app, Home
  Assistant, the Supervisor and its plugins, measured by the Supervisor and
  updated every few seconds, with a history line per app. Restart, Stop and
  Start, each asking first and saying what it will cost (integrations that
  talk to the app, its sidebar panel, whether it starts again at boot).
- **Level 2, every process** — off by default. Switched on in Settings, and
  in effect once Protection mode is turned off on the add-on's Info page.
  Every process on the machine, grouped by the app it belongs to, with its
  CPU, memory and command line. The Settings page says what turning
  Protection mode off does, and ticks off the three steps.
- **End process** — a second switch, off by default. Only for processes
  inside apps; never Home Assistant, the Supervisor, its plugins or the
  operating system. Asks the process to stop first, and offers Force end
  only if it is still running five seconds later. A "Never end these" list.
- **Runaway apps.** An app above a CPU threshold for long enough is marked
  in the panel and turns on a Home Assistant binary sensor. Nothing is
  stopped automatically.
- **Home Assistant integration** with sensors for the machine's CPU and
  memory, the busiest app and its CPU, and the runaway binary sensor.

### Security

- The AppArmor profile denies reading any other process's environment or
  memory, so Level 2 cannot see other apps' tokens or passwords.
- The add-on rates 5 in the add-on store, not 6: `host_pid` costs two points
  whether or not Protection mode lets it take effect.
