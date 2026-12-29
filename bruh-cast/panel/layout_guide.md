# A room's layout

One YAML file per room says everything its screens draw. The screen draws it itself, at its own sharpness, and moves controls under the finger, so it is made of the parts below and nothing else: no web pages, cards, cameras or pictures.

A page is 1280 wide and 800 high whatever the screen is. `at` is `[x, y, width, height]` from the top left. Later parts lie on earlier ones. Leave 58 at the left and right edges, where an Echo Show takes swipes for itself, and make anything a finger uses at least 80 by 80.

```yaml
name: Bedroom              # optional
look: auto                 # auto (by the time of day), day, evening or night
colors:                    # optional; all, day, evening, night
  all: {accent: "#4fd1c5"}
controls: {}               # controls of your own, below
pages:                     # up to 6; the first is shown when the controls open
  - name: Room
    parts:
      - {kind: header, at: [58, 18, 1164, 92]}
```

Color names: plate (the background), light_edge, dark_edge, hole, text, quiet, key, key_low, accent, main, main_text, hole_text. A color is one of these or `"#rrggbb"` in quotation marks. `colors:` changes what a name means, and only takes `"#rrggbb"`.

## Ready-made parts

- `header`: the room's name, a sentence on how it is, and the clock. A page without one still shows a line at the top when something fails.
- `fader` (`of`, `name`): a light, fan, speaker, blind or thermostat, or a list of lights that move together. Sideways changes a light's warmth. Its number and name take 88 of its height.
- `dial` (`of`, `name`): the same things, one at a time. As big as its height; the words go beside it when it is wider than high.
- `blind` (`of`, `name`): a cover.
- `slide` (`of`, `name`): a lock's bolt. The only part that works a lock.
- `switches` (`of`: a list, `names`): up to 6 on or off, side by side.
- `key` (`name`, `sub`, `main: true` for the big colored one, `color` of its words, `lamp`: a thing whose being on lights it, or `none`), with one of:
  - `run: scene.x`, `run: script.x`, or `run: now` (the key that changes with the time of day, set in Cast's Edit room)
  - `page: <another page's name>`
  - `do:` with `of:`. toggle, on, off; for a media_player also play_pause, next, previous, stop, volume_up, volume_down, source (`with: "HDMI 1"`); for a cover open, close, stop; for a remote send (`with: "DPAD_UP"`); for a button press.

With more than one page, a swipe on a bare part of the plate turns the page too.

## Shapes

`box` (`round`), `circle`, `arc` (`from`, `to` in degrees, 0 at the top, clockwise; `wide`), `line` (`at` is `[x1, y1, x2, y2]`; `wide`), `icon` (`icon: mdi:television`), `path` (an SVG `path`, `view`: its square's size, 24 unless said), `text` (`text`, `size`, `bold`, `align`: start, middle or end; it shrinks to its width).

Every shape takes `color`, `alpha` (0 to 1) and `show`: always, on, off, held (a finger is on it) or gone (the thing is unavailable). A box or circle takes `look`: flat, `raised` (a key or a cap, with its shadow) or `sunk` (a hole). `spin` turns a shape about its own middle, `turn` about its control's.

In a `text`: `{room}`, `{clock}`, `{status}`, `{name}`, `{value}` (of the thing it is on, as the finger has it), `{sensor.outdoor_temperature}`, `{media_player.tv:media_title}` (an attribute).

**Any number may be two, `[at 0, at 100]`, and any color two.** The shape then goes from one to the other as its thing does. In a control the thing is the control's; on a page, give the shape `of:`. A switch is 0 or 100, a sensor its own number held to 0 to 100.

## Controls of your own

Make one under `controls:` and use it as a `kind`, as often as you like.

- `box: [width, height]`: what its parts are placed in. It is scaled to fit `at`, and keeps its shape.
- `by`: how a finger works it. up, down, left, right (drag that way for more), turn (270 degrees), tap, or none.
- `span`: how far a drag is for all of it, in its own units.
- `sets: warmth`: it changes a light's warmth and not its level.
- `parts`: shapes only.

Where it is used it takes `at`, `of`, `name`, and what a key takes: `run`, `page` or `do`. A tap on one that is dragged turns its thing on or off, or does that. Drags click under the finger and stop at a fan's steps by themselves.

```yaml
controls:
  ring:
    box: [300, 300]
    by: turn
    parts:
      - {kind: circle, at: [0, 0, 300, 300], look: sunk}
      - {kind: arc, at: [12, 12, 276, 276], from: -135, to: [-135, 135], wide: 18, color: accent}
      - {kind: circle, at: [48, 48, 204, 204], look: raised}
      - {kind: line, at: [150, 62, 150, 88], wide: 8, turn: [-135, 135], color: accent}
      - {kind: text, text: "{value}", at: [60, 130, 180, 40], size: 34, bold: true, align: middle}
pages:
  - name: Room
    parts:
      - {kind: ring, at: [820, 140, 400, 400], of: fan.bedroom, name: Fan}
```

## What a layout cannot do

It decides what is there and how it looks, not what the screen may do. A room's screens may use the room's own lights, fans, speakers and TVs, blinds, thermostats and scenes. A lock, a switch, a script, a button, or anything from another room has to be allowed by a person first, in Cast: Edit room, Also allowed. A garage door, a gate or a door cannot be moved from a screen at all.
