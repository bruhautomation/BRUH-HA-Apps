# BRUH Twinkly

BRUH Twinkly makes calm, good-looking effects for Twinkly lights and puts
them on the lights. It opens in the sidebar as **Twinkly**, for
administrators only.

Twinkly's own app has hundreds of effects, but most are fast and bright and
few can be slowed down. Every look in BRUH Twinkly is slow by default. At
the slowest speed one change takes about 24 seconds, or a little less when
the lights' memory has no room for a loop that long.

## Before you start

Set your lights up in the Twinkly app first: plugged in, on your Wi-Fi, and
(for a tree) mapped with the app's camera if you want effects that know
where each bulb is. If you map them later, press **Find my lights** again so
BRUH Twinkly reads the new map. It talks to the lights directly over your
home network and does not need a Twinkly account.

It is made for color Twinklys (RGB and RGBW): trees, strings, curtains and
icicles. On a set with only white bulbs, colors come out as warmer or cooler
white, so choose from **Whites** there.

## Finding your lights

The first time you open BRUH Twinkly it asks to **Find my lights**. It asks
every address on Home Assistant's own network whether it is a Twinkly, which
takes a few seconds. If your lights are on a different network (a separate
VLAN for gadgets, say), type their IP address instead. The Twinkly app shows
it under the device's settings, and your router lists it too.

If your router later gives the lights a new address, they show as *Not
answering*. Press **Find my lights** on **My lights** and they are found
again, with their looks. Reserving their address in the router stops it
happening.

You can add as many sets of lights as you have. The picker at the top
chooses which one the page is about.

## Looks

The **Looks** tab is every look, with a small animated tree for each. Tap one
to try it on your lights. Nothing is stored until you press **Send to my
tree**: close the page, or wait 15 minutes, and the lights go back to what
they were playing. **Edit** opens it in the editor, where your changes
are saved as your own copy.

Forty looks come with it:

- **Whites**: Warm White, Candle White, Soft White, Cool White, Moonlit
  White, a warm twinkle, a quiet twinkle, a warm sparkle, Champagne and
  Golden Hour
- **Classic colors**: classic multicolor, a multicolor twinkle, classic
  bands, red and green, red and gold, evergreen and gold, holly berry, candy
  cane and peppermint
- **Vintage**: vintage multicolor, Vintage C9 (faded painted-glass bulbs),
  a vintage twinkle, bubble lights, Grandma's Tree, mercury glass and sepia
- **Gentle motion**: candlelight, hearth, slow breath, color drift, gilded,
  winter frost, silver and blue, frosted pine
- **Something different**: snowfall, snow on evergreen, starlight, gold
  stars, northern lights, ember glow
- **My looks**: the looks you saved, the newest first. The numbered versions
  of one look (Porch, Porch 2, Porch 3) are one group: it says which version
  is playing and which are on your lights, and **Show versions** opens it.
  Each version there starts with what sets it apart from an earlier one.
  Looks you numbered yourself from 1 stay separate, and so do designs left
  with the name My look.

A look that is an exact copy of another says *Same as* and has **Remove
copy**, which asks first. Nothing changes on your lights, and where the copy
was kept on them the other look is kept instead. To delete any other look of
yours, select **Edit**, then **Delete**.

## Making a look

The **Create** tab has a preview on the left and the controls on the right.

- **Style**: Steady (no movement), Twinkle (bulbs gently dim and return),
  Sparkle (a few bulbs flash softly), Breathe (the whole tree slowly
  brightens and dims), Color drift (each bulb slowly moves between your
  colors), Candlelight (a warm flicker), Snowfall (soft flakes drifting down
  the tree) and Glow wave (a slow wave of light rising up the tree).
- **Colors**: up to eight. Tap a color to change it, its **×** to remove it,
  and **+** to add one.
  The **Whites** and **Start from** chips fill them in for you.
- **Arrangement** (with more than one color): **Mixed**, **In order** along
  the string, or **Bands** up the tree.
- **Speed**: Very slow to Lively. The line above the slider says what it
  means, such as "each bulb dips about every 16 s".
- **Strength**: how far the effect moves from the base color. Subtle is
  barely there.
- **How many bulbs**: for Twinkle, Sparkle and Snowfall, how many take part.
- **Sparkle color**: for Sparkle and Snowfall, the color of the flash.
- **Look brightness**: how bright the look is drawn, separate from the
  lights' brightness at the top.

**Shuffle** rearranges which bulb gets which color. **Preview on my tree**
plays the look on your real lights straight from Home Assistant while you
change it, then puts back what was playing when you stop or leave the page.
**Save and put on my tree** keeps it and writes it to the lights.

