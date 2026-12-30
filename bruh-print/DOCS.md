# BRUH Print — reference

## Installation

1. Add this repository to Home Assistant, install **BRUH Print**.
2. Start it, and open its panel from the sidebar.

**There is nothing to enable for USB.** The add-on's `config.yaml` declares
`usb: true`, which is a manifest permission rather than a user setting — the
Supervisor maps the host's USB devices in when it creates the container, and
the Configuration tab has no switch for it because there is nothing to
switch. Protection mode does not need turning off either; this add-on does
not ask for the Docker API.

The add-on log's first few lines say what it found on the USB bus, which is
the quickest way to tell the three "no printer" causes apart:

```
[16:04:11] INFO: USB printers: LabelWriter 450 Twin Turbo (0022:01010112345600)
```

## Options

| Option | Default | What it is |
| --- | --- | --- |
| `enable_ha_integration` | `true` | Deploy the `bruh_print` integration and run the bridge |
| `install_lovelace_card` | `true` | Copy the card into `/config/www/bruh_print` at every start. Off keeps an installed card working and stops updating it. |
| `default_stock` | `edcc-082wh` | Which label a new design and a bare `print_text` assume |
| `enforce_stock` | `true` | Refuse a label whose stock is not in the target roll |
| `log_level` | `info` | `debug` also logs successful status polls |

`default_stock` and `enforce_stock` only seed the panel's own settings on the
first run. After that the panel owns them, so changing one there is not
undone by the next restart. The default stock is also the label text prints
on: picking a **Label** on the Quick tab, or pressing a roll on the Lovelace
card, changes it for both, so they always name the same roll.

## Label stock

A stock is two measurements and they are not interchangeable:

- **across the print head** — the width the head covers in one pass
- **along the roll** — how far the paper travels for one label

Nothing can work this out for you. A LabelWriter feeds to the next die-cut
gap and has no idea what shape the label it just printed was, so if a label
comes out rotated with the text running off the edge, the two numbers are the
wrong way round. Press **Rename or resize** on the Printer tab and then **"These are
the wrong way round"**. Lining the roll up is what tells you: it measures both
edges of the real paper, and if the two measurements match the catalog's the
other way round it says so and offers the swap.

**Text direction** is one setting, on the Printer tab, per stock. A label
much longer than it is wide is a wrap-around label, so its text runs *along
the roll* automatically; the picker says which way "automatic" decided, and
picking **Across the label** or **Along the roll** corrects it for good. The
Quick tab and the designer both follow it and neither asks again — a
direction that could be set in three places is three controls that can
disagree about a property of the roll.

**Rename or resize** opens the rest: what the roll is **called**, the two
measurements, the swap, **the blank border kept clear of the edge** and how
many labels are on a full roll. The name is yours — a built-in row arrives
called what is printed on the box you reorder by, which is the right thing to
search a supplier for and the wrong thing to read on a picker six months
later; rename it to whatever you call the roll and every label picker says
so. Editing a built-in saves an override, so a future release correcting the
catalog cannot take your name back off it. The border
sits beside the two measurements because it is the third number that decides
how big anything printed on this roll comes out, and the dialog says how much
of the label the artwork actually gets once it is taken off.

**Hide** takes a built-in row off the list, and **Hidden labels** under the
table brings it back as it came. A row you added or changed says **Delete**
instead: its size and any lining up go with it, so it asks first.

### The margin

BRUH Print keeps **2mm** clear of every edge by default. That is not a style
choice: the head does not start at the edge of the liner, thermal stock curls
at the die cut, and a LabelWriter's registration wanders a fraction of a
millimetre either way as the roll unwinds. The designer's canvas is what is
left once the margin is off, and text is fitted and centred by its own
**ink** — not by the font's line box, which reserves room for ascenders and
descenders a given word may not have, and not by the advance width, which is
where the next letter would start rather than where this one ends.

A stock you have added or corrected keeps whatever margin it was saved with,
so raising the default does not undo your measurement. Change one roll's
margin under **Rename or resize**. It is also shown on the stock row, next to the two
measurements: a roll carrying a 5mm border prints artwork a centimetre
smaller than the label, and that is worth being able to see without opening
anything.

### Lining up a roll

**What the printer does.** A LabelWriter finds the top of a label with an
infrared photocell looking for the sense hole punched in the gap between
labels. Top of form is that gap sitting *over the cutter bar* — which is
past the print head, not at it — so a form feed "places the next label beyond
the starting print position. Therefore, a reverse-feed will be automatically
invoked when printing on the next label." Everything about where ink lands
follows from those two facts, and where the hole sits relative to the die cut
is punched into the **roll**.

So one printer and one roll can begin laying ink a few millimetres after the
label's leading edge, every time, for good, with nothing wrong anywhere in the
driver. On the roll this feature was built for it is **4.7mm**: the top margin
came out 9.9mm where it should have been 5.2, the bottom 0.3mm, and the last
4.7mm of the raster ran off the end into the gap. **No command moves it
earlier** — the manual's own feed-direction command, `ESC f 1 n`, only ever
feeds *forward*, and the printer will not reverse paper on request. What BRUH
Print can do is know where the printable part starts and lay labels out inside
it.

**The question is where the printable area is, so the calibration prints a
numbered grid over it and you read off where the label sits.** Four
coordinates, one rectangle, no signs.

1. Press **Line up this roll** on the bay that holds it, then **Print**. One
   label comes out with a grid on it — drawn to the full width of the print
   head and run on past the end of the label, so some of the ink lands on the
   backing and on the next label. That overrun is the instrument.
2. Type where the label's four edges fall on the grid. The drawing beside the
   boxes shows which edge is which.
