# Changelog

## 0.1.25

### Added

- A look that is the same as another has **Remove copy**. It asks first, and nothing changes on your lights. (#3240)

### Changed

- On My looks, the numbered versions of one look are one group. It says which version is playing and which are on your lights, and **Show versions** opens it. (#3240)
- Each version starts with what sets it apart from an earlier one, such as "Dimmer, compared with Porch 2." (#3240)

## 0.1.24

### Changed

- No longer marked experimental in the app store.

## 0.1.23

### Changed

- On My lights, the stored look that is on now says **Playing** instead of offering Play. (#3093)

### Fixed

- The light and its Look select no longer turn unavailable when the lights miss one answer. They keep their last state while the app asks again every 10 seconds, and become unavailable after four misses in a row. The app's log says when the lights stop answering and when they answer again. (#3094)
- Restarting or updating the app no longer logs an error in Home Assistant, unless the app stays away for over three minutes. Restart Home Assistant once to load this.

## 0.1.22

### Changed

- The version number is in the header. Select it to read the changelog. It was at the bottom of the page before.

## 0.1.21

### Added

- Select the version number at the bottom of the page to read the changelog.

## 0.1.20

### Changed

- On My lights, the text above the stored looks says first that your looks and the built-in ones always stay in Looks, and that Keep only decides what goes back on the lights after a clear. A warning appears only when something stored, such as an effect from the Twinkly app, is not saved in Looks. (#3021)

### Fixed

- A look that uses the whites from Create is described as candle, warm, soft, neutral or cool white instead of orange, saved looks included. (#3019)
- A look with exactly the same settings as an earlier one says "Same as …" instead of repeating that look's description. (#3020)

## 0.1.19

### Changed

- On My lights, each card explains clearing the memory once, beside the controls that clear, and everything for keeping looks is together under the stored list. (#2918)

### Fixed

- The line under each look now says in everyday words what the lights do, and different looks no longer share one line. (#2916)
- A look's tag now names what most of the tree is doing, with the same style names as the buttons in Create. A still pattern with a few glints is tagged Steady, not Sparkle. (#2917)

## 0.1.18

### Fixed

- On a phone, the section buttons above the looks are one line you swipe sideways, so the first looks are on screen without scrolling. (#2885)

## 0.1.17

### Added

- Create now says you can describe a look to brAIn in words, with an example, when brAIn is installed. (#2641)

### Changed

- When a look you describe to brAIn is too quick to stay calm, the lights show its nearest calm version and you hear what was slowed. (#2795)
- My looks now starts with the look you saved or changed last. (#2640)
- The line under a described look now says its layers, such as gold glints over red and white stripes, so different looks read differently. (#2639)
- My lights now says that clearing the memory only takes looks off the lights, that yours stay in Looks, and that Twinkly app effects do not come back. (#2638)

### Fixed

- Looks with long names now reach lights that refused them, still show their full name here, and the log says how each play or save ended. (#2736)
- On a first install, Home Assistant no longer logs that the BRUH Twinkly integration was not found. It is offered for setup after the restart. (#2797)

## 0.1.16

### Added

- **Preview a look has every setting in Home Assistant's action editor.** Speed, strength, how many bulbs, arrangement, white temperature, sparkle color and seed could only be typed in YAML.
- **Lights you removed can be deleted from Home Assistant.** They stayed as an unavailable device with nothing to press. Open the device's page and choose **Delete** from its menu.
- **A set with only white bulbs says so on its card.** Colors come out there as warmer or cooler white, and the page called such a set *Color*.

### Changed

- **The line above Speed in Create says how long one change really takes on your lights.** Slow looks are shortened to fit the lights' memory, which also makes them run faster, but the page went on giving the time for the speed alone. Five colors of Color drift said 24 seconds a color and took 8. A note on the preview says so too.
- **Needs Home Assistant 2024.4 or newer.** It said 2023.6, where the app installed but its integration could not be added.

### Fixed

- **All the looks you keep come back when BRUH Twinkly makes room.** With **Manage the memory for me** on, the first three or so took all the space and the rest were dropped without a word. They now share it, and if some still do not fit, the message says how many came back.
- **A look that cannot be written no longer leaves the lights dark.** When the lights refused a new look, they stayed off, and if the memory had just been cleared to make room, the looks you keep were gone. The lights now go back to what they were playing, with the kept looks written back first. If they stopped answering altogether, the kept looks come back with the next look you send.
- **Lights you turn off stay off.** If you turned the lights off, played something else or stopped a preview while the preview was still starting, the preview came on again a few seconds later, and the page showed nothing to stop.
- **Moving bands in several colors no longer jump once a loop.** A described look with bands of two or more colors changed every bulb's color at once each time its loop started again, or was refused as flashing. The bands now go round a whole number of times, so some of these looks move a little faster than before.
- **One set of lights that is put away no longer takes the others with it.** When an address did not answer at all, Home Assistant waited over twenty seconds and marked every Twinkly unavailable, and the page stayed empty as long. Lights that do not answer are now given up on in seconds and left alone for half a minute. A press of a button still asks them at once.
- **Mapping your tree in the Twinkly app is noticed without restarting BRUH Twinkly.** Press **Find my lights** after mapping it. The bulb map, model and firmware are also read again once a day and when the lights come back after being unplugged. Before, they were read only when the app started.
- **Choosing another set of lights ends the preview on the first set.** The page asked the newly chosen lights to stop instead, so the first ones went on showing the preview for up to 45 seconds.
- **The page comes up by itself when you open it while the app is starting.** It asked once, got no answer and stayed empty until you reloaded it.
- **Enter renames your lights.** In the rename box it pressed **Cancel**. The list at the top also shows the new name straight away.
- **Remove says when it did not work.** Nothing happened and nothing was said.
- **Lights that moved to a new address tell you what to do.** The message only said to check the plug and the Wi-Fi. It now also says to press **Find my lights**, which finds them again with their looks.
- **Saving a look and putting it on the lights no longer leaves copies behind.** When the write failed, the look had been saved without a word, so trying again saved another one. The message now says it is saved but not on the lights.
- **White temperatures up to 9000 K work.** Anything above 6500 K was drawn as 6500 K.
- **Home Assistant finds BRUH Twinkly again after you reinstall it from another repository.** Its entities stayed unavailable until you removed the integration and added it again.
- **Older firmware no longer shows an empty Memory heading** on **My lights**.
- **Log level also covers the lines about page requests.** They were written at every level, *error* included, and *debug* hid some of them.

## 0.1.15

### Fixed

- **Lights you add keep their own name.** A tree the Twinkly app calls "Living Room Tree" was shown as "Twinkly" here, in Home Assistant and to brAIn until you renamed it. Lights already added under the wrong name take their own name back; a name you typed stays.

## 0.1.14

### Fixed

- On Create, "Save" and "Save and put on my tree" stay at the bottom of the screen while you change the look, on a phone and on a laptop, instead of sitting below the whole form; Delete has its own button at the end of the form (#2504).
- Tapping a look says "Trying" it at the top straight away and switches the tree on, instead of waiting for the next check; the Looks intro now says where Send to my tree and Stop appear (#2505).

## 0.1.13

### Changed

- Looks made from a description say on their card how they move (Sparkle, Color roll, Color flow…) and in one line which colours they use and how slowly, instead of "Described" (#2421).

### Fixed

- On My lights, an older copy of a look that is still stored is folded under that look and says it goes when the memory is cleared; the look count and the Keep button agree, or the button says it keeps only the looks that can be kept (#2422).

## 0.1.12

### Fixed

- Colour dots that are close to their chip's background (a white on the light theme, a near-black on the dark one) get a thin edge, so Icy shows all three of its colours and Cool's dot can be seen (#2342).
- Looks stored on the lights are shown by the look's current name, a movie written from a look edited since says "Older version of your look", one from a deleted look says so, and Create never suggests a name the lights already carry (#2343).

## 0.1.11

### Fixed

- Stored looks have a labelled Keep switch instead of a "Not kept" button that kept the look when pressed, and the sentences explaining how to tap it are gone; the add-a-look menu fits on a phone (#2256).
- The app shows the name a set of lights was given in Home Assistant (a renamed light, else a renamed device) on every screen, and a Rename made in the app is no longer lost at restart (#2257).
- Create › Colors: each chosen colour and the + are 48px and easy to tap again (#2258).

## 0.1.10

### Changed

- The app's page link in the Home Assistant app store and the integration's Documentation link now open its overview on bruhautomation.com (https://www.bruhautomation.com/bruh-twinkly/) instead of its folder on GitHub.

## 0.1.9

### Fixed

- My lights says what keeping a look does, and every stored look shows Kept or Not kept, instead of "None kept" beside a list of stored looks (#2149).
- A set of lights' card leads with its looks: Rename and Remove are in a More menu away from Blink (Remove still asks first), each look says whether it is yours, built in or from the Twinkly app, the memory bar has a Used/Free legend, and the facts about the lights are folded under "About these lights" (#2150).

## 0.1.8

### Fixed

- The Documentation tab says what tapping a look does: it tries the look, and nothing is stored until **Send to my tree**. It also lists the `preview_look`, `stop_preview` and `refresh` services, says Sparkle color applies to Snowfall too, and says who may delete a look through brAIn.
- The automation example on the Documentation tab is a valid automation, and the services' example look name is a real look, *Twinkling Warm White*.

## 0.1.7

### Changed

- My lights lets you keep a stored look from its own row, or keep every stored look with one button, and the kept count follows; the menu now offers only looks that are not stored on the lights (#2057).
- On a phone, Create keeps the tree pinned under the top bar while you move Speed, Strength, How many bulbs, Look brightness or change the name (#2058).

## 0.1.6

### Fixed

- Create's note under the preview is always light on the dark stage, and when the preview cannot be drawn it says so in plain words instead of "Failed to fetch" (#1877).

## 0.1.5

### Fixed

- Create starts a new design with a name no look has yet (such as "My look 2"), and saving under an existing look's name now says, and asks, that it will replace that look (#1957).
- My lights › Keep on these lights lists the looks kept on the lights, each with Remove, plus a picker to keep another. When none are kept it says what that means for the looks stored there. Changing the list writes nothing to the lights (#1958).

## 0.1.4

### Added

- A look can now be described rather than picked from the eight styles: up to six layers (solid, gradient, wave, flowing colour, twinkle, sparkle, pulse, flicker) laid along the tree's height, angle, spiral or distance from its middle, each with its own colours, blend and region, still drawn as a calm, seamless loop. A described look can be previewed on the lights at once without saving anything, or saved like any other; a wrong setting is refused with the field named. This is the add-on's half of describing any effect in words: brAIn will use it next (1846).
- Looks opens with a row of section chips, My looks first, so any section is one tap from the top (1794).

### Fixed

- The brightness slider, switches, colour chips, the Keep on these lights rows and the Edit button are at least 44px on a touch screen, and the My look label is dark enough to read in the light theme (1793).
- Cards in a row keep their Edit button on the same line at the bottom, whatever the length of their name and description (1795).

## 0.1.3

### Added

- Twenty more built-in looks, forty in all, every one calm: a new Vintage section (Vintage C9, Vintage Twinkle, Bubble Lights, Grandma's Tree, Mercury Glass, Sepia, and Vintage Multicolor moved there), more whites (Quiet Twinkle, Champagne, Moonlit White, Golden Hour), more classic colors (Red & Gold, Evergreen & Gold, Holly Berry, Classic Bands, Peppermint), Hearth, Silver & Blue, Frosted Pine, Gold Stars and Snow on Evergreen.

## 0.1.2

### Fixed

- Trying a look while the lights do not answer says it could not reach them, and the next tap starts a fresh preview; before, every later tap said "Trying" while nothing played (1780).
- brAIn's picture of the Create tab shows the drawn preview: the page draws a preview for Home Assistant's internal add-on network too, one at a time and with the bulb count capped; every change is still only accepted from Home Assistant's own proxy (1780).

## 0.1.1

### Changed

- Tapping a look tries it on your lights live and writes nothing into their memory. A bar at the bottom says what is playing and what the lights go back to, with Stop and Send to my tree; only Send writes the look so it stays. Leaving the tab, switching lights, closing the page or 45 seconds without the page puts back what was playing (1778).
- Small buttons are at least 44px on touch screens (1778).
- The page answers reads (GET and HEAD) from Home Assistant's internal add-on network, so brAIn can photograph it like every other BRUH panel; every change is still only accepted from Home Assistant's own proxy (1777).

### Fixed

- A look sent while a preview was running that could not be written (no room, the lights stopped answering) left the lights on a frozen preview frame; they now go back to what was playing before (1778).

## 0.1.0

### Added

- First release. Twenty calm looks for Twinkly lights (whites, classic colors, gentle effects and a few special ones), an editor to make your own with a live 3D preview, a preview on the real lights, and the looks written into the lights' own memory so they keep playing without Home Assistant.
- Finds Twinkly lights on Home Assistant's network, or adds them by IP address. Works with trees, strings, curtains and icicles, RGB and RGBW, and firmware with one stored effect or many.
- The lights' memory, shown as what is stored and how full it is, with Play for each look, a list of looks to keep on the lights, and an optional switch that lets BRUH Twinkly make room by itself.
- The `bruh_twinkly` integration: a light (on, off, brightness) and a look picker for each set of lights, and the services `play_look`, `turn_on`, `turn_off`, `set_brightness`, `save_look`, `delete_look` and `get_status`.
