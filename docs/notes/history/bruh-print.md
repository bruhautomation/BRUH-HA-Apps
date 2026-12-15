# BRUH Print: history moved out of docs/notes/bruh-print.md

## There is no CUPS in the container, and that is the design

The first cut left out `ESC c/d/e/g` (density) and `ESC h`/`ESC i` (text-speed / barcodes-and-graphics mode) on the theory that a byte sent to the wrong firmware is a wedged printer rather than a lighter label — and what shipped was every label printing at the printer's own defaults, which is the fast mode at normal density, and on ordinary thermal stock that reads as faint. The complaint was the labels, not the theory, so

A label is mostly white, so replacing each repeated blank line with one byte took a 375-line label from 31,886 bytes to 474 — of which about 370 were `ETB`, the one opcode in `protocol.py` written from memory rather than from something unambiguous. A firmware that does not read `0x17` as "repeat the previous line" gets a valid preamble and then 370 bytes it cannot use, and prints nothing: **there is no error to report, because the bytes were accepted** — the write returns its count, the status read answers, and the panel says `Printed 1 on the left roll`. The saving is real and it is three milliseconds of USB 2.0, which is not worth a guess.

It was called "a no-op by construction — the renderer already knows where the left edge is", which mistakes *our* state for the *printer's*: the manual says

## Read the manual. Three of this file's bytes were written from memory and all three were wrong

We sent binary 1 and 2, so on a Twin Turbo roll select may have been a no-op, which with two different stocks loaded means labels on the wrong-size roll and reads as bad alignment.

- **Four knobs could not answer where the printing starts, and the printer had already written the answer down.** The third report of "they aren't aligned" was the first one measured, and the measurement is why this is a feature rather than a fourth guess: a ruler printed through the real renderer and the real printer came out 672 × 375 dots with its ink inset **exactly 24 dots on all four sides**, and the photograph — deskewed against the printed ruler's own 5mm ticks, the one scale in the picture that cannot be wrong — read 18.26 px/mm across and 18.36 down against a die cut at 18.32 and 18.20. The renderer and the wire bytes were **proved correct before anything was changed**. What was left was one number: top margin 9.9mm where it should have been 5.2, bottom 0.3mm — the printer begins laying ink **4.7mm after the leading edge**, every label, with the last 4.7mm of the raster running off the end into the gap. 0.6.0 answered that with a signed feed and across offset, 0.7.0 added a lateral media position and a die-cut gap beside them, and 0.8.x had four boxes with four signs and four meanings and no way for a person holding a wrong label to tell which one was theirs. The owner printed, measured, typed, printed again, and asked for them to go. **They were right, and `gap_mm` is what proved it**: it was plumbed correctly, it changed the bytes, and it moved nothing — which is an answer and not a null result, because it means the printer *is* finding the sense hole on this roll and positioning every label relative to it. `ESC L` was only ever the maximum search distance the manual says it is. Three primary sources settle the rest: the manual's top of form is "the inter-label gap over the cutter bar", **beyond the head**, and a form feed "places the next label beyond the starting print position. Therefore, a reverse-feed will be automatically invoked when printing on the next label"; DYMO's own CUPS driver sends 156 `ESC` bytes as a reset, `ESC q` once per *document*, `ESC L` as the exact page height, blank rows as `ESC f` skips, `ESC G` per page and `ESC E` per document; and DYMO's PPD for the 2¼″ × 1¼″ label declares 1.5mm unprintable at each feed end. So a 4.7mm band is not firmware behaviour on DYMO stock — it is **this roll's hole sitting where DYMO's does not** (every label starts late, and no command reverses paper) or **the reverse feed after a tear-off not happening** (the first label of a job and nothing after it), and only a two-copy print tells them apart. Nothing typed into a box can.

## So the four knobs are one `Calibration`, and every field on it is measured

A **5mm pre-skip** was added on the theory that it made a negative start measurable and it did the opposite — the skip pushes the ladder's 0 further down a band that is blank either way, so both signs read 0 at the top and the one number that separated them was the one nothing printed; it also lengthened the sheet past one label, which lands copy 1's tail on copy 2's leading edge, where the second copy's top is read.

## The instrument is a label and it was rebuilt once, from its own rendered bitmap