3. Press **Apply**. BRUH Print says what your printer does with this roll, in
   one sentence.
4. Press **Print a check label**. It draws a frame around everything the roll
   can print on. A complete frame means the answer was right; a missing side
   says which way it is out.

**It is a loop, not a form.** Both prints live at the top of the step you type
into — **Print the grid again** and **Print a check label** — so reading a
label, changing one number and printing again never leaves the dialog. And
opening the wizard on a roll that is already lined up takes you straight to the
numbers, **filled in with what that roll is set to now**: change one, press
Apply, and nothing else moves. (The right-hand edge is the exception and starts
empty. It sets nothing — it is read to check the stock's own measurements —
so there is nothing stored to show back.)

**Before you read anything, three things about the label in your hand.** None
of them is guessable from the paper, and every one of the four readings is
meaningless without all three.

- **Which way up.** The plain columns count *downwards*, so the end with the
  small numbers is the top — and it is the end that came out of the printer
  first.
- **Which scale is which.** The white numbers on the black strips run
  **across** the label; those are X. The black numbers in the plain columns
  run **down** it; those are Y.
- **What the numbers are.** Millimetres, counting from the corner the printer
  starts at. Every scale has a number every 5mm and a tick every 1mm, so where
  an edge falls between two numbers you count the ticks: an edge two ticks past
  the `25` reads `27`.

**The four numbers.**

| | What to read |
| --- | --- |
| **X1** | The number on a black strip where the label's **left-hand** edge falls. The strip's numbers count up from left to right; if they count down, turn the label round. It is a scale across the whole 672-dot print head, so the part of it that misses the paper is the part telling you where the paper sits. |
| **X2** | The number on that same strip where the **right-hand** edge falls. Leave it empty if the strip stops short of the edge — the label is wider than the print head, so there is nothing printed out there to read. Everything else still works without it. |
| **Y1** | The number in a plain column where the label's **top** edge falls — **and 0 if the top edge is above the grid**, which is what it looks like when the grid's own `0` is printed with blank label above it. |
| **Y2** | The number in that same column where the **bottom** edge falls. The grid runs on past the end of the label, so this edge is always on it. |

**Why `Y1` is 0 so often, and why that costs nothing.** Nothing can print
before the first row the printer lays, so a printer that starts *after* the die
cut has the label's leading edge above the grid entirely — there is no scale up
there, because there is no ink up there. `0` is both the honest reading and the
useful one: the printable area starts at the first row that can carry ink,
which is the grid's own `0`, and labels are laid out from there. How much of
the label is lost above it is `catalogued length − (Y2 − Y1)`, worked out and
reported rather than asked for.

The other sign is the directly measurable one. A printer that begins *before*
the leading die cut has its first rows land on the paper ahead, so the die cut
falls partway down the grid and `Y1` is the number it falls at — the whole
label is printable, and every job now feeds that far before it prints. Both
edges are then on the grid, so `Y2 − Y1` is the label's real length, measured
rather than taken from the catalog.

**Choosing where to print on it.** Everything above says where the *paper* is
— what the printer can reach. **Where to print on it** is the area to use
inside that, one number per edge: **Top**, **Bottom**, **Left** and
**Right**. They are the only numbers in the wizard that nothing on the label
answers, which is why they are ruled off under their own heading — the four
readings work precisely because none of them is a preference.

Leave them at nothing and labels use everything the printer can give them.

The clearest case is the feed axis. The printer starts where it starts, so a
roll with a 4.7mm dead band prints inside 4.7 → 31.75 and the blank edge at
the top is deeper than the one at the bottom however carefully the artwork is
centred. **Even up the ends** fills the bottom box in for you — with the dead
band *plus* anything you have asked for at the top, since that is what the
top edge really loses. Any other number is yours to type.

They are on top of what the printer already cannot reach: the band at the
leading edge on a roll that starts late, and the far edge of a label wider
than the print head. The two bands on one axis are capped against that axis
together — 20mm at each end of a 31.75mm label is one pair that does not fit,
and it is scaled evenly rather than truncating whichever came second, because
the commonest reason to set two at once is to centre something.

An even border on all four sides is a different control that already exists:
the stock's own **Margin**, under **Rename or resize**. This is the uneven
one.

0.11.0 shipped one of these, at the bottom, on the argument that holding more
back at the *top* would only push the artwork further from the middle. True
of the feed axis, and it answers the wrong question — somebody setting a
border is saying where on the label the printing goes rather than
compensating for a machine, and the across axis has no dead band to
compensate for at all.

**What this deliberately stopped measuring.** Two earlier hypotheses — a first
label of a job that starts later than the rest, and a printer not re-syncing on
the sense hole at all — each needed two printed copies compared against one
another, and neither has ever been confirmed on a real printer. Chasing them is
what made the wizard ask six numbers across two labels with two of them read
from the opposite end of the label to the thing they were about. A roll lined
up under 0.9.x keeps whatever it measured; nothing derives them any more.

**The three outcomes.**

- **It prints from the die cut.** Nothing to correct, and that is a different
  state from *nobody has measured this roll* — the panel says which.
- **A dead band on every label.** The first few millimetres of every label
  cannot carry ink, so labels are laid out inside what is left — the
  designer's canvas simply stops where the band does, so there is nothing to
  be warned about and nothing to lose ink to.
- **It starts before the die cut.** The first rows would land on the label
  ahead, so every job feeds that far before it prints, and the whole label is
  printable.

**Forget** throws the measurement away. Not back to a guessed default — to
nothing: an uncalibrated roll gets byte-for-byte the job this add-on has always
sent, which is the promise every measurement here is added under.

The two stocks this add-on ships knowing, read off the roll cores:

