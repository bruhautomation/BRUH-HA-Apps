# BRUH Print

**📖 Full documentation: [bruhautomation.com/bruh-print](https://www.bruhautomation.com/bruh-print/)**

Design and print labels on a USB DYMO LabelWriter, from Home Assistant.

A full label designer in the sidebar, fill-in-the-blank templates, a
one-word "type it and print it" path that sizes the text for you, roll
selection for the 450 Twin Turbo, and a Lovelace card so you can print from
a dashboard.

## What it does

**Type a word, get a label.** The Quick tab takes what you typed and finds
the largest arrangement that fits — every way of breaking the words across
lines is rendered and the biggest wins. `Spare keys` comes out on two
lines because that is bigger than one; `Attic` comes out on one because
that is. The tab reads in that order too: what to say, the picture, then
**Print** — on a phone the preview is on the same screen you are typing on,
and the label, copies, font and the rest sit under one line that says what
they are currently set to.

**A real designer.** Text, Code 128 barcodes, QR codes, boxes and rules,
dragged and resized on the label itself. Everything is in millimetres and
every preview is the printer's own render — the picture you
see is the bitmap that goes to the head. Boxes snap to the label's edges and
centre lines, to each other and to a 1mm grid, with a line drawn at whatever
they caught; the canvas *is* the printable area — the margin, the band a roll
cannot print on and any edge you asked to keep clear are already off it, so
everything you can see prints; nothing can be dragged, typed
or nudged off the label; and text re-fits as you resize its box rather than
after you let go. The bar above the label is the add strip and one **⋯ Label
setup** button — which stock, what it is called, which way its text runs and
whether boxes line up as you drag are all one press away, so the label itself
gets the screen. The font picker shows each font *drawn by the label
renderer*, because a list of family names shows the one thing a font choice
is not about.

**Templates.** Write `{{sample}}` anywhere in a text, a barcode or a QR code
and it becomes a box to fill in — in the panel, in the Lovelace card, and in
`bruh_print.print_template`. `{{date}}` and `{{time}}` fill themselves in.
One called **Food** is there from the start: a name, a weight, today's date and
a use-by date, on whichever label is loaded.

**It knows which labels are in the printer.** A LabelWriter cannot tell you
what stock is loaded, so BRUH Print remembers — per roll, on a Twin Turbo —
and refuses to print a 2.25″ label onto a 0.56″ roll. That refusal is the
single most useful thing in here: without it, a run of fifty prints across
the backing paper fifty times.

**No CUPS, no drivers.** It speaks the LabelWriter's raster protocol
directly over USB. There is no spooler to get stuck and no PPD to install.

## Supported printers

The DYMO LabelWriter 400 and 450 series over USB: 400, 450, 450 Turbo,
**450 Twin Turbo**, 450 DUO (its label side) and 4XL.

A LabelWriter it does not know is still driven, as a 450, with the width and
the second roll read from the name the device reports. Twin Turbo roll
selection is enabled from the model, so a printer with one roll never shows a
control that does nothing. DYMO's LabelManager tape printers and postal
scales are ignored.

> **The LabelWriter 550, 550 Turbo and 5XL are not supported.** They take a
> different set of commands, which BRUH Print does not send, and they refuse
> rolls without DYMO's own RFID tag. The panel recognises them and says so on
> the printer's card.

## Getting started

1. Install the add-on and start it. **There is no USB setting to turn on** —
   the add-on's manifest declares `usb: true`, so the Supervisor maps the
   printer in for you. The log's first lines say what it found:

   ```
   INFO: USB printers: LabelWriter 450 Twin Turbo (0022:21040321401861)
   ```
2. Open the panel. The Printer tab should show your LabelWriter.
3. Tell it what is loaded. Pick the stock for each roll — the two cryo
   stocks are already in the list, along with the common DYMO part numbers.
4. **Line up this roll**, once per roll, on the bay that holds it. One label
   prints with a numbered grid over the whole area the printer can reach; you
   read off where the label's four edges fall on it — X1 and X2 across, Y1 and
   Y2 down — and type them in. Nothing to measure with and no signs to get
   right: every number is a coordinate read off a scale printed on the same
   label. BRUH Print then says what your printer does with that roll in one
   sentence, and every print on it uses the answer.
5. Press **Print a check label** on that bay. It prints a frame around
   everything the roll can print on with "Should reach every edge" inside it.
   If the frame is complete you are done; if a side is missing, press
   **Change the numbers** and adjust one — both prints are at the top of the
   step you type into, and re-opening a roll that is already lined up brings
   its numbers back filled in, so a small correction is one box.
   **Where to print on it** on that step is the other half: a number per edge
   — top, bottom, left and right — holding that much of the label blank on
   purpose. **Even up the ends** fills the bottom one in for you, which is
   what makes the top and bottom edges match on a printer that starts a few
   millimetres in.
6. Check **Text direction** on the stock row. A label much longer than it is
   wide reads along the roll automatically and the picker says so; anything
   else is one press, once, for that stock. Nothing asks again per print.
7. Type something on the Quick tab and print it.

## From Home Assistant

Eight services, all of which return what happened so a script can branch on it:

| Service | What it does |
| --- | --- |
| `bruh_print.print_text` | Fit a word or a line to a label and print it |
| `bruh_print.print_template` | Fill in a saved template and print it |
| `bruh_print.print_label` | Print a complete label document |
| `bruh_print.reprint` | Print something from the history again |
| `bruh_print.set_roll` | Say which labels are in a roll |
| `bruh_print.print_test` | Print a check label — a frame around everything the roll can print on |
| `bruh_print.choose_label` | Choose the label text prints on — the Quick tab and the card both show it |
| `bruh_print.get_status` | Return the printer, what is in each roll and the templates with their fields. Prints nothing. |

```yaml
action: bruh_print.print_template
data:
  template: Freezer bag
  fields:
    contents: "{{ states('input_text.leftovers') }}"
    date: "{{ now().strftime('%-d %b') }}"
  copies: 2
```

And six entities: the printer, one per roll (an estimated count, with the
stock in its attributes), the last label, a count for today, and a single
`problem` binary sensor whose `reason` attribute says what is wrong in
words.

## The Lovelace card

Installed and registered automatically. Add **BRUH Print** from the card
picker.

```yaml
type: custom:bruh-print-card
title: Label the freezer
mode: text
quick:
  - label: "Leftovers"
    text: "Leftovers"
  - label: "Dated freezer bag"
    template: Freezer bag
    fields: { contents: Leftovers }
```

Give a button every field its template asks for. `{{date}}`, `{{time}}` and
`{{datetime}}` fill themselves in.

`mode: template` turns it into a form for one saved template. The card reads
the integration's sensors and calls its services — it never talks to the
add-on directly, so it works from a phone on mobile data through Nabu Casa
exactly as it does on the LAN.

Printing is a service call, so it works whatever your entities are named.
The status pill and the roll boxes are the sensors, which the card finds by
the end of their entity id — if yours are named something else (a renamed
device, or a second BRUH Print) it says so and keeps printing, and
`printer_entity`, `left_roll_entity`, `right_roll_entity` and
`problem_entity` are how you point it at them. [DOCS.md](DOCS.md#what-the-card-needs-and-what-it-only-shows)
has the whole of it.

Home Assistant serves the card with a month-long cache header, so it is
registered under a URL that changes whenever the file does. An update reaches
your dashboard on the next page load, with nothing to clear. If a dashboard
still shows the old card straight after this update, refresh it once (or
close and reopen the app) — the *old* URL is the one your browser cached, and
that is the last time it will need doing.

**The card shows "Custom element doesn't exist":** restart Home Assistant
once. Home Assistant only serves the `/config/www` folder if that folder was
already there when it started, and BRUH Print has just created it — so on a
house that never had one (most houses, unless you already run a custom card
or HACS) the card cannot be fetched until Home Assistant restarts. BRUH Print
raises a repair in **Settings > System > Repairs** that says so, and it clears
itself afterwards. You will not have to do it again.

## Documentation

[DOCS.md](DOCS.md) has the full reference: the label document format, the
stock catalog, how the raster protocol works, and what to do when a label
comes out wrong.
