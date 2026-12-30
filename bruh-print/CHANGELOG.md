# Changelog

## 0.16.9

### Added

- History has a search box. It finds a label by its words, by what its barcode or QR code holds, and by the name of its template. (#3231)
- The Quick tab shows your saved templates beside Text. Select one to fill it in and print it. (#3233)

### Changed

- On a tablet-width screen the header shows one roll: the one text prints on, with its name. The other is on the Printer tab. (#3230)

### Fixed

- On a laptop the header is one row, or two rows that line up, and roll names have more room. (#3230)
- A numbered template left open moves **From** on when a number is printed somewhere else, unless you typed **From** yourself. (#3233)

## 0.16.8

### Changed

- No longer marked experimental in the app store.

## 0.16.7

### Added

- History can print a label again with today's date when the label carries the day it was printed. It shows both dates first. It is not offered when the label also holds another date or a time, such as a use-by date. (#3076)

### Changed

- A History row names the label it was printed on once that roll has been changed, and says when printing it again uses the other roll. (#3075)
- `{{date}}` and `{{time}}` use Home Assistant's time zone, read each time the app starts. (#3076)

### Fixed

- A numbered batch says why it holds more labels than its title, such as "29 lessons, 41 labels: 12 printed twice". (#3073)
- History rows with the same words say what differs. Prints of the same label fold into one row, whichever roll they came from. (#3074)

## 0.16.6

### Changed

- The header says BRUH Print, with the app's icon and the version number beside it, on a phone too. Select the version to read the changelog. It was at the bottom of the page before.

## 0.16.5

### Added

- The app's version is at the bottom of every tab. Select it to read the changelog.

## 0.16.4

### Fixed

- Printed today starts again at midnight in Home Assistant's time zone, by itself. Restart Home Assistant once after updating. (#3001)

## 0.16.3

### Added

- The dashboard card now offers your saved templates in one row above the text box. Choose one to fill in its fields, then press Print. Restart Home Assistant once after updating. (#2898)

### Changed

- Cards already on your dashboards get the row too. A card saved in the visual editor before gets it once you switch on "Offer the saved templates" there. (#2898)

### Fixed

- A card made for one template now shows the template's own number of copies. The box said 1 while the app printed more. (#2898)

## 0.16.2

### Fixed

- A batch in History now names only the numbers it printed, such as "Jars 4–5, 9", instead of everything from the lowest to the highest. (#2884)

## 0.16.1

### Added

- A Food template is included: a name, an optional weight, today's date and an optional use-by date, printed on whichever label is loaded. (#2813)

### Changed

- On the Quick tab, the link that switches rolls now names the other roll's label and its size. (#2619)

### Fixed

- When a print is refused, the app's log now says why in words, on one line. (#2798)
- On a first install, Home Assistant no longer logs that the BRUH Print integration was not found. It is offered for setup after the restart. (#2797)

## 0.16.0

### Added

- **A note when the font cannot draw a character.** Chinese, Thai, Hindi and most emoji print as empty boxes. The preview and the answer to an automation now name them.
- **Automations can name a label the way the panel does.** `stock` takes the name or the part number shown on the Printer tab, as well as the id the panel never showed.
- **Hidden labels** under the stock list brings back a built-in label you hid. **Delete** now asks first, because a label's size and lining up go with it.

### Changed

- **Edit design changes the template you opened.** The save dialog offers **Save changes**, so automations, voice and the card print the new design. It used to make a second template of the same name that nothing printed. **Save as a new template** is there too, and asks for a name no other template has.
- **BRUH Print now asks for Home Assistant 2024.4 or newer.** Its integration could not load on anything older, so the app installed there and its actions, sensors and card never appeared.
- **The Configuration tab says what each option really does.** *Default label stock* and *Check the label against the roll* are used on the first start only and are changed in the panel after that, and turning off the Lovelace card keeps an installed card but stops updating it.

### Removed

- **The Compact print mode is gone.** It sent a command the printer reads differently, so a label came out garbled or not at all. A house that had it selected is back on Standard.

### Fixed

- **A template prints from the dashboard card again.** A card with `mode: template`, and any quick button with a `template:`, was refused by Home Assistant with "extra keys not allowed" as soon as the card knew what was loaded.
- **The dashboard card no longer throws you out of the box while you type.** The roll count moves a few seconds after every print, and the card rebuilt itself around it, so the end of the next label went missing.
- **The card's visual editor keeps everything you type.** It kept only the first letter of a title, a template name or a label stock.
- **Checking the paper tells the truth.** A LabelWriter that was ready answered "busy", and one that was out of labels or jammed was never reported. The button is now **Check paper**: a LabelWriter does not report its lid, so the panel no longer says it can.
- **The designer's Left, Top, Width and Height boxes take what you type.** Each key press rewrote the number, so 2.5 came out as 32.9 and clearing the box first left a sliver.
- **Typing on the Quick tab no longer replaces the design open in the designer.** Only **Open in designer** does that now.
- **The designer names the label the design is for, even when that roll is not in the printer.** It showed a loaded roll's name over another label's size.
- **Automatic text size keeps words whole.** *Frozen strawberries* could print as *strawberri* and *es* on two lines, because a cut word fits at a larger size.
- **A LabelWriter 550 is no longer mistaken for a 4XL.** The panel names the 550, 550 Turbo and 5XL correctly and says they are not supported: they take different commands as well as DYMO's own tagged rolls.
- **DYMO tape printers and postal scales are left alone.** A LabelManager or a scale on the same machine could be picked as the label printer.
- **Continuous tape can be used.** Quick and the designer had 1 mm to draw in. A new label on it is 50 mm long, and **Length along the roll** under **Label setup** changes that.
- **Print the last label again works from an automation.** `bruh_print.reprint` without an entry failed with "no such route"; it prints the most recent label, as its description says.
- **A reprint follows the roll.** If the rolls had been swapped since the label came out, printing it again was refused. It now goes to the side that holds that label.
- **A print asked for while the app is starting waits for it.** It was refused in the second before the app was ready. A request left over from longer ago than two and a half minutes is dropped, so nothing prints late.
- **A long run is not reported as "not answering".** After two minutes Home Assistant is told the run has not finished and to look at the printer before sending it again.
- **Home Assistant notices an unplugged printer and a stopped app.** The Problem sensor stayed off until somebody tried to print. An unplugged printer now shows within a minute and a stopped app within about three. Restart Home Assistant once after updating.
- **Rotation works in the action editor.** Picking one for `bruh_print.print_text` was refused as an invalid value.
- **Line breaks you type are kept.** An address typed on three lines, or sent by an automation, was reflowed into other lines. Text without line breaks is still arranged for the largest letters.
- **`bruh_print.print_test` checks the roll that is loaded.** Without a stock it was refused in a house that had loaded anything but the default label.
- **`{{date}}` in a card button prints the date.** The README showed a button with `date: "{{date}}"`, and the label came out with the braces on it.
- **Adding a label no longer replaces one you have.** Two names that differ only in punctuation became one label, and the second wiped the first and its lining up. A size that cannot be right, such as millimetres typed as inches, is refused with the reason.
- **History shows everything it keeps.** It listed 30 prints of up to 200, and **Clear the history** counted only those 30.
- **A long part number on its own is not cut off.** At a text size you set, a word wider than its box ran off both edges when it was the first or only word. It now carries on to the next line.
- **A roll that runs out still says it is running low.** When the count reached 0 the warning went away and the roll read *Not counted yet*.
- **A roll you never counted no longer reports 0 labels to Home Assistant.** Its sensor is unknown until you count it, so an automation that warns below a number stays quiet for a roll nobody counted and for an empty side.
- **A printer with one roll no longer prints a label meant for another roll.** A stock recorded for the right side, before the printer was plugged in or on the Twin Turbo it replaced, still counted as loaded, and its labels went onto the one roll without a warning.
- **Printed today counts today.** It counted the last 24 hours, so it fell during the day, stopped at 200 on a long numbered run, and went to 0 when the history was cleared. It now starts at midnight and only goes up.
- **Many copies of a template ask before they print.** Quick and Design already asked above ten labels; Templates asked only for a numbered run, so a typo in Copies printed them all.
- **A template with no words on it prints under its own name.** An asset tag or a QR label made from a template was called *(untitled)* in History, on the last-label sensor and on the dashboard card.
- **A number of copies that is not a number gets a plain answer.** It came back as an unexpected error asking for a bug report. The answer now says which value has to be a number.
- **The Printer tab fits a small phone.** Its first card stuck out of the column on a 360-pixel screen.

## 0.15.19

### Security

- **The panel takes a change only from Home Assistant's sidebar.** Another app on the same machine could reach the panel directly; now it may at most look at it. Nothing changes for you: the sidebar, the dashboard card, the actions and brAIn work as before.

## 0.15.18

### Fixed

- The dashboard card no longer shows "Custom element doesn't exist" on some page loads. It now waits for Home Assistant's page to start before it registers.

## 0.15.17

### Fixed

- Templates pick up the next number from History, so a run printed from the designer, with Edit or with Print again moves the template on: after a run of 33–57 it offers 58. A reprint of an old number, or a label that only shares a number with a template, no longer moves it (#2269).
- The two roll pills in the laptop header have room above and below their two lines (#2270).
- History rows no longer show a text box's size in millimetres; an empty box adds nothing to a row (#2271).

## 0.15.16

### Changed

- Reverts 0.15.15's changes (#2269, #2270, #2271) while the development loop redoes them: its monitor flagged the run that made them. They return in the next release.

## 0.15.15

### Fixed

- Templates pick up the next number from History, so a run printed from the designer, with Edit or with Print again moves the template on: after a run of 33–57 it offers 58 (#2269).
- The two roll pills in the laptop header have room above and below their two lines (#2270).
- History rows no longer show a text box's size in millimetres; an empty box adds nothing to a row (#2271).

## 0.15.14

### Changed

- The sidebar entry says Print instead of BRUH Print, like the other BRUH apps.

## 0.15.13

### Changed

- The app's page link in the Home Assistant app store and the integration's Documentation link now open its overview on bruhautomation.com (https://www.bruhautomation.com/bruh-print/) instead of its folder on GitHub.

## 0.15.12

### Fixed

- The card's two roll tiles say the same thing in the same words: the chosen roll "Your text prints here", the other "Tap to print here instead" (#2159).
- Printer › What is loaded shows both rolls the same way: one plain size line each and the same buttons in the same order, Full roll included; for a stock that does not say how many labels a roll holds, Full roll asks once and remembers it (#2160).
- History says what differs between prints of the same words (the text size, alignment, font or the like) instead of repeating "Same words, a different layout" on every row (#2161).

## 0.15.11

### Fixed

- A numbered template opens with From one past the last number it printed, and says where the last run ended, even when that run was printed before the template kept its number or the template was saved again; a reprint of an old label does not move it on (#2067).

## 0.15.10

### Changed

- Roll counts no longer use "left" to mean remaining: the Printer tab's button is now "Count this roll", counts say "remaining", and the status chips say "350 labels" (#1971).
- On wide screens the Quick tab's Print button sits right under the text box, with the label, copies and font options after it (#1972).

### Fixed

- The dashboard card's Print button is dimmed and says "Type something to print" while the text box is empty, matching the Quick tab (#1970).

## 0.15.9

### Changed

- The roll pill at the top of every tab is one line, "Text prints on: Left roll · N left", and names the other roll only when it is running low; nothing in it looks like a link (1804).
- A healthy printer's page opens on a short status line and the two rolls, each with what is loaded and how many labels are left; the paper check, connection info and lining up are folded away, and both roll pickers show the stock's name with its size on the line beneath (1805).

### Fixed

- History rows whose words are the same but whose labels differ say how (the code they hold, the stock, or a different layout), and the same label saved in another shape by an older release folds into one row (1803).

## 0.15.8

### Changed

- History: a batch of one template printed with different words lists each label's words, and a label printed more than once shows once with its count, so batches can be told apart; numbered runs keep their range title (1723).
- A numbered template remembers the last number printed: its From field starts at the next one, keeps leading zeros, and says "Last run ended at N" (still editable) (1724).
- A roll whose labels are narrower than its backing reads in plain words ("0.75" × 2" labels"), with the backing and print size behind a Details toggle on the Printer tab, and the card's roll tile fits on one line (1725).

## 0.15.7

### Changed

- The card's two roll tiles are the same height on a phone: instead of a badge squeezed into one, the roll that prints typed text says "Typed text goes here" and the other "Tap to print text here" (1627).
- History shows a label's whole text, wrapped, instead of a title cut at a fixed length, and a template's name on its own line, so two labels that start the same way can be told apart (1628).

### Fixed

- A roll whose name gives a size typed with curly quotes (as a phone keyboard writes them) is now read, so What is loaded says it is that label on a wider backing and what the roll is set to print, instead of a size that contradicts the name. Every size the add-on writes uses the same inch mark and ×, and continuous tape reads "wide, continuous" (1629).

## 0.15.6

### Changed

- A roll with no count says what setting it does ("Tell me how many are on the roll and I'll warn you before it runs out"), and a counted roll shows "N left" in the top bar and the phone status chip (1551).

### Fixed

- History rows show the part of the label's text that follows the title, so similar prints can be told apart (1552).

## 0.15.5

### Changed

- A roll with no count shows a "Set labels left" button with "Not counted yet" beside it, instead of a small line of text that had to be tapped (1448).
- The printer card's buttons say what they do: "Check paper and lid" and "Show connection info", each with one line saying what it will do, and the paper-and-lid answer replaces that line once asked. Dots, resolution and serial moved into the connection info (1446).

### Fixed

- On a narrow card the "prints text" badge drops under the roll's name instead of running past the edge of its tile (1447).

## 0.15.4

### Added

- A template with a number prints a run: From and To, with a line such as "Prints 28–52, 25 labels". The run is one row in History (1366).
- The Lovelace card can list your saved templates to print from (`show_templates`, off by default) (1367).

### Changed

- History folds every print of the same label into one row ("3 prints, last Nov 21") with one Print again, and "Open" is now "Edit" (1364).
- Each loaded roll says "About N left" or "Not counting yet — tell me how many are on it", and that line is the button that sets the count; a low roll is marked in the header, on the Printer tab and on the card (1365).
- The card's roll tiles are the same height at every width, and "prints text" is a small badge beside the roll's name (1367).
- A roll whose name gives a label size different from its stock size says why ('0.75" × 2" label on a 1.0" backing') instead of showing two figures that disagree (1368).

## 0.15.3

### Fixed

- The label picker on the Design bar shows the whole label name with its size, wrapping on a phone instead of cutting it to "Address …", so two labels can be told apart (1283).
- The dashboard card's roll tiles say "Left roll" and "Right roll", mark the roll text prints on, and show "about N left" only when counting is on. "Not counted" is gone (1284).

## 0.15.2

### Fixed

- The roll chip at the top says which roll is which in words ("Left: Address Labels · prints text") instead of bare L and R with sizes, and marks the roll text prints on (1279).
- The printer card shows its status on its own line. "Ask about paper and lid" says what it does and puts its answer in that line. A printer that is not in use shows only "Use this one", and "Line up again" is a smaller button (1280).
- History folds identical prints in a row into one ("I am THANKFUL for ×3, last Nov 13"), and shows the template or the label's words. Print again on a folded row prints one label. Clearing the history says how many prints it removes (1281).
- On Quick, the disabled Print button says what it needs ("Type something to print"), and the "Prints on" line switches rolls when two are loaded (1282).

## 0.15.1

### Fixed

- The Print button on the dashboard card is readable on Home Assistant's default blue: its label measured 2.6 to 1 against the fill and is now 4.8 to 1. The card's error text is darker too (1233).

## 0.15.0

### Changed

- The panel follows the shared look every BRUH panel now uses: one centred page column, with the top bar, the tabs and the content starting and ending on the same edges at every width, and body text at 14 pixels instead of 15.
- The Printer tab's sections (Printer, What is loaded, Label stock, Settings) are spaced apart and each holds its content in a card. Settings is one card, no wider than a form needs to be, instead of bare fields with a line of text far narrower than the menus under it. The label stock list and the History list are each one card with a line between rows.
- On Quick, the Print button and the "Prints on" line sit in a card of their own. On Design the add buttons wrap instead of running off the edge on a phone, and Print takes its own full-width row.
- Buttons, text boxes and menus share one height and corner, text is one of four sizes, and the panel uses the same three screen-width breakpoints as the rest.
- The Lovelace card follows the shared card layout: 16 pixel padding, a 16 pixel title, 14 pixel text, 44 pixel buttons with 8 pixel corners, and the theme's own primary colour on the Print button.

## 0.14.11

### Fixed

- Template titles and the other small headings now use the app's own size (15 px, semi-bold) instead of the browser's default, so the template pane's title lines up with the list beside it.

## 0.14.10

### Added

- A `bruh_print.choose_label` service sets which loaded label a text print uses when it names none. The panel's Quick tab and the dashboard card both show and change this one choice, so they always name the same roll; an automation's text print without a stock follows it too (#1174).

### Changed

- Printer tab: each roll's actions are one row with the main one first; "Forget the lining up" sits with the numbers it throws away; counting is a box under the rolls that says what counting gives you (#1173).
- History rows show a small picture of each label, a date line with the count and roll, and a button that says how many it will print (#1171).

### Fixed

- The card and the Quick tab no longer disagree about which roll text prints on (#1174).
- With nothing typed, the Quick preview says "Your label appears here" and Print waits for text; a request that gets no answer says "BRUH Print did not answer. Check that the add-on is running, then try again." instead of "Failed to fetch" (#1172).

## 0.14.9

### Fixed

- Every text on the Lovelace card reads at 4.5:1 or better in light and dark: the Print button, the "printing on this" label and the printer chip take colours made from your theme's text colour instead of its blue and grey (#1101).
- With label counting off, each roll tile on the card says "not counted" with no empty bar, instead of "about 0 left"; long roll names wrap instead of being cut (#1102).
- Closed sections on the Printer tab no longer lay their controls out under the visible ones, so "Which measurement is which?", "Add a stock" and its fields never overlap the selects or the roll buttons (#1103).
- The "not counting" note on the Printer tab has a "Count what is left" button that turns counting back on where you are, and the Quick tab's status no longer says how many are left while counting is off (#1104).

## 0.14.8

### Fixed

- A lined-up roll says "Lined up ✓", with what it measured behind a tap. Its button turns into a quiet "Line up again", and "Forget the lining up" sits on its own line away from "Print a check label". "Not counting what is left" is said once, not on every roll (#1024).
- Label stock is laid out so its controls cannot overlap at any width: each stock is a line of facts above a line of controls, and Add a stock is a grid. Its help names the button by its real name (#1025).
- History groups a run of labels printed from Home Assistant too, such as "Lessons 32–57 · 26 labels". Titles and dates wrap instead of being cut off (#1026).
- The printer card says "Idle" unless this panel is printing, when it says "Printing now". "Ask the printer" is now "Check paper and lid" (#1027).
- With one template, Templates opens it with its preview, its fields and the name automations use for it. With several, the cards say they can be opened (#1028).

## 0.14.7

### Changed

- History shows each print on two lines with Print again and Open side by side, and prints made in one run of the same label are one row ("Lesson 47–57 · 11 labels"), so a phone shows about ten at a glance (#939).
- Quick says which roll it prints on ("Prints on: Address Labels (right)"), shows a sample on the real-size label before you type, and the header chip marks the roll in use (#938).
- The Printer tab folds into sections (Printer, What is loaded, Label stock, Settings), so it is a quarter of its old length on a phone; the printer in use says "Printing now" instead of a greyed button, and "Add a stock" is a full-size target (#940).

### Fixed

- Grey helper text, placeholders, dates and the green "lined up" pill are readable on every tab, in light and dark (#937).

## 0.14.6

### Fixed

- Printing text from brAIn (`print_label`) prints the label on the loaded roll; it used to build a preview and print nothing. A print that prints nothing now always says why (#783).
- A template whose label holds one number (such as "Lesson 16") takes that number as a field, so "print lesson 29" prints Lesson 29; the printer's status lists the field, and a field the template doesn't have is named in a note instead of being ignored silently (#784).
- The panel shows its tabs and form on phones whose frame starts at no width, without opening and closing the sidebar first (#794).

## 0.14.5

### Fixed

- Roll sensors now read unknown, and the status read leaves out the remaining count, while "Keep an estimate" is off, instead of reporting 0 or a full roll (#655).

## 0.14.4

### Changed

- **The add-on says when Home Assistant needs a restart, and only then.** It compares the integration code Home Assistant loaded with what was just installed and says so in its log only when they differ. The first update with this change still asks once.

## 0.14.3

### Changed

- Marked **experimental** in the add-on store, like every BRUH add-on.

## 0.14.2

### Added

- `get_status` says which stock a text label with none named prints on, and whether each template's stock is loaded.

### Fixed

- Printing text with no label stock named uses the stock in the printer when only one is loaded, instead of the add-on's default stock, which was refused whenever that roll was not loaded. The default still wins when it is loaded.
- A label refused because its stock is not loaded names the stock ids that are, so brAIn can print on one of them.
- The print services no longer show a "Roll" field the services stopped taking.

## 0.14.1

No change to printing. The two places that put a file's own permissions back
after an atomic write carry a CodeQL suppression comment explaining why.

## 0.14.0

**`bruh_print.get_status`, so something asking to print can see what is
loaded first.** Which printer is attached, the stock in each roll, the saved
templates with the fields each needs, and the last few labels — as response
data, printing nothing. brAIn reads it before "print a freezer label that says
chili", so it names a template and a stock that are really there instead of
guessing and meeting the stock refusal.

## 0.13.1

**You pick a roll by its name, and the size is underneath it.** The picker
led with `2.25" × 1.25"` and put the name below in grey, on the argument
that these controls are width-bounded so the tail is what a narrow window
loses. That is true of the catalog's own names and beside the point: a
person opening this list is not shopping, they are asking *which of my rolls
is this* — and 0.13.0 made a roll something you can rename, so the answer is
the name you gave it. `Address Labels` and `Removable 3/4" x 2"` are two
rolls; `2.25" × 1.25"` and `1.0" × 2.0"` are two measurements to compare
before you have chosen anything. The size is still on every surface, a line
down or a press away.

The design bar's button says the name too, capped so it cannot grow the row
— **150px, measured at 390px**, where the bar takes a third row at 180. The
first cut of that cap swept from 900px, where one row holds up to 220, and
the row-count check added last release caught it on the phone.

**Deleted:** the caption under the design canvas — *Drawing on 34 × 12.4mm
of a 50.8 × 25.4mm label*. It quoted two measurements and no relationship
between them, and what makes them differ is a margin, a lined-up roll and
any held edges, none of which is on that tab — so it could only raise the
question it could not answer. The canvas *is* the printable area, which is
what the caption was there to say; the picture says it already. Same
reasoning that removed the hatched bands and the head-margin note in 0.12.0,
applied to the sentence that outlived them.

## 0.13.0

**The tab strip is one row on a phone.** Five names beside five glyphs need
485px of strip — measured — so at 390px they came out on two rows and at
320px on three: a third of the screen spent on navigation, above a tab whose
whole job is type, look, print. The glyphs are what give way, because a word
is the only thing on a tab that says what the tab is and `▦` is not a name
for Templates. One row from about 352px up. Two things were in the way and
both are worth naming: the tabs were pinned to 16px by the touch-floor block,
whose rule is about iOS zooming a control that takes **focus** — a `<button>`
never does, so a tab was never one of them; and the row is what wraps, so the
44px targets and the five names both survive at every width.

**The designer's place-it tools are three named rows.** They were two rows of
glyphs — eight in the first, four in the second — with what each did in a
tooltip, on the pane whose commonest device has no hover. `⇤ ⇔ ⇥ ⤒ ⇕ ⤓ ↔ ↕` in
a line is not eight controls, it is one illegible strip. Same eight actions,
now under the word that says which question each answers: **Across**, **Down**
and **Nudge 1 mm**.

- The four number boxes are **Left / Top / Width / Height** rather than
  X / Y / W / H, with the unit said once above them instead of four times.
- Everything steps in **whole millimetres**. The arrows moved half a
  millimetre and left boxes sitting at 6.5mm; they round to the millimetre
  *before* they move, so four presses from a dragged 6.4 land on a round
  number rather than on 2.4.
- **⟳ Rotate** moved down beside Duplicate and Delete, which is the row of
  verbs that act on the selected box, and the duplicate `Rotate` dropdown in
  the element's own fields is gone. The two disagreed: a quarter turn swaps
  which dimension the contents run along and only the button swapped the box
  with it, so the dropdown left turned text in a box that stayed wide.

**A roll is yours to name.** Renaming has worked since the Printer tab had an
Edit dialog and nothing on the screen said so — the button was called `Edit`,
which is a verb with no object, and its tooltip listed the measurements and
never the name. It is **Rename or resize** now, and the Name field says what
it is for: a catalog row arrives called what is printed on the box you
reorder by, and the roll in the bay is the freezer labels.

**Cut from the Quick tab:** the closed disclosure said `Label, copies, font —
1.25" × 3.44" · printer starts 2.4 mm`. Both extras were answered better one
line further down — the picker inside names the stock and the picture beside
it *is* that label — and the leading dead band stopped being a fact about the
job at all in 0.12.0, when the canvas became the printable box. It says the
nouns.

**Fixed:** a stock row reported a drawable width a quarter of a millimetre
wider than the renderer's own on a label wider than the print head. A `Stock`
cannot know which printer it is on, so it answered without one while the
preview was cropped to the box the renderer built — the class of disagreement
between the overlay's millimetres and the picture under them that 0.12.0
exists to remove.

## 0.12.0

**The designer draws what prints, and nothing else.** The canvas used to be
the whole label with three things drawn on it to aim away from: a dashed
rectangle around the stock's own margin, a hatched strip where a 2.25" label
overhangs a 2.24" print head, and a hatched band where a roll's printer lays
no ink at all. Each was honest and each asked the same thing of a person —
lay a label out, then move it off the parts that were never yours. They are
one inset on **one printable rectangle** now, the preview is cropped to it,
and the caption under the canvas says how big that is (`Drawing on 48.2 ×
16.7mm of a 57.2 × 31.8mm label`). Everything on the canvas prints.

It also fixes something that was wrong for as long as the designer existed:
the drag overlay's millimetres have always been the canvas's while the image
under them was the whole sheet, so every box was offset by the margin in code
to compensate. There is no offset to get wrong any more.

And the note the head's own reach used to produce — *"This stock is 2.25"
across and the print head reaches 2.24" — the outer 3 dot columns are the
printer's margin"* — is gone. A note is the shape of answer that tells you
about a region after you have already laid artwork into it.

**Where to print on the label now has all four edges.** 0.11.0 shipped one
band, at the bottom, on the argument that holding more back at the *top* only
pushes artwork further from the middle. That is true of the feed axis and it
answers the wrong question: somebody setting a border is saying where on the
label the printing goes, not compensating for a machine, and the across axis
has no dead band to compensate for at all. **Top, Bottom, Left** and
**Right** sit under *Where to print on it* in the line-up wizard, each pair
capped against its own axis — 20mm at each end of a 31.75mm label is one pair
that does not fit, and it is scaled evenly rather than truncating whichever
came second. The bay's own sentence names every edge that is held.

**Even up the ends** does the addition it always should have: the top of a
label loses the printer's dead band *and* anything held at the top, so
matching it at the bottom is both, not just the dead band.

Fixed along the way:

- A box on a raster is two edges, and each is rounded once. Rounding the
  left edge and the width separately left a 2mm border coming out 24 dots on
  one side of a narrow label and 23 on the other.
- A calibration that could not be honoured used to report only the number it
  had been cut down to. It names what was asked for as well, because a guard
  that refuses has to change the next attempt.
- `measure-print-panel` measured the pinned top bar by where the page
  happened to stop scrolling, so a tab whose content got *shorter* read as
  chrome that would not pin. It reads the bar's own geometry now.

## 0.11.0

**Lining a roll up is a loop, and it shipped as a form.** 0.10.0 got the
question right — print a grid, read where the label's four edges fall on it —
and then made every correction start from scratch: the only route back to a
printed label was to close the dialog, find the bay, press a button on the
card and open the wizard again to an empty form. So a reading that came out
a millimetre wrong meant reading all four again.

Both prints are now at the top of the step you type into — **Print the grid
again** and **Print a check label** — and neither leaves the step or clears a
box. Opening the wizard on a roll that is already lined up goes straight to
the numbers, **filled in with what that roll is set to now**, and the end of
the wizard has a **Change the numbers** button back to them. The prefill is
worth one sentence about why it is safe: three of the four coordinates fall
straight out of the stored answer, and re-applying them is a *fixed point* —
measured over four passes, for every shape a roll can be in, a person who
changes nothing and presses Apply changes nothing. The fourth is the
right-hand edge, which sets nothing on a calibration (it is read to check the
stock's own measurements) and honestly starts empty.

**And you can now choose a printable area smaller than the one the printer
can reach**, which is what somebody tried to do by typing a short `Y2` and
got refused for. That refusal was the *visible* half of the problem. The
quiet half was worse: `Y2` is where the paper's bottom edge falls, so pulling
it in is read as a printer that starts further into the label — the area
comes out the right size in the wrong place, on every label, with nothing on
screen saying so.

So it is a field of its own, **Keep clear at the bottom**, under its own
heading and ruled off from the four readings — because everything above it is
a coordinate of the paper and this is the one number nothing on the label
answers. It exists because the *other* end is not a choice: the printer
starts where it starts, so a roll with a 4.7mm dead band prints inside
4.7 → 31.75 and the blank edge at the top is deeper than the one at the
bottom however carefully the artwork is centred. **Match the top** fills in
the number that makes them match. There is deliberately no box for the top,
because holding more back there would only push the artwork further from the
middle, and an even border on all four sides is the stock's own **Margin**.

Two things it does not do. It **changes no bytes** — the job on the wire is
the one the same roll sends without it — and it **does not clip**: the
printer can reach there and has been asked not to, so ink drawn into the band
still prints and is reported. The designer hatches it (`KEPT CLEAR`, beside
the leading band's `UNREACHABLE`, drawn alike because both are areas to aim
away from and named apart because only one of them is the machine), and a
check label's frame comes in to meet it. The three refusals that remain now
name that box, so a guard that says no also says what to do instead.

**Which label you are drawing on moved to the design bar.** It is not a
setting, it is the paper — it decides the size of the canvas, which way the
text runs and which boxes are off the edge — and somebody switching between a
freezer label and a tube wrap was opening **⋯ Label setup**, changing it and
pressing Done three times a session.

It is a **button** showing the size (`2.25" × 1.25" ▾`) that opens a list,
rather than the drop-down it was in the sheet, and the reason is a
measurement: a `<select>` lays out to its widest option, and these run to
`2.25" × 1.25" — Chemical-Resistant Cryo Labels`. Capped hard enough to fit a
390px row it still took 164px, which with **⋯** beside it left the add strip —
the primary control on that tab — *32 pixels wide* with its own buttons
rendering underneath the picker, where a click on one hits the picker. The
bar takes a second row on a narrow phone instead, which costs the canvas 40px
and is the cheaper failure; the desktop shape is unchanged. Stocks are now
named size-first everywhere for the same reason, in one place rather than
two: the size is the half that says which roll this is, and it is the half a
width-bounded control has to keep.

**The Quick tab's placeholder is an instruction.** `Chest freezer — chili`
was a worked example chosen to show the autofit breaking a phrase across two
lines, and what it actually did was have somebody ask why their label said
chest freezer. A greyed-out sentence in an empty box reads as content, on the
one box in the panel whose emptiness must not need explaining. It says
`Enter label text here...` — on the panel and on the dashboard card, which
are the same control in two places.

## 0.10.0

**The calibration was asking for an offset, and an offset is not a thing
drawn on a label.** That is the failure under every version of this feature,
and it survived two rewrites that were each about the right thing. 0.6.0 to
0.8.x met a misaligned label by adding a box to type a millimetre into until
there were four, with four signs. 0.9.0 replaced them with one measurement.
0.9.1 rewrote the instructions for reading it. None of them changed the shape
of the question, which was always: *how far is the first row the printer lays
from the die cut, and which way?*

Nothing on the label answers that. It has to be **inferred** — from which end
of a ladder got cut, from whether a heavy bar is on the paper, from one copy
compared against another — and the direction is exactly the part nobody can
see. Hence three hypotheses that look identical from a photograph, six
readings, two printed labels, and two of the six read from the opposite end of
the label to the thing they were about. No amount of better wording could have
reached that: the instructions were vague because the question was.

**A rectangle IS drawn on a label.** So the calibration now prints a numbered
grid over the whole area the printer can reach, the label lies on it, and you
read off where its four edges fall:

| | |
| --- | --- |
| **X1**, **X2** | where the left and right edges fall on the scale running **across** |
| **Y1**, **Y2** | where the top and bottom edges fall on the scale running **down** |

Four numbers, one shape, no signs — a coordinate has none. Where the printing
starts is decided by which side of the grid's own zero the top edge landed on,
not by anything you have to work out.

- **The sheet is longer than the label, and the overrun is the instrument.** A
  sheet exactly one label long begins at the die cut, which is what made the
  leading edge unreadable in the first place. Running on past the trailing die
  cut is what puts it on a scale.
- **`Y1` is 0 whenever the label's top edge is above the grid**, which is the
  common roll — the printer starts a few millimetres after the die cut, so
  there is no scale up there because there is no ink up there. That is not an
  exception to be explained; it is what reading a coordinate off a scale does
  at the end of the scale, and it is the useful answer too, because the
  printable area starts at the first row that can carry ink. How much of the
  label is lost above it is worked out and reported rather than asked for.
- **The across scale repeats every 15mm down the sheet** instead of twice and
  then every 30. An across coordinate is read *at* a vertical edge, and a 4"
  shipping label had its whole middle with no across scale on it at all.
- **One picture instead of two.** The map of read points and the separate
  figure for the two procedures the top reading used to be are one drawing of
  the label lying on the grid. The label is drawn as an outline so the grid —
  and the black strip the across readings come off — runs straight through it.
- **Two things it deliberately stops measuring.** A first label of a job that
  starts later than the rest, and a printer not re-syncing on the sense hole at
  all: both needed two printed copies compared against each other, neither has
  ever been confirmed on a real printer, and chasing them is what made the
  wizard ask six numbers across two labels. A roll lined up under 0.9.x keeps
  whatever it measured.

**Nothing about printing changed.** The stored calibration and the whole send
path are byte-for-byte what 0.9.1 shipped — which is the measure of how much
of this was the question rather than the answer.

## 0.9.1

**The wizard told you why before it told you what to look at.** 0.9.0 replaced
four boxes with one measurement, and then asked for it in the voice the code
comments are written in: every one of the six readings carried the reasoning
that put it there — that a late start has nothing printed in the band it is
being asked about, that two copies are the only way to tell one hypothesis
from another — set in the same grey as the reading rule itself, run together
in one span. That voice is right where somebody changing the arithmetic reads
it. It is the wrong one for a person standing at a printer holding two labels,
and the report was that the wizard was vague about what it wanted measured.

A reading is now three things and nothing else: **what to look for**, in ink;
**what to type**; and **what to do when the obvious thing is not there**.

- **The top reading is drawn, because it is two procedures and not one
  measurement.** Whether you type `0` or read a number off the ladder is
  settled by one thing you can see in a second — is the heavy bar printed on
  this label? — and prose has to give the test, the first answer and the
  second answer in a single clause before it can say anything at all. There
  are now two small pictures of the same label differing in exactly that,
  each captioned with its own answer, and the second carrying the reading its
  edge works out to.
- **The drawing was arguing the opposite of the form.** The badge for that
  reading was an arrow spanning the blank band at the top of the label — a
  dimension line across a region, which means *measure this* — while the box
  it named takes `0`. It points at the label's top edge now, the same way the
  two across readings point at its side edges.
- **Three things you cannot get off the paper are said before the first
  box**: which end of a label is its top (the ladder counts downwards, so it
  is the end with the small numbers, and the end that came out first), which
  of the two labels you are holding, and that the marks are millimetres — a
  number every 5, a tick every 1 — worked through on an example. Six readings
  taken the wrong way up derive a confident wrong answer.
- **The six boxes are grouped the way you pick things up**: the strip across
  the paper, then one label, then the other. A flat list of six asks you to
  hold both labels at once.
- The instruction is set in ink rather than in the aside's grey, the "leave it
  empty" cases say what they actually look like on the paper, and `DOCS.md`'s
  own table of the six says the same new thing.

No arithmetic changed. A roll lined up under 0.9.0 keeps its measurement.

## 0.9.0

**Four boxes to type a millimetre into, and none of them could answer the
question.** Every release from 0.6.0 to 0.8.x met a misaligned label by adding
a control — a feed offset, an across offset, a paper position, a die-cut gap —
until there were four, with four different signs, four different meanings, and
no way for somebody holding a wrong label to tell which one was theirs. The
owner of the printer printed, measured, typed, printed again, and said: stop
adding knobs. They were right, and not only about the count. A correction
somebody guesses is a guess whatever it is called, and the printer had already
answered every question that mattered on a piece of paper nobody was reading
properly.

### What was measured, and what it ruled out

0.7.0's theory was that the dead band at the leading edge was BRUH Print's own
over-feed: `ESC L` is a search budget the manual says print lines and fed lines
both count against, so an over-generous one fed onto the paper. `gap_mm` was
added to wind it down and find out. It was plumbed correctly, it changed the
bytes, and **it moved nothing** — which is the answer, not a null result: the
printer *is* finding the sense hole on this roll and positioning every label
relative to it. `ESC L` was only ever the maximum search distance the manual
says it is.

Three primary sources settle the rest.

- The *LabelWriter 450 Series Technical Reference*: top of form is "the
  inter-label gap over the cutter bar", which is **beyond the print head**, and
  a form feed "places the next label beyond the starting print position.
  Therefore, a reverse-feed will be automatically invoked when printing on the
  next label."
- DYMO's own open-source CUPS driver, as the shape of a document it knows the
  firmware takes: 156 `ESC` bytes as a reset, `ESC q` **once per document**,
  `ESC L` as the exact page height, blank rows as `ESC f` skips, `ESC G` per
  page and `ESC E` per document.
- DYMO's PPD for the 2¼″ × 1¼″ label, which declares **1.5mm unprintable at
  each feed end**.

So a 4.7mm leading band is not firmware behaviour on DYMO stock. It is either
this roll's sense hole sitting where DYMO's does not — every label starts late,
and no command can reverse the paper — or the reverse feed after a tear-off not
happening, which costs one label per job and nothing after it. **Only a
two-copy print tells those apart, and nothing a person can type into a box
can.**

### Line up this roll

One button per bay. It prints two calibration labels, you read six numbers off
them, and `calibration.derive` decides which of the three things this printer is
doing. Every reading is taken against a ladder printed on the same label, which
is the only kind of measurement that cannot be wrong about its own scale — the
old dialog asked people to hold a ruler against a label and type tenths of a
millimetre.

- **A** and **B** — where the label's two edges cut a white-on-black scale
  drawn across the whole 672-dot print head. `B` may be left empty: a label
  wider than the band has nothing to read there.
- **C** and **D** — where label 1's leading and trailing die cuts fall on the
  feed ladder.
- **E** and **F** — the same two on label 2, which is the entire evidence for
  the reverse-feed hypothesis.

**The two signs are read from different ends, and getting that backwards is the
one mistake this rewrite made twice.** Nothing can print before the point where
the printer begins, so a printer that starts **late** leaves a blank band at the
top of the label with the ladder's own `0` and its heavy bar at the bottom of
it — and there is nothing inside that band to measure it with. `C` is therefore
`0`, which is a reading and not a missing one: it says the printer began at or
after the die cut. The size comes from `D`, where the trailing die cut falls
short of the label's own catalogued length by exactly how late the printing
started. A printer that starts **early** is the directly measurable one: its
first rows land before the leading die cut, so the die cut cuts the ladder and
the number it cuts it at *is* the distance — and with both die cuts on the
ladder, `D − C` is the label's real length.

An earlier cut of this fed a deliberate 5mm before the first row, on the theory
that it made a negative start measurable. **It made the reading it was added for
impossible instead**: the skip only pushes the ladder's `0` further down a band
that is blank either way, so both signs read `0` at the top and the one number
that distinguished them was the one nothing printed. It cost the label as well —
a sheet fed 5mm and then printed one label long overruns the die cut by five
millimetres more than the printer's own late start does, landing copy 1's tail
on copy 2's leading edge, which is exactly where `E` is read. The calibration
job now feeds nothing before raster line 0, and `MAX_LATE_MM` is the floor that
answers the hazard the new rule introduces: a late start is derived *from* the
catalogued length, so past any plausible registration fault the likelier answer
is that the roll is not the length the stock row says, and that is what it says.

The three answers: **the same on every label** is a dead band the layout is
drawn inside; **level on copy 2 and late on copy 1** is the missing reverse
feed, answered by one more print opened with `ESC @` ("sets top-of-form as
true") and otherwise recorded as an after-tear-off allowance charged to the
first copy of a job only; **a drift between the two copies** is the hole not
being found at all, and the drift measures the pitch that makes `ESC L` exact.
Two of those store nothing until a second print settles them, because a
half-answer left on disk is a roll calibrated by a guess.

### The panel

- **Removed:** `Print the ruler`, `Where the printing starts`, the whole offset
  dialog with its six boxes, `POST /api/stock/{id}/offset`,
  `POST /api/printer/head-scale` and `POST /api/printer/test`. The offset and
  paper-position pills are gone from the stock row and the Edit dialog has no
  route to any of it — a stock row is a catalog entry and where the printing
  starts is a fact about a roll in a bay.
- **Each bay** carries what this roll does in a sentence (`Not lined up yet` /
  `Lined up: sits 7.3 mm along the head; the printer starts 4.7 mm in`), the one
  button that measures it, `Print a check label`, and `Forget`. The check label
  is a frame around everything the roll can print on with *Should reach every
  edge* inside it: if the frame is complete the answer was right, and a missing
  side says which way it is out.
- **The designer draws the band it cannot reach** — hatched, at the sheet's
  leading edge, turned with the label's own `rotate` — and outlines any box
  lying in it. It never refuses: the crop happens on the way to the printer and
  nowhere else, so the canvas still shows the label somebody drew rather than
  their printer's registration.
- The Quick tab's summary line gains `· printer starts 4.7 mm in`, and only when
  it is not zero.
- `bruh_print.print_test` keeps its service id and now prints the check label.
  Renaming it would turn an automation written last week into a validation
  error, which is worse than a service whose name is one release behind what it
  prints.

### Under it

The job stream takes DYMO's own document shape: sync run, roll select, density
and quality once; then per copy `ESC L`, `ESC B 0`, `ESC D`, any skip, the rows;
`ESC G` between copies and `ESC E` or `ESC G` at the end. `skip_lines` scales by
`LINE_REPEAT`, because the manual says a line's distance follows `ESC h`/`ESC i`
— the graphics-mode length bug in a third place. The crop for a dead band
happens in `_send` and nowhere else, and ink lost to it is a note rather than a
refusal.

**Old stock rows migrate rather than being dropped**: `media_across_mm` and
`offset_across_mm` were always one edge, so they add into `calibration.across_mm`;
an offset that moved artwork 4.7mm back toward the leading edge was describing a
printer that started 4.7mm late, so `start_mm` is that offset's negation; a
measured `gap_mm` is kept. A roll nobody has measured prints byte-for-byte the
job it always got — that is the promise every measurement here is added under,
and `Forget` is what puts a roll back to it.

## 0.8.0

**The image element was never completable, and every release shipped it as a
picker that could only ever be empty.** There is no upload control anywhere
in the panel — no file input, no `FormData`, no request to `POST /api/assets`
in `app.js` or `index.html`. What existed in the UI was one `<select>` in the
element props pane listing the contents of `/data/assets`, and `/data` is not
reachable from the Terminal, Samba or the File Editor: those see `/config`.
So the only way to put a file where the picker could see it was to already be
inside the container. Meanwhile the README and DOCS both advertised uploaded
images as a designer feature.

That is worse than not having it. A half-feature that cannot be finished is a
picker that is always empty, a documented capability that does not exist, and
four routes of attack surface — a multipart upload, a size cap, a suffix
allow-list, a path-escape guard and a Pillow decoder taking bytes off the
wire — serving nobody.

### Removed

- **The `image` element and everything behind it**: the catalog entry, the
  drawer in `render/image.py` (the module stays — it is named for the bitmap
  it produces, not for this feature), the `assets` parameter threaded through
  `render()`, `POST/GET/DELETE /api/assets`, `asset_list()`, the `assets` key
  on `/api/state`, the props picker in `app.js`, and `asset` from the props a
  template placeholder may be substituted into.
- **Nothing on disk is touched.** `/data/assets` and anything in it is
  somebody's files; an add-on that tidies up after itself without being asked
  is an add-on that loses data. It is simply no longer served, and it is no
  longer in `backup_exclude` — which is now empty and therefore gone, so
  everything BRUH Print keeps is backed up, and all of it is small.

### Changed

- **A retired element type is dropped with a note; an unknown one still
  refuses the whole document.** `Element.from_dict` refuses a type it does not
  know, deliberately — rendering it as nothing would be a label silently
  missing its barcode — and if `image` had simply left the catalog, every
  saved label, history entry and `bruh_print.print_label` payload holding one
  would have become unopenable and unprintable, *whole*. That is the wrong
  failure: the picture could never have been uploaded in the first place, so
  what is being refused is the rest of somebody's label over a box that was
  always empty. The two are different claims — "this came from a newer BRUH
  Print and there is no telling what is missing" against "we took this away
  and know exactly what is lost" — so `label.RETIRED` names the second, and
  `Label.from_dict` drops it and says so on the label's notes. The filter is
  at the Label level because an element cannot express "drop me": it returns
  one or it raises, and raising is the answer reserved for the type we do not
  know.
- **`client_max_size` is a named 2 MB rather than nine.** It was sized for an
  image upload; deleting it outright would have fallen back to aiohttp's 1 MB
  default, which is a limit nobody chose and nobody could explain the day a
  template with sixty fields is refused. The largest thing the panel now
  accepts is a JSON label document.

## 0.7.0

**Half a label, and the one control that could have fixed it was the wrong
axis of freedom.** A solid-fill label on the 0.56" × 3.44" cryo wrap came out
inked across the left of its width and blank across the rest. Measured off
the photograph: the label is **687 px wide, the inked band is 335 px — 49%**,
ink starting about 0.7mm in from one edge and stopping dead at the halfway
point. The 2.25" stock does not show it at all, and 0.6.0's across offset did
nothing whatever it was set to: "I try and try and it doesn't do anything."

It is structural and it is in the packing. `protocol.pack_line` pads a short
line **on the right**, so a rendered sheet always lands flush against **head
dot 0** and the rest of the 672-dot head is blank. That is correct and
invisible for a 2.25" stock, whose raster is 672 dots and covers the whole
head. A 0.56" stock renders **168 dots — a quarter of it** — and nothing
anywhere in this driver knew where the paper sits under the other three
quarters: the model table carries `dots`, `bytes_per_line` and `dpi` and not
one field about lateral media position. So a narrow roll registered anywhere
but the dot-0 end of the head is printed on only where it happens to overlap,
and the rest of the raster goes onto the liner or into air. 49% of 168 dots
is about 82, which puts that roll some 86 dots — 7.3mm — in from the head's
first dot.

**And the across offset structurally could not have fixed it**, which is why
nothing they tried did anything. `offset_raster` moves artwork *within the
rendered sheet*, and the sheet for this stock is 168 dots wide: shifting
right pushes ink off the sheet's own right edge and loses it, and can never
move the sheet further along the head. On a solid fill it is invisible into
the bargain — a fill shifted inside a full sheet still covers the overlap.
The reporter was reaching for the only control there was.

### Added

- **Where the paper sits under the head**, per stock, in millimetres from the
  head's first dot. Default `0.0`, because dot-0 registration is the shape
  the 2.25" stock demonstrably has and a guessed number would be a
  misalignment this add-on invented. It is **not** `offset_across_mm` and the
  two are kept apart everywhere a person reads or types them: the offset is
  registration wander in tenths of a millimetre moving artwork *within* the
  label, this is where a whole label lands on a fixed head and on narrow
  media it is centimetres. They clip against different edges — the offset at
  the label, because the sheet is one label and stays one label; the position
  at the head's last dot, because past that there is no heater — so they
  cannot be added together and applied once. `render.image.for_the_head` is
  the one named place they meet, in that order.
- **Print the scale across the head**, beside the calibration label in the
  same dialog. The other two labels are drawn to the stock's own sheet — 168
  dots on this roll — so every mark they make is *inside* the thing whose
  position is in question, and neither can say anything about it. This one
  ignores the stock's width and draws a millimetre scale from head dot 0
  right across the printable width, **numbered every 5mm**, because the
  person holding it sees a strip of paper with part of a ruler on it and no
  view of where the ruler began: a bare ladder has nothing to count from,
  and 14mm of wrap carries two or three numbers wherever the paper turns out
  to sit. Read the number where the label's own edge falls; that is the
  number to type in. Neither across correction is applied to it, deliberately
  — a scale that moved with the number it measures would read the same thing
  however wrong that number was, and this one is an absolute instrument.
- **It prints outside the paper, and the control says so before you press
  it.** A direct-thermal head fires wherever it is told; past the web the
  heat goes into the liner and then the platen. Three things make that
  acceptable and none of them is left implied: it is ticks and digits rather
  than a solid band, so the dots fired off the paper are a small fraction of
  one pass; it is one label rather than a habit; and the firmware treats it
  as entirely ordinary — the manual is explicit that "the printer does not
  check for inter-label gap when printing. It is the responsibility of the
  host computer to avoid overrunning the label area." What is not acceptable
  is a solid full-width band over bare platen rubber, which is exactly why
  this is a ladder.
- **The gap between labels**, per stock, empty by default. `ESC L` is defined
  hole to hole, which is the label *plus the gap after it*, and this add-on
  has only ever sent a guess: the label plus 25% with a 60-dot floor — 469
  dot lines for a 375-line label, 1.56" against a hole-to-hole pitch probably
  nearer 1.31". That guess is a candidate for the other measured fault on
  this printer. Setting the gap makes the budget arithmetic instead.

### Fixed

- **`pack_line` truncated a line past the head silently**, and said in its
  own docstring that this was safe "because the renderer never draws past the
  printable width". That was true of the renderer and it was never the whole
  guarantee — a lateral media position is precisely a way to push ink past
  the last dot. The guarantee now belongs to `place_on_head`, which crops at
  the head and **reports** what it lost, in millimetres, naming the edge, in
  the same voice the offset's note uses. What is left in `pack_line` is a
  backstop against a bug upstream, and it says so.

### The dead band at the leading edge, and the instrument for it

The other thing the reporter measured, on the 2.25" roll: feed offset at 0,
then −8mm, then −4mm, photographed each time. At −4 the artwork lands
correctly at the trailing edge, and **the dead band at the leading edge did
not move across any of the three settings** — about 4mm every time, while
everything else moved exactly as the offset predicts. `offset_raster` cannot
touch that by construction: it moves artwork within a sheet that is one label
long, and it cannot move where the sheet starts.

Whose fault the late start is remains open, and nothing here guesses. Either
it is the printer's genuine top-of-form position, in which case ~4mm is a
hardware fact and the offset is the end of the road; or it is **our own
over-feed**, because the manual says an over-long budget is free *on the
grounds that the sense hole re-syncs the counter* — and if that hole is not
being detected on third-party stock, the printer spends the whole budget and
lands long by the difference, 76 dots, 6.4mm, the same order as the 4mm
observed. So what is built is the instrument, exactly as the calibration
label was built for the offset: measure your roll's die-cut gap, type it in,
and the budget becomes label-plus-gap. **Winding it to 0 is the experiment** —
if the band shrinks, it was ours.

Three rules on that control, all of them about not breaking a printer that
works:

- **Empty is not zero.** Unset keeps the 25%-with-a-floor headroom untouched,
  and a roll nobody has measured prints **byte for byte** the job it printed
  before this release — asserted as the whole payload, because "the same
  budget" and "the same job" are different claims and only the second is the
  promise. Zero is a real, settable answer, and conflating the two is
  `${VAR:-default}`'s trap in another language.
- **Zero is reported, not refused.** A budget equal to the label is exactly
  the shape that shipped before 0.5.0 and made every label drift down the
  roll — so it says so, on every print, beside the label somebody is reading.
  Refusing it would take away the one setting the experiment needs.
- The `0x7FFF` clamp still holds, so a number typed into a box can never put
  a printer into continuous-feed mode; the graphics-mode doubling still
  scales the budget with the lines, one fact named once.

## 0.6.2

### Fixed

- **The ruler print rendered on the event loop.** Every other render and
  every USB write goes through `asyncio.to_thread`, as the server's own
  docstring says; `h_printer_test` was the one call that did not, so
  printing the ruler stalled the panel and the card's polling for the
  length of a Pillow render. It runs on a thread now, like its sibling
  `h_printer_calibrate` already did.

## 0.6.1

### Fixed

- A module-level logger that nothing logged through, removed. Not a bug — a module that arrived carrying another one's boilerplate, from before there was anything to say — and it is here because `tests/test_code_scanning.py` now fails on the shape. It had shipped three times, always the same way, and a sweep is a moment where a rule is a test. This module reports its failures to its caller rather than logging them, so the honest fix was no logger rather than a log line.

## 0.6.0

**The renderer was right, the wire bytes were right, and the labels were
still landing 4.7mm too far down the roll.** That was measured before
anything was changed, which is the only reason this release is a new feature
and not a fourth guess.

The same ruler label was printed through the real renderer locally and
through the real printer. The rendered bitmap is 672 × 375 dots with its ink
inset **exactly 24 dots — 2.03mm — on all four sides**: symmetric, correct,
nothing to fix. The photograph of the printed label was then deskewed and
measured against the printed ruler's own 5mm ticks, which is the one scale in
the picture that cannot be wrong:

- **Scale is right and isotropic.** 18.26 px/mm across the ticks and 18.36
  px/mm down them, against 18.32 and 18.20 px/mm on the label's own die cut.
  300 dpi across the head and the graphics-mode line doubling down the feed
  are both landing. Nothing is stretched, squashed, doubled or halved.
- **Nothing is clipped.** The printed box measures 46.6 × 21.4mm and carries
  exactly ten across ticks and five down ones, which is what the ruler emits
  for a drawable area of about 46.8 × 21.4mm. The whole artwork is on the
  label.
- **One defect, and it is vertical placement.** Left margin 5.2mm, right
  5.5mm — horizontal registration is fine. Top 9.9mm, bottom 0.3mm — both
  should have been 5.2mm. The printer begins laying ink **4.7mm (0.185",
  about 55 dot lines at 300 dpi) after the leading edge**, and the bottom
  4.7mm of the raster runs off the end of the label into the gap. It happens
  to be blank margin there, which is why nothing looked cut off.

That is top-of-form registration: a physical property of one printer and one
roll, which this add-on has never had any way to express.

**So a stock now carries a print offset**, signed, in millimetres, on both
axes, defaulting to 0.0 so nothing changes for anyone who has not measured
theirs. It is applied to the rendered sheet on its way to the printer and
nowhere else: the label, the preview and the design canvas are untouched,
because the offset is a correction to where the machine puts the paper and
not a change to anybody's layout. A shift that slides blank margin off one
edge costs nothing and says nothing; a shift that would push real **ink** off
the label prints anyway and comes back with a note saying how much, past
which edge, and which control to change — this add-on refuses a print for
exactly one reason and this is not it.

**The manual documents a feed-direction print-position command, and it is
deliberately not what this uses.** `<esc> f 1 n` Skip "n" Lines is real,
unambiguous and in the printer's own steps — and it only ever moves paper
*forward*. The fault measured above is a printer starting **late**, whose
correction is a negative skip, which is not a thing. Using `ESC f` for one
sign and a raster shift for the other would also give one control two
behaviours at the sheet's edge: a skip pushes the tail of the raster past the
die cut into the gap, where the manual is explicit that the printer does not
check, while a raster shift keeps the sheet exactly one label long — which is
what lets the add-on see the ink it is about to lose and say so. The across
axis had the same choice and the same answer: `ESC B n` moves in whole bytes
of eight dots (0.68mm a step, against a fault measured in tenths), is
likewise one-directional, and is already sent as `ESC B 0` in every preamble
to clear whatever another driver left in the printer — which it could no
longer do if it were also carrying a per-roll correction. One mechanism, both
axes, both signs, rounded to whole dots exactly once.

**And a number you have to guess is a number you guess wrong, so there is
something to measure with.** The ruler could not do this job: it is drawn
inside the stock's margin, so on the roll in question there was nothing
within 5mm of the die cut to measure against. The new **calibration label**
is drawn to the full sheet with the margin ignored, with two thick rules
meeting at the exact corner where the raster begins and 1mm ticks running
along each of them. You hold it up, read the gap between the label's own edge
and the thick line, and type it in with a minus in front. The sign is spelled
out in words on the label, in the dialog and under each box, because nobody
knows which way "+" goes on a label printer. Saved offsets are applied to the
calibration label too, so printing it again is how you check a correction
worked. It lives beside **Print the ruler** on the Printer tab, as **Where
the printing starts** — two questions, two labels, neither of them merged
into one that answers both badly.

**The margin is on screen now.** The roll in this report carried a 5.2mm
border where the shipped default is 2.0 — almost certainly typed in by hand
to compensate for the misregistration above, since the panel offered nothing
else — and it was visible nowhere: the artwork simply came out small and
floating in white. It rides on the stock row beside the two measurements, and
the Edit dialog asks for it in words as *the blank border kept clear of the
edge*, next to the two measurements rather than as a bare "Margin (mm)" at
the bottom, and says how much of the label the artwork actually gets. Nobody's
saved value was changed.

## 0.5.0

**Three of the bytes this add-on sends a printer were written from memory
rather than from the manual, and all three were wrong.** DYMO publishes a
LabelWriter 450 Series Technical Reference. It was read properly this time,
and it contradicts what the code believed in three places — two of which
produce exactly the reported symptom: labels printing out of alignment.

**`ESC L` is not the length of the label.** The manual: *"nl, n2 = number of
dot lines **from sense hole to sense hole**"*, and *"this command indicates
the **maximum distance the printer should travel while searching for the
top-of-form hole or mark**. **Print lines and lines fed both count towards
this total**."* It is a search budget, hole to hole — not a length. BRUH Print
sent the height of its own raster, which is wrong twice over: hole-to-hole is
the label *pitch*, which includes the inter-label gap, and because printed
lines are charged against the budget, printing a full label exhausted the
entire allowance at exactly the moment the artwork ended, before the sense
hole it was supposed to reach. The search gave up short on every label and the
error accumulated down the roll. It is a real budget with headroom now, and
**continuous stock finally gets the mechanism the manual gives it** — a
negative length selects continuous-form mode, where the form feed advances far
enough to clear the tear bar, which this add-on had never sent.

**The dot tab is state inside the printer, and we never set it.** The manual:
*"Both the dot tab variable and the bytes-per-line variable are **held by the
control electronics until they are changed by a new command sequence or are
reset to default values by a power-on reset or a software reset**."* BRUH Print
deliberately did not send `ESC B 0`, on the reasoning — written in this
repository, in as many words — that it was "a no-op by construction". It is
not: the dot tab is not something our renderer controls, it is a value the
printer keeps. Anything that ever set it, DYMO's own software included, leaves
it set, and every label after that starts that many bytes to the right. The
preamble states where the line begins now instead of inheriting a stranger's
answer.

**And roll select was sending the wrong kind of number.** The manual is
explicit, and deliberately so — every other parameter it documents is plainly
binary (`ESC D n`, *"1 <= n <= 84"*), while this one spells the encoding out:
*"30 (ASCII '0') = Automatic selection, 31 (ASCII '1') = Left roll, 32
(ASCII '2') = Right roll"*. BRUH Print sent binary 1 and 2. On a Twin Turbo
with two different stocks loaded, a roll select the printer does not recognise
means every label goes to whichever bay was last used — which is a label
printed on the wrong-size stock, and looks from the outside exactly like bad
alignment.

> **Worth checking after this update:** the roll byte is the one change here
> that could *regress* a Twin Turbo whose bays work today. It is what the
> manual says and it has not been tested on hardware. Print the ruler from the
> Printer tab and check which bay it comes out of.

What the manual **confirmed correct** and is unchanged: the 300 x 600 graphics
mode really does step half as far per dot line, so sending each raster line
twice is right; 84 bytes per line is 672 dots, the width of the head; and the
density commands are what made labels dark.

**The Lovelace card could not print, and 0.4.0 is what broke it.** The card
gates Print on finding its sensors — but printing is a *service call*, and the
service exists whenever the integration is loaded, whatever the entities are
named. A renamed device, a renamed entity or a second BRUH Print gave a card
that could not print at all, on a printer that was working. Those are two
different questions and they are asked separately now: the service decides
whether Print works, the sensors decide only whether the card can show what is
loaded — and when it cannot, it says which of the two is missing and names the
`printer_entity` / `left_roll_entity` / `right_roll_entity` options that point
it at renamed ones. Those options existed and were documented nowhere.

**And the card announced prints it was never told about.** It reported
`printed || copies || 1`, so a service call that came back with nothing to say
rendered as *"Printed 1"*. Driven against the shipped code, the worst case was
the add-on answering `printed: 0` with the note "The printer did not answer."
and the card rendering **"Printed 1. The printer did not answer."** as a green
success. It reports what actually came back now, and an unconfirmed print says
so.

Twenty-one of these were reproduced as failures against the shipped card
before anything was changed, in a real browser.

## 0.4.0

**The card was not being served at all, and nothing could have said so.**
Home Assistant registers the `/local` folder only if `/config/www` already
existed when Home Assistant *started* — it is one `os.path.isdir` in core's
frontend setup. The add-on creates `/config/www/bruh_print` when the **add-on**
starts, which on any ordinary install is afterwards. So on a house that never
had a `/config/www` — and you only have one if you already installed a custom
card or HACS — `/local` is not a route on that run, **every** request for the
card is a 404, and the dashboard shows Home Assistant's own "Custom element
doesn't exist: bruh-print-card". Restarting the add-on cannot fix it. Only
restarting Home Assistant can, and only once.

Hashing the card's URL in 0.3.0 could not have helped: the whole prefix was
missing. And the integration checked that the *file* existed — which passes
happily — so it registered a URL it had no reason to believe was reachable,
the one thing that function's own comment claimed to prevent.

BRUH Print now asks the running server whether `/local` is served and raises
a **repair** naming the single restart that ends it, clearing itself once the
check passes. It fails open everywhere: a diagnosis may never become a gate
that stops a working card from registering.

**And the card can now say when it has nothing to work with.** With no
integration, or the add-on stopped, it drew a text box, a Print button that
failed with a service-call error, and a status pill reading *ready* — the one
sentence it had lived inside the rolls block, so turning the rolls off turned
off the only explanation. It names what it went looking for whatever
`show_rolls` says, carries its own version so a screenshot answers "which card
is this", and stops offering a button that cannot work.

**Nothing in this repository had ever executed the card**, which is why that
shipped twice. `measure-print-card.mjs` loads the real card into a browser and
fails on a missing explanation, an enabled Print with nothing behind it, a
`side` reaching a service call, or a target under 44px. It runs in CI.

**The panel was built for a laptop and used on a phone.** Measured at
390 x 780 — an iPhone once Home Assistant's own header has taken its share —
the top bar was **247px, a third of the screen, before any content**: a
wordmark duplicating the header directly above it, three status chips totalling
497px in a 362px row so they wrapped, and tabs on a second row. The design bar
was another 269px in five rows, so the canvas began at y=590 and got 166px. On
the Quick tab the preview began at **y=899 — entirely below the fold**, on the
one screen whose whole purpose is type, look, print.

Now: the wordmark goes on a phone (the host header already says it), the three
chips become the one control they always were — all three opened the Printer
tab — the status row scrolls away while the **tabs stay pinned**, and the
design bar is a single row. Chrome above content **247 -> 153px**, pinned
chrome **247 -> 96px**, the design bar **269 -> 62px**, the canvas top
**590 -> 279**, and the Quick preview **899 -> 362**, with Print on the same
screen. The Printer tab also stopped scrolling sideways at 390px: a `<select>`
sized to its widest option was setting a 413px floor for a 390px window.

**"What is snap?" was a fair question.** A `#` glyph and a verb with no object.
It is a mode you set once, not an action, so it has left the phone's primary
row for the label-setup sheet as **"Line boxes up as I drag"**, with a sentence
saying what it does. **Rotate** moved into the properties pane beside align and
nudge, where every other per-element control already lives.

**And the prose that cost a row every time you looked at it is gone.** Each
lede was judged on its own: deleted where the control beside it already said
the same thing, shortened where it carried one fact, and kept where the fact is
available nowhere else — the Printer tab still says a LabelWriter cannot tell
what stock is in it, because that is why the feature exists.

## 0.3.0

**The Lovelace card never updated, and the card you were looking at was the
0.1.0 one.** Home Assistant serves `/local` with a 31-day cache header, and
the integration registered the card at a fixed URL — so the add-on rewrote
the file on every start and no browser ever fetched it again. Two releases
on, dashboards were still running the first card, with its roll dropdown and
its lab placeholders; and that card's `side` is exactly what the current
panel refuses when the stock is loaded in the other bay, which is why it
"could not print". The card is registered under a URL carrying a hash of the
file's own bytes now, so an update reaches the dashboard on the next page
load. One refresh is needed the first time, because the *old* URL is the one
your browser cached — after that, never again. The integration also keeps
looking for a card that is not there yet rather than giving up until the
next Core restart, and the card's own version string is tested against the
add-on's.

**Labels print dark now, and slowly by default.** The driver deliberately
sent no density or print-quality command, leaving the printer at its fast,
normal default — which on ordinary thermal stock comes out faint. Standard
and compact modes send `ESC g` (dark) and `ESC i` (the printer's
"barcodes and graphics" mode, 300×600) in the order cups-filters has sent
them for twenty years. The slow mode steps the paper at 600 lines an inch, so
every raster line goes twice and the label length doubles with it — sent
as-is the label would come out half its length. **Darkness** and **Print
speed** are on the Printer tab under Settings; **Bare minimum** still sends
neither, for a firmware that will not take them.

**One setting for which way the text runs.** It used to be asked in three
places — a Turn picker per stock, a Turn on the Quick tab, a Turn in the
designer — plus a `Swap to 1.25" × 2.25"` button nobody could parse. Now each
stock has one **Text direction** (automatic reads the shape, and the closed
picker says what it decided), the Quick tab and the designer both follow it
and say so in a sentence, and nothing asks per print. The measurements moved
into an **Edit** dialog per stock with the two numbers labelled in words,
**"These are the wrong way round"** where Swap was, a **Margin** and the
labels-per-roll count. The designer gained **⟳ Rotate** for turning a text
or barcode box a quarter at a time.

**Text is fitted and placed by its ink, inside a 2mm margin.** The autofit
measured advance widths and the font's line box — neither is where the ink
is — so a word could touch the edge and fill barely half its box at the same
time. Measured: "Rice" in a 40 × 12mm box filled 0.60 of the height before
and 0.96 after, centred within half a dot where it was eight off. The margin
was 1mm, which on a LabelWriter whose registration wanders and whose head is
three columns short of a 2.25" label meant text at the die cut. It is 2mm by
default (a stock you corrected keeps its own), the designer draws the
printable area with the margin tinted and the clipped columns hatched, and
every text box keeps a little breathing room inside itself.

**The designer is a tool you can aim with.** Boxes snap to the printable
area's edges and centres, to each other and to a 1mm grid, with a guide line
drawn at whatever they caught; text re-fits *while* you drag a corner rather
than after you let go; nothing can be dragged, typed or nudged off the label;
a box that cannot be drawn — a barcode too narrow for its data — is outlined
in red; and there are align, fill and nudge tools for a thumb. **The font
picker shows the fonts**, each row drawn by the label renderer itself. Two
bugs found by driving it: selecting a box rebuilt the overlay under the
finger holding it, so a drag never worked from the first press; and a 90°
label was previewed as the printed sheet under an overlay laid out for the
design canvas, so on a tube wrap the box you held and the words it described
were in two different places. The designer previews the canvas now.


## 0.2.2

**"Ask the printer" could only ever say it had nothing to report**, and the
reason was on this side of the cable.

`config[(0, 0)]` — interface 0, altsetting 0 — is the interface this add-on
printed through, hardcoded. The USB printer class defines two protocols and
devices routinely expose both as *altsettings* of one interface: `01`
unidirectional (bulk OUT only) and `02` bidirectional (OUT and IN).
Altsetting 0 is very often the unidirectional one — so there was no endpoint
to read from, no question was ever sent, and the panel reported the printer
as silent. The printer was fine.

BRUH Print now walks every interface and altsetting and prefers one with both
directions, falling back to one that can at least print. **Which one it
chose is reported rather than decided silently**, because a choice nobody can
check is a choice nobody can correct — and this one was wrong for two
releases with no way to see it.

**The two silences no longer share a sentence.** "No status reported" meant
both *the printer did not answer* and *there is no channel to ask on*, so a
person read it and went to check hardware that was working. They are now
"asked, but the printer did not answer" and "no read-back channel on this
printer, so it cannot be asked — printing is unaffected". Neither is ever
rendered as ready.

**And the lab vocabulary is gone.** This prints labels for a house, and it
was written as though it printed them for a bench: `Buffer A pH 7.4` in every
placeholder, a "Cryo vial" template, a "Sample id" field, a "reagent name" in
the docs. The examples are a chest freezer, a freezer bag, spare keys and a
pantry jar now. The two stock *names* stay as they are — "Chemical-Resistant
Cryo Labels" is what is printed on the roll and what you would reorder by.

**And a USB details button**, beside Print the ruler. Interfaces,
altsettings, endpoints, and which one is in use. This add-on has now been
debugged twice by somebody standing at a printer reading a panel that could
not say what it had found — and USB descriptors are always readable, even
from a device that answers nothing. Worth copying into a bug report.

Note what this does **not** claim to fix: printing. A unidirectional
altsetting prints perfectly well, so if labels are still not coming out, the
0.2.1 note below is the live one and the **If nothing comes out** setting is
still the thing to work through.

## 0.2.1

**It said it printed and nothing came out.** Every layer reported success —
the bulk write returned its byte count, the status read came back, the panel
said "Printed 1 on the left roll" — and the printer produced nothing.

A 375-line label went down the wire as **474 bytes**. About 370 of those were
`ETB` (0x17), which this add-on assumed means "repeat the previous line". A
label is mostly blank, so nearly the whole job was that one opcode — and it
is the one opcode in `protocol.py` written from memory rather than from
something unambiguous. A printer that does not read 0x17 that way receives a
valid preamble followed by 370 bytes it cannot use, and prints nothing. There
is no error for it to report: the bytes were accepted.

**Compression is off by default now.** Every row is sent as its own `SYN`
line, which is what cups-filters' DYMO path has printed with for twenty
years. The same label is 31,886 bytes — under three milliseconds of USB 2.0.
That is not a saving worth a guess.

`ESC B 0` (dot tab) is gone from the preamble too. It was a no-op by
construction — the renderer already knows where the left edge is — and a
no-op in a preamble is pure risk: a firmware that does not take the command
may swallow the byte after it and desync everything that follows.

**And a setting for the part that cannot be tested from here.** Whether a
given LabelWriter firmware accepts every command in the preamble is not
something an add-on in a container can find out, and a printer that takes a
job and prints nothing is otherwise a guessing game played one release at a
time. **If nothing comes out** (Printer tab → Settings) offers three shapes:

- **Standard** — the new default; what everything is tested against.
- **Compact** — adds the `ETB` compression, for a printer that understands it.
- **Bare minimum** — also drops roll select, which costs a Twin Turbo its
  second bay. The last thing to try.

Change it, press **Print the ruler**, and tell us which one worked.

The tests that were supposed to hold this asserted the compression *happens*
— they pinned the bug in place. What replaces them walks a finished job the
way a printer would, knowing only `SYN` and the escape commands, and fails on
any byte such a reader cannot use. Against 0.2.0 it reports
`byte 98 is 0x17, which a printer that knows only SYN and the escape commands
cannot read`.

## 0.2.0

**You pick the label. BRUH Print remembers where it is.**

A roll is not a thing anybody wants to choose — it is where a label happens
to be, which the add-on already knows. Every roll picker outside the Printer
tab is gone: from the Quick tab, the designer, the templates, the Lovelace
card and the four print services. Naming the stock has already named the bay,
and two ways to say where a label goes is one way to contradict the other.

The services still *accept* `side`, quietly and undocumented, so an
automation written against 0.1.2 does not start failing validation. Nothing
offers it. `set_roll` keeps it, because saying what is loaded is a statement
about a bay by definition.

**Only what is in the printer can be picked.** The full catalog is fourteen
rows of which two are real; offering it on the Quick tab made the commonest
first action a choice between twelve wrong answers and then a refusal for
picking one. The catalog lives on the Printer tab, where the question is
"what did I just load". Everywhere else the picker can only be right. A
printer with nothing recorded still offers everything — an empty picker is a
panel that looks broken.

**Each stock remembers which way its labels read.** A 0.56 × 3.44 cryo wrap
reads along the roll and a 2.25 × 1.25 label reads across it — always, for
that stock. That is a property of the label, not of the job, so it is stored
per stock and switching labels switches the turn with it. Set from the
Printer tab, where "automatic" says what it decided rather than leaving you
to print one to find out. Swapping a stock's dimensions re-derives it, since
the shape is what the guess reads.

The old global "turn text along the roll on tall, narrow stock" switch is
gone: one setting cannot answer for stocks that disagree with each other.

**The remaining count is a control, not a readout.** Press the bar and type
what is really left — the number is an estimate that drifts the moment
somebody prints from another machine, and a number you can see and cannot
correct is a number you stop reading. Or turn it off: **Keep an estimate of
how many labels are left** hides every bar and stops the count. Hidden and
still counting would be worse than not counting, because turning it back on
would reveal a number that has been quietly wrong for a month — so the gate
is one method every print path goes through rather than five call sites
remembering to ask.

**On the card, the rolls are the selector.** Tap one and that is what prints,
with the chosen one outlined. A single-roll printer draws the same box as a
readout, because a selector offering one choice is not a selection.

**Two buttons that did not say what they were for** now do, on hover and on
focus: **In use / Use this one** (which printer everything prints to, only
meaningful with more than one plugged in) and **Ask the printer**, renamed
from "Check it" — it asks how the printer is right now and prints nothing.
**Swap** names the two numbers it exchanges (`Swap to 1.25" × 2.25"`), so it
is readable without the tooltip; the tooltip explains what the pair means.

## 0.1.2

**The panel rendered as unstyled HTML.** Every view stacked down the page,
the previews broken images, the tabs plain buttons — because `style.css` and
`app.js` 404'd, and so did every API call.

Ingress mounts an add-on panel under `/api/hassio_ingress/<token>/`, so an
absolute `/static/style.css` is a request to Home Assistant's own root. The
page's three asset references and all twenty-odd `fetch` calls were absolute.
They are relative now, and `api()` strips a leading slash the way brAIn's
does — which is where the convention already was, and where this should have
been read from in the first place.

**Serving at `/` is the one arrangement in which that bug is invisible**, and
it is the arrangement the demo panel and the layout measure used. Both now
serve and drive the panel under a prefix, so CI exercises it where ingress
actually puts it. The measure also checks that the CSS and the JS *arrived*
before it drives anything: a page whose stylesheet 404s still lays out, and
every click then times out on a control that was never built — which reads as
a flaky selector rather than as "the panel did not load". Against 0.1.1 it
now says exactly that.

**And the panel was serving its own source tree.** `add_static("/static/",
PANEL_DIR)` meant `GET /static/server.py` answered 200 with the file, as did
every module under `stores/` and `dymo/`. There is no credential in this
add-on and the panel is admin-only behind ingress, so nothing leaked that
matters — but an add-on serving its own source is a mistake waiting to become
one. Four named routes now serve the four files that are actually assets.

## 0.1.1

**0.1.0 could not start.** The panel bound its port, logged "listening on
0.0.0.0:8097", and died on the next line:

    TypeError: access_log_class must be subclass of
    aiohttp.abc.AbstractAccessLogger

`QuietAccessLogger` was a plain class with a duck-typed `log` method, and
`run_app` type-checks the class it is handed. Nothing caught it because
nothing ever handed it to aiohttp: every test constructed it directly, and
the demo panel CI boots called `run_app` without an access logger at all. So
the demo now serves exactly the way `server.main()` does, and there is a test
that runs aiohttp's own check rather than a restatement of it — it fails
against 0.1.0 with the same TypeError, word for word.

**And it said it was listening before it was.** The "listening on
0.0.0.0:8097" line sat above the `run_app` call, so it printed whether or not
the server came up — directly above the traceback proving it had not. That is
BRight's own `panel_port` lesson repeated in a new add-on. The line is now the
callback `run_app` invokes once the site is actually serving; what comes
before it says "starting".

**And the docs were wrong about USB.** They told people to "turn USB access
on in the add-on's configuration", which is not a thing that exists: `usb:
true` is a manifest permission the Supervisor applies when it builds the
container, so the Configuration tab has no switch for it and never did. The
README, DOCS, the startup warning and the panel's own "cannot open the
printer" message all said some version of it. They now say what is actually
worth checking — the power brick, the cable, and whether another add-on has
claimed the printer.

## 0.1.0

First release.

- **A label designer in the sidebar.** Text, Code 128, QR, boxes, rules and
  uploaded images, dragged and resized on the label itself, in millimetres.
  Every preview is the printer's own render — the picture on screen is the
  bitmap that goes to the head, because a preview drawn a second way is a
  preview of the second way.
- **Type a word, get a label.** Every arrangement of the words across lines
  is rendered and the largest wins, so `Buffer A` comes out on two lines and
  `9912` on one.
- **Templates.** `{{field}}` in any text, barcode or QR becomes a box to fill
  in — in the panel, in the card, and in `bruh_print.print_template`.
  `{{date}}` and `{{time}}` fill themselves in.
- **It knows what is in the printer.** Stock per roll, checked before every
  print. A LabelWriter cannot report its own media, so the alternative to
  remembering is a 2.25″ raster printed across a 0.56″ roll's liner, once per
  copy.
- **Twin Turbo roll selection**, gated on the printer's own capability so a
  single-roll model never shows a control that does nothing.
- **The DYMO raster protocol, directly over USB.** No CUPS, no PPD, no
  spooler. `ETB` run-compression takes a typical label from 32 KB to 7 KB.
- **Six services and six entities**, including a `problem` binary sensor
  whose `reason` attribute says what is wrong in words.
- **A Lovelace card** with a text mode, a template mode and one-press quick
  buttons. It reads the sensors and calls the services, so it works through
  Nabu Casa exactly as it does on the LAN.
- **The ruler.** One label with millimetre ticks on both axes — the only way
  to check a stock's measurements are the way round the catalog thinks, since
  the printer never reports what it printed on.