| SKU | Name | across × feed | per roll |
| --- | --- | --- | --- |
| `EDCC-082WH` | Chemical-Resistant Cryo Labels | 2.25″ × 1.25″ | 1000 |
| `ED1F-060WH` | Cryogenic Labels (tube wrap) | 0.56″ × 3.44″ | 350 |

...plus the common DYMO part numbers (30252 address, 30256 shipping, 30336
multipurpose, 30330 return address, 30323 large shipping, 30346 library,
30299 jewellery) and a continuous 2.25″ entry, on which a new label is 50 mm
long until you change **Length along the roll** under **⋯ Label setup**.

Adding your own takes a name and the two measurements; the margin and the
labels-per-roll count are optional. Editing a built-in saves an override — a
future release correcting one cannot undo your measurement.

### The 2.25″ label on a 2.24″ head

The LabelWriter 450's print head is 672 dots at 300 dpi, which is 2.24″. A
2.25″ label is three dot columns wider than the printer can reach, so the
canvas stops at the head rather than at the paper. BRUH Print clips rather
than scaling: scaling every element down by half a percent to hide it would
make a barcode's module width fractional, and a barcode whose bars are 1.4
dots wide does not scan.

Through 0.11.0 this was a *note* on the render — a sentence about the
printer's margin, printed under a canvas somebody had already laid artwork
across. It is an inset on the printable area now, which is the whole
difference: you cannot draw there, so there is nothing to be told about
afterwards.

## What is loaded

Tell BRUH Print which stock is in which roll and it will refuse a label that
does not match. That refusal is the point of the feature. Without it, sending
a 2.25″-wide raster to the 0.56″ roll prints across the liner — once per copy,
so a run of fifty ruins fifty labels and there is no error anywhere.

**Nothing asks you which roll.** You pick the label; BRUH Print knows which
bay it is in, because you told it on the Printer tab. There is no roll picker
on the Quick tab, in the designer, on a template, on the card, or in the print
services — a roll is where a label happens to be, not a decision. The bay
holding that stock wins; a printer with nothing recorded prints on the left,
which on a single-roll model is the only bay. A stock recorded for a right roll
is ignored on a single-roll model.

(The services still accept a `side` if one is passed, so an automation
written before 0.2.0 keeps working. Nothing offers it. `set_roll` keeps it,
because saying what is loaded is a statement about a bay.)

**Only what is loaded can be picked.** Every stock picker outside the Printer
tab lists the rolls that are actually in the printer. The Printer tab is
where the whole catalog lives, because that is where the question is "what
did I just load".

**You pick a roll by its name**, with its size under it — the question a
picker answers is *which of my rolls is this*, and once a roll can be
renamed the answer to that is the name you gave it. A built-in row arrives
called what is printed on the box you reorder by; **Rename or resize** on
the Printer tab is where you change it to whatever you call the roll.

The remaining count is an **estimate**, counted down from prints — nothing on
a LabelWriter reports a real level, so it is only as good as the last time
you set it. Press the bar on the Printer tab to correct it, or turn
**Keep an estimate of how many labels remain on each roll** off under Settings
and BRUH Print stops counting entirely. A roll you have counted is marked as
running low at a tenth of a full roll, or 20 labels if that is more, and stays
marked at 0. A roll nobody has counted says *Not counted yet*, and its sensor
is unknown.

## The label document

The format the designer produces, `print_label` takes, and templates store.
All measurements are in millimetres from the top-left of the *drawable* area
(the label minus its margin).

```json
{
  "stock": "edcc-082wh",
  "rotate": 0,
  "name": "Pantry jar",
  "elements": [
    {
      "type": "text",
      "x_mm": 1, "y_mm": 1, "w_mm": 38, "h_mm": 11,
      "props": {"text": "Chest freezer — chili", "font": "sans-bold", "size_mm": 0,
                "align": "center", "valign": "middle", "wrap": true}
    },
    {
      "type": "barcode",
      "x_mm": 1, "y_mm": 13, "w_mm": 53, "h_mm": 14,
      "props": {"data": "LOT-2026-0093", "hri": true}
    }
  ]
}
```

`rotate` turns the *design canvas*: at 90 or 270 you lay the label out on its
side, which is how a 0.56″ × 3.44″ tube wrap is designed as a long strip and
printed as a narrow one.

You do not set it per print. A **new** label takes the stock's own **Text
direction**, and changing the stock in the designer changes it with them; a
**saved** label keeps whatever it was drawn at, because that is a layout
somebody made rather than a property of the roll. The one place the direction
is decided is the Printer tab.

`length_mm` (10 to 500) is how long the label is on continuous stock, and
means nothing on any other. Left out, the label is as long as what is on it.

An element's own `rotate` is a different thing — it turns that box's contents
within the label, and the designer's **⟳ Rotate** button is what sets it. Text
and barcodes have one; a QR code, a box and a rule look the same whichever way
up they are, so the button says so instead of doing nothing.

`size_mm: 0` on a text element means "as large as fits its box". A non-zero
size that does not fit is reported as a note and clipped — never silently
shrunk, because you set it on purpose, probably to match another element.

### Element types

| Type | Notes |
| --- | --- |
| `text` | Auto-fits at `size_mm: 0`, keeping words whole. Only a word of more than 20 characters is broken, and only when it would otherwise be smaller than 1.5 mm. At a size you set, a word wider than the box wraps mid-word. |
| `barcode` | Code 128, sets B and C. Human-readable text underneath by default. |
| `qr` | Error correction L/M/Q/H, default M. Always square. |
| `box` | Outline or filled, optional corner radius. |
| `line` | A rule; orientation follows whichever dimension is larger. |

