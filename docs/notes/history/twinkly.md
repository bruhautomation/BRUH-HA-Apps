# BRUH Twinkly specifics: history moved out of docs/notes/twinkly.md

What some rules in `docs/notes/twinkly.md` cost to learn: the issue that asked for them and the first version that got them wrong. None of it is needed to follow the rules; it is here for the next person who wonders why the card, the preview or the flash limit reads the way it does. The add-on has not yet been tried on real lights, so every lesson here came from the fake (`tests/manual/twinkly_fake.py`), a real Home Assistant, or a screenshot.

## Drawing a look

- **A described look is layers, not code.** A first version of the flash limit counted flicker as a third of its base rate while drawing its parts at 7× with jitter, and let about 3.5 Hz through. That is why `_reversals` now bounds each layer by its quickest part as drawn, why `check_measured` counts turns on a drawn test tree as a second check, and why `_layer` and `_reversals` change together.
- **A described effect is `twinkly_design` `preview` then `save`.** brAIn's half came with #1846; the add-on's `preview_look`/`stop_preview` and the `layers`/`loop` fields came in BRUH Twinkly 0.1.4, which is why an older add-on answers `TWINKLY_TOO_OLD`.

## Writing, previewing and the memory

- **A preview that cannot start leaves nothing behind.** Before `Live.start` took a failed preview off the tree, a preview left registered with no stream made every later tap swap frames into nothing and report success.
- **A play must forget the cached status on every path.** The path that plays a look already stored returned without `forget_status`, so the integration's immediate refresh read the old look.

## The page answers the hassio network

- **The page answers the ingress proxy and loopback, and a GET or HEAD from the hassio network.** brAIn's screenshots of every BRUH panel come from the hassio network, and they were refused while the page answered the proxy alone. Before `/api/render` was on `READER_POSTS`, brAIn's picture of Create showed the refusal instead of the tree.

## The integration

- **After an action the coordinator refreshes at once, not debounced.** With `async_request_refresh` a light switched off read on for ten seconds.

## The page

- **A tree's card is laid out in the order a person uses it.** The order came from #1958, #2057 and a 390 px walk-through after them. The memory bar was an azure-to-gold gradient that meant nothing, and the card once said "Keep on these lights" and "None kept" beside seven stored looks, with nothing saying what kept meant; that is why it now opens with the one sentence about keeping and uses only the words Kept / Not kept / Keep / Stop keeping.
- **A new look never takes a saved look's name.** #1957.
- **On one column (under 900 px) Create's tree is pinned under the top bar.** #2058.
- **A gradient surface with text on it carries its colour too.** #1877: in the light scheme the Screens audit measured the stage note at 1.36:1 against a white page it never sits on, because the stage's night was only a `radial-gradient`.