Its first version put the copy number and the across ruler in the top 14mm and started the feed numbers at 15, which is exactly the band the top reading is taken in on the roll it was built for (9.7mm) — so a 4.7mm dead zone would have been typed in as 10, and the across ruler's own "0 5 10" sat where somebody would look for a feed number.

- **The question is where the printable area is, and every release up to 0.9.1 asked it as an OFFSET** (`panel/calibration.py`, `server._calibration_label`). That is the failure under all of them, and it survived two rewrites that were each about the right thing. 0.6.0–0.8.x answered a misaligned label by adding a box to type a millimetre into until there were four with four signs; 0.9.0 replaced them with one measured `Calibration`; 0.9.1 rewrote the instructions for reading it. None of them changed the shape of the question, which was *how far is raster row 0 from the die cut, and which way* — **and a distance-with-a-direction is not a thing drawn on a label**. It has to be inferred, from which end of a ladder got cut and from one copy compared against another, and the sign is exactly the part nobody can see. Hence three hypotheses that are identical from a photograph, six readings, two prints, and two of the six read from the opposite end of the label to the thing they were about. No wording could reach it: the instructions were vague because the question was.

## A rectangle IS drawn on a label, so print a grid over the whole printable area and read the four coordinates of the paper on it

`X1`/`X2` across

## The sheet is ONE label and longer than the label, and the overrun is the instrument

(`gap_mm` was plumbed correctly, changed the bytes and moved nothing, which is the measurement proving this printer *does* find the sense hole)

## Lining a roll up is a LOOP, and 0.10.0 shipped it as a form

The only route from a wrong reading back to a printed label was to close the dialog, find the bay, press a button on the card and re-open the wizard to an EMPTY form — so a millimetre out meant reading all four coordinates again.

## A printable area somebody CHOSE is a different claim from the paper's edges, and one field could not hold both

**0.11.0 shipped ONE of them — the trailing band — and the argument for that was wrong in a way worth writing down**: it said the printer starts where it starts, so the only band worth having is the one that evens out a late start, and asking for more at the top would only push the artwork further from centre. True of the feed axis, and it answers the wrong question — a person setting a border is saying where on the label the printing goes, not compensating for a machine, and the across axis has no dead band to compensate for at all.

## One rectangle, and the designer draws it rather than drawing around it

Four things used to be drawn on the canvas to aim away from — the stock's own `margin_mm` as a tinted band, a dashed rectangle inside it, a hatched strip where a 2.25" label overhangs a 2.24" head, and a hatched band at the leading edge this roll cannot reach — plus the held band beside it. Each was honest and each asked the same thing of a person: lay a label out, then move it off the parts that were never yours. They are