Every module of a barcode and every module of a QR code is a whole number of
printer dots. That is not tidiness — a fractional module width rounds each
bar independently, so five 1.4-dot bars come out 1, 1, 2, 1, 2 and a scanner
reads the wrong widths. If a symbol cannot fit at one dot per module you get
a note saying so rather than a barcode that does not scan.

## The designer

Everything under the canvas is the server's own render — the same renderer
that packs the printer's bytes — so what is on screen is what comes out.

**The canvas IS the printable area.** The stock's margin, the band a roll's
printer cannot reach, the far dot columns a 2.25″ label loses to a 2.24″ head
and any edge you asked to keep clear all come off before the picture is
drawn, so everything on the canvas prints. Nothing is written under it: the
picture is the answer, and the two numbers a caption there could quote —
what you are drawing on, and the label it came off — differ by a margin, a
lined-up roll and any held edges, all of which are set on the Printer tab.
The **Left / Top / Width / Height** boxes in the properties pane are the
millimetres you work in.

Up to 0.11.0 the canvas was the whole label with three things drawn on it to
aim away from — a dashed rectangle around the margin, a hatched strip at the
head's reach and a hatched band at the leading edge. Each was honest and each
asked you to lay a label out and then move it off the parts that were never
yours.

**Boxes line up as you drag.** Edges and centres catch on the printable
area's edges and centre lines, on the other boxes' edges and centres, and on
a 1mm grid — and a thin line is drawn at whatever it caught, because a box
that jumps with no line reads as the editor moving things on its own. The
grid never wins over a real alignment one millimetre away. **Line boxes up
as I drag** under **⋯ Label setup** turns it off; the choice is remembered.

**Text re-fits while you drag.** The size of the glyphs is the thing being
chosen when you drag a text box's corner, so the preview re-renders during
the drag rather than after you let go.

**Nothing can be placed off the label.** Dragging, resizing, typing a Left,
Top, Width or Height, nudging and turning all clamp to the printable area.

**A box that cannot be drawn is outlined in red** — a barcode too narrow for
its data, a QR code with nowhere to go, a fixed text size that clips. The
notes under the label say what is wrong and the label still prints: the rule
here is that a print is refused only when it cannot be right.

**The font picker shows the fonts.** Each row is a sample drawn by the label
renderer, because a list of family names shows the one thing a font choice is
not about — and a CSS preview would show your browser's idea of "Monospace"
beside a label that prints in DejaVu Sans Mono.

**What the fonts can draw.** Latin, Greek and Cyrillic letters are in all of
them; Hebrew and Arabic are in some. Chinese, Japanese, Korean, Thai, Hindi and
most emoji are in none, and a character the font does not have prints as an
empty box. The notes under the label name the characters, and so does the
answer an automation gets.

**Where the box sits, in three named rows.** Under the **Left / Top / Width /
Height** boxes are **Across** (against the left edge, centred, against the
right, or fill the width), **Down** (the same four down the label) and
**Nudge 1 mm** (four arrows). The arrows are a thumb-sized way to do
something a number field asks for a keyboard, and they round to the
millimetre before they move — an arrow that carried the fraction a drag left
behind could never reach a round number, which is the whole reason you reach
for one. Everything on this pane steps in whole millimetres; the drag is what
offers finer.

**⟳ Rotate** sits with **Duplicate** and **Delete**, which is the row of
verbs that act on the selected box. It turns the box a quarter at a time,
taking the box with it so the words still have room. Text and barcodes only —
a QR code, a box and a rule look the same whichever way up they are, so the
button is there and greyed out rather than missing.

**The bar is the add strip, which label you are on, and one button.** The
label picker shows what the roll is called (`Address Labels ▾`, its size in
the list it opens) and offers what is loaded; it is on the bar rather than in the sheet because
it is not a setting, it is the paper — it decides the size of the canvas,
which way the text runs and which boxes are off the edge. Everything else
about the label rather than about a box on it — what it is called, which way
its text runs, and whether boxes line up as you drag — is behind **⋯ Label
setup**.

It is a button and not a drop-down for a measured reason: a `<select>` is
laid out to its widest option, and the stock names run to `Chemical-Resistant
Cryo Labels — 2.25" × 1.25"`. At 390px that left the add strip — the primary
control on this tab — 32 pixels wide with its own buttons rendering
underneath the picker. The button is capped for the same reason, and a long
name wraps inside it, so it is shown whole. The bar takes a second row on a narrow phone anyway; what must
never come back is the five-row bar this replaced, which put the label being
designed below the fold.

## Templates

Write `{{field}}` in a text, a barcode's data or a QR code's data. Saving
takes the fields from the label itself, not from what the form declared, so a
placeholder you deleted stops being asked for.

`{{date}}`, `{{time}}` and `{{datetime}}` fill themselves in, in Home
Assistant's time zone. Restart BRUH Print after changing the time zone.

### Food

BRUH Print comes with one template, called **Food**, for a container going in
the fridge or freezer. It prints the name, the weight, today's date and a
use-by date.

- **Weight** and **Days until use by** can be left empty, and then their lines
  are not on the label. Give the days as a whole number from today: `3` prints
  the date in three days.
- It fits any label. It prints on the label typed text prints on, as large as
  it will go.
- It is yours to change or delete. A deleted Food does not come back, and an
  update leaves a template of your own called Food alone. **Edit design** makes
  it a template for the one label it is drawn on.

```yaml
action: bruh_print.print_template
data:
  template: Food
  fields: {name: Lentil soup, weight: 2 lb, use_by_days: 3}
```

### Editing and filling in

