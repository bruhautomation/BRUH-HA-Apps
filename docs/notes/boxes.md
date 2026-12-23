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
- **Dragging is pointer events**, not HTML drag and drop, so it works by finger. A mouse drags at once; a finger holds the box for 350 ms first, because a finger that moves straight away is scrolling, and a `touchmove` listener that is not passive stops the page scrolling after that. Toasts hide during a drag: they sat over the drop bar and swallowed the drop. A slider rounds to 5, so the dialog sends progress only when the slider was moved.
- **brAIn has two tools**: `boxes_status` reads (`ANALYST_TOOLS`), `boxes_edit` is on `ANALYST_DENIED`, `GATED_MCP` (both copies) and `CONTRACT_REFUSED_TOOLS`. Voice has every service but `delete_box`.
- **A box's colour is a cue**: the ring it is ticked in and a dot, never the whole row. Everything a row can do that is not opening or ticking it is in its ⋯ menu (`openPop`), one menu shared with the header and the selection bar.
- **A dialog asks before it throws typing away** (`tryClose`, `dialog.unsaved`), and toasts and menus move into an open dialog, because a modal covers the page. Only the newest toast stands: an older one's Undo would be refused.
- **`many` is page-only**: one journal entry for a change to several boxes, on `MANY`'s fields or finish or delete. It is not in `HA_ACTIONS`, so nothing outside the page can delete a list in one call.
- **The one-line add is read in the page** (`readQuick`), and shows what it read before anything is added. Labels and rooms match only ones that exist; anything else stays as words.
- **`person` was added in 0.2.0** without raising the schema version, so an older app still opens the file. A journal entry from before has no `person`, and `_write` gives it an empty one.
- **The morning reminder** (`custom_components/boxes/reminder.py`) is the integration's, off by default, and says nothing on a day with nothing due.
- **The store name is BRUH Boxes; the sidebar, the entities, the slug and the page say Boxes.** brAIn compares sibling names without the BRUH (`siblings.plain`).
- **Looking at it**: `python3 tests/manual/boxes_demo.py` serves the page with a made-up house. Nobody's real list goes in the repository, in a test or in a screenshot.
- **Untested**: the Morph cards on a real tablet.
- **The cards register only once Home Assistant's root element exists.** The frontend replaces `window.customElements` with its own registry while it starts, and a card defined before that is never found again ("Custom element doesn't exist", 3 loads in 4 when measured). `boxes-cards.js` waits on `whenDefined('home-assistant')`, with a timer for a page that has none.