(the margin, the dead band, the head's shortfall, the four holds)

A caption survived that removal for two releases — `Drawing on 34 × 12.4mm of a 50.8 × 25.4mm label` — and it was the same shape of answer one layer up: two measurements with no relationship between them, where what makes them differ is a margin, a lined-up roll and any held edges, none of which is on that tab. So it could only raise the question it could not answer, on a line read every time the designer opens. The picture is the printable area, which is what the caption was there to say.

## The head is 672 dots whatever is loaded, and nothing knew where narrow media sits on it

A solid fill on the 0.56" wrap printed across **49% of the label** — measured off the photograph, 335 inked pixels of a 687-pixel label, ink starting 0.7mm in from one edge and stopping dead — while the 2.25" stock was perfect.

**And the 0.6.0 across offset could not express the fix, which is why the reporter's "I try and try and it doesn't do anything" was exactly right**:

## Printing is a service call, and the card gated it on the sensors

— which is how 0.4.0's "say what is missing" block turned into a card that could not print at all

— driven against the shipped card, the add-on answering `printed: 0` with the note "The printer did not answer." produced **`Printed 1. The printer did not answer.`** in green.

Twenty-one of these were reproduced as failures against the shipped card before anything was changed, which is the only reason to believe the tests hold them.

## A control that needs a tooltip to have a purpose gets a name instead

; Swap became `Swap to 1.25" × 2.25"`, which named the numbers and still explained nothing — a person reading it asked what the whole across/along business was for — so it is now a sentence in the Edit dialog, `These are the wrong way round`, under the two measurements labelled in words, where the thing it exchanges is on screen

## Every URL the panel emits is relative, because ingress mounts it under a prefix

0.1.1 shipped three absolute asset references and twenty-odd absolute `fetch` calls, which reached a real install as unstyled HTML with all five views stacked down the page and every preview a broken image — the CSS, the JS and the whole API 404ing together.

that convention was already in the repo and reading it was the whole job

## Nothing says it is listening above the call that would make it so

— which is BRight's `panel_port` bullet word for word, repeated in a new add-on by writing the obvious line in the obvious place

## A text box is fitted and placed by its INK, and the margin is 2mm

Measured on "Rice" in a 40 × 12mm box: 0.60 of the height before, 0.96 after.

## The designer previews the CANVAS, and everything else previews the sheet

For as long as the designer existed, a turned label put the box being held and the ink it described in two different places; latent while `rotate` was a select nobody touched, and reachable the moment every new label on a wrap stock took 90° from its stock.

## The Lovelace card is registered under a URL that changes with the file

and for two releases that was a fix to the wrong layer

## Nothing had ever executed the card, which is why it shipped broken twice

It was verified against the old behaviour first — reverting the trouble block produced fifteen failures — and it runs in CI's `layout` job.

## The panel was built at 1440px and used at 390px

Measured on the demo panel at 390 x 780 — an iPhone once Home Assistant's own header has taken its share — the top bar was **247px, a third of the viewport, before any content**: a `.wordmark` duplicating the host header one row above it, three status chips totalling 497px in a 362px row (so they wrapped) that **all three called `show('printer')`**, and tabs on a second row. `.design-bar` was another 269px in five rows, putting the canvas at y=590 with 166px of height; on Quick the `.preview-frame` began at **y=899, below the fold**, on the one tab whose whole purpose is type, look, print.

Chrome above content 247 -> 153px, pinned chrome 247 -> 96px, the design bar 269 -> 62px, the canvas top 590 -> 279, the Quick preview 899 -> 362.

## A control that is a mode does not deserve a slot on a phone's primary row, and `⌗ Snap` was both

`⟳ Rotate` moved the other way, into the props pane: it acts on the *selected element*, and every other per-element control already lived there (it sits with Duplicate and Delete — see the bullet on the three named rows).

## A word is what a tab is called, and five glyphs beside five words needed 485px

Measured on the real strip: at 390px the five tabs came out on two rows and at 320px on three — a third of a phone screen spent on navigation, above a tab whose whole job is type, look, print.

## A roll's name is somebody's, and nothing on the screen said so

**Showing the name on the design bar's picker button was tried and measured and reverted**: the bar is one flex line whose base sizes are the controls' own content, so a picker wide enough for a name pushes the add strip onto a row of its own — one row to two at 900px, two to three at 390px, 52px of chrome above the label being designed. 147px is what that row has.

## A picker answers "which of my rolls is this", and it was answering "what size is it"

`designStockFits`' row-count check caught it one release after it was written, which is the only reason that is a paragraph here rather than a shipped regression.

## A service mapped onto a route that only prints when told to is a preview with a green tick

`tests/test_bruh_print_services.py` drives the bridge into a real panel and asks the stand-in printer, not the mapping.

## Moved out in the December 2026 consolidation

What an old release did, how a bug was found, the tests that used to hold a rule, and rules a later one superseded, taken out of `docs/notes/bruh-print.md`; each fragment is the text that was cut, word for word, under the bold rule it came from. The rule itself stayed in the note, in the present tense, unless a note under the fragment says what replaced it.

### There is no CUPS in the container, and that is the design

> **Density and print quality ARE sent now, and for one release they deliberately were not.**

> **`ESC B 0` (dot tab) IS sent, and the reasoning that kept it out was wrong.**

> The test that was supposed to hold this asserted the compression *happens*; what replaces it walks a finished job the way a printer would, knowing only `SYN` and the escape commands, and fails on any byte such a reader cannot use.

### Read the manual. Three of this file's bytes were written from memory and all three were wrong

> — never sent before, so the shipped continuous stock was wrong in a second way;

### So the four knobs are one `Calibration`, and every field on it is measured

> **The two signs are read from different ends, and the first cut of this had it backwards.**

### The instrument is a label and it was rebuilt once, from its own rendered bitmap

> , and every one of those constraints is asserted off the rendered bitmap rather than described.

> It is drawn at the canvas's own 0,0 and to the canvas's own size now — it used to add the dead band back in by hand and subtract the held one at the other end, and both are inside `printable_box`.

### A rectangle IS drawn on a label, so print a grid over the whole printable area and read the four coordinates of the paper on it

> The stored `Calibration` and the whole send path are unchanged, which is the measure of how much of this was the question rather than the answer.

> ; 0.9.x asked for it directly and could not have it, that being the one region of the label with nothing printed in it.

> Every release up to 0.9.1 asked for an OFFSET, and a distance with a direction is not a thing drawn on a label: it has to be inferred, and the sign is the part nobody can see.

### The sheet is ONE label and longer than the label, and the overrun is the instrument

> repeat every 15mm rather than 0.9.x's pair-then-every-30, because

> The copy number went with the second copy.

### One rectangle, and the designer draws it rather than drawing around it

> **The head's shortfall stopped being a NOTE**, which is the shape of answer that tells somebody about a region after they have laid artwork into it. **It also removed an offset rather than fixing one**: the drag overlay's millimetres have always been the canvas's while the image under them was the whole sheet, so every box was offset by the margin in five places in `app.js` — a millimetre of drift that only showed on the smallest labels.

> `printable_feed_mm` and `drawable_mm` are the box's size, which means they now carry the margin too — they used to be the label less the dead band, and one name for two areas is how

### Which label you are drawing on is the paper, not a setting, and it is a BUTTON because a `<select>` measurably could not fit

> the button shows what the roll is CALLED, capped, and the dialog holds the sizes.

Superseded by the design bar's picker bullet (#1283), which the note now points to.

### One picture, where 0.9.1 needed two

> `CAL_HOLDING` keeps 0.9.1's three things a person cannot get off the paper, with "which of the two labels" replaced by "which of the two scales" now that there is one sheet.

### The head is 672 dots whatever is loaded, and nothing knew where narrow media sits on it

> The old across offset could not express the fix: `offset_raster` shifted artwork *within* the sheet, and the sheet here is 168 dots — pushing right only shoved ink off that sheet's own edge, and could never move the sheet further along the head. That is why the two were separate numbers, and why they are now **one**: there is a single left edge,

> **The old calibration label could not measure this either, structurally** — it drew to the *sheet*, and every mark it made was inside the 168 dots whose position is the question — so the one that replaced it is drawn to the whole print head by construction, and

### Printing is a service call, and the card gated it on the sensors

> Those options existed in `_find` from the first release and were documented nowhere.

> **And the card announced prints it was never told about**: `answer.printed || data.copies || 1` over `result?.response || {}` meant a call that came back with nothing to say rendered as `Printed 1`. A print nobody confirmed

### Which way text sits on a label belongs to the STOCK, not the job, and it is asked in ONE place

> It was nonetheless asked in three places for a release: the per-stock picker, a `Turn` select on the Quick tab and another in the design bar, plus a `Swap to 1.25" × 2.25"` button — and the person using it said, correctly, that they did not understand any of them.

### A control that needs a tooltip to have a purpose gets a name instead

> "Check it" is **Ask the printer** (and its tooltip says it prints nothing);

Superseded by #1446 (the button is named for what it returns); the note now names the current button.

> **In use** is disabled when there is only one printer, because a toggle that cannot be toggled is a control asking to be understood.

Superseded by #1280: the printer in use has a status line, and another printer's card carries only **Use this one**.

### `config[(0, 0)]` is not "the printer's interface", and hardcoding it took the read channel away

> so `Ask the printer` could only ever answer

> : this one was wrong for two releases with no way to see it.

### `build_app` is not `main`, and 0.1.0 shipped a panel that could not start

> Every route had a test, every width had a measure, and the add-on bound its port, logged `listening on 0.0.0.0:8097` and died on the next line: `run_app` type-checks `access_log_class` and `QuietAccessLogger` was a plain class with a duck-typed `log`. Nothing caught it because nothing ever handed the class to aiohttp — the tests constructed it directly (with one argument, where `AbstractAccessLogger.__init__` takes two and `log_format` has no default) and the demo panel CI boots called `run_app` without an access logger at all. The demo now serves exactly the way `main()` does, which is the actual guard; the test that reproduces it drives `AppRunner.setup()`, because the `issubclass` check lives in `Application._make_handler` and a synchronous `AppRunner(...)` construction passes against the broken code.

### `usb: true` is a manifest permission, not a setting, and four places told people to go and find it

> They name the power brick, the cable and a CUPS add-on holding the printer now, and `test_bruh_print_addon` greps all four for the old claims, because the wrong sentence is what gets copied into the next release note.

### Nothing had ever executed the card, which is why it shipped broken twice

> Every test it had was a grep of its source — the same failure `terminal_proxy`'s `pop` test is the canonical example of.

### The panel was built at 1440px and used at 390px

> At 390px the top bar was a third of the viewport before any content: a `.wordmark` duplicating the host header, three status chips that **all called `show('printer')`**, tabs on a second row, a five-row `.design-bar` and a Quick preview below the fold. The wordmark is dropped below 700px, the three chips become the one control they always were,

> (`Label, copies, font - 2.25" x 1.25"`)

Superseded by the summary bullet (*A summary is what is behind the fold*): the summary no longer carries the size.

> `measure-print-panel.mjs` carries the budgets as constants with the old numbers in the comment, measures the pinned chrome **after scrolling**, and gained a `phone-printer` run — no run had ever visited that tab narrow, which is how a 413px page in a 390px window survived: a `<select>` sized to its widest option was setting the row's min-content, and `.strow` needed `min-width: 0`, which is the same bug as the design tab's picker one selector over.

### A control that is a mode does not deserve a slot on a phone's primary row, and `⌗ Snap` was both

> , so `TestPanelUI` asserts the deleted sentences stay deleted.

### A roll's name is somebody's, and nothing on the screen said so

> which is the same rule that turned "Check it" into `Ask the printer`,

> **Showing the name on the design bar's picker button was tried and measured and reverted**: a picker wide enough for a name pushes the add strip onto a row of its own (one row to two at 900px, two to three at 390px), so the button stays capped and the name lives in the dialog.

Superseded by #1283: the design bar's picker shows the whole name with the size under it.

### A roll's actions are one row, main action first, and Forget lives inside "What it measured"

> (The "Count what is left" box under the rolls was replaced by a line on each roll: see `countBlock` below.)

### History shows a label's words whole, never a cut of them, and a roll with no count says what counting is for

> The stored title is the label's first words cut at 80 characters, and everything chosen from it failed the same way: the title alone, the rest after it cut again at 160 (1552), and a template's name in place of the rest made every print of one template that began alike an identical row. When

> , oldest first and a repeat once with its count: the row took only the newest's words, and dropped even those when they equalled its title, so every batch of one template read as the same row.

### Four knobs could not answer where the printing starts, and the printer had already written the answer down

> **Four knobs could not answer where the printing starts, and the printer had already written the answer down.** The printer begins laying ink 4.7mm after the leading edge on the measured roll, with the last 4.7mm of the raster running off the end into the gap; the renderer and the wire bytes were proved correct before anything was changed, and `gap_mm` (plumbed correctly, changed the bytes, moved nothing) proved the printer *does* find the sense hole, so `ESC L` is only the search distance the manual says it is. A late band is either **this roll's hole sitting where DYMO's does not** (every label starts late, and no command reverses paper) or **the reverse feed after a tear-off not happening** (the first label of a job and nothing after it), and only a two-copy print tells them apart. Nothing typed into a box can — four knobs with four signs and four meanings were the failure, and they are one `Calibration` now.

The whole bullet: the two hypotheses it names are the branches of `derive` in *So the four knobs are one `Calibration`*, and the grid that replaced the two-copy reading is *A rectangle IS drawn on a label*.

### History folds the same label printed in a row

> **History folds the same label printed in a row** (#1281): identical label document, stock and roll make one row dated by the last one (and since, wherever the prints fall: see the fold below), and its Print again prints one, so the fold spends nothing a separate row would not. A row whose title does not already say so names its template or the words on it.

Folded into *History folds every print of one label, not just a run of them*, which keeps the Print-again rule; the row's heading is now *History shows a label's words whole*.

### A picker answers "which of my rolls is this", and it was answering "what size is it"

> **The button's cap is the fix the earlier reasoning could not see** — a control that must not grow needs a CAP, not a shorter fact, so `.designstock` is capped and the name ellipsises inside it while the caret sits outside the truncation. **150px, and the width it is measured at is the whole story**: 180 was tried first off a sweep that started at 900px (where the bar holds one row up to 220) and 390px takes a *third* row at 180 — the phone is the binding width precisely because its bar has already given way to two, and those two are what `CANVAS_TOP_MAX` was measured against.

Superseded by #1283 (220px cap, the name wrapping over its size), folded into this bullet.