**Edit design** opens a saved template in the designer. **Save as template**
then offers **Save changes**, which changes that template, so whatever prints
it by name prints the new design, and **Save as a new template**, which asks
for another name and leaves the old one alone.

A template with no fields of its own whose text holds one number — `Lesson 16`,
or `Drawer 2` beside a QR code of `2` — takes that number as a field called
`number`, so `fields: {number: 29}` prints `Lesson 29` and leaving it out
prints the number it was saved with. Two different numbers (`Box 3 of 12`) are
left alone; write `{{field}}` for the one you mean.

A field the template does not have does not stop the print: the
`print_template` service answers with a note naming it and the fields the
template takes, so a stale field in an automation keeps working and is still
said.

Substitution is plain string replacement with no expression language, on
purpose: a template that can evaluate is a template that can be made to
evaluate something else by whoever sends the automation payload, and the
value of a label expression language is nearly zero against that.

Printing a template is refused while a field that has to be filled in is
empty, from the panel, the card or an automation: the refusal names the field,
so nothing prints fifty labels with a hole in them. The panel's preview names
it before that.

### Printing a template from Quick

The Quick tab opens on **Text**, with your saved templates beside it, the most
used first. Select one to fill in its boxes and print it. Select **Text** to go
back; what you typed is still there. Scroll the row sideways when there are more
than fit. Changing or deleting a template is on the Templates tab.

### Numbered runs

On the Quick and Templates tabs, a template with a `number` field shows **From** and
**To**. Enter 1 and 25 and the line under them reads *Prints 1–25, 25 labels*
before anything prints. Leave **To** empty to print one label.

Next time **From** starts one past the last number printed and keeps any
leading zeros. Printing a newer number from the designer or from History moves
it on too; reprinting an old one does not. It moves on in a form that is already
open, unless you typed in **From** yourself.

## History

Every print lands on the **History** tab with a picture of the label, the date,
the count and the roll. Repeat prints of one label fold into one row, and a
numbered run is one row. A run that printed a number more than once says so:
*29 lessons, 41 labels: 12 printed twice*.

Type in **Search labels** at the top to see only the rows whose label says
that. It searches every print that is kept, including what a barcode or QR code
holds and the name of the template. Capitals and accents do not matter.

Rows with the same words have a line that says what differs, such as the text
size or an extra box. When the roll has been changed since, the row names the
label it was printed on, and says if printing it again uses the other roll.

- The button on a row prints it again, and says how many labels that is.
- **Print with today's date** is there when the label carries the day it was
  printed, as `2026-12-03`, `3 Dec` or `December 3, 2026`. It prints the same
  label with today's date written the same way. The row shows both dates first.
  It is not offered when the label also holds another date or a time, such as a
  use-by date, or when the date is written in numbers another way, such as
  `12/3`. Use **Edit** for those.
- **Edit** opens the label in the designer. What was printed stays in History.
- **Clear the history** empties the list. It does not change *Printed today* or
  the count on a roll.

The last 200 prints are kept. Each label of a numbered run is a print of its
own, so a run of 50 takes 50 of them.

## Services

See `services.yaml`, or the Developer Tools service picker, for every field.
All but `get_status` return `printed`, `side`, `notes` and `status`.
`get_status` prints nothing and returns the printer, what is in each roll, the
templates with their fields and which of them may be left empty, and which
stock text prints on.

```yaml
# One word, biggest that fits
action: bruh_print.print_text
data:
  text: Chest freezer — chili
  copies: 2

# Fill in a template. No roll to name — the template's label says which
# stock it is for, and BRUH Print knows which bay holds it.
action: bruh_print.print_template
data:
  template: Freezer bag
  fields: {contents: Chili, date: 3 Sep}

# Tell it a new roll went in
action: bruh_print.set_roll
data: {side: left, stock: edcc-082wh, remaining: 1000}
```

## Entities

| Entity | State | Worth knowing |
| --- | --- | --- |
| `sensor.bruh_print_printer` | Model name | `two_rolls`, `dots_across`, `serial`, `text_prints_on` (the label text prints on) |
| `sensor.bruh_print_left_roll` | Estimated labels left, unknown while the roll is not counted | `stock_name`, `size`, `loaded`, `low` |
| `sensor.bruh_print_right_roll` | The same | Unavailable on a one-roll printer |
| `sensor.bruh_print_last_label` | What came out last | `entry_id` — pass it to `reprint` |
| `sensor.bruh_print_printed_today` | Labels printed since midnight, in Home Assistant's time zone | Goes back to 0 at midnight by itself |
| `binary_sensor.bruh_print_problem` | `on` = trouble | `reason` says what, in words |

None of them goes unavailable because the add-on stopped. They report it, about
three minutes after it stops, and keep their attributes — Home Assistant hides
the attributes of an unavailable entity, so the reason would go with them. A
printer that is unplugged shows up within a minute.

## The Lovelace card

`install_lovelace_card` copies `bruh-print-card.js` into `/config/www` on
every start and the integration registers it, so there is nothing to add to
your dashboard resources by hand — **BRUH Print** is in the card picker.

Core serves everything under `/local` with `Cache-Control: max-age=2678400`,
which is 31 days. Updating the file in place therefore reaches nobody: the
browser keeps what it has. So the card is registered under a URL carrying a
hash of the file's own bytes — change the card and the URL changes with it,
leave it alone and the cached copy is still used. That is a hash of the
*content* rather than of the card's version string, because the version is
what somebody remembers to bump and the hash is what changed.

One refresh may still be needed on the update that introduces this, on each
browser: the URL your browser cached is the old one, and only a reload asks
Home Assistant for the page that names the new one.

If the integration is set up before the add-on has finished copying the card
in — a first install, or an add-on update while Home Assistant was already
running — it keeps looking for about twenty minutes rather than waiting for
the next Core restart.

