# Boxes specifics

Boxes specifics: the store and its journal, who may ask what, the importer, the page's dragging, the integration's choices, brAIn's tools.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing anything under `boxes/`; add a note here, not in `CLAUDE.md`.

- **One writer, one function.** Every change, from the page, the integration or brAIn, is `Store.act(action, data, who)` (`panel/store.py`). It runs in one transaction, and a `BoxError` leaves nothing changed. `_set_progress` is the one place that says what progress means: above 0 is Active and started, 100 is finished, back below 100 is open with no finish date.
- **The journal is the undo.** Each act writes the rows it touched, before and after, as one entry. Undo writes the `before`s back, so it covers labels, moves that renumber a day, a whole import. A change after an undo deletes what redo held. A toast's Undo names its entry and is refused when something newer stands, or it would take back somebody else's change.
- **A finished box keeps its record.** Home Assistant's "Clear completed items" sends a delete for every completed item in `todo.boxes`; `todo.py` refuses it, because those rows are the household's history and costs.
- **A repeat moves on.** Finishing a repeating box clears its `repeat` and puts it on the next one, so reopening and finishing the old one again does not make two. `day` in the rule keeps the 31st through February.
- **The done day is `completed_date or date`.** Boxes imported from before finish dates were kept have none. The importer leaves it empty instead of inventing one; every total reads `done_day`.
- **The page answers only the ingress proxy and loopback.** Unlike BRUH panels that let the hassio network read them, this one is somebody's plans and costs, so it has no entry in `brain/panel/devloop/screen_targets.py` and no screenshots of it leave a house. `/api/ha/*` takes the token in `/config/.boxes/api_token` and only `store.HA_ACTIONS`.
- **`panel_admin: false`**, so every signed-in user has it. History names the user from the ingress proxy's `X-Remote-User-*` headers.
- **Today is the house's day.** `dates.set_zone` takes Home Assistant's time zone (`server._ask_house`), and the page draws "today" from the state it is sent, never the browser's clock.
- **Dragging is pointer events**, not HTML drag and drop, so it works by finger. A mouse takes a box anywhere, a finger only its handle, because a finger on the box is scrolling. Toasts hide during a drag: they sat over the drop bar and swallowed the drop. A slider rounds to 5, so the dialog sends progress only when the slider was moved.
- **brAIn has two tools**: `boxes_status` reads (`ANALYST_TOOLS`), `boxes_edit` is on `ANALYST_DENIED`, `GATED_MCP` (both copies) and `CONTRACT_REFUSED_TOOLS`. Voice has every service but `delete_box`.
- **Looking at it**: `python3 tests/manual/boxes_demo.py` serves the page with a made-up house. Nobody's real list goes in the repository, in a test or in a screenshot.
- **Untested**: the Morph cards on a real tablet.
- **The cards register only once Home Assistant's root element exists.** The frontend replaces `window.customElements` with its own registry while it starts, and a card defined before that is never found again ("Custom element doesn't exist", 3 loads in 4 when measured). `boxes-cards.js` waits on `whenDefined('home-assistant')`, with a timer for a page that has none.
