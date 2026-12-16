# BRUH Cooking specifics: history moved out of docs/notes/cooking.md

What each rule in `docs/notes/cooking.md` cost to learn: the release that got it wrong, the report that showed it, and the tests that once held it. None of it is needed to follow the rules; it is here for the next person who wonders why an offline appliance, a preset or a restart notice reads the way it does. Pointers to tests under `tests/` name files that were removed in November 2026 with the old suite; the rules they enforced still hold.

## The import and the rename

- **The domain is `bruh_cooking`, never `breville_cooking`.** `tests/test_cooking_addon.py::TestTheRename` grepped for a leftover of the old domain, and the built bundle was checked for the new websocket command names.
- **The add-on is a script and has no panel.** With no ingress and no port it had no watchdog URL, so `TestWatchdog` (the repository's every-add-on-is-watched test) exempted it.

## Tests

- **Two suites the repository's stubbed Home Assistant cannot run.** CI once had a `cooking` job that ran `bruh-cooking/tests` and vitest when `bruh-cooking/` changed, and failed when the committed bundle was not the one the source builds; `.github/workflows/ci.yml` today runs only Checks, hassfest and AppArmor. `tests/test_addon_service_responses.py` imported the integration under the repository's stubs to prove every service brAIn calls was registered to answer, which is why the package was first held to Python 3.11.
- **An offline appliance reports no readings, and the registry is never asked by identifiers.** When this was written the real-HA suite could not be run where it was written (the pinned test package did not build there), so the note said to run it in CI before trusting it.

## The restart after an update

- **A restart nobody made is said where people and brAIn look, not only in the add-on's log.** 0.1.9's fixes did not show on the house that reported them: every number the walkthrough quoted (132.8, 134.6, 125.6 °F) is what 0.1.8's `get_presets` answered and 0.1.9's cannot, so Home Assistant was still running the integration it loaded before the update, and the only thing that said a restart was owed was a line in the add-on's log (inferred from those numbers; the house's own record was not read). That is what brought `restart.py`, `deployed.json` and brAIn's `restart_needed`.
- **The check only exists in Home Assistant once 0.1.10 has been loaded.** #1184 quoted the presets of 0.1.8, still running; #1185 is where brAIn took over the first restart owed, in `cooking_status` and then in its own Repairs issue (`cooking_restart_required`), because Cooking's own issue could only come from a loaded copy that has `restart.py`.
- **The restart notice is fixable and raised per update** (#1637). Before it carried `data.for`, "Ignore" on one update's notice hid every later one in that run: Home Assistant keeps a dismissal when an issue is raised again under the same id.

## Presets

- **A sous vide preset cooks the whole degree it shows, on every path that says it.** 0.1.4 rounded the panel and the cook and left `get_presets` converting unrounded (125.6, 132.8 …), which is where "one function per rule" came from.
- **The seafood note fits shellfish** (#1561). `NOTE_RAW_SAFE_FISH` was fish-only wording, shown on shrimp.

## Offline and out of contact

- **How long is said from `last_contact`, the time shown beside it.** 0.1.9 counted from `offline_since`, which was set only when the change to offline was seen, so an appliance already offline when Home Assistant started said "Offline for under a minute" on every read, beside a cook days old (#1117). #1818: "not heard from at all yet, for at least 4 h 53 min" beside a start time read as two answers, so the live text now names which clock the duration runs from.
- **`offline_since` and the time the text names are one value.** There was a separate `offline_since` clock, set only when the change to offline was seen, so an appliance offline from the start had an empty field beside a text giving a duration and a time, and one that dropped later had a field hours from the time in the text. `watched_since` kept in `.storage`, and `last_error` kept beside it, came from #1984: a restart had started the watch again and turned Problem off for another ten minutes, and started from a blank status.
- **Readings keep their last value, marked as old; controls go unavailable** (#1186, and #1986 for an appliance never heard from).
- **That record is written only when something is seen.** 0.2.16 dated an outage from the restart that began watching for an appliance already offline when the record began to be kept (#2076); the adoption from the Status and Error sensors' restored states followed.
- **Out of contact is said with a time, turns Problem on after ten minutes, and leaves no cook-only entity unavailable** (#1295, #1296, #1461, #1734). #1461 limited Problem to a cook left open, so an appliance unplugged between cooks never read as a fault; a house then read Problem off beside an appliance unreachable for most of an hour (#1734), and Problem became "out of contact ten minutes", cook open or not. #1460: a value glued to its explanation ("unknown: it has not been heard from yet…") read as a status line, so `last_cook_note` is its own field.
- **The offline attribute text names no clock time** (#1638). A time in a sentence is frozen in one zone and one day: it read as UTC beside a UTC `offline_since`, and a bare "14:05" read the next day pointed at the wrong one.
- **The two settings numbers stay editable while the appliance is offline** (#1560). #1562 asked for offline to be said and needed nothing new: the status sensor already stayed available in state `offline` with the reason and the thing to try.
- **Offline is said on Status and Problem, never on Error** (#1635, #1636, #1735). 0.2.13 gave the Error sensor an `offline` state of its own with the offline attributes, which a house read as Status said twice (#1735), so it went back to `ERROR_OPTIONS` and `none`.
- **Whether a cook is open is one rule, `coordinator.cook_open`.** 0.2.8's settings numbers read `status.active`, which reads inactive whenever the appliance is offline, and so stayed editable over a cook left open as contact went.
- **An unavailable control is explained where it can be read** (#1733, #1736, #1737).

## The account

- **The account says how it stands, in Home Assistant and in the add-on's log.** 0.1.4's add-on log said nothing about the account, which is why run.sh's `report_accounts` reads the integration's account file.

## Entity ids

- **Entity ids are never renamed on their own.** `BrevilleEntity.device_info` was once built once in `__init__`; it re-registered the old name every time an entity was re-added, which a rename of one id does, and undid the rename for the rest.