### What the card needs, and what it only shows

The card does two things, and they depend on two different things.

**Printing is a service call** — `bruh_print.print_text`, or
`bruh_print.print_template` on a template card. Those exist whenever the
integration is loaded, whatever the entities happen to be called, so that is
the only thing that can take the Print button away. When it does, the card
says which service is missing:

> This card cannot print: Home Assistant has no `bruh_print.print_text`
> service.

**The status pill and the roll boxes are the sensors**, and the card finds
them by the end of their entity id. A renamed device, a renamed entity, or a
second BRUH Print — anything whose id does not end in `printer`, `left_roll`
or `right_roll` — leaves it with nothing to show. It says that too, and it
goes on printing, because a readout may not take the action away:

> Printing works from here, but this card cannot find the printer sensor or
> the roll sensors, so it cannot show what is loaded.

(0.4.0 disabled every Print button whenever it could not find those sensors,
which stopped the card printing on houses where printing was perfectly fine.
Gating an action on a status readout is the error; the two questions are
asked separately now.)

Point the card at your entities by name:

```yaml
type: custom:bruh-print-card
printer_entity: sensor.label_maker_printer
left_roll_entity: sensor.label_maker_left_roll
right_roll_entity: sensor.label_maker_right_roll
problem_entity: binary_sensor.label_maker_problem
```

A named entity always wins. Leave one out and the card goes on looking for
that one by suffix, so naming the odd one out is enough — and a second BRUH
Print, whose ids all carry a `_2`, is found without naming anything.

### What you can set on it

Title, mode, template, stock, copies and what to show are in the card's visual
editor. `quick`, `fields` and the entity options are set in YAML.

| Option | Default | What it does |
| --- | --- | --- |
| `title` | `BRUH Print` | The card's heading |
| `mode` | `text` | `text` for a box to type in, `template` for one template's form |
| `template` | | The template's name. Required with `mode: template`. |
| `fields` | `[]` | With `mode: template`, the fields the form asks for: a name, or `key` with an optional `label` and `default` |
| `stock` | | The id of the stock text prints on, instead of the roll marked *Your text prints here* |
| `copies` | `1` | Copies per press. A template starts at its own number of copies unless this is 2 or more. |
| `quick` | `[]` | One-press buttons: `label` plus `text`, or `label` plus `template` with `fields` |
| `show_status` | `true` | Show the printer status pill |
| `show_rolls` | `true` | Show the roll tiles |
| `show_templates` | `true`, or `false` with `mode: template` | Offer the saved templates in a row above the form |

```yaml
type: custom:bruh-print-card
title: Label the freezer
quick:
  - label: Leftovers
    text: Leftovers
  - label: Dated freezer bag
    template: Freezer bag
    fields: {contents: Leftovers}
```

### Printing a saved template

With a template saved, the card has one row of buttons above the text box:
**Text**, then each template in the panel's order. The row scrolls sideways
when there are many. Press a template and its fields take the text box's
place, with optional ones marked and Copies starting at the template's own
number. A template with a number opens at the one after the last it printed.
Choosing prints nothing; the **Print** button does.

The roll tiles say where the chosen template prints: on the label it was made
for, or, for one that fits any label, such as Food, where typed text prints.
Only the second can be moved, by pressing the other tile.

`show_templates: false` takes the row away. A card saved in the visual editor
before the row existed has that line in it, so it stays without one until
**Offer the saved templates** is switched on.

```yaml
type: custom:bruh-print-card
show_templates: false
```

### What the card says after a print

