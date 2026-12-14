# BRUH Bambu Studio: history moved out of docs/notes/bambu.md

What some rules in `docs/notes/bambu.md` cost to learn. None of it is needed to follow the rules; it is here for the next person who wonders why the panel, the card and failure detection work the way they do. The note's first bullet (the full Bambu entry) was left as written in the December 2026 consolidation, so its own history is still there.

## The panel

- **The panel's layout rules.** A vertical one-finger drag on the 3D view was taken by the stage as a scroll and never turned the view. A floating toolbar over the view's bottom edge was tried and dropped, because it covered the picks there.
- **Anything the panel redraws on its poll must be a node that outlives the redraw if it holds state a person set.** The ⓘ on failure detection was built inside `printerCard`, so every four-second `renderPrinters` replaced it with a closed one, which read as "it closes by itself". An absolute popup anchored at the ⓘ ran off the left edge under 640px.
- **The Studio tab on a touch screen never shows the browser's error.** The old `Could not reach the screen: ${e.message}` showed brAIn's screenshot harness's own refusal message to the person.
- **brAIn's listener is known to be stopped before anyone waits.** The task folder said "connected" while nothing claimed from it and a design waited 30 seconds to fail.

## Failure detection and the plate

- **Any other blind look, while the detection is otherwise watching, is calm and says why** (#1507).
- **A finished print's banner is one instruction.** The banner once said the plate clears itself while the finish look beneath said the part was still on it.
- **A blind look's instruction is written once, by the watcher.** The panel said clean the lens while the card said nothing is needed.

## Files and pictures

- **A print file is shown by `printName`.** The look marks on a layer line were first spaced a dot apart in pixels, which a later rule (narrow each button to the spacing when more looks than fit 40px apart sit on the line) superseded; the two are one sentence in the note now.