With brAIn installed you can also describe a look in words: see
[brAIn](#brain).

Below the preview, BRUH Twinkly says how long the look's loop is and how much
of the lights' memory it will use.

## How looks get onto the lights

A Twinkly plays effects from its own memory. BRUH Twinkly draws the whole
look in advance, as a loop that joins up seamlessly, and writes it into that
memory. That is why the looks keep playing when Home Assistant is off, or
after the lights lose power.

The memory is small. A tree holds about fifteen effects and a fixed number
of frames, and the looks you write share it with the effects you added in
the Twinkly app. The **My lights** tab shows what is stored and how full the
memory is:

- **Play** puts any stored effect on, including ones from the Twinkly app. The
  one that is on now says **Playing** instead.
- Each stored look has a **Keep** switch. A kept look is written back when the
  memory is cleared to make room. Under the list you can keep a look that is
  not stored now. Each row also says whether it is your look, a built-in look
  or one from the Twinkly app. Those from the Twinkly app cannot be kept.
- Clearing the memory takes every look off the lights. Yours stay in **Looks**,
  to send again any time. Effects from the Twinkly app, looks you deleted and
  older versions of a look you changed are not saved in BRUH Twinkly, so they
  do not come back.
- **Write the kept looks to my lights** clears the memory and writes them,
  sharing the space between them.
- **Clear memory** empties it. Nothing is written back.

In the Twinkly app a look you sent has a short name, such as *Candlelig*,
because some lights refuse a longer one. Here it keeps its full name.

Rename and Remove are under **More** on each set of lights; Remove asks
first. Rename is there until you name the lights in Home Assistant: that name
is then used, so change it there.

A Twinkly cannot delete one effect at a time, only all of them. So when a
look does not fit, BRUH Twinkly asks before it clears anything. Switch on
**Manage the memory for me** and it stops asking: it clears the memory,
writes the new look, then writes back the looks you chose to keep, sharing
what space is left between them. If some do not fit, it says how many came
back.

Older firmware keeps only one effect. Then every look you play replaces it,
and nothing needs managing.

## The lights' controls

The bar at the top of every tab shows what the lights are playing, with
their brightness and an on/off switch. **Blink** on the My lights tab
flashes the lights three times, so you know which set is which.

## Home Assistant

With **Home Assistant integration** on (the default), BRUH Twinkly adds the
`bruh_twinkly` integration. Restart Home Assistant once so it loads the
integration, then add it under **Settings › Devices & services ›
Discovered**. Each set of lights becomes a device with:

- a **light**: on, off and brightness. Turning it on plays what played last.
- a **Look** select: every look, and choosing one plays it.

If the lights miss an answer, both keep their last state and the app asks
again every 10 seconds. They become unavailable after four misses in a row. The
app's log says when the lights stop answering and when they answer again.

Lights you remove in the app show as unavailable here until you delete them
from their device page.

And these services, each answering with a sentence, and each failing with the
reason when it cannot do what was asked:

| Service | What it does |
| --- | --- |
| `bruh_twinkly.play_look` | Play a look by name (`look`), on the lights you name (`tree`) |
| `bruh_twinkly.turn_on`, `turn_off` | Turn the lights on or off |
| `bruh_twinkly.set_brightness` | Set brightness, 0 to 100 |
| `bruh_twinkly.save_look` | Make or change a look: `name`, `style`, `colors` or `kelvin`, `speed`, `strength`, `density` and more; `play: true` puts it on |
| `bruh_twinkly.preview_look` | Show a look straight away without storing it: a saved look by name, or one described with `style` and `colors` or `layers`. The lights go back after `hold` seconds (10 to 900) |
| `bruh_twinkly.stop_preview` | End a preview and put back what was playing |
| `bruh_twinkly.delete_look` | Delete one of your own looks |
| `bruh_twinkly.get_status` | Every set of lights and what it is playing, and every look |
| `bruh_twinkly.refresh` | Read the lights from the add-on now instead of waiting for the next poll |

`tree` can be left out when you have one set of lights. A look's name can be
part of the name when only one look matches.

```yaml
# Candlelight at dusk, off just before midnight.
- alias: Tree on at sunset
  triggers:
    - trigger: sun
      event: sunset
  actions:
    - action: bruh_twinkly.play_look
      data:
        look: Candlelight
- alias: Tree off at night
  triggers:
    - trigger: time
      at: "23:59:00"
  actions:
    - action: light.turn_off
      target:
        entity_id: light.living_room_tree
```

## brAIn

With brAIn installed, everything here can be asked for: *"put the tree on
classic multicolor"*, *"make a look like warm white but with a few slow gold
sparkles"*, *"dim the tree to 30%"*. You can also describe a look that no
style makes: *"make red and white stripes climb the tree slowly, with a few
gold glints"*. brAIn can show it on the lights before it is saved. No look may
flash, so one described too quick is shown in its nearest calm version, and
brAIn is told what was slowed. brAIn uses the same services, so what it does
shows in the panel. A voice assistant agent set to **Voice assistant**
can do everything here except delete a look.

## Options

- **Home Assistant integration**: deploy the companion integration (on by
  default).
- **Log level**: how much the add-on writes to its log.

## If something does not work

BRUH Twinkly was built from the Twinkly local API as the community documents
it. If something does not work on
your lights, open an issue with your model and firmware (both on the My
lights tab).