The confirmation is the add-on's own: how many labels came out, which roll
they came off, and any notes about the label itself ("the barcode would not
fit at one whole dot per module"). *Printed 1 on the left roll* is that
answer, not the card's assumption about it.

Three other things can happen and each gets its own sentence, because they
send you to different places:

| What came back | What the card says |
| --- | --- |
| A refusal | The add-on's own sentence — *the left roll holds Cryogenic Labels and this label is for Chemical-Resistant Cryo Labels* — never "print failed" |
| An answer saying nothing printed | *BRUH Print took the job and printed nothing*, with the note that says why |
| Nothing at all to confirm it | *BRUH Print took the job, but sent nothing back to say a label came out. Check the printer.* |

The last one is the one worth knowing about. A service call that resolves
means Home Assistant accepted it, which is not the same claim as a label
existing — and a card that reports the first as the second is exactly what
"the card doesn't print anything" looks like from the other side.

### The card shows "Custom element doesn't exist"

Restart Home Assistant once. This happens on a house that had no
`/config/www` folder before installing BRUH Print, which is most houses —
you only have one already if you have installed a custom card or HACS.

Home Assistant decides whether to serve `/local` **while it is starting**,
and only if `/config/www` is already there. BRUH Print creates it when the
**add-on** starts, which is after Home Assistant started, so on that first
run `/local` is not being served at all: every request for the card is a 404,
and what the dashboard shows in its place is Home Assistant's own message
about the card's element. Restarting the add-on cannot change it — the
decision was made before the add-on existed on that boot — and after one
restart of Home Assistant it never happens again.

The integration checks this itself and raises a repair in **Settings >
System > Repairs** saying exactly that, so it is not something you have to
work out from an empty dashboard. The repair clears itself once Home
Assistant is serving the folder. The card is registered either way: the URL
it is registered at starts working the moment Home Assistant restarts.

## How the printing works

There is no CUPS in this container and no DYMO driver. `panel/dymo/` speaks
the LabelWriter's own raster protocol:

```
ESC x156       a sync run, so a printer mid-anything starts from a known state
ESC @          a reset — only where a roll's calibration asked for one
ESC q '1'|'2'  roll select — ASCII digits, not 1 and 2 (see below)
ESC c|d|e|g    print density: light, medium, normal, dark
ESC h|i        300 x 300 (fast) or 300 x 600 ("barcodes and graphics", slow)
                                                     ...and then per copy:
ESC L hi lo    how far to search for the next sense hole (see below)
ESC B 0        dot tab: where on the head a line starts, in bytes
ESC D 84       bytes per line (672 dots / 8)
ESC f 1 n      feed n blank lines before the first row (see below)
SYN <84 bytes> one raster line, one per row
ESC G          short form feed, between copies
ESC E          form feed, after the last one
```

The split matters: roll select, density and speed are sent **once per job**
and everything under `ESC L` is sent **per copy**, which is the shape DYMO's
own CUPS driver uses and the only shape in which two copies of one job can
carry different values — which is exactly what the calibration print needs,
since the first label of a job is the one that follows a tear-off.

That is the **Standard** mode and the default: one `SYN` and one full line
for every row, which is the shape cups-filters' DYMO path has printed with
for twenty years. A 2.25″ × 1.25″ label is 31,886 bytes, or under three
milliseconds of USB 2.0.

There used to be a **Compact** mode that sent `ETB` (`0x17`) for a line the same
as the one before it. `ETB` does not mean that: DYMO's reference says a
run-length-encoded line follows it, so the printer read the rest of the job as
run lengths and printed nothing. The mode is gone, and a house that had it
selected is back on Standard.

**Bare minimum** drops roll select as well, for a firmware that will not take
`ESC q`, along with the dot tab and the darkness and speed commands below. On
a Twin Turbo that means the printer uses whichever bay it used last, and the
left margin is left wherever the last driver to talk to that printer set it —
which is why it is the last thing to try rather than a safe default.

### The roll byte is an ASCII digit

`ESC q` is the Twin Turbo's whole reason for existing, and its parameter is
the *character* `1` or `2` — `0x31` / `0x32` — not the numbers 1 and 2. DYMO's
reference spells ASCII out for this one command, where every other parameter
it documents is plainly binary (`ESC D n`, "1 <= n <= 84"). BRUH Print sent
`0x01` / `0x02` up to this release. If a printer does not read those as roll
selectors it ignores the command, and every label goes to whichever bay it
used last — which on a machine with two different stocks loaded is a label
printed on the wrong-size liner, and reads from across the room as the
alignment being off.

The manual documents a third value, ASCII `0`, for **automatic** selection.
BRUH Print does not send it and will not: the printer then "assumes that both
rolls have the same media, and it will toggle back and forth as rolls become
empty", and this add-on's whole design is that the panel knows which stock is
in which bay. A printer choosing a bay for itself is the 2.25″ raster on the
0.56″ roll that the stock check exists to prevent.

### What `ESC L` actually is

It is **not** the length of the label, and it is not the height of the
artwork. DYMO's own reference calls it the "number of dot lines **from sense
hole to sense hole**", and says the command "indicates the maximum distance
the printer should travel while searching for the top-of-form hole or mark.
**Print lines and lines fed both count towards this total.**"

So it is a budget, and printing spends it. A LabelWriter finds the top of
each label by watching for the punched hole in the gap between labels; the
hole re-syncs its position counter, and everything about where the next
label starts follows from that. Send the height of the artwork — 375 dot
lines for a 2.25″ × 1.25″ label — and the budget runs out on the last line
of the artwork, which is *before* the gap the hole is in. The hole is never
seen, the counter is never re-synced, and each label starts a little further
along the roll than the one before it. That is the difference between a
label that is slightly off and a roll that gets worse as it goes.

BRUH Print sends the label's own length **plus a quarter of it**, with a
floor of 0.2″ for short stock — 469 dot lines for that same label, 938 in
the 300 × 600 mode, where the printer is counting in half-steps. Generous is
the safe direction and it is what the reference advises: on stock with
top-of-form marks "the actual distance fed is adjusted once the top-of-form
mark is detected", so an over-long budget costs nothing (the printer's own
power-up value is 10.2″), and a short one is the bug above.

**Continuous stock takes a different value entirely.** There are no sense
holes on paper with no die cut, so any positive budget sends the printer
hunting for something that is not there. Setting the length to a negative
16-bit value puts it into continuous-feed mode, where a form feed instead
"feeds enough dot lines to allow for the last line of print data to extend
past the printer tear-bar". A stock whose feed measurement is `0` — which is
how the catalog says "as long as the artwork" — gets that.

`ESC B 0` (dot tab) **is** sent, in Standard. It was left out for
a release on the grounds that it is a no-op — the renderer already knows
where the left edge is — and that reasoning is wrong. The dot tab is a
variable held *inside the printer*, "until they are changed by a new command
sequence or are reset to default values by a power-on reset". Whatever DYMO
Connect, another driver or an earlier job last set is what our first line
starts at, and each unit is a byte: eight dots of left margin, on every line
of every label, with nothing on this side able to see it. Sending it is how
a job stops inheriting a stranger's margin. **Bare minimum** does not send
it, along with everything else.

`ESC f 1 n` (skip *n* lines) **is** sent, and only ever in the one direction
it has. It feeds blank paper before the first row, which is what a roll whose
printer would start *before* the die cut needs — and it is measured in the
printer's own steps, so it is scaled by the graphics-mode line doubling exactly
as the raster and the `ESC L` budget are. A skip left unscaled in the 300 × 600
mode is half the distance asked for.

