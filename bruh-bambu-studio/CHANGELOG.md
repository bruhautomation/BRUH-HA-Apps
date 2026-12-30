# Changelog

## 0.7.13

### Changed

- The dashboard card shows the print and its state first. A camera that sends no pictures is one line under it, such as "Camera off since Dec 26, 12:22 AM". Select it for what to check. (#3265)

### Fixed

- Printers no longer shows a second fan on an A1 or A1 mini, which has none. On a printer that has one it is called "Side fan" instead of "aux". (#3268)

## 0.7.12

### Changed

- No longer marked experimental in the app store.

## 0.7.11

### Added

- Files: a file or design you printed says when it was last printed and how it ended. (#3103, #3178)

### Changed

- Files: a design nobody named is listed under its file's name. (#3102)
- The dashboard card shows times in the date and time format of your Home Assistant profile. Restart Home Assistant once after updating. (#3100, #3177)

### Fixed

- Files: a file whose last slice failed says why in one sentence, such as "Does not fit on the plate", and its main button opens it where you can fix it. (#3099, #3175)
- A camera that comes back for a moment no longer restarts "Not sending pictures since", and one that keeps coming and going gets its own advice. (#3101, #3176)
- Failure detection says it can't watch a print while the camera sends no pictures. (#3174)

## 0.7.10

### Fixed

- The icon in the header and the browser tab is the app's own BRUH icon, the one the app store shows. It was a plain roof and nozzle.

## 0.7.9

### Changed

- The header shows the app's icon, BRUH Bambu Studio and the version number, on a phone too. Select the version to read the changelog. It was in Settings before.

## 0.7.8

### Added

- The app's version is at the bottom of **Settings**. Select it to read the changelog.

## 0.7.7

### Changed

- **A model of any size can be uploaded or imported**, as long as Home Assistant's disk has room for it. Uploads over 16 MB were refused on the way in, and the app itself stopped at 512 MB. A big upload shows how far it is and carries on after a short break in the connection.

## 0.7.6

### Fixed

- When a printer's camera stops sending pictures, Printers and the dashboard card both say so and since when. If it is still silent after the printer has been off and on, they give a different next step. Home Assistant's camera stays unavailable until a picture has arrived. Restart Home Assistant once after updating. (#3028)
- Working out a part's time and weight always stops completely when you start a slice of your own or update Bambu Studio.

## 0.7.5

### Changed

- Files: designed parts show their print time and filament weight soon after they are saved, and older ones are filled in one at a time. Any file still without them says so in one sentence and has a Work out time and weight button that never starts a print. (#3027)

## 0.7.4

### Fixed

- A print with no build plate named is now sliced for Textured PEI, the plate Bambu Studio itself starts with. It was sliced for a Cool Plate, so PLA printed on a 35 °C bed instead of 65 °C and could come loose. Name another plate when you print and it is used, and a Bambu Studio project keeps the plate saved in it.

## 0.7.2

### Added

- After a print, the dashboard card says to take the part off and has a Plate is clear button. (#2927)

### Fixed

- A camera that stops sending pictures now says since when, also after a restart, and tells you whether to restart the printer now or after the print. (#2925)
- A part or print with a slash in its name, such as 1/2 inch, now shows its whole name in the app and on the dashboard card. (#2926)

## 0.7.1

### Fixed

- The Bambu Studio screen comes back by itself after one of its helper programs crashes, and a printer that is printing no longer says Printing twice. (#2886)

## 0.7.0

### Added

- Send a part you made with Claude straight to the Design tab. The new `bruh_bambu.add_part` action takes the design script, builds it here and keeps it as a version, ready to view, change and print. Restart Home Assistant once to get it.

### Security

- A design script can no longer read or write files through numpy or CadQuery. The app writes the files.

## 0.6.2

### Changed

- A print started by an automation, by voice or by brAIn while the last one is still on the plate now asks once and waits for your answer, instead of printing onto it. (#2785)

## 0.6.1

### Changed

- When a printer's camera stops, its box says since when, what to check and offers Try again, instead of an old picture with a Pause button. (#2652)
- The nozzle and bed temperature sensors show whole degrees. During a print, the details on the Status sensor can be a minute behind; its state and errors are not. (#2678)

### Fixed

- A print that is starting or ending says what it is doing, such as Preparing, Finishing or Paused, instead of "Stage 255". (#2829)
- A print adds far fewer rows to Home Assistant's history. State changes and errors still show at once. (#2678)
- How long ago a print ended stays right after the printer drops off the network or the app restarts, and the card and Printers screen agree. (#2651)
- Every printer temperature on the card and the Printers screen now says °C, and a phone shows the names of all four readings in full. (#2650)
- Beige, tan and brown filament in the trays is named beige or brown instead of orange, yellow or red. Bright orange is still orange. (#2649)
- A printer camera that connects but sends nothing now shows as unavailable in Home Assistant, the Status sensor says what to check, and it comes back by itself. (#2735)
- On printers that only send whole files, such as the A1, jobs stored on the printer now show their picture, get planned looks at named layers, and print. (#2734)
- Stopping the app no longer logs a shell error, and temporary files left behind by a stop are cleaned up at the next start. (#2796)
- Installing the app for the first time no longer puts an "integration not found" error in Home Assistant's log. The setup tile still appears after Home Assistant restarts. (#2797)

## 0.6.0

### Added

- **The H2C is in the list of printer models.** Without a model nothing could be sliced for it.
- **The *Slice a file* action can slice an STL or a STEP for one of your printers.** Name the printer, the tray, the material, the plate and any slicer settings, as for *Print a file*. It used to need the exact names of two Bambu Studio profiles.
- **A printer you removed can be deleted in Home Assistant too.** Its device and dead entities stayed for good. The dashboard card leaves it out.
- **You can edit a printer.** Press **Edit** beside it under *Settings › Printers* to change its name, model, address or access code. Messages told you to set a printer's model where there was nothing to set, and the only way was to type everything again.
- **You can update Bambu Studio.** *Settings › Bambu Studio* shows the version you have and gets the newest one when you press **Update**. It used to stay on the version of its first start.
- **You can see how much room old slices take, and delete them.** Every slice is kept in `/share/bambu/sliced`, which the Files tab does not list. *Settings › Bambu Studio* shows their size and deletes the ones older than 30 days when you ask.

### Fixed

- **Printing one model on two printers at the same time sends each printer its own G-code.** Both slices were given the same file name, so an X1C could be sent the G-code made for an A1 mini.
- **Two models sliced for one printer at the same time keep their own settings and filament.** The second one's settings could replace the first's before it was sliced.
- **A service call made while the app is stopped never runs later.** A print, a nozzle temperature or G-code asked for while the app was stopped was reported as failed, then carried out whenever the app next started, even days later. It is now withdrawn, and one older than two minutes is refused.
- **A service call fails after one minute when the app is not running.** It used to hang the script, card button or brAIn for 17 minutes.
- **One damaged request file no longer stops every `bruh_bambu` service.** The part of the app that answers Home Assistant ended on it and stayed stopped until the app was restarted. It now skips the file, and is started again if it ever stops.
- **The camera of an X1, P2S or H2 comes back by itself after the printer drops off the network.** The last picture stayed on the panel, the card and in Home Assistant until the app was restarted, and failure detection had nothing new to look at.
- **Reconnecting or moving a printer ends its old camera stream.** With Home Assistant's camera entity open, the old stream went on beside the new one.
- **A wrong access code says so.** The Printers tab said *Lost the connection to the printer (code 5)*. It now says the printer refused the access code and what to check, and a printer nothing answers for names the address instead of staying on *still connecting*.
- **The alert for a failed print says the print was paused, with Resume and Stop.** It was sent before the printer had answered, so the phone said *print looks failed* with a Pause button about a print that was already paused.
- **An alert ends when the print is resumed, stopped or finished at the printer.** It stayed open, on the panel and on the phone, and its Stop button could end a print that had been looked at and resumed.
- **Ignoring a pause the printer made itself is enough once.** A clog or a first layer fault raised the same alert again every two seconds, with a new notification each time, until the print was resumed.
- **The panel no longer stops answering for several seconds when failure detection turns the chamber light on.**
- **One damaged 3MF no longer empties the Files tab.** The list, `list_files` and brAIn's file list all failed until the file was removed by hand. The file is listed now, and printing it says it is damaged.
- **A print, slice, import or design message that runs into an unexpected error says it failed.** It stayed *running*, or brAIn stayed *thinking*, until the app was restarted, and the part could not be used or deleted.
- **A link with a space or an accented letter in its file name imports.** The import spun for ever.
- **An import that is cut off halfway says so.** The part that had arrived was kept as if it were the whole model.
- **A file with an accent, a comma, a bracket or an apostrophe in its name prints.** It was sliced and then refused as *not a name the printer can store*.
- **A plate that uses only some of a project's filaments feeds from the right AMS trays.** One that prints with filament 3 alone was fed from tray 1. The order follows what Bambu Studio itself sends; it has not been tried on a printer here.
- **Print on a file marked *Slice ready* sends that slice.** It sliced the file again with the profile's own settings, so the walls, infill or layer height chosen in Slice were missing from the print. The Print dialog has a tick for the slice made earlier, with its time and weight; untick it to choose other settings.
- **A slice belongs to the file it was made from.** Two models called `lid.stl` shared one slice, and a model that was changed kept the slice of its old shape, so brAIn could print the wrong part. Slices made before this version are not linked to their file any more; the file is sliced once more when it prints.
- **A file set up for another kind of printer is refused, and the message names both.** An X1C's sliced file or project could be sent to an A1 mini. X1C, X1, X1E, P1S and P1P still print each other's files.
- **The tray you name for a sliced file of one filament is the tray it prints from.** `print_file` ignored `slot` for such a file.
- **A 0.2, 0.6 or 0.8 mm nozzle is sliced for.** Everything the app sliced was for a 0.4 mm nozzle, whatever the printer said was fitted. Set the size on the printer's screen when you change it. Files, services and designed parts all follow it. A layer too thick for a 0.2 mm nozzle is brought down to 0.14 mm, and the part's conversation says so.
- **Manual print prints what its dialog shows.** Unticking *Spiral vase*, or clearing *Walls*, changed nothing when brAIn had set it. A cleared field now goes back to Bambu Studio's own profile.
- **Manual print offers the trays for the version you are looking at.** It asked about the current version and printed the one on screen, so a two-colour version could come out in one colour.
- **A name, a colour or *Keep working from* is no longer lost while brAIn works on a part.** It looked saved and was gone when brAIn answered. Those controls wait until it has.
- **`infill_density` and `wall_loops` in a print's `settings` are used.** `print_part`'s own example named them, and they were ignored without a word.
- **Two printers with the same name are asked about.** A print, pause or stop by that name went to whichever was added first. The answer now gives both serial numbers, and **Add** suggests a name of its own for the second.
- **A Bambu Studio download that fails leaves nothing behind.** The 200 MB file stayed in the app's storage every time. One left by an earlier version is removed at the next start.
- **A link typed in *AppImage download link* is used.** It did nothing once any Bambu Studio was installed. The app now downloads it at the next start, and again when you change the link.
- **A version pinned without its `v` no longer restarts Bambu Studio at every start of the app.**
- **Speed works for a print started from the printer's own storage.** The choice in the dialog was dropped. *Copies* is not offered there any more, because a file already sliced cannot be laid out again.
- **A plate's time and weight are its own.** Printing one plate of a file that holds several gave the figures of all of them together. The row in Files says when its figures are for all the plates.
- **An upload that is cut off leaves no broken model in the library.**
- **A file copied over Samba into a folder of its own can be deleted from the Files tab.** It failed with *Something went wrong inside the panel*. It works after the app has started once more.
- **Log level *trace* shows as much as *debug*.** It showed less, and the start-up script ignored the setting.
- **A spool in an AMS HT is shown as *AMS HT 1*, and a print is not started from it.** It was called *AMS 513*, and a print from it quietly used the external spool. Printing from an AMS HT is not supported here yet; Bambu Studio on the Studio tab can do it.
- **The P1P and P1S no longer show a chamber temperature of 5 °C.** They have no sensor for it.
- **A body you hid in the 3D view stays hidden when brAIn builds the next version.** It came back while its label still said it was hidden, and Wireframe stayed pressed on a solid part.
- **A print says when something you asked for was not used.** A Bambu Studio project and a sliced file keep their own settings, and slicer settings, a material or a colour sent with one were dropped without a word. A tray named for a project that prints with one filament is now used.
- **Turning `install_lovelace_card` off takes the printer card out of Home Assistant.** The card stayed in the picker at an old version.
- **The *Chamber light* action works from a YAML file with `on: true`.** Home Assistant reads an unquoted `on` as true, and the action was refused.
- **Messages about brAIn name things that exist.** They sent you to an *Automation integration* option, which is called **Automation tasks**, and to a Morph add-on, which is now part of brAIn.

### Security

- **A website opened inside Bambu Studio cannot use the app.** Bambu Studio shows web pages, such as MakerWorld, inside the app, and the app treated anything calling from inside it as itself. A hostile page could start a print or move a printer. The app now refuses what a web page sends it.

## 0.5.24

### Fixed

- **Set print failure detection names its On field.** Home Assistant could not read that name, so the action's form showed "enabled" with no proper label.

### Security

- **The panel takes a change only from Home Assistant's sidebar, and shows the Bambu Studio screen nowhere else.** Another app on the same machine could reach the panel directly; now it may at most look at it. Nothing changes for you: the sidebar, the dashboard card, the actions and brAIn work as before.

## 0.5.23

### Fixed

- The dashboard card no longer shows "Custom element doesn't exist" on some page loads. It now waits for Home Assistant's page to start before it registers.

## 0.5.22

### Fixed

- While the camera sends nothing, Failure detection marks the planned looks the print has already passed as missed and no longer announces a passed layer as "Next"; when the camera comes back, one look is taken straight away, as before (#2541).
- The no-camera message says once that nothing is being checked, then what to check on the printer for its kind of camera, and that detection tries again every 10 seconds by itself (#2542).

## 0.5.21

### Changed

- Files rows for parts designed with brAIn show the print time and weight from their last slice, marked as an estimate because the part is sliced again when it prints (#2430).

### Fixed

- On a phone the printer's current or last print name uses the card's full width and stays within two lines; tap it to read the rest, on Printers and on the Lovelace card (#2428).
- A print named by its parts and then by the same parts with counts lists each part once (#2428).
- Black filament dots have a visible outline in dark mode (#2429).

## 0.5.20

### Fixed

- A print's name whose repeat is a comma list no longer keeps a stray comma ("Ring, Ring" reads "Ring"), and a "Plate 2 of 3" label stays together (#2385).

## 0.5.19

### Changed

- Failure detection's header is two rows at every width: the heading, ⓘ and switch on one, and the state with its sentence across the card's whole width on the next (#2351).

### Fixed

- When most looks at a print so far could not see the plate, Failure detection says the print is not being checked and names one thing to do, the "Can't see the plate" state shows on a phone too, and the Home Assistant sensor says the same (#2349).
- A print's name no longer repeats its objects: a run of words said twice is said once and the plate goes last ("Part A, Part B x2 · Plate 1"), on Printers and on the card (#2350).
- Files: every model not sliced yet has an enabled Slice while the printer is busy, sliced with the profiles a print of it would use; Print shows only on files with a slice ready (#2352).

## 0.5.18

### Fixed

- Printers: each AMS slot shows material and colour on their own lines with no dangling "·", and the slots use the width of the AMS box (#2264).
- The Lovelace card says "Last print · ended … ago" after a print ends, instead of a big 100%, the layer count and a full bar (#2265).
- Studio on a laptop shows the same "did not connect" message and Retry as on a phone, never noVNC's own error page (#2266).
- Failure detection says when the camera couldn't see the plate at the last look and what to check, instead of a green Ready, and no longer shows a pill that reads like the printer's own (#2267).
- A print made of repeated parts is named like "Assembly ×3" on Printers and the card, with the right count (#2268).

## 0.5.17

### Changed

- The app's page link in the Home Assistant app store and the integration's Documentation link now open its overview on bruhautomation.com (https://www.bruhautomation.com/bruh-bambu-studio/) instead of its folder on GitHub.

## 0.5.16

### Fixed

- Files: a row not sliced yet gives its estimate, or says "estimate after slicing", and every 3MF badge says what the file holds the same way (with print settings, model only, or G-code) (#2156).
- A multi-plate job's name is shown as its first plate and how many more ("Storage Box Lid +4 more") on Printers and on the card, with the whole name a press away, instead of a run-together name cut off mid-word (#2157).
- Files rows that share a title say their format in the title ("Rotor · STL", "Rotor · 3MF"), so a model's two files no longer look like a duplicate (#2158).

## 0.5.15

### Fixed

- The Documentation tab now says what voice may do with the printers: a voice assistant can start a print of a file and design and print a part (up to 4 copies), and still cannot stop a print, slice, send G-code or import a link. It used to say voice could not start a print, and it left out the `bambu_design` tool. It also says these limits apply only to an agent set to Voice assistant.
- The Documentation tab lists the failure detection sensor's `unsure` state and *Could not check*, says the detection entities exist on every printer (unavailable while detection is off), and gives the printer card's `entities:` option.

## 0.5.14

### Changed

- While no printer is free, Files shows Print disabled with when a printer frees up, and an unsliced project offers Slice on its own; the buttons come back once a printer is free (#2065).

### Fixed

- When failure detection cannot see the plate, the card says "Camera can't see the plate" in the warning colour instead of "Last look saw nothing", and Printers' Watching pill, shield and camera badge warn while most looks are blind (#2064).
- On a phone, Printers shows the running job's whole name, wrapping instead of cutting it off (#2066).

## 0.5.13

### Added

- Every upload to a printer writes one line in the add-on's log: the encryption each connection used, how the printer ended the connection, and the printer's answer. A failed print job's message carries the same details, so a report can quote them (#949).

### Fixed

- A print whose upload the printer refused now ends as a failed job with the printer's words. Before, the job stayed at "uploading" forever and the error was only in the log (#949).
- An upload the printer refuses is checked against the printer's storage: if the whole file is there, the print goes ahead. If it is not, the upload is tried once more with older encryption (TLS 1.2) before the job fails (#949).

- Sending a print to an X1 Carbon should no longer fail at 100% with "426 Failure reading network stream"; the fix in 0.5.11 did not hold on a real printer. The panel ended the upload's connection without the closing message an encrypted connection is meant to end with, and the X1 Carbon treats that as a file cut short. The panel now sends that message, waits a few seconds for the printer's answer without depending on it, and then closes the connection (#949).

## 0.5.12

### Changed

- While every printer is busy, Files says which one and roughly when it will be free, and that a print sent now is refused (#1967).
- Designed parts in Files show just the file name under the title, without the "Design name · file" label (#1969).

### Fixed

- A print whose plate name repeats the end of its project's name shows that name once, and on the card it gets its own full-width line instead of four lines beside Pause (#1965).
- Files that arrived with link-style names ("Part+Name", "%20") are titled in plain words, with the original file name unchanged underneath (#1966).
- Failure detection states the next look and its reason once, worded as still to come ("Once the first layer is down …") (#1968).

## 0.5.11

### Fixed

- Sending a print to an X1 Carbon no longer fails at 100% with "426 Failure reading network stream". The printer uses TLS 1.3, and the panel closed the upload's connection while the printer's own messages were still unread on it. That close reset the connection and threw away the end of the file. The panel now finishes the upload, reads what the printer sent, and only then closes the connection (#949).

## 0.5.10

### Fixed

- One blank camera picture no longer blames the lens: failure detection says the camera showed nothing usable, shows the frame it judged, and names the lens only after three blank looks in a row; Check now shows what the camera saw (1801).
- On the card, a blank look is one short line that opens to the full explanation on a tap, and the time left and job name no longer wrap beside Pause (1802).

## 0.5.9

### Changed

- The spool holder shows no percentage (it has no reader to measure what is left), a filament type reads without "-AMS", and the spool holder's tile fills its row (1720).
- A failure-detection look that could not see the print gives one instruction on the Printers screen and the card: when something blocks the view it says so, does not suggest cleaning the lens, and does not offer Check now until the view changes (1721).
- Files: each row's line and button agree on its slice state, a file with only an estimate says so, a linked slice's own time and weight are shown, and the badge names the file type so two files with the same title can be told apart (1722).

## 0.5.8

### Fixed

- Upload lets you pick a model on a phone, in the Home Assistant app and in the browser: the picker no longer filters by file type (the Home Assistant app's Android picker greyed out every file, STLs included, and iOS greyed out 3MFs), and the file's name is checked after it is picked instead. A download a phone saved as `part.3mf.zip` is taken as `part.3mf`.

## 0.5.7

### Added

- Files has a Sliced / Not sliced filter (1625).

### Changed

- Files shows a file's name under its title when two rows share a title, when the title reads differently from the file, and for a designed part ("Design name · file …"), instead of a small 3MF/STL chip (1625).
- The finished-print banner gives one instruction, "Take the part off, then tap Plate is clear", with the button across the card on a phone, and is shown only while the plate is not clear; failure detection says it is waiting for the part to be taken off, so the two never disagree (1626).
- A failure-detection look that says the print is fine but is not sure (a bed seen edge-on) shows as "Could not check", names the layer, and looks again three layers on instead of at the plan's next look; a confident failure still pauses as before (1673).

## 0.5.6

### Fixed

- The green "in use" tag on the active AMS tray and the "Now" label on the failure-detection timeline are readable in light and dark themes (1550).
- Failure detection's "Where it looks" scale covers the whole print: an estimated plan follows the printer's own layer count instead of a first guess (re-planned only when the count moves by more than a tenth), and the hint says looks are spread over all of its layers (1549).
- AMS trays are labelled with the filament's own name plus a colour word that matches the swatch (named from hue, lightness and saturation), for example "PLA Basic · Purple", so two trays of one product line can be told apart (1548).

## 0.5.5

### Changed

- The printer card's Failure detection line: when one look could not see the print but the print is otherwise fine, the line is calm (no amber), says what the camera showed, that nothing is needed, and at which layer the next look is. Only a light that is off still warns, because a person can turn it on (1507).

## 0.5.4

### Changed

- Files › Import: the paste box's placeholder fits on a phone ("Paste a Printables, .stl or .3mf link", the field on its own line) and the MakerWorld hint is one sentence (1445).
- Files › Library: a file that is not sliced yet says "Slice & print", and same-named files show their kind (3MF, STL) beside the name (1443).
- Printers: the header shows one state with the last print ("Last print: <name> · 2 h ago") instead of two statuses, and the temperature tiles are labelled Nozzle, Bed and Chamber (or Part fan) at every width (1441).
- Printers › Failure detection: after a print, one line says whether it was watched and gives one action; the look strip and its key sit under "Looks this print" (1442).

### Fixed

- The Design tab says when brAIn is installed but not picking up requests, with what to do, before you wait, instead of failing 30 seconds later; it reads the mark brAIn 5.5.25 and later leave, and an older brAIn behaves as before (1485).
- Studio on a phone: when the screen cannot connect, the black area says so plainly with a Retry button, and the touch controls wait until it connects (1444).

## 0.5.3

### Changed

- The card's failure-detection line says a whole sentence ("Couldn't see the print — light is off") without cutting it off, and its label stays on one line (1360).
- Failure detection stops taking looks it cannot use: after one look that comes back blind with the chamber light off it holds, says so on the Printers screen with a "Turn the light on" button, and looks again as soon as the light comes on. With "Turn the chamber light on to see" set, it turns the light on once and carries on; a print starting in the dark with that setting off is warned about before the first look (1361).
- Files: every row has its Print button in the same place and a slice line ("1 h 30 min · 31 g", or "Not sliced yet"); a 3MF and an STL of the same model sit together (1362).
- Printers: each printer's header has its state (Printing, Finished, Ready) and, under the name, the file with its progress or "finished 2 h ago", in the same words the card uses (1363).

## 0.5.2

### Fixed

- A print's name whose characters this screen cannot draw no longer ends in empty brackets ("Clicker ()"), on the card and on the Printers tab. The stored file name is unchanged (1275).
- The Files list shows a small "Slices on print" tag beside Print instead of a bold line on every unsliced row, and the same model kept as STL, 3MF and STEP shows its format on each row even when the names differ in case or punctuation (1276).
- The card's Failure detection row agrees with itself: a check-mark shield when all is well ("On · waiting for a print"), and a warning shield with the reason when the last look saw nothing. It fits on one line on a phone (1277).
- A warning that the last print could not be watched folds to one quiet note once no print is running. Its only button turns the chamber light on for the next print, and only when the light is off (1278).
- The look marks on the layer line no longer overlap when a print has more looks than fit (1255).

## 0.5.1

### Fixed

- The dashboard card's main button, its Stop button and the text on warning and failure notices are readable on Home Assistant's default theme, light and dark.

## 0.5.0

### Changed

- Printers, Files and Settings now sit on the same page width and the same left edge, and the top bar lines up with them at every screen size. Studio and Design stay full width, as they need the room.
- On a printer's card, the right-hand column is one thing: Failure detection, On the printer and Temperatures and G-code are boxes of the same shape, with their text and arrows in the same place.
- Settings sections have proper headings, and the folds in Settings use the same arrow as the ones on the printer card.
- Files is three clear parts: the library's title and Upload, the import box (link, notes and import progress), and the file list with its search above it. On a phone, Print and the three dots sit under a file's title, so a name is no longer squeezed into three lines.
- Design's list of parts is one card with its rows divided by lines, and its title lines up with the part's name.
- Spacing, text sizes and rounded corners follow the shared BRUH standard: body text is 14, buttons and fields are one height, and every card has the same padding.
- The Home Assistant card (bruh-bambu-card) follows the shared card layout: 16 padding, title 16 semibold, 44px buttons with 8px corners, and the theme's primary colour.

## 0.4.9

### Fixed

- The Home Assistant card on Settings keeps the normal card padding and rounded corners when it shows a warning.
- The Top, Front, Right and Iso buttons under the 3D view are no longer squeezed or cut off on a phone; the row wraps instead.
- In Settings › Print failure detection, a line now divides the Alerts go to row from the first printer.

## 0.4.8

### Changed

- A print's name is shown as a person would write it everywhere (the job title, the printer's storage, the Files list and the dashboard card): no folder, extension, slicer time stamp, trailing "(1)" or underscores, and no empty boxes for characters the screen has no font for. The job title wraps at spaces and shows the whole name on a tap; the printer's subtitle fits on a phone ("Wi-Fi good") (#1166, #1169, #1170).
- When the last look was blind, Failure detection shows the reason in one visible line with Turn on light and Check now on one row (#1168).

### Fixed

- Failure detection no longer says "Every planned look is done" when most of the looks saw nothing; it says up front that it could not watch the print and why (#1167).
- A file in the library with a sliced copy beside it (not only in the sliced folder) no longer reads "Not sliced yet", and files with the same name but different kinds are labelled 3MF or STL (#1166).
- The Files list's Slice menu item works again.

## 0.4.7

### Fixed

- A closed ⋯ menu, Temperatures or G-code section no longer lays its buttons out under the visible ones, so Refresh, Reconnect, Delete and Open in Studio never sit over the camera buttons, the "i", Print or ⋯ at any width (#1096, #1098).
- Each Files row keeps Print and ⋯ beside the title, so rows are shorter on a phone; an opened menu takes the row in the flow (#1096).
- A long print name wraps to two lines instead of being cut, and characters the device has no font for are left out of the shown name instead of drawn as boxes; the full name is in its tooltip (#1097).
- A file row shows its newest slice's plate picture (or a clear icon for its kind), its print time and grams when it has a slice, or "Slices when you print" (#1099).
- A failure-detection look that could not see is its own state in the timeline and the count ("2 could not see"), never the green "fine" dot, and the card offers "Turn on light" beside the notice when the chamber light is off (#1100).

## 0.4.6

### Fixed

- The camera's light, pause and full-screen buttons are 40px and nothing covers them: the printer's ⋯ menu (Refresh and the rest) opens under its own row instead of floating over the camera (#1019).
- Once a print has finished, a look the camera could not take is a quiet "Last look: camera could not see" line instead of the orange warning, which now shows only while a print is running (#1020).
- Each marker on the "Where it looks" timeline is a 40px target, spaced so a finger can pick one (#1021).
- 3MF files from other slicers and sites show their own picture, and a file with none shows its kind instead of a grey hatch. The Library has a search box and sorts by newest or name (#1022).
- Each file row says how long the print takes and how much filament it uses, or "Not sliced yet — Print will slice first". A tiny file reads "<0.1 MB", and a file's ⋯ menu opens in its row, so it no longer runs over Delete and "Open the design" (#1023).

## 0.4.5

### Fixed

- The blue Print and Upload buttons and the active tab label are readable (5.4:1, was 3:1) (#936).
- Long file names in Files › Library wrap onto two lines on a phone instead of being cut after about 14 characters, so near-identical names can be told apart, and the version chip no longer clips (#935).
- The Printers page no longer scrolls sideways on a phone, and the layer timeline is one tappable track that picks the nearest layer, instead of thin ticks (#934).
- When the camera could not see the last print, failure detection says so at the top with what to check, a blind look is no longer shown in green as fine, and the unclear "could not be read" line is plain (#933).
- Each AMS spool says its colour and material ("White PLA"); the remaining amount shows only when the printer sends it, and "level u…" is gone (#932).

## 0.4.4

### Added

- Files in the Bambu list now name the slice already made from them, so a reprint needs no reslice (#653).

### Changed

- The design chat says it cannot open a link or see a photo and asks for the measurements instead (#623).

### Fixed

- A finished print's plate clears when the finish look sees it empty or lifted out (#651).
- An A1 no longer shows a chamber temperature or 100% for spools it cannot measure, look marks on the layer line no longer overlap, and the panel no longer 404s on noVNC's package file (#652).

## 0.4.3

### Changed

- **An update asks for a restart only when it needs one.** The panel compares the integration code Home Assistant loaded with what was just installed, so a version-only update shows no restart banner or notification, and the printer card follows its own file so a card change needs only a page reload. The first update with this change still asks once. The card's retry also now runs on Home Assistant's event loop, where it belongs.

## 0.4.2

### Fixed

- **Restart Home Assistant no longer says it failed while Home Assistant is restarting.** Home Assistant often stops before it answers the restart request, and the panel read that silence as an error after 15 seconds; it now says Home Assistant is restarting, and says it failed only when the request never reached Home Assistant (#550).

## 0.4.1

### Changed

- **The version is one line under the 3D view** — which version, its size, its weight and how many warnings — and what changed, the warnings, the dimensions and the other versions open from it. It stays open or closed as you left it. The "Overall" size line under the view is gone (the size is in that line).
- **More room for the conversation on a phone.** The body pills share the view tools' row, the view is a little shorter, and the message box starts one line tall and grows as you type.

### Fixed

- **Failure detection's i stays open** until its ✕, the i again or Escape: the printer card's redraw every four seconds was closing it. It also fits the window — on a phone it sits inside the screen, and a long explanation scrolls inside itself.

## 0.4.0

### Added

- **A Settings tab.** The printers you added, **Find printers** and *Add a printer by hand*, print failure detection's settings for each printer and where its alerts go, brAIn's model and your standing instructions, the 3D view's drag direction, and the Home Assistant card all live there now, out of the way of the printers. While Home Assistant owes a restart, a banner on the Printers tab still offers it.
- **Choose brAIn's model.** One for Design conversations and one for print checks (*brAIn's choice*, Haiku, Sonnet, Opus or Fable).
- **Your standing instructions for brAIn.** *Designing* is added to every Design conversation (units, wall thickness, fillets, screw clearances…) and *Printing* is followed whenever brAIn picks print settings or starts a print (plate, layers, walls, infill, brims, materials…). What you say in a conversation still wins, and the built-in instructions they add to can be read underneath.
- **The plate is watched after a print, even with failure detection off.** Only once a print has finished (nothing is looked at while it runs), a picture a minute or so says when the part has been taken off, and the finished print leaves the card: the printer says *Ready*. **Plate is clear** says so by hand, and that plate is kept as the empty plate the next finish is compared with, so later prints clear by themselves without asking brAIn.
- **An i on failure detection** says when brAIn looks (the moments in the G-code, sudden changes, after a doubt, Check now, the finish), what the free checks between looks do, and how it copes with a moving bed.
- **↓ Latest** in a Design conversation scrolled up, back to the newest message.
- **Home Assistant's Plate clear sensor works with failure detection off**, since the plate watch now does.

### Changed

- **One header row.** On a phone the panel's name is dropped (Home Assistant's own bar already says it) and the five tabs share one row with their icons, so there is no second header under Home Assistant's.
- **A cleaner, denser layout throughout.** Quieter filled buttons, one spacing and radius scale, Refresh, Reconnect and Remove in the printer's **⋯** menu, Pause and Stop beside the print, the speed as a select, smaller readings, and each file in the library one row with **Print** and a **⋯** for the rest.
- **Where it looks reads as a timeline.** Layer 1 to the last layer, *Now* at the layer it is on, a key (planned, looked fine, doubt, failure, missed), and the next look said under it. A dot says what it is for when pressed. "11/8 looks" is now "3 of 8 planned looks done · 8 extra", which is what it counted.
- **On the printer is a list, newest first**, with each job's date and size and **Print**; its pictures, which rarely arrived, are gone. The first eight are shown, and the rest on **Show all**.
- **The Design tab fits the window.** On a desktop the view and the conversation are side by side at the window's height; on a phone the part fills the screen under the bar, the conversation scrolls inside itself under the 3D view, and **▾** folds the view away for a long conversation. 3MF, STEP and Delete are in the part's **⋯**. The versions row shows once there are two.
- **Invert vertical drag is the default** (dragging down raises the view). Turn it off in Settings › 3D view for Fusion 360's way.

### Fixed

- **A look is no longer a picture of a moving bed.** Each look takes four frames about a second apart and brAIn is shown the sharpest; brAIn is also told that a smear or a plate that has moved is not a failure.
- **A part's age no longer reads "20756 days ago"** when it has no time.

## 0.3.3

### Added

- **Measure snaps the way Fusion's does.** Near a corner, the middle of an edge, an edge, the centre of a flat face or a face, the pick takes that point, and a marker says which. The distance is drawn on the line at its middle, the ΔX, ΔY and ΔZ legs are dashed in the axes' colours and listed under the view, a face beside a point gives the distance square to the face, and two faces or two edges give the angle between them. The last five measurements stay listed until **Clear**; Escape starts the current one again. On a phone a tap snaps from a little further away.
- **Change a body's colour from its dot.** The dot on a body's pill under the 3D view offers the AMS trays' colours first, then any colour, and **Back to brAIn's colour**. The colour is saved on the part and is what that body prints in: Print starts from the tray closest to it, Open in Bambu Studio names it, and brAIn is told it on the next message (it stands down once brAIn writes a colour of its own for that body). The name still hides or shows the body.
- **Invert vertical drag**, in the 3D view's **?**, puts the vertical turn back the old way round. It is remembered on this browser.

### Changed

- **Dragging down lowers the view**, and dragging up raises it, as Fusion 360's turn does by default. One finger on a phone moves the same way.

### Fixed

- **The body pills and the measurements are on screen in full screen**, with the view, rather than left behind under it.

## 0.3.2

### Added

- **The 3D view moves the way Fusion 360's does.** Drag (or Shift + middle-drag) turns the part about the point you grab, middle-drag or right-drag slides it, the wheel zooms toward the pointer rather than the middle, and a double-click puts a point in the middle. On a phone one finger turns, two fingers slide and a pinch zooms toward your fingers. The view keeps Z up and never flips over the top, and the part sits on a bed that reads like the printer's.
- **Home and named views that move rather than jump.** Home goes back to the corner view with the whole part in sight, and Top, Front, Right and Iso turn to that side, each framing the whole part.
- **A bigger 3D view.** **Full screen** fills the screen with the view and its tools (it fills the window where Home Assistant's frame refuses full screen), and Escape or **‹ Leave full screen** leaves. On a desktop the view starts taller and its bottom edge drags to make it taller still.

### Changed

- **The dashboard card is compact.** Each printer is its name and state on one line, the camera, the progress with the time left, failure detection's line (or its alert with the buttons that answer it), the temperatures and Pause or Resume. Stop, speed, the light, Refresh, Reconnect and the AMS trays are behind the printer's ⋯, which opens in the card. A printing printer with an open alert is about 400 px tall, down from about 560.
- **The printer card on the Printers tab is laid out by what matters now.** The name and Refresh/Reconnect across the top, then the camera, the job and its controls, the temperatures and the filament, with failure detection and the printer's storage beside them on a wide screen. Removing a printer is in the card's ⋯ menu rather than a ✕ beside Refresh. The speed is shown once (its switch), the stage once (in the job), and an AMS's four trays fit on one row on a phone.
- The Design tab says a version's size once, and the 3MF and STEP downloads look like the buttons beside them.

### Fixed

- **No green bar through the camera.** The progress line drawn along the bottom of the camera picture is gone (the progress ring says it), a frame cut short is never shown (the last whole one stays), and a camera that encodes 1080 rows as 1088 no longer shows the eight extra rows as a green band along the bottom.
- **The camera picture fits its box.** The box takes the stream's own shape (16:9, 4:3) instead of a fixed 16:9, so nothing is letterboxed, stretched or cropped.
- **Files on the printer show their pictures.** The pictures were read all at once, and a printer serves one storage session well, so most failed and were shown as "3MF" for good. They are now read one at a time, a read that fails is tried again, a read cut short is never remembered as "no picture", a printer that never answers the end of a read no longer stalls the next one, and pictures remembered as missing by an earlier version are read again. A file with no picture shows a quiet plate, not a word.
- **An A1's AMS Lite reports no humidity.** The AMS Lite is open to the room and has no humidity or temperature sensor, but the printer's report still carries a number for it, which showed as a humidity chip on the Printers tab, a reading in Home Assistant and a figure brAIn was told. A1 and A1 mini (and any AMS the report itself calls an AMS Lite) now report none; a real AMS on an X1, P1 or H2 keeps its humidity and temperature.

## 0.3.1

### Fixed

- **A bare model sliced for an A1 is sliced for the A1's 256 mm bed.** Slicing an STL with a printer profile named directly handed Bambu Studio the profile without the family settings it builds on, so the bed size never arrived: the slice used a 200 mm bed, moved the part to its middle and refused anything wider. Profiles are now handed over complete, a printer can be named by the name you gave it (its model chooses the profile, not the words in its name), and a profile that does not say how big the bed is is refused, naming the printer. (#430)

## 0.3.0

### Added

- **Print failure detection.** A switch on each printer's card on the Printers tab. While a print runs, brAIn looks at the camera at the moments a print is most likely to fail and compares what it sees with Bambu Studio's picture of the finished plate and with its previous look. When something may be wrong it tells you, with **Ignore** and **Pause print**; when the print has clearly failed (spaghetti, a part come loose, a blob on the nozzle, nothing coming out) it pauses the printer and tells you, with **Resume — not a failure** and **Stop print**. Choose *Only warn* if it should never pause, and Relaxed, Balanced or Careful for how often it looks and how sure it must be.
- **It looks where prints fail, not every few seconds.** The print's own G-code is read when it starts, and the looks are planned for the first layer, a few millimetres up, the layer where the part narrows sharply, the first bridges and overhangs, supports, a colour change, a part getting tall and thin, the last layers, and once in any long stretch with nothing else. A print of 8 looks on Balanced; anything doubtful gets a second look a few minutes later, and a doubt the second look clears closes itself. The card shows the plan as dots along the print's layers.
- **Free checks run all the time, without brAIn:** a covered lens or a dark chamber (everything stands down and says so, and the chamber light can be turned on to see), a camera picture that has stopped changing, a sudden change on the plate (which asks brAIn to look now), and the printer's own camera alerts.
- **Plate clear.** After a print it watches for the plate being cleared, comparing it with the empty plate it saw before the first layer, or asking brAIn once when it changes. **It's clear** on the card says so by hand.
- **In Home Assistant:** per printer a **Failure detection** sensor, **Print problem**, **Plate clear** and **Camera covered** binary sensors, and a **Last print check** camera with the frame brAIn judged. A notification goes to Home Assistant and, if you choose a phone in the detection settings, to the phone with the picture and the buttons that answer it. Services `bruh_bambu.check_print`, `print_alert_action` and `set_failure_detection`, and a `bruh_bambu_print_alert` event. The dashboard card shows detection too.
- brAIn's looks need **brAIn 3.8.8 or later**, which hands it the pictures; with an older brAIn the free checks run and brAIn's looks answer that they could not see.

### Fixed

- **Downloaded 3MF and STEP files have their names.** A part downloaded from the Design tab was saved as `file` with no extension; it is now saved as the part's name, its version and its kind, such as `Wall hook v3.3mf`.

## 0.2.6

### Added

- **Design and print a part from Home Assistant.** Three new services, `bruh_bambu.design_part` (a new part from a description, or a change to one), `bruh_bambu.design_status` (how a part is doing: built, still working, brAIn's reply, any print) and `bruh_bambu.print_part` (print a part on a printer), run the Design tab's own conversation and its own Slice and print. brAIn's chat and voice use them to make a part and send it to the printer when asked. Without brAIn, `design_part` says brAIn is needed. (#375)

### Fixed

- **Starting a design without brAIn no longer leaves an empty part behind.** The Design tab now checks for brAIn before it makes the part.

## 0.2.5

### Added

- **Bambu Studio works on a phone.** On a touch screen the Studio tab has controls like a remote desktop app: tap to click, hold to right-click, two fingers to zoom and move around. A toolbar switches one finger between moving the view, dragging (for sliders and the 3D view) and scrolling, Fit goes back to the whole screen, and Keyboard opens the phone's keyboard with Backspace and Enter beside it. With a mouse the tab is unchanged. (#374)

## 0.2.4

### Changed

- **A print starts without asking whether the plate is clear.** A printer that is idle, finished or failed is taken to be ready, and brAIn starts on it straight away. A printer that is printing or paused is still refused, and the refusal says which. (#371)

### Fixed

- **Printing more than one copy works.** Asking for two or more copies of a designed part failed with "can not set repetitions when slice all". Bambu Studio only repeats a plate for its own project files, so copies of anything else are now laid out as copies on the plate before slicing, and arranged by Bambu Studio. A print-in-place part stays in one piece. (#367, #328)
- **A command the printer refuses is reported as refused.** Printers with Bambu's newer authorization firmware turn down commands unless Developer Mode is on, and raise "MQTT Command verification failed, please update Studio or Handy". The add-on used to report those commands as done. It now says the printer refused, and that Developer Mode needs turning on under Settings › LAN only mode › Developer mode on the printer. The Printers tab and the status sensor explain the code too, and say that updating Bambu Studio will not help. (#368)

## 0.2.3

### Fixed

- **Printed designs get the printer's start and filament-change G-code.** Bambu Studio 2.x printer profiles keep their start, end and filament-change G-code in template files they include by name, and the profiles brAIn's designs were sliced with left those out for every printer model. They are now merged in, and a profile whose template is missing is refused with its name rather than sliced without its start-up G-code. (#328)
- **When Bambu Studio refuses to slice a design, you see why.** The message used to end at "run found error, return -2, exit…", which is Bambu Studio signing off, not the reason. The design conversation and the jobs list now show Bambu Studio's own error lines in full, every exit code the slicer can return is explained in plain words, and an "invalid parameters" refusal says which check failed (a plate number, the filament count, the nozzle mapping) and what to change. (#328)

## 0.2.2

### Fixed

- **The printer card's camera no longer flickers between frames.** 0.2.1 decoded each frame off screen and then gave its address to the picture on show, which still left that picture empty for a moment while it loaded. Each frame now loads into a second picture behind the one on screen, and the two change places only once it is ready, so the picture you see is never part-way through loading.

## 0.2.1

### Fixed

- **A print never stops on settings Bambu Studio refuses.** 100 % infill in a grid (or gyroid, cubic, honeycomb…) pattern ended *grid doesn't work at 100% density*: Bambu Studio fills a solid part only with rectilinear, concentric or aligned rectilinear lines. Before every slice the settings are now checked against Bambu Studio's own rules, the profile's defaults included, and fixed where they disagree (100 % infill prints rectilinear; a spiral vase gets one wall, no infill, no top and no supports). The conversation says what was changed, and brAIn is told the rules so it does not ask for them. The error that did reach you showed `100%%`; it shows `100%` now.
- **Open in Bambu Studio opens the part as a project.** Bambu Studio loaded a designed part as geometry only, warning *The 3mf file has invalid config*, because the file named no printer. It now opens a copy that carries the printer's, process and filament settings for one of your printers (with the part's settings and one filament per colour), so the plate, the colours and the settings are there when it opens. Set a printer's model on the Printers tab for this.
- **brAIn's replies in the design conversation render as rich text.** Bold, italics, code, lists and headings show as formatting instead of asterisks and dashes.
- **The camera no longer flashes.** The printer card and the dashboard card blanked the picture while each new frame loaded, every second or two. A frame is now decoded before it replaces the one on screen, and a frame that fails to arrive leaves the last picture up.

## 0.2.0

### Added

- **The printer card shows the printer's camera.** Live, over your network: a P1 or A1 sends pictures on port 6000, an X1, P2S or H2 streams RTSPS on port 322 (switch on *LAN mode live view* on the printer). Light, pause and full-screen buttons sit on the picture, and Home Assistant gets a **Camera** entity per printer that the dashboard card shows too.
- **The printer card was redesigned.** The state and what the printer is doing inside it (levelling, heating, changing filament…), a progress ring, time left and the clock time it finishes, the picture of the job, temperature and fan tiles, and the AMS as spools: colour, material, filament name, how much is left, the tray **in use**, and the AMS humidity. The spool on the holder is shown as well. Each printer message (HMS code) links to Bambu Lab's page about it.
- **Refresh and Reconnect.** **Refresh** asks the printer for a full report, for after you change a spool; pressing a tray has the AMS read its tag again. **Reconnect** drops the connection and opens a new one. Both are also the `bruh_bambu.refresh` and `bruh_bambu.reconnect` services.
- **What is on the printer, with pictures.** *On the printer* lists the print jobs on its storage with each one's picture (read out of the file where it lies), to print again or delete.
- **Pictures in the Files tab.** A sliced 3MF shows its own plate picture; an STL, STEP or plain 3MF is drawn once and kept. Each row also shows its filament colours and grams, its time and its plates.
- **Every common print option, everywhere you print.** Build plate type, speed, bed levelling, flow and vibration calibration, first-layer inspection, timelapse and copies, plus the slicer settings: layer height, first layer, walls, top and bottom layers, infill and its pattern, wall generator, seam, ironing, supports (type, angle, from the plate only), brim and its width, skirt, **print by object**, prime tower, flush into infill or objects, spiral vase, fuzzy skin and nozzle temperature. They are offered in the Files tab's Print dialog, in **Manual print**, in `bruh_bambu.print_file` (`plate_type`, `speed`, `copies`, `settings`), and to brAIn in the conversation, all from one list.
- **brAIn designs for the printer and keeps you in the loop.** It knows each printer's build volume and nozzle, splits a part that does not fit, lays out copies and print-by-object jobs, and keeps a second colour to a few layers because every colour change purges filament (it says roughly what a wasteful design costs). It states its plan before it prints, sees which printers are busy and when they finish, and warns about a damp AMS. The conversation now shows the sliced time and filament per colour, then when the print started.
- **A Stage sensor** per printer, and the status sensor's attributes now include the stage, the AMS units, the tray in use, the spool holder, the fans and the HMS codes.

### Fixed

- **The integration, the sensors and the cards appear without hunting for them.** Home Assistant loads the integration only when it starts, and nothing said so. The Printers tab now has a **Home Assistant** card that says whether the integration is set up and offers **Restart Home Assistant** when it is not loaded yet; Home Assistant shows a notification too. After the restart the add-on sets the integration up by itself. The card says how to add the dashboard card, and Morph gets its card within two minutes of being installed (it used to wait for an add-on restart).
- **A slice that Bambu Studio rejects names the setting.** A two-colour print stopped with *the file carries a setting value it rejects* and nothing else. The message now ends with the setting and the reason Bambu Studio printed.
- **The Print choices line up.** The three cards under **Print** had their text centred by the button, so a short one sat indented; they are left-aligned cards with icons now, with Auto print marked as recommended.

## 0.1.6

### Fixed

- **Bambu Studio no longer closes when a print starts.** Its built-in web pages (the print and device dialogs are pages) asked the graphics card for their buffers, the container may not open `/dev/dri/card0` (*libEGL warning: failed to open /dev/dri/card0: Permission denied*), and the page's process died and took Bambu Studio with it. They draw in software now.
- **A print from the panel slices on its own.** The headless slice behind Auto print, Manual print and the conversation keeps its own Bambu Studio settings folder, so it no longer writes to the one the window in the sidebar has open. On a machine short of memory, the window is closed while the slice runs and opens again, on the same file, when it ends; the Studio tab says so meanwhile. Printing stays on your network: the slice runs here, the file goes to the printer over FTPS and the print starts over MQTT, with no Bambu cloud involved.
- **A slice that was killed says so.** A slice ended by running out of memory or by a crash now names that, instead of only an exit number.

## 0.1.5

### Fixed

- **Designed parts slice again.** Every print of a designed part, from Auto print, Manual print or the conversation, stopped with *Bambu Studio could not slice it (exit 239): run found error, return -17*. The slicer settings brAIn hands Bambu Studio did not say which of Bambu Studio's own printer and process profiles they came from, so its command line could not tell that the process suits the printer and refused it. They name it now.
- **A failed slice says why in words.** The panel reads Bambu Studio's exit code (*the process profile does not list this printer as compatible*, *part of the model is over the edge of the bed*, and others) instead of quoting its log line.

## 0.1.4

### Added

- **brAIn starts the print from the conversation.** Say *print it* (or press **Auto print**) and brAIn picks the printer, the AMS tray for every body and the settings, and starts the print; the conversation says how it went. It asks first only when something it needs is missing: no idle printer, a colour or material that is not loaded, or a printer whose last print may still be on the plate. It used to answer that it could not start a print and send you to the Print button.
- **Print offers three ways.** **Auto print** hands it all to brAIn, **Manual print** is the print dialog, and **Open in Bambu Studio** opens that version on the Studio tab to set up and print there.
- **Multi-colour parts print in their colours.** Each body of a designed part now prints from its own AMS tray: the design's 3MF names a filament per body, and the print dialog picks a tray for each body by colour (and says which colour is not loaded).

### Changed

- **A designed part's 3MF is one object with a part per body.** Bambu Studio arranged each body as its own object, so a print-in-place part could come apart on the plate. Versions built before 0.1.4 still print, in one filament.

## 0.1.3

### Added

- **Find printers on your network.** The Printers tab looks for Bambu Lab printers on the network Home Assistant is on (and does so by itself the first time it is empty), listing each one's model, serial and address. **Add** fills in everything but the access code, and after **Save** the panel says whether the printer answered. A printer that has moved to a new address offers **Update address**, keeping its access code. `bruh_bambu.find_printers` does the same from an automation. It reads the certificate each printer's MQTT port answers with, so it works without broadcasts reaching the add-on.

### Fixed

- **Bambu Studio no longer stops on "Switching language failed".** The image had no locales, so Bambu Studio could not switch to English (or any other language) and, on a first start, closed. It now has a locale for every language Bambu Studio ships, and starts in English.

## 0.1.2

### Added

- **Import a model from a link.** The Files tab has a box for a link: a Printables model page brings every model file on it into `/share/bambu/imports`, and a link to an `.stl`, `.3mf`, `.step`, `.obj` or `.amf` file downloads it. `bruh_bambu.import_url` does the same from an automation. MakerWorld (what Bambu Handy shares) needs a signed-in Bambu account, so it says to open the model from Bambu Studio's MakerWorld page on the Studio tab instead.
- **Bare models print.** An STL, a STEP or a 3MF from Printables is sliced with Bambu Studio's own profiles for the printer, and the print dialog asks which AMS tray (or the external spool) to use. `print_file` takes `slot`, `material` and `colour` for the same; with no tray named it picks the best-matching one.
- **The 3D view shows the part in its colours.** brAIn now gives every body the colour it prints in, and the view draws it that way: a white part is white, a multi-colour part shows each colour, and older versions use the colour brAIn suggested for printing. A key under the view hides or shows a body when you tap it.
- **How to move the 3D view.** A **?** in the corner of the view explains the touch gestures on a phone and the mouse controls on a computer. It opens by itself the first time.

### Changed

- **The Files tab lists what you brought in.** The add-on's own slices and every version of a designed part are no longer in it; a designed part is listed once, as its current version, with **Open design**, and its Print opens the design's own print dialog.
- **A missing library is named, not restarted.** Before starting Bambu Studio the add-on checks every library it needs. If the image lacks one, the Studio tab lists which ones and says to update the add-on or pin an older Bambu Studio, instead of starting a slicer that stops on its first line, over and over.

### Fixed

- **Bambu Studio 2.x starts.** It links WebKitGTK 4.1 and the image only had 4.0, so it stopped on start with `libwebkit2gtk-4.1.so.0: cannot open shared object file`. The image now has both, plus the other system libraries Bambu Studio's Linux build links.

## 0.1.1

### Fixed

- **The add-on image builds.** The CAD tools Design with brAIn uses were pinned to a release of networkx that needs Python 3.12, and the add-on runs Python 3.11, so the image could not be built and 0.1.0 could not be installed. They are pinned to versions that install on 3.11.
- **The panel starts.** It used an aiohttp feature newer than the aiohttp in the add-on's image, so once the image did build, the panel would have stopped on its first line. It now runs on the image's own version.

## 0.1.0

### Added

- **Bambu Studio in the sidebar.** The add-on downloads Bambu Lab's own Linux build of Bambu Studio on first start, keeps it in `/data`, and runs it on a virtual screen you use from the Home Assistant sidebar through noVNC. It is started again if its window is closed. The version is the latest release unless you pin one.
- **Your Bambu Lab printers, in Home Assistant.** Add a printer by IP address, serial number and access code. The add-on keeps a LAN connection to it (MQTT on port 8883) and shows its state, progress, time left, temperatures, speed, chamber light and AMS trays.
- **Printing from anywhere.** Print a file from `/share/bambu` on any printer: a project that is not sliced yet is sliced first with Bambu Studio's own command line, uploaded to the printer over FTPS, and started. Pause, resume, stop, speed, chamber light, nozzle and bed temperatures, homing and G-code are all a press on the panel or a service call.
- **The `bruh_bambu` integration**: `print_file`, `slice_file`, `pause_print`, `resume_print`, `stop_print`, `set_speed`, `set_light`, `set_temperature`, `send_gcode`, `open_in_studio`, and three reads (`get_status`, `list_files`, `printer_files`), each answering with the add-on's reply and raising with its reason on a refusal. Five sensors per printer: status, progress, time left, nozzle and bed temperature.
- **Design parts with brAIn** (optional, needs brAIn with its Automation integration on). A Design tab: describe a part, and brAIn writes it as a parametric CadQuery script that the add-on checks and builds into STEP, 3MF and STL; a 3D view with orbit, view presets, measuring and wireframe; a version for every change that builds, and any version can be the base for the next; build failures go back to brAIn to fix before you see them; a parts list you can reopen to carry on the same conversation; and **Print**, which shows brAIn's recommended material, colour and slicing settings (editable), picks the best-matching AMS tray, chooses Bambu Studio's own profiles for the printer, slices and starts.
- **A printer card for Lovelace and for Morph** (`custom:bruh-bambu-card`, `custom:morph-bambu-printer`): progress, time left and finish time, layer, temperatures and AMS, with pause, resume, two-press stop, speed and light.
- **brAIn can run the printers** through those services (its `bambu_status`, `bambu_print`, `bambu_control` and `bambu_slice` tools).