It cannot express the other sign. A printer beginning **late** would need paper
pulled back, and nothing in the command set does that — so that case is answered
by sending a **shorter sheet**: the rows that fall in the dead band are cut off
the front, so the first row that goes out is the first one that can carry ink and
the last still lands at the die cut. Nothing is moved relative to anything else,
the sheet stays exactly one label long, and BRUH Print can see the ink it is
about to lose and say so. `ESC B n` (dot tab) is one-directional in the same way
on the across axis, in steps of eight dots, and it is already carrying the more
important job above — where a narrow roll sits under the head is
`calibration.across_mm`, applied to the raster.

### How dark, and how slowly

A LabelWriter that is told nothing prints at its own defaults — normal
density, text speed — and on ordinary thermal stock that comes out light.
Two commands change it, and both are on the Printer tab under Settings:

| Setting | Default | What it does |
| --- | --- | --- |
| **Darkness** | Dark | `ESC c/d/e/g` — how much heat the head puts into each dot. Turn it down if labels smudge or the paper curls. |
| **Print speed** | Slow & dark | `ESC h` (fast, 300 x 300) or `ESC i` (the printer's "barcodes and graphics" mode, 300 x 600). The slow one steps the paper at 600 lines to the inch, so the head dwells twice as long over every line: darker, and more accurate for barcodes and QR codes. |

In the slow mode BRUH Print sends each raster line **twice** and doubles the
`ESC L` budget with it, because both are counted in those 600-per-inch steps
— a 300 dpi raster sent as-is would come out half its length with everything
on it squashed. A long run takes roughly twice as long to print; that is the
whole of the cost, and Fast is one menu item away.

These are the 400/450 generation's encodings — the same bytes, in the same
order, that cups-filters' DYMO path has sent for twenty years. The caution
that used to keep them out of the preamble has not gone away: another
generation's command set can differ, as the unsupported 550 series' does, and
a byte a firmware reads as something else is a wedged printer
rather than a lighter label. **Bare minimum** is the escape route — it sends
neither command, leaving the printer exactly where it was before any of this.

## When something goes wrong

**"Check paper" says it cannot be asked.** That is about the add-on, not
the printer: this LabelWriter's interface exposes no bulk IN endpoint, so
there is nothing to read a reply from. Printing is unaffected — a
unidirectional printer prints perfectly well. Press **Show connection info** to see
which interfaces and endpoints it does expose.

**"Check paper" says it did not answer.** That one is about the printer,
and it is ordinary: a LabelWriter mid-feed does not reply, and neither does
one whose firmware predates the status command.

**It says it printed and nothing came out.** The bytes were accepted and the
printer did not use them — which produces no error anywhere, because from
the add-on's side the job succeeded. Printer tab → Settings → **If nothing
comes out**: change it, press **Print a check label** on a bay, repeat.
Standard is what everything is tested against. Bare minimum drops roll select
(which costs a Twin Turbo its second bay) along with the darkness and speed
commands, so use it only when Standard prints nothing. Whether a given
LabelWriter takes every command in the preamble is not something this add-on
can ask it, so please say which one worked.

**"No DYMO printer is on the USB bus."** In order of likelihood: the printer
has no power (a LabelWriter with no power does not enumerate at all); the
cable is a charge-only one; it is plugged into a hub the host has not
enumerated. There is no setting to check — see the note under Installation.
If the log says `/dev/bus/usb is not mapped into this container`, the
Supervisor did not map the device tree, which is a host or Supervisor
problem rather than a configuration one.

**"...is connected but this add-on may not open it."** The kernel refused the
device node. Restart the add-on. If it persists, something else on the
machine has claimed the printer — a CUPS or print-server add-on will do that
on sight.

**"...is claimed by something else on this machine."** As above: two drivers
cannot own one LabelWriter.

**A print was refused.** The add-on log has one line for it, with the reason
in words.

**The label comes out sideways.** Two different things wear that sentence.
If the *whole* label is turned — the text running off the long edge — the
stock's two measurements are the wrong way round: press **Rename or resize**
on the Printer tab and then **"These are the wrong way round"**. If the label is the
right shape and the words are simply lying the wrong way along it, that is
**Text direction** on the same row, and it is one press.

**The label comes out blank, or half of it does.** Print a check label. If
the frame reaches every edge, the artwork is outside the printable area — the
designer's canvas *is* that area and clamps boxes to it, so this usually
means the stock is wrong rather than the label. If the frame is missing a
side, or lands across the liner on a narrow roll, the roll needs lining up.

**The words sit too close to the edge.** They should not: text is fitted and
placed by its ink, inside a 2mm border and a little breathing room inside its
own box. If a particular roll needs more, raise **the blank border kept clear
of the edge** under **Rename or resize** on the Printer tab — it is per stock, so nothing
else changes.

**Everything is printed too far down the label (or too far to one side), the
same amount every time.** That is top-of-form registration, and it is a
property of the printer and the roll rather than of anything BRUH Print
draws: the artwork is the right size and the right shape, it just starts in
the wrong place. Press **Line up this roll** on the bay that holds it and work
through it — see *Lining up a roll* above. If it is only *some* labels, or it
gets worse down the roll, that is a different fault and it was fixed in 0.5.0
by sending a real top-of-form search budget; make sure you are not on an older
version.

**Nothing prints and there is no error.** Check the roll is seated and the
lid is closed, then press **Check paper** on the printer's card. A LabelWriter
reports an empty roll, a paper jam and a fault. It does not report its lid, so
look at that yourself. "The printer did not answer" is itself an answer (it is
what a printer mid-feed says).

## Backups

Everything BRUH Print keeps is in `/data` and all of it goes into a Home
Assistant backup: stocks, rolls, templates, history and settings. Nothing is
excluded and there is nothing worth excluding — it is all small, and none of
it is a credential, because this add-on has no login.
