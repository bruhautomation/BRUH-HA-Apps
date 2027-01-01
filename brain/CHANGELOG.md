# Changelog

All notable changes to **brAIn**, newest first. This project adheres to [Semantic Versioning](https://semver.org).

## 5.13.0

### Added

- Change Igor by voice. Say "make the clock bigger", "turn the kitchen one down at night" or "add the porch light to the den panel" and it is done on the device. Every setting, every panel and each part of it can be changed this way, typed or spoken.
- brAIn puts faces, themes and sounds on Igor's devices: one from Igor's gallery, a changed one, or one you describe. It can look at a picture first. This needs Igor 0.9.17.
- "Undo that" takes back what brAIn changed on Igor, one change at a time, up to the last 30. What somebody changed since is left alone.

### Changed

- By voice, brAIn asks for a yes before a change to Igor that could cut a device off or open something up, such as the microphone, the camera, the wake word, an update or a new device.
- By voice, something you have not exposed to voice assistants is never newly put on an Igor screen.

### Fixed

- When Igor rounds a number you ask for, brAIn now says the value the device really has.

## 5.12.0

### Added

- brAIn manages Igor. Ask what your voice assistants and wall panels are doing, or have it change their settings, name them, move them to another room, update them, or make one chime so you can find it. It also finds new devices and adds the one you say, after asking you. This needs Igor 0.3.0, and shows up only where that app is installed.
- brAIn designs what Igor's wall screens show: it reads a panel, changes it, looks at a picture before it saves, puts it on a screen, and takes the last change back. Removing a panel asks you first.
- brAIn never newly puts something on your `protected_entities` list on an Igor screen. What is there already may stay.
- By voice you can ask about Igor and find a device. Everything else is typed.

## 5.11.5

### Added

- When one of your automations is the reason for a card, the card says what to do now and offers the change to that automation. You see the change before anything is written. (#3281)

### Changed

- When brAIn finds that something is normal for a device, it sets the next report like it aside too, for up to 30 days. It looks again if the report gets worse, lasts much longer, or what made it normal changes. Locks, alarms, leaks, smoke and cold storage always get a fresh look. (#3275)
- A card about a device that answers only in part says what you have lost, not the names of its sensors. (#3283)
- A tank or counter that climbs and resets is compared with its lowest and highest of the month, not with the hour. (#3277)
- Morph gives a layout rule as the reason for a new order only when the rule asks for it. Otherwise it says what your other rooms already do, and an order with neither is not suggested. (#3282)
- ⚙ › Notifications: **Say urgent problems aloud** now says what is spoken at the level you chose, or that nothing is and what to choose. (#3269)
- After an errand that only looked something up, brAIn tells you what it found instead of speaking of a cart it cannot buy. (#3238)

### Fixed

- Cards no longer give a wrong length for how long a door has been open or a device has been missing. (#3279, #3283)
- A reading that is ordinary at another time of day is no longer reported as unusual. (#3277)
- If you told brAIn earlier, in plain words, that a device is not in use, every check now knows it. An answer that says more than that, such as "just this week", does not silence anything. (#3278)
- A device missing for over a week is no longer set aside only because earlier reports like it were marked wrong. (#3280)
- A door sensor that drops out for a moment is no longer read as the door opening again.
- Icons in room titles and in cards your house built show in the pictures brAIn takes of Morph. (#3271)
- A sensor named Motion reads "Motion detected" in a list, not "Motion motion". (#3272)

## 5.11.4

### Added

- brAIn manages BRUH Photos. Ask how your albums are doing, or have it add a shared album from its link, change its settings, sync it, or remove it. By voice you can ask about an album and sync it; adding, changing and removing one is typed. This needs BRUH Photos 0.2.0, and shows up only where that app is installed.
- The development loop reads BRUH Photos like the other BRUH apps: whether it runs, and the errors in its log. It never takes a picture of its page.

## 5.11.3

### Changed

- No longer marked experimental in the app store.

## 5.11.2

### Added

- A backup voice for Assist: when your assistant's text-to-speech cannot speak, for example because its credits ran out, a second one reads the answer aloud, and the first is used again as soon as it works. Choose it in ⚙ › Chat & terminal, if your house has a second engine. (#3126)
- Remove on every note in Insights › Notes, with Undo. brAIn can also correct a note in its place, and what it said before is kept. (#3128)
- When a device reports a fault of its own, such as an empty water tank, that fault gets its own card and stays until the device says it is clear, even if brAIn sets aside another card about the same device. (#3131)
- A robot vacuum that cleans at night with its clean water tank low is reported that evening, while you can still fill it. (#3130)
- The house rhythm can learn your bedtime from a script or scene you run most nights, and your mornings from something you use every day, such as a connected toothbrush. It names what it used. (#3120, #3135)
- Asking about a script or scene now says when you usually run it. (#3120)
- The weekly report names one or two open boxes from BRUH Boxes that suit the coming days, with their hours, cost and the reason. Outdoor work is never put on a wet or snowy day. (#3132)
- An older note strikes through a line about something you closed later, with the day. (#3079)
- A card your house built can ask Morph since when something has really been so, and brAIn offers to check your cards for times that count from a restart. (#3089, #3173)
- Update all, on the card of routine updates. It installs them one after another, with brAIn after the other apps and Home Assistant last, and says what was not installed and why. Keep the page open until it is done. (#3223)

### Changed

- The Morph dashboard no longer warns that it is experimental.
- Changing an entity's ID now lists the templates and dashboard cards that still use the old one, as well as automations, scripts and scenes. (#3146)
- When brAIn changes what a HomeKit Bridge reaches, it also tells you about any other accessory that came or went. (#3146)
- A report about a device that stopped answering now says what you can no longer do and gives one step for that kind of device. Model codes are under Details. (#3212)
- Calculated readings that go blank together are one report, and your answer to it holds for each of them. If they usually go blank and come back, there is no report. (#3134)
- "Why didn't brAIn tell me" now says what a reading was compared with, in numbers, and which rule a look was about. (#3118, #3121)
- A card brAIn set aside is looked at again when the report grows: more things named, a bigger count, a much worse reading, or another step or port. (#3209)
- An unusual reading now says the value, whether it is higher or lower than usual, and the usual range. Readings from one appliance share a card, and sizes of 1 GB or more are shown in GB. (#3125)
- The question about a rule you turned off has clearer buttons, Tell me again and Keep it quiet. It is not asked about a rule you mostly marked wrong. (#3123)
- To Do says a device works again once it has been reporting for half an hour without a break, and asks you to tick it off. Two items about one device become one only when they ask for the same job, and "Make it its own item" takes them apart. (#3078, #3163)
- A report about an offline device starts with what no longer works, and says what to do if the step does not help. (#3145)
- Timeline: a device that did the same thing several times is one row in its section, with every time counted, and rows are in order of their latest change. A door, lock or safety sensor that is offline says since when in the same row. (#3166)
- Settings › Sources lists only cameras brAIn can look at, each named by its device, room or recorder. A camera turned off in Home Assistant has no switch and is not counted; one you had allowed can be removed. (#3081)
- Knowledge: facts name a device instead of showing its entity id, use your assistant's name, no longer end in a confidence word in most cases, and a fact about a door is tagged with the door. (#3083)
- Knowledge: a correction leads with what you said, with brAIn's wrong guess in small type under it. (#3162)
- Morph's rules for cards your house built itself are clearer about options that cannot be used, tomorrow's rain, old weekdays, wake-up counts, the moon in light mode and the figures in a drawing. If you have cards of your own, Morph may ask whether brAIn should check them. (#3084, #3087, #3168, #3169, #3170, #3171)
- Morph: on a wide screen, two sections set to half the page sit side by side, and a section set to two thirds keeps that width. (#3137)
- Morph: small tiles in the same row are the same height. A much taller card beside them keeps its own. (#3139)
- Bringing Morph to a Home Assistant dashboard: a door or motion list from a room's title row shows only while something in it is open or does not answer, and always when brAIn cannot tell which state is the quiet one. (#3115)
- When Morph suggests another order, it says in one sentence what moves and why, and shows the order now and after in full, with what moves in bold. (#3213)
- Knowledge: a fact made from an Ignore or an answer leads with what is true, with your own words in small type under it. (#3253)
- Morph: a scene is highlighted only while its lights are still as it set them, so turning a light on after Off clears the highlight. A scene that does not say which lights it sets is not highlighted. (#3258)
- Morph: summaries brAIn writes for a card give clock times instead of countdowns, and name a chore only while it is still to do. (#3259)
- Morph has new rules for the cards your house built: buttons stay readable on a dark sky, and a chart stops where its readings did. (#3261, #3263)

### Fixed

- An entity you kept away from Siri stays away when its ID changes: the HomeKit Bridge's own list gets the new ID, and brAIn warns you first where it could not do that. (#3146)
- A card brAIn made for your house that asks brAIn a question is answered again, on dashboards and on BRUH Cast screens, without the card having to be rewritten. (#3210)
- brAIn no longer reports messages as "held and not sent" while they wait for the morning brief. (#3147)
- The day a device went away is its real last day, not the day Home Assistant restarted. When nobody recorded it, the report says "for at least" so many days. (#3122)
- Things you told brAIn not to report stay quiet after a restart. When such an answer ends, brAIn can tell you when and why. (#3144)
- A vacuum's readings that only exist while it cleans are no longer reported as missing between runs. (#3208)
- A device your network report already lists as silent no longer gets a second report about frozen readings. (#3207)
- A door sensor that is stuck says for how many days, and its start time no longer changes. (#3117)
- A dehumidifier that your automation runs in a crawl space or similar is reported when it stops while the air is damp. (#3140)
- brAIn no longer looks at the same unchanged finding again and again. It looks once, and again when something involved changes. (#3119)
- A new finding is no longer let go as a repeat of itself. (#3205)
- An unchanged report about a device's own state that comes back stays set aside. A failure that happens again is always looked at. (#3209)
- When a look finds that a card had it wrong, such as a sensor that has moved, the old advice goes with it. A serious card, or one about safety, a door, food or water, stays on the list. (#3214)
- Muting an unusual reading also stops brAIn looking into it or asking about it. Other faults on that device are still reported. (#3141)
- A reading that is ordinary for the month is no longer reported because of a few samples of one hour. (#3206)
- The question about a turned-off rule follows the current readings, and closes itself when nothing is unusual any more. (#3124)
- "On all night" leaves out settings that Home Assistant shows as lights, and no longer counts coming back online as being switched on. (#3133)
- A To Do item made from an automation names the device to check. (#3165)
- "You told brAIn" quotes you only when you were talking about the same problem. (#3143)
- Closing a device's Wi-Fi drops no longer hides another fault of that device from the weekly report. (#3142)
- The weekly report no longer brings back a door sensor calibration you ignored. (#3079)
- The terminal and brAIn's tools use the name you gave the assistant. (#3211)
- Timeline: a door that closed at the same moment as several lights went off is no longer shown as open for hours, and time a door or lock spent offline is not counted as time open or unlocked. (#3082)
- Ask on a phone shows your recent chats first. The welcome is only there when you have none. (#3080)
- Settings › Developer names each app with its own version when fixes are waiting to be installed, and matches Notes. (#3164)
- An opened group of blinds, lights or fans says Mixed on its All slider when they are not all the same. It used to show 100% with half of them closed. (#3088)
- The history of a group of blinds says "Open", not "On". (#3172)
- Morph's weather card says "Rain likely tomorrow at 3:00 PM" when the rain is tomorrow. (#3086)
- A summary brAIn writes for a card no longer asks you to take off a 3D print when the plate is already clear. (#3085)
- Bringing Morph to a Home Assistant dashboard: a card or group that Morph shows only at times is shown at the same times. The condition is on the card's Visibility tab. (#3136)
- Bringing Morph to a Home Assistant dashboard: wide climate, readings and sensor cards fill their section, and a narrow chart no longer prints its time labels over each other. (#3113)
- Morph cards on a Home Assistant dashboard: scenes no longer repeat the room's name. (#3138)
- brAIn is told to build a switch inside a custom card so that it looks the same on Home Assistant's dashboards. (#3114)
- The "Morph is learning" notice can be read in full on a phone. (#3201)
- After Home Assistant restarts, Morph's cards show when a door really opened or somebody really came home, from Home Assistant's history. Where the history does not say, no time is shown. (#3089, #3173)
- Timeline: a change made through an app's own account, such as a wall screen, is no longer shown as a person's. It says which app it came from and which script it ran. (#3254)
- Morph asks again for a card whose code could not be fetched, and draws it when it comes. Only one that stays missing is reported. (#3225)
- Morph's charts no longer draw a line across hours with no reading, and a reading that stayed the same is drawn on to now. (#3263)

## 5.11.1

### Fixed

- The integration finds the brAIn app through Home Assistant's own connection to the Supervisor. It used a token that stops working in Home Assistant 2027.6, which would have stopped the Claude connector and slowed voice. This also ends the *Deprecated use of the Supervisor API token* repair that brAIn caused.

## 5.11.0

### Added

- **Design the room controls on an Echo Show by asking.** "Make the fan dial bigger", "add a page for the TV", "start over with something minimal". brAIn reads the room's layout, tries a change, looks at a picture of it, and puts it on the screen; "undo that" takes it back. It can also make new controls from shapes. Typed only, never by voice. Needs BRUH Cast 0.3.0.

## 5.10.4

### Changed

- The version number is in the header at every width, where only a wide screen had it. Select it to read what's new. On a phone it sits under the logo.

## 5.10.3

### Changed

- **The room bar on an Echo Show or a tablet running TECHO5 opens with a tap.** TECHO5 keeps every swipe that starts at the side of its screen, so the bar could not be swiped open there. Tap it and it opens wider, clear of that edge. Slide along it and let go, or tap a room. A tap beside it puts it away.

### Fixed

- The Home tab uses the whole width of those screens again. 5.10.1 left an empty strip beside it.

## 5.10.2

### Changed

- The GardenRX app is now called **BRUH Garden**, and brAIn calls it that everywhere. Its tools work before and after you move to the new app.

## 5.10.1

### Fixed

- The room bar at the right edge of the Home tab can be used on an Echo Show with **BRUH Cast** 0.1.2. The Show keeps a finger that starts at the side of its screen for itself, so the swipe that opens the bar never reached it. The page now stops a little short of that edge there.

## 5.10.0

### Added

- brAIn can manage the screens of the new **BRUH Cast** app: ask it to show a dashboard on a screen, for good or for a minute, to put the usual one back, to add a screen, or to look at what one shows. Voice can show a page and put the usual one back.

## 5.9.16

### Changed

- There is one place to sign in to Claude. Until you are signed in, **Ask** shows a **Sign in to Claude** button instead of a chat and a terminal that each asked in their own way. The sign-in screen has one button, and the token and API key are folded under **Other ways to sign in**.
- A chat message that fails because Claude is signed out says so and gives you the button, and typing `/login` in the chat opens the sign-in screen.

### Fixed

- **Sign in to Claude** no longer stops at "Preparing sign-in…". Claude Code changed the form of its sign-in link and brAIn did not recognise the new one. If no link arrives within a minute, brAIn now says so.
- A sign-in code that Claude refuses gives the reason in one sentence.
- The terminal no longer asks how to sign in when you signed in with a token.

## 5.9.15

### Security

- brAIn refuses to run a command that directly changes its own app settings, whatever permission level you chose. You change them in ⚙ or on the Configuration tab. (#2949)

## 5.9.14

### Added

- On a card about several devices, such as "3 devices are off the network", you can leave one of them out. The card stops counting it until it answers again, and Bring back undoes it. (#2900)

## 5.9.13

### Added

- brAIn tells you when a door opened while its lock still read locked, with both times. (#3045)
- When BRUH Browser finds a product or fills a cart, brAIn can give you the link to each item's page. (#3018)
- Notes left by a command can carry the day they were written (`brain note --written`). (#3002)

### Changed

- A reply brAIn stopped before answering is kept: it reads it again by itself once, and otherwise a Try again button sends your words for you. Something you asked for is never done twice by itself. (#3003)
- When brAIn asks whether to hear about an ignored kind of report again, it names the devices that matter, says why, and says how many cards Yes brings back. It does not ask when they are all silenced or often off. (#3048)
- The card about a door's two sensors says which one seems wrong, starts with how the door really reads, and calls the door unlocked only when the lock says so. (#3050)
- brAIn no longer spends a look on events with nothing to judge, such as a finished house check, the morning marker or a tapped button. Anything you type is still read. (#3042)
- Knowledge shows what you answered as a full sentence, with brAIn's question and your words there or one press away. (#3007)
- On the dashboard, a room's scenes sit beside its name when there is room and under it when there is not, without a Scenes heading. (#3037)
- On a phone, a thermostat's modes, fan and one extra button fit on one line, up to seven buttons, each still easy to press. (#3040)

### Fixed

- "Last night" on the Timeline names only what began or ended that night, plus anything left open or unlocked in the day before. It leaves out sensor faults you ignored and devices long silent, but always says when a sensor found water, smoke, gas, carbon monoxide or heat. (#3006)
- Timeline › Media lists what was played, where and for how long. One TV or speaker is one row under its own name. (#3004)
- A to-do about a device that went quiet says when the device started working again, with Clear to take it off. Two to-dos about one device become one. (#3005)
- Notes are listed by the day they were written, newest first. (#3002)
- A lock's door sensor that is stuck is reported once, with the date it last changed, and no longer comes back each time the door closes or after you have answered it. (#3044)
- A fridge, freezer or room that stays off its target for longer than usual says so on the closed card, in amber, with since when. (#3010)
- The sentence at the top of the dashboard no longer gives tomorrow's overnight low as the whole day's temperature. (#3013)
- On the dashboard, a TV and its cast copy in one section are one tile, and a screen's switch is lit only when it is on or something is playing. (#3008)
- Your own cards on Morph's page line up with Morph's tiles, with the same edges and gaps. (#3038)
- On Home Assistant dashboards, Morph's scenes card shows every scene in one control and thermostat buttons use their short names. (#3039)
- Cards brAIn writes say once how tomorrow compares with today, never read a finished print as an empty plate, and stay inside the card on a phone. The dashboard offers to check the cards you already have. (#3009, #3011, #3012)
- Opening the dashboard after an update and before restarting Home Assistant no longer logs an error. (#3046)
- With your own name for the assistant, reminders, grouped notifications, spoken alerts and the To Do list in Home Assistant use it too. "brAIn" stays where the app itself is meant. (#3049)
- The record of why brAIn stayed quiet keeps one line per decision, with the latest figures. (#3047)
- When you ask what HomeKit is missing, brAIn counts only what no bridge carries, and lists what you left out by name separately. (#3043)

## 5.9.12

### Changed

- People profiles now add only what a person types in Ask › Chat or into Knowledge, in the words they typed. What is said by voice or in the terminal is still remembered, but not on a profile. (#2949)

### Fixed

- On brAIn's page, the morning brief, the weekly report, the phone brAIn writes to, the quiet hours, a card's own times, stopping a check and Undo after an answer now need a person, not a command brAIn runs itself. (#2949)
- An approval asked for in Minecraft, and the Yes to muting a rule or following a new one, can no longer come from a command brAIn runs on its own. (#2949)
- "brain memory consolidate" in the terminal adds to People profiles again. (#2949)

## 5.9.11

### Added

- Ask brAIn what somebody asked by voice, in the chat, the terminal or Claude desktop: it now finds it, with who spoke, the device and the room where that is known. (#2991)

### Fixed

- When a voice request stops before its answer, brAIn now tells you what it had done, what gave an error and what it did not see finish. (#2990)
- When Claude ends a voice request without a word, brAIn now says what it did ("I turned off den lamp.") instead of "Done.", says so if a step gave an error, and records that there was no reply. (#2990)
- With a short timeout set on a voice agent, brAIn now says it is on it before Home Assistant stops listening. (#2990)
- With fast voice mode off, a request that was done but ends without a reply is no longer answered with an error or run a second time. (#2990)

## 5.9.10

### Fixed

- When brAIn could not read your reply on a card, the card says so and lets you ignore it for the reason you gave. (#2900)
- brAIn is now told that "we don't care about this one", typed on a card, means Ignore, with your words as the reason. (#2900)

## 5.9.9

### Changed

- Notes opens on your newest note. brAIn's own list sits below it, and reports about brAIn itself are a short count with one button to the full list. (#2899)
- The card about brAIn's own files now says in plain words which folder is large, what is in it, and whether it can go or you should ask brAIn first. (#2955)

### Fixed

- brAIn's screens and Home Assistant's status now name the same problem with brAIn. A part that has stopped comes before a waiting restart or a pause. (#2901)
- A sensor that starts reading oddly gets its card even when several others are already on your list or answered. (#2953)
- Putting a whole room back with one press now counts as undoing an automation once, not once for every light. (#2956)

## 5.9.8

### Changed

- Reports, and the to-dos made from them, now say in a few plain words how brAIn knows, such as "from the weather forecast", and say the same on every screen. (#2958)

### Fixed

- A to-do that an older version named after the check that found it no longer shows that check's name. (#2958)

## 5.9.7

### Changed

- brAIn asks about turning a kind of report off one question at a time, and about bringing one back one at a time. A question about bringing one back shows what it last held back. (#2959)

### Fixed

- When brAIn is looking into one problem and finds a separate one on a second device, that one now gets a look of its own, and stays when you finish the first. (#2960)

## 5.9.6

### Changed

- When one of your own dashboard cards cuts off text or has buttons too small on a phone, the dashboard asks about the repair in one note, not in Needs you. (#2957)

### Fixed

- BRUH Browser's status goes back to idle an hour after an errand ends, so an old failure no longer looks like one happening now. An automation that reads the outcome later should read `last_result`. Restart Home Assistant after updating. (#2915)
- Ask brAIn how long a 3D file takes to print, and it gives the time and weight shown on the Files page and says when they are an estimate. (#2924)
- A task that breaks off now fails within seconds with a reason. When three in a row go wrong without being refused or stopped, brAIn's health says so until one works. (#2952)
- brAIn can now read what happened in an automation or script run that ended in an error. (#2951)

## 5.9.5

### Changed

- A door used all day is one Timeline line you can press for every opening, and appliance and app faults have their own heading, Device problems. (#2904)

### Fixed

- On a phone, the section you choose is shown whole and at full strength in its row, and an edge only fades where more is hidden. (#2902)
- Last night now names what changed first. A door, window or lock that its Zigbee or Z-Wave network has not heard from for over a week is said as that, not as open or unlocked, and one that has simply been open for over a week is said as that too. (#2903)
- The media button says "1 paused" when nothing is playing, and brAIn can check your own media cards so a paused screen is no longer counted as playing. (#2905)
- The panic button's question now fits inside its button, on a phone and on Home Assistant dashboards. (#2906)
- A room or floor with many scenes now shows them on more than one line, so names are no longer broken and buttons no longer overlap. (#2908)
- A plug that brAIn knows powers a machine now says whether the machine is running, idle or on standby, and an idle one is no longer counted as active. (#2909)
- The weather card no longer says rain is unlikely while it is raining or rain is forecast, and it says when a forecast is still loading or did not load. (#2910)

## 5.9.4

### Fixed

- Home Assistant's AI tasks get an answer again. Since 5.9.2 every one timed out. The same goes for the `brain.ask` and `brain.run_task` actions, scheduled insights, the Minecraft companion, and what the other BRUH apps ask brAIn. (#2952)

## 5.9.3

### Changed

- In Morph, turning off a switch that brAIn knows powers a machine, such as a computer, asks for a second tap while the machine may be running. (#2878)

### Fixed

- brAIn no longer restarts over and over while taking pictures of its own screens. While the Development loop is on, Diagnostics says when one release keeps starting again. (#2948)
- A new check's finding gets its first look as soon as Claude's usage limit resets, and Diagnostics says when findings wait for that reason. (#2887)
- While Home Assistant still needs a restart after a brAIn update, Diagnostics names the checks waiting for it on that line, not as a separate fault. (#2888)
- House checks keep running on time while the development loop takes pictures or looks through apps, and Diagnostics no longer calls them stuck for it. (#2901)
- On a house with thousands of devices, brAIn no longer freezes while hiding names in its report pictures, and the Timeline pictures are taken. (#2945)
- Voice sends a late answer to your phone while the alarm is armed, says why it could not answer, keeps an answer about another service's sign-in, and gives the same outside temperature as your dashboard. (#2873)
- Scheduled events leave a change you made alone, name a door that was opened again, and say plainly when one never closed. One damaged event no longer stops the others. (#2874)
- After Undo, your next Yes or No to a dashboard suggestion counts, and a skipped nightly job that was overdue can be put back. (#2876)
- Filling a house book chapter in again keeps the lines that are still true, a sentence with "Dr." or "No. 4" is no longer cut in half, and a Yes no longer saves the question itself as a memory. (#2875)
- Settings › Permissions shows your saved choice from the start instead of "Ask first", and an everyday word in somebody's name is no longer replaced throughout a report. (#2879)
- A door, person or device that only lost its connection keeps the time it really changed, and brAIn no longer takes a restart for the moment a device went silent. (#2877)
- The paused notice says your total Claude use reached the limit, names on the Timeline fit on a phone, and a house book line no longer shows the same label twice. (#2882)

### Security

- Approving an action, raising the budget, feature switches, mutes and people's profiles are now only for a person, not for a command brAIn runs itself. (#2872)

## 5.9.2

### Added

- Many To Do items raised by a house check, mostly about setup and devices, close themselves once the check finds them put right twice. History says why and has an Undo. (#2699)
- A note in Insights can ask you one question: press an answer or type one, and the note shows what you said. The question also waits in Needs you. (#2714)
- The weekly report names any part of your backups that grew by more than 1 GB, by how much and over how many days, once for each growth. (#2751)
- Notification settings now let you choose phones, sound and quiet hours for safety, chores, kids and everything else, and automations can send by kind instead of naming a phone. (#2783)
- brAIn tells you when one of its own regular jobs, such as the weekly report, has stopped coming, with the reason, and drops it once the job comes again. (#2745)
- The morning brief says once a year when it is the longest night, the longest day, the first frost, or the first day the heating runs. (#2807)
- The Timeline opens with one sentence about last night: what was opened or unlocked and when, or that nothing was. Press it to see that night's events. (#2809)
- When your alarm is armed for home or night with somebody home, brAIn treats the house as asleep from 21:00: it checks the doors, keeps ordinary messages for the morning and holds the brief until you are up. (#2764)
- A home run from wall buttons and an alarm keypad now gets a usual wake and bedtime too, and brAIn says which one it measured them from. (#2709)
- Scheduled events now also lists holds, held messages, snoozed cards and brAIn's nightly jobs, each with a way to stop, skip or bring it back, and Morph's Coming up shows timed actions with a Stop. (#2806)
- People shows what Knowledge holds about each person on their card, and an adult can add a child whose notes the adults here can edit. (#2727)
- Each child can have their own Minecraft bedtime: a time and the evenings it applies. brAIn says when ten minutes are left, then goodnight by name. (#2812)
- When an update changes a prompt you have your own version of, Instructions marks it Behind and shows what changed, so you can add it to yours. (#2835)
- brAIn's rules for building cards now say to keep finding a device's readings after its entities are renamed, and to say when an option you set cannot be used. (#2789)
- A Scenes card can now give scenes your own names, show them as chips or rows, and group them under headings, on Morph's page and on Home Assistant dashboards. (#2815)
- Dashboard rules can now be about one room or card, and brAIn checks how a changed card on Morph's page looks on a phone before saying it is done. (#2787)
- When brAIn builds a card from now on, its rules say a moving desk or blind must stop when you let go, and cutting power to a running machine must take a second tap. Cards you already have stay as they are until you accept the offer to check them. (#2739)

### Changed

- Needs you now says brAIn's questions about how to talk to you are about that and can wait, so the page shows only one count of questions. (#2620)
- Notices that need nothing from you no longer count on Needs you, and every question has a Dismiss that records nothing. It is not asked again, apart from a card repair, which Dismiss puts off for a week. (#2723)
- brAIn's own list in Insights › Notes now shows what is next, what waits for you, what waits for a fix or an update, and what is scheduled. (#2779)
- Knowledge now shows full sentences that name what they are about, with your own words or the question you answered underneath. (#2621)
- Every fact on Knowledge says what it is about, and opening one shows when it was last confirmed, when it was last used and what replaced it. (#2804)
- With the Learning loop on, brAIn studies one topic a week, keeps one fact per calendar event and drops it 30 days after it ends, and the weekly note says what it learned. (#2803)
- Minecraft settings look like the other sections, each family box carries the person's name, and bedtime is picked by name and said in words. (#2725)
- The switch in the header now offers Auto, Light, Medium and Dark, changes only the screen you press it on, and replaces the "When it is dark" setting. (#2722)
- Asked what it decided not to say, brAIn now lists one device once, with the number of its entities, so older decisions fit in the answer too. (#2851)
- Settings › Dashboard › History now says what was edited outside the dashboard, shows an hour of those edits as one row that opens, and skips updates that changed nothing. (#2824)
- Dashboards with custom cards open faster: card code is compressed and downloaded again only when it changes. (#2821)
- While brAIn works on your dashboard, each line says in plain words what it is doing, without commands, file paths or codes. (#2825)
- A request typed on a card that is really about the page is now carried out straight away, with Undo, instead of asking you to press Just do it. (#2826)
- Your own changes to the Morph dashboard's code stay in use through an update, and one is paused only when it really clashes with the update. (#2685)
- Converted dashboards no longer repeat brAIn's cases in every room, and Morph's page loads only the card files it actually uses. (#2788)
- brAIn offers to check your own dashboard cards so that a card's question box sends it only what you typed, not the card's own notes joined on. (#2790)
- brAIn's rules for building media cards now say to list each TV once and not to count an idle player as a screen that is on. (#2630)
- brAIn's rules for building sleep cards now say not to call an older night's total 'last night' once the next night has begun. (#2629)

### Fixed

- Updates to check lists only changes you can try yourself: each line says what you see now and which page to open. Changes with nothing to try are left out. (#2586)
- History now says "You said" only for your own words and "Noted" for words brAIn wrote, and brAIn no longer learns from its own notes as if you had said them. (#2726)
- Undo after Dismiss on Updates to check brings the whole card back, with its lines and its own buttons. (#2871)
- The house book leaves out a line that only describes a switched-off automation until you switch it on again, and marks any other line about it as switched off. (#2623)
- A rewritten house book leaves out automations that are switched off, repaired faults and things that were only true for a while, and uses the newest of what brAIn has learned. (#2837)
- The count of what needs you is the same number everywhere, and Home Assistant's sensors and Ask can now say how many of each kind make it up. (#2852)
- A message your phone's push service refuses is now recorded as "did not arrive" with the reason, which brAIn can tell you in Ask, and an urgent one also appears in Home Assistant's own notifications. (#2805)
- The morning brief and the weekly report are told when a sensor or feed has not updated for over a day, and to leave it out rather than give it as today's. (#2782)
- After a quiet morning the panel says brAIn looked and had nothing to say, and an older morning brief is shown with the date it was written. (#2581)
- A question that is not about your house no longer leaves a card on Insights, and older answers that hold nothing about your house are no longer shown. (#2585)
- After Home Assistant restarts, the Timeline shows one line saying when it restarted, not a row for every door, light and blind that came back unchanged. (#2624)
- The line about what the house is doing no longer calls a door open when the lock on it reads locked, and leaves out sensors you told brAIn to ignore. (#2622)
- A TV showing art is no longer said to be playing, and after Home Assistant restarts the Timeline keeps the time a lock was really unlocked. (#2724)
- From 21:00, arming the alarm with somebody home settles the house for the night, some of each day's readings are kept for the evening, and a weather service that is down is not shown as weather. (#2694)
- A freezer inside its range, or a room sensor whose same drift brAIn already looked at twice and let pass, no longer starts a look or sits waiting for budget. (#2849)
- When brAIn leaves a sensor alone that has sat on one value, it now says how long it has really held it and which rule let it pass. (#2847)
- Lights changed by a scene or script you press yourself are now counted as your doing, not as the scene's. (#2675)
- Changes made by brAIn or another app are no longer shown or learned as if a person had made them. (#2583)
- Playing Minecraft no longer pushes house changes out of History; failed changes say so, and a new Can be undone button shows only what you can still put back. (#2693)
- When the end of a timed action does not go through, brAIn tries again for up to six hours where that is safe, leaves alone what somebody has changed since, and says on your phone, if one is set up for notifications, when it still has not worked. (#2671)
- Every change in History now says whether it went through, including commands from the terminal, tries that failed, and changes brAIn took back by itself. (#2763)
- What you teach brAIn is no longer lost when its memory document fills up; brAIn still finds it, and anything you delete stays deleted. (#2667)
- After you correct something, brAIn gives the new fact first, and marks the old one as replaced when it next tidies its memory. (#2668)
- Chats no longer loses your older conversations to brAIn's own background runs, so one from more than a month ago still opens. (#2710)
- What you ignored, muted or put off stays out of new cards, briefs, weekly notes and conversation notes, unless it is about safety, and each month's first weekly note lists your mutes. (#2778)
- Saying Yes to one of brAIn's older questions no longer saves the question itself as something it knows; older questions that a Yes could not turn into a fact are taken off the list. (#2674)
- Suggestions, settings and diagnostics now write times and dates like every other page, and a quoted reply or saved note is shown exactly as it was written. (#2838)
- Asked how it is doing, brAIn now gives its session and weekly usage with reset times, and every usage pause of the last day with its cause. (#2848)
- When the choices the Minecraft companion offers never appear in the game, it now says them in chat by number. After several in a row Diagnostics says so, and Settings says why. (#2729)
- Settings > Personality now shows each trait under its name in plain sentences, writes dates as dates, and says a voice is set only when one is. (#2625)
- Settings names what each button runs, shows every camera's device and room, lists a refused suggestion once, and counts the problems it actually shows. (#2728)
- Restarting brAIn, even several times during a slow start or on a slow memory card, no longer makes a good release look broken and get taken back. (#2845)
- The development loop no longer reports a fault because Home Assistant was restarting at that moment; it reports one only when a later try, at least half an hour on, still gets no answer. (#2855)
- A Home Assistant restart still owed after an update is no longer sent as a fault report of its own. Reports about other faults mention it instead. (#2856)
- The dashboard's service rests while nothing changes, instead of checking its whole history and reading every dashboard again every two seconds. (#2711)
- An open dashboard no longer reads everything again every minute; it reads only the part that changed, and nothing while the house is quiet. (#2682)
- Answers to the dashboard's suggestions, its lessons and its use records are no longer lost when two things are saved at the same moment. (#2792)
- When you delete a dashboard in Home Assistant, brAIn stops keeping it a day later and moves its last version to an archive folder. (#2822)
- Turning a dashboard into Morph's cards keeps cover groups and fan groups as Morph cards, and Home Assistant's card picker lists both by name. (#2828)
- Updates now bring Morph's newer theme colors to every house, keep any color you changed yourself, and list what moved in Settings › Dashboard › History with Undo. (#2820)
- After Home Assistant restarts, Morph's cards no longer show the restart as the time a door closed, a person arrived or a device went offline. (#2818)
- A scene is no longer shown as current after its lights are switched off, even if it left one lamp off or a bulb is not answering. (#2817)
- The ages in an opened garage, lock or alarm card say when something really changed, not when its device reconnected or Home Assistant restarted. (#2627)
- On a phone, Coming up shows how many things happen at once inside the dot, so the number no longer covers the event's words. (#2823)
- A BRUH Bambu Studio printer's tile now says what the printer is doing and when to take a finished print off, and an opened card with nothing in it says so. (#2628)
- Morph's cards on a Home Assistant dashboard now use the dashboard's own font, and lock, garage, vacuum, panic, alarm and thermostat cards are no longer cut off. (#2683)
- A siren's tone menu and volume slider are now tall enough to tap easily on a phone, and brAIn's rules for building cards cover edge spacing, strike-through and unsplit times. (#2791)
- When one of your own dashboard cards needs a repair, the case in Needs you now says what is wrong, where the card is and what Yes changes. (#2854)
- Every rule you have given the dashboard is now sent with every change you ask for and with every set of variants, however long the list is. (#2681)
- Say the opposite of an earlier dashboard rule and the new one replaces it, with Undo. If two old rules disagree, a later learning pass asks which one holds. (#2684)
- When updates add rules for dashboard cards, the suggestion to check your own cards now keeps every new rule until that check has finished. It names as many as fit, and brAIn checks against all of them. (#2827)
- Morph's rules for your own cards now call a lock that is not answering offline, never unlocked, and a restart no longer makes brAIn's text look out of date. (#2738)
- Morph's rules for your own cards now stop last evening's sentence from leading a card after 5 AM, and drop it once the door it covers is closed or locked. (#2631)
- The weather card says rain is unlikely only for the hours its forecast covers, and brAIn offers to check your own weather cards for a missing forecast shown as dry. (#2626)

## 5.9.1

### Added

- brAIn can add what it learns later to a report it already sent, and no longer sends the same problem twice in one day. (#2836)
- When an update brings a fix that a change to brAIn's page was standing in for, brAIn suggests once that the change can come out. (#2808)
- Settings, Developer has a list of names to keep out, such as a surname, a child or a neighbour. They are replaced in every report and picture brAIn sends. (#2743)
- The Screens check also reports separate buttons that touch each other. (#2839)
- Each rule you ignored now shows since when, who ignored it and how many reports it has held back; brAIn asks once about one ignored for two months. (#2697)
- brAIn now tells you when a safety automation can never run because its trigger or condition waits for something its sensor never reports. (#2746)
- brAIn now lists the automations whose time limit is lost when Home Assistant restarts, and can add a regular check that survives one. (#2747)
- brAIn now tells you when an automation clears a phone notification by a tag that nothing sends, and names the closest tag that is sent. (#2811)
- brAIn now notices an integration that logs the same warning all day, and names the integration, what it is about and the repeated line. (#2698)
- When BRUH Task Manager says an app is running away with the processor, brAIn now reports it in Needs you and clears the report when it stops. (#2799)
- Add a device and, within a day, one card offers a name and a room for it, in a table you review and can undo. (#2780)
- Once a month, one card says how much old history Home Assistant keeps for nothing and which energy meters jumped. Its button cleans it up, and always waits for you to press Apply because it cannot be undone. (#2752)

### Changed

- Each app has one Screens report that every release updates, and Screens and release-health reports no longer use up your daily limit. (#2800)
- brAIn photographs every tab with each release and the sections of Settings a few at a time. Pictures of Ask show an example conversation, never yours. (#2721)
- When brAIn is asked to print and a print may still be on the plate, it passes on the printer app's question and starts only when you say the plate is clear. An automation that starts a print waits for the same answer. (#2785)
- brAIn looks at things that are not urgent less often when few of those looks lead to a card you confirm. Diagnostics shows the figures. (#2701)
- A 3D print paused overnight is one line in the morning brief, and a print whose camera sees nothing for ten minutes gives one card that clears itself. (#2781)

### Fixed

- When the list of waiting reports is full, brAIn turns a new one away and tells you, instead of losing an older one without a word. The daily limit counts every report sent in 24 hours. (#2664)
- An answer to an older report reaches brAIn even after newer reports have pushed it off the list, and on days with nothing to send. (#2666)
- A report made while pictures are being sent is kept at once and answered within seconds, and a restart in the middle no longer sends reports twice. (#2840)
- In the pictures brAIn sends, a place called Work no longer blacks out every sentence with that word in it; only the place's name is covered. (#2720)
- Reports read as English again when a place or a phone has an everyday name such as Work or Phone. People's names are still always replaced. (#2665)
- Pictures of the other BRUH apps' cards show the cards again, a card that cannot be drawn is listed as an error, and an app without screens says so. (#2719)
- The previews of the BRUH Garden, Print, Bambu Studio and Boxes cards draw the cards, and a card that cannot be drawn says why in one sentence. (#2648)
- A page with a row of pictures that scrolls sideways is no longer reported as wider than the phone, and every picture in it is still covered. (#2615)
- One card you confirm no longer makes brAIn treat that thing as serious from then on, and marking a report wrong undoes such a conclusion at once. (#2696)
- Marking an odd reading wrong no longer hides a different fault on the same device later, such as the sensor going silent. (#2695)
- A fridge or freezer that stays warm for an hour is reported even if you once marked a short defrost peak as not a problem. (#2663)
- "Stop reminding me" about frost now lasts until the cold season is over and says so, and one door left open gives one card instead of two. (#2802)
- Ignoring Wi-Fi drop-outs no longer hides a Z-Wave or Zigbee sensor that has gone silent; the two are separate rules now. (#2679)
- A noisy night no longer uses up the day's closer looks: they are spread over the day, and leaks, locks, doors, food and overheating go first. (#2672)
- A fridge or fermentation probe going up and down around its automation's limit no longer keeps brAIn busy. One that rises well past it still does. (#2700)
- When somebody undoes what an automation did, brAIn now considers it once, and knows when it happened and how soon after the automation. (#2582)
- Settings opens on what you saved. For a moment, or longer on a slow connection, it used to show switches as off and limits at their defaults.
- A cold pipe or air duct no longer raises an urgent “room is getting too cold” alert. All cold pipes share one warning card, and cold pipes never hide a room that really is freezing. (#2662)
- In a room with several doors, brAIn now matches each lock to its own door's contact sensor by name, so a locked, shut door is no longer called open. (#2702)
- A battery sensor that has gone silent is listed once, with the day it was last heard and its battery type, and its Morph tile is dimmed. (#2749)
- A dehumidifier that stopped weeks ago while the air is still damp is reported, with the day it last ran. (#2748)
- A freezer or fridge far too warm for food for 45 minutes gives one critical card and one urgent message, whatever you muted or answered before. The card says at what temperature it clears, and tells you again only if it gets a good deal warmer. (#2750)

## 5.9.0

Two features that spent Claude runs and almost never led to a useful card are
gone.

### Removed

- brAIn no longer asks Claude about ordinary changes as they happen: a door, a
  light, somebody arriving. Something odd that starts and ends between two
  house checks is no longer noticed.
- brAIn no longer asks why you did something by hand. The **Ask why you did
  something** option, **Ask now** in ⚙ › Developer and `brain why` are gone.
  What it already learned stays in Memory.

### Changed

- Leak, smoke, carbon monoxide and gas alerts still reach your phone at once,
  without asking Claude. Changes on your protected entities are still looked at
  straight away, and the house checks still run every six hours.

## 5.8.0

### Added

- House pages, in **Memory › House book**. brAIn writes a page each about up to
  five rooms, systems and devices it knows the most about. Every line names what
  it came from, and you can edit, delete or add lines; yours are kept through
  every rewrite.
- A page shows where two things brAIn was told disagree, and marks a line whose
  source is no longer in the house.
- Nothing is written until you select **Write the pages**. After that brAIn looks
  once a week and rewrites only the pages whose facts or automations changed, in
  one Claude run. The page says how many tokens the last run used.

## 5.7.0

Nothing you see changes in this release. It rebuilds the inside so that later
changes are smaller and safer.

### Changed

- The panel's server was one file of 39,493 lines. It is now one file per area
  of the house, 1,400 lines at most, with the same pages and the same answers.
  The page's own script (24,485 lines) is split the same way.
- A crash report names the area it happened in, such as `areas/chat.py:120`.
- brAIn's own development loop reads each fix for cheating before it is
  released rather than after, and releases brAIn at most once a day unless a
  fix is urgent. Fewer updates, and fewer restarts that end your terminal.
- Every change to brAIn is now checked by opening it in a browser and doing the
  everyday jobs: answering a card, undoing it, asking a question, changing a
  setting.

## 5.6.6

### Added

- Print a part you designed in Claude. With the Claude connector on, Claude hands the finished design to BRUH Bambu Studio 0.7.0, which builds it on the Design tab, slices it and prints it when you ask. Voice cannot hand one over.

## 5.6.5

### Added

- Diagnostics shows what brAIn's folders and your newest backup take up, and brAIn says when one of its folders grows fast. (#2751)
- The restart card in brAIn has a Restart Home Assistant button. It asks first, and says why on the card if Home Assistant refuses. (#2744)

### Changed

- What brAIn reads at the start of every conversation is about half the size on a large house, and keeps what you asked it not to raise, which a long memory used to push out. (#2713)
- brAIn writes far less to Home Assistant's database, keeps its counts across updates, remembers what you muted, and no longer calls an unanswered message ignored. (#2833)

### Removed

- Attributes that changed by the minute (`published_age_minutes`, `published_age_seconds`, `loop_age_s`, `heartbeat_age_s`, `uptime_s`) are gone from brAIn's entities, and the usage sensors carry `last_updated` only when a reading is old. A template that reads one finds nothing. (#2833)

### Fixed

- Updating Claude Code no longer leaves old downloads in brAIn's folder and backups, and a large pile left by earlier versions is removed at the next start. (#2670)
- brAIn now clears what finished programs leave in its folder once a day. Your sign-in, your chats and anything you saved are never touched. (#2688)
- The browser sensor now says how the last errand ended for every ending, including one stopped by Claude's usage limit. (#2636)
- On a first install, brAIn's setup is offered in Home Assistant once the restart lets Home Assistant find it, instead of causing an error beforehand. (#2797)
- Choosing a stronger model no longer means brAIn looks closely into fewer things: it uses that model first, then Sonnet, and Settings says how many a day. (#2690)
- If one of brAIn's own files is damaged, brAIn keeps it, says once what was lost and what to set again. A failed press now answers in plain words. (#2834)
- brAIn no longer loses track of which version Home Assistant has loaded, and its notices name only the version installed now. (#2832)

## 5.6.4

### Added

- Ask brAIn for a food label with a weight or how long it keeps, and it prints BRUH Print's dated Food label. (#2813)
- Diagnostics now lists whether the chat, voice, tasks and cards each have brAIn's Home Assistant tools, how many, and when that was last checked. (#2737)
- Ask brAIn to give an item, game mode, skin or message to a Minecraft player who is off, and it happens when they next join. (#2784)

### Changed

- Ask brAIn for the log since a time or the last restart, and add or remove one voice name without retyping the others. (#2810)
- brAIn can reload any part of Home Assistant that has a reload, and can give an entity or device back its original name. (#2801)
- Home Assistant's AI Task requests to brAIn now use far less of your Claude allowance, and still read the house when the answer needs it. (#2703)

### Fixed

- brAIn reads Home Assistant's error log again on newer versions, and says so when the log is in a form it cannot read. (#2673)
- brAIn finds errors further back in another app's log, counts each one once, and `ha log addons` shows as many lines as you ask for. (#2691)
- Giving a device another voice name no longer stops Assist from answering to its own name. (#2707)
- Dashboard changes now say which dashboard they really touched, and restoring one can be tried first without changing anything. (#2830)
- If brAIn's Home Assistant tools get switched off in the terminal, brAIn says so within a minute and a Switch on button brings them back. (#2644)
- Very long task answers now arrive whole, and a task can notify through a notify entity as well as a phone's notify action. (#2831)

## 5.6.3

### Added

- brAIn answers a long voice request later, on the speaker you asked or on your phone, and knows your household's names, including ones you corrected. (#2777)

### Fixed

- A voice request that takes minutes is no longer cut off: brAIn says it is on it, keeps working for up to ten minutes, then tells you the answer. (#2704)
- After a voice request is cut off, the next thing you say is answered on its own; brAIn returns to the first request only if you ask. (#2717)
- When Claude's usage limit is reached, voice says when brAIn is back instead of reading out Claude's error, and an automation is no longer handed that error as an answer. (#2715)
- New voice conversations start quickly again after your rooms, devices or brAIn's memory change, instead of being slow from then on. (#2705)
- Voice no longer forgets your rooms and devices for a few minutes when Home Assistant is briefly slow or restarting. (#2716)

## 5.6.2

### Security

- brAIn's page now refuses one of brAIn's own sessions that tries to change the house rules, switch on No limits or acting without asking, add a camera or calendar brAIn may look at by itself, or remove a tripwire. You change them there as before. (#2686)

## 5.6.1

### Fixed

- When Home Assistant does not answer about a light, cover, switch or player while one of that kind is protected, brAIn now refuses instead of risking a group that contains it. (#2692)
- brAIn's background runs no longer load every connector of your Claude account, so they use less of your plan. Chat and terminal keep your connectors. (#2712)

### Security

- The keys Home Assistant uses to reach brAIn can no longer be read by brAIn's own sessions, and the Claude connector refuses new sessions while its switch is off. (#2687)
- brAIn now refuses to open files that hold passwords and keys, and says why. A voice assistant is also told which Claude model it runs on. (#2718)
- Clearing every conversation at once with brain.clear_conversation now needs a Home Assistant administrator. Anyone signed in can still clear one conversation they name. (#2656)
- Passwords, keys and tokens given to brAIn's admin actions no longer reach Home Assistant's log through the line brAIn writes for each action. (#2708)
- A study session that runs out of room now finishes with the same read-only tools it started with, instead of wider ones.

## 5.6.0

### Added

- **Ask brAIn to slice a plain model file for a printer.** Name the printer, the filament tray, the material, the plate or the infill, and it is sliced with Bambu Studio's own profiles. brAIn used to ask for profile names. Needs BRUH Bambu Studio.
- **Name a new floor and a new group in the Morph dashboard's Edit.** They stayed "New floor" and "New group" until somebody edited the file.

### Changed

- **A script runs by voice only when you expose it to Assist.** brAIn took every script as exposed, and battery, leak and smoke sensors too, which Home Assistant does not do by itself. If something stops working by voice, switch it on under Settings › Voice assistants › Expose. This is for agents set to *Voice assistant*, the level a new agent starts at.
- **What you switched off under Expose is off for brAIn's voice agent too.** It still saw and controlled a light, switch, cover, scene or media player you had switched off there.
- **An Access switch that is off now refuses that folder.** Off for `/share`, `/media`, `/backup`, other apps' configuration or local apps, Claude's file tools are refused the folder in the chat, the terminal and automations. Before, brAIn only stopped taking ownership of it. A shell command can still reach it.
- **An account sign-in goes ahead of an older pasted key.** After an old key or token had died, signing in again said "connected" while the chat and the cards went on using the dead one. Nothing you saved is deleted. A sign-in is also checked as soon as it finishes, so "sign-in failed" no longer stays over one that worked.
- **Your conversations are no longer in Home Assistant backups.** Chats you had deleted, and since 5.5.115 a copy of every chat with its pictures, were in each one. **The backups you already have still hold them**: delete the ones you do not need, or keep them somewhere private. After restoring a new one, brAIn keeps its memory but not your past chats.
- **No limits can only be switched on by a person, in the panel.** A session with a shell could switch it on for itself, which took the protected list and your house rules off everywhere. What you have chosen stays as it is.
- **While you protect anything, brAIn does not hand a sentence to another assistant.** Home Assistant's own assistant, Google or Alexa would act on "unlock the front door" without looking at your list. brAIn uses the device's own action, which is checked.
- **The protected list is followed further.** Groups, a script inside a script, speakers that play together, the relay behind a garage door, a light show's end scene and Z-Wave, ZHA or deCONZ commands, on their own or as a step in a script, are checked for a protected device now, and so is a device that is part of another one. brAIn may refuse something it did before; it says what is protected, or that it could not tell.
- **House rules catch more ways of doing the same thing, and brAIn asks when it cannot tell.** "Never open the garage" also covers a position, a toggle, a group, a script and a scheduled event.
- **Saving a camera picture follows your camera list.** A voice request or an automation's task that saves a snapshot or a recording is refused unless the camera is ticked under ⚙ › Sources, and it counts toward the day's looks.
- **With `auto_generate_context` off, brAIn leaves `/config/CLAUDE.md` alone.** Saving a personality or filing memory wrote it anyway. A `CLAUDE.md` you wrote before installing brAIn is kept as well.
- **Restore in Morph takes back the dashboard, its cards and its code, and nothing else.** Lessons you wrote since and your Home Assistant dashboards stay as they are.
- **A deleted chat is really gone about half an hour later.** It waited in brAIn's trash, pictures included, until you deleted another one.
- **For your automations:** *Gone quiet* and *Came back* also watch what you add to a label, an area or a device later. `brain.add_todo`, `brain.intent` and `brain.check` fail when nothing could be written, where they said it was done. The two "Usage Resets At" sensors read unknown between sessions.
- **The option texts say what the options do.** `enable_insights` off stops the insight cards, not every Claude run; **Automatic insights** in ⚙ › Model & usage pauses the rest. An empty `model` lets brAIn pick a model for each job.
- **The chat asks in words before it uses one of your house's tools**, not "mcp__brain__call_service". In a voice agent's settings, *Usage limit sensors active* is now **brAIn's own entities active**, which is what it switches.

### Fixed

- **A leak, smoke or gas detector that stops answering no longer ends its own reminders.** Going offline was read as "clear", so a leak detector that drowned in the leak silenced it. The card now says it stopped reporting, and the reminders go on until it reports clear or you answer.
- **A leak alarm gets through when the phone is gone or the disk is full.** It goes to Home Assistant's own notifications then, and the phone is tried again. A leak that lasts through a restart is one card with one alarm.
- **A leak or smoke alert you have answered is not sent again a minute later.** Answered before brAIn's next look at the house, the same alarm was taken for a new one. A sensor that trips again still gets a new alert, also within minutes of a **Snooze**, when it was silent.
- **An emergency playbook sends its message even when a device fails.** The steps ran one after another with the message last. A playbook you already accepted is offered once as an edit: accept it. The leak message no longer says the water was shut off when nothing could shut it.
- **Something switched on for a while is switched off again even when its device fails.** A scheduled "water for 90 minutes" skipped the closing step after a slow valve reported an error, and `brain.turn_on_for` gave up on a plug that was offline at that moment. The closing step runs now, and a plug that returns within six hours is put back.
- **Messages held through quiet hours are not lost when they cannot be sent**, and the morning message leaves out what you fixed or snoozed overnight.
- **Your automations load on Home Assistant 2026.10 and later.** One automation with a brAIn condition in it stopped every automation in the house from loading, and brAIn's two triggers never fired.
- **brAIn starts without internet, with a busy Supervisor, and with packages to keep.** An outage cost five minutes at each start, a Supervisor that timed out ended it, and any entry in `persistent_apk_packages` or `persistent_pip_packages` ended it every time.
- **Memory filing and study sessions work when you signed in with an API key or a pasted token.** Those passes ran signed out. They also use the model brAIn plans for them, or your `model` option, and not your account's default, which can be its most expensive.
- **`ha share push` of a folder only copies.** It deleted everything else in the destination folder. It also refuses a path that leaves `/share`.
- **Undo works for a file that had not been changed in weeks, and after two quick edits.** `brain undo --all-today` undoes today's edits; it took every edit on record.
- **Undo on a fixed card no longer deletes automations you made since.** It put the whole of `automations.yaml` back. Now only what the fix changed goes back, and what you asked for elsewhere meanwhile is left alone.
- **Undo keeps what you saved right after brAIn's edit.** Anything saved within two minutes of an edit, or while a fix was still running, counted as brAIn's own and was undone with it. brAIn keeps a copy of each file as it left it now, so this holds for edits made from this version on.
- **A file change you undo leaves History, and the change under it can be undone too.** It stayed on the list, and the older one asked you to undo that one first. A change you undo with `brain undo` leaves History too. An edit you refused is no longer listed as made, in History or in `brain undo`, and **Show older** skips nothing.
- **Applying a suggestion keeps the changes you made to the automation since it was offered**, and an automation that uses `!secret` keeps its secret.
- **A script that turns off "all" lights runs again when you protect a lock.** brAIn could not see what such a script reaches and refused it. It reads the script's own steps now, and still refuses one that reaches something protected.
- **brAIn no longer saves over your own edit.** An ESPHome file, a Home Assistant dashboard you saved right after brAIn changed it, and facts filed while you had the memory document open could all be lost.
- **A damaged findings or To Do file is kept, not erased.** An Ignore is no longer forgotten because the list of answers is full, and moving to a new machine no longer turns your other answers into Ignore.
- **Clean-ups leave what is only offline.** Lights of a bridge that had not answered counted as orphaned entities, and what a meter counted during a power cut counted as a spike in your energy history. A meter correction starts at the hour you picked, on your own clock.
- **"Tell me when the dryer finishes" works**, and a one-off runs once even when its device does not answer.
- **brAIn can add the first automation or scene to a new house**, and lighting scenes to rooms with accented or non-Latin names.
- **A scene schedule you said no to stays gone.** It was offered again whenever the hour your house gets up moved.
- **A fix that edits a file and reloads takes effect straight away**, and one that fails half way puts back a name or room it had already changed.
- **Restore returns a white lamp to white, closes a water valve and quiets a siren.** History offers no Undo it cannot keep, and says why.
- **brAIn's actions do what they say.** An automation that snoozes itself comes back on, `brain.run_task` with `notify: true` tells you when it is done, and `brain.step` moves a fan one speed at a time and a Fahrenheit thermostat one degree.
- **A task whose run ends with an error always gets an answer.** It was dropped without a word, so whatever had asked waited until its own time ran out.
- **An insight job no longer sends its report again after every restart.** A Camera check job keeps its cameras when you change its settings, and an emptied time, prompt or notify service stays empty.
- **Removing or replacing a voice agent leaves brAIn as it was.** It could take away the sidebar entry, the notification buttons, the to-do list and the sensors. If yours are gone, open an agent's settings and switch **brAIn's own entities active** on.
- **In Home Assistant:** a to-do you tick off stays ticked, the *Restart required* repair says why when Home Assistant cannot restart, two `brain.study` topics asked for together are both studied, and the forms for a job or an agent say what is wrong.
- **A print, a backup, an update or an import is no longer called failed while it is still working.** brAIn gave up after 15 or 30 seconds, so labels were easily printed twice.
- **Better answers by voice.** brAIn looks before it says something is not exposed, "when did the garage open?" is answered on your own clock, "what did we pick today?" with today's harvest, and "off" always turns a light off. Voice also starts when `memory.md` was saved in another encoding.
- **On a current Home Assistant, brAIn can again add and rename people, change your main dashboard, and answer an AI Task that asks for fields.** Another name for Assist no longer takes a device's own name away. A blueprint brAIn imported never showed up: import it again.
- **Two approval requests at the same moment no longer hang the chat**, and a new chat works however many are open. With sixteen running, every first message was refused.
- **An answer cut off by a restart says so**, and Ask comes back to the chat you were in. brAIn shuts down in about two seconds with a chat open; it hung until Home Assistant cut it off.
- **Messages in the chat are no longer lost.** A waiting message goes out when you are in another chat, comes back after a restart and no longer wipes what you are typing. A first message that could not be sent leaves the page as it was, so you can send it again.
- **A conversation is never run in the chat and the terminal at once.** They went separate ways. Switch to terminal asks before it ends an answer.
- **/clear in Ask starts a fresh page**, and a summary Claude Code makes of a full conversation is no longer shown as a message from you.
- **With *Start Claude in the terminal* off, the menu starts Claude again.** It closed the terminal.
- **Chat: smaller things.** A helper's words no longer read as the answer, two devices no longer mix up their chats, the context figure is right for newer models, Enter sends on the list page, numbered steps keep their numbers, and code under a step stays code. **Session details** in the ⋯ menu opens again.
- **The morning brief mentions what went wrong overnight, and the weekly report covers the week.** Both counted from the moment they were written, so a freezer that warmed up at 2 AM was in no brief.
- **The weekly report has its electricity and cost back on a current Home Assistant**, with every meter in kWh.
- **Scheduled reports are made once, not twice.** Most used your Claude allowance twice for one card. A report you delete while it is being made stays deleted.
- **A gas, water or energy meter no longer uses up Claude runs by counting.** Each tick started a look every ten minutes, day and night.
- **A usage limit that has just reopened no longer pauses brAIn**, which it could do for a whole day.
- **Devices are no longer misread as silent or finished.** brAIn read ZHA's clock as UTC, so healthy Zigbee devices looked quiet for hours, and took a washer whose plug had gone offline for a finished one.
- **A suggestion you are trying out counts on Needs you when its week is over**, not before. The page counted it all week, and Home Assistant's own count never did.
- **"Is that normal?" compares with the same hour of the week**, not the whole month.
- **A backup of one app no longer counts as a backup of Home Assistant**, so the "no recent backup" card may appear now.
- **Locks and doors are watched first in a house with many windows**, and the bedtime check runs in houses that settle near midnight.
- **Checks on automations read them as they are.** One dead trigger among several, a step you switched off or a rule made yesterday is no longer a serious fault. Trying one out reads the hour on your clock, and says which part it cannot read.
- **Fewer wrong cards.** Small changes in air readings, air pressure at altitude, an air conditioner set to cool, a silent soil sensor and an app made to run once no longer raise one, and a nearly flat battery gets one card, not two.
- **A card never says "Nothing needs doing now" about a leak, smoke or door sensor**, and a number in its summary is no longer cut: a freezer at -18.2 °C could read "2 °C".
- **Insight cards on a dashboard show when things are fine again**, and charts with live readings keep up. A report that is all fine can be opened and read.
- **Teach, correct and profile people in any alphabet.** In Russian, Greek, Arabic, Hebrew, Chinese, Japanese and others, facts were dropped as repeats and corrections held up the queue.
- **What you teach is remembered.** A lesson followed by "thanks" was skipped, a correction was refused as "Already known", and a filing pass you started yourself stopped the hourly one until a restart. A fact another app leaves in the shared memory folder is read whatever its file is called.
- **Memory: smaller things.** A Yes or No to one of a study session's guesses answers that guess, Clean up never offers something you told brAIn yourself, and `brain memory import` takes an export of up to 16 MB, the memory document included.
- **Rain, wind and calendar days are right** in houses that use inches or mph, and in every time zone.
- **`/config/CLAUDE.md` names your protected entities and takes in what brAIn learns overnight**, and the `additional_directories` option works.
- **A slip in a dashboard file, or a power cut during a save, no longer stops Morph.** It keeps the last version it could read and says what is wrong.
- **Morph no longer says "All closed", "Everything is locked" or "Nobody is home" when it cannot know.** An unlocked lock or an open garage door in a list says so, where it read "Off".
- **A garage door in one of Morph's groups asks before it opens**, and tapping a row in a list opens its history instead of switching the device.
- **"Let brAIn change it" works on the Overview dashboard.** On one Home Assistant still makes by itself, brAIn tells you to take control of it first.
- **Morph's cards work on Home Assistant dashboards.** Rows in a group, alarm codes, the color track, replies to a case and the Ask card did nothing or the wrong thing, and cards went stale after Home Assistant restarted. Thermostat, alarm and narrow lock cards are no longer cut off there; a thermostat with no height set is a little taller.
- **A wall tablet no longer slows down or flashes** on dashboards with Morph's room rail or a hosted card.
- **Morph: what cards show.** Small numbers keep their decimals, Coming up has all of the day's appointments, the US National Weather Service has its forecast, buttons a device does not have are gone, times follow the 12- or 24-hour clock in your profile, and hidden devices stay off a new dashboard.
- **Morph: a request cut off by a restart says so**, and every line you write in `LEARNED.md` is followed and kept. A Yes to a suggestion about the dashboard is acted on even when it could not start at once.
- **In the first setup, a card you untick stays unticked.** It was ticked again within 15 seconds, and Try again did nothing.
- **Settings keep what you choose.** Calendars ticked one after another are all saved, ⚙ › Dashboard no longer cuts off what you are typing, and ⚙ › Minecraft says that it saved. A choice that could not be saved goes back to what is stored.
- **Menus and dialogs work from a keyboard, and a screen reader says what brAIn answered.** Long menus scroll on a phone, To Do fits a small one, and accepting a word in Japanese, Chinese or Korean no longer sends too early. The gear has a name for one, too.
- **Buttons in Diagnostics come back when the run is over**, a test that waits its turn says so, a refused press says why in a sentence without a number in front, and messages name pages that exist.
- **Upkeep:** an update whose safety check did not finish is asked about again, Tidy can add and take back an alias, and the house book's weekly rewrite is not lost and Stop sharing always sticks.
- **Command line:** `ha log` shows the log again, `ha entity set light.kitchen on` turns the light on, `brain undo 0` undoes nothing, `brain memory undo` says what goes with it, `ha entity set` says when Home Assistant does not answer, and `brain doctor --rehearse` and `persist-install` work or say why not.

### Security

- **A website open in the browser inside brAIn can no longer use the panel.** brAIn can open web pages in a browser that runs in its own container, and the panel took a request from there for one of its own. It now refuses a request made by a website.
- **A Home Assistant token added with `claude mcp add` is no longer written to the app's log.** If you added one in brAIn's terminal and have shared a log since, delete that token in your Home Assistant profile and make a new one.
- **`brain.clear_conversation` can only clear a conversation.** Any signed-in user could have it delete a file such as `configuration.yaml`. The `model` and `notify_entity` of brAIn's actions can no longer carry a command or reach another action.
- **Nothing is bought by voice, whichever level the agent has**, and a purchase card can only show the cart that is bought: a shop, price or total that differs is refused.
- **Voice keeps to what you exposed.** A template, an entity id with a path in it or another spelling of a script's name could read or run something that was not. The limit on copies to print, and the rule that a box is never deleted by voice, hold whichever way it is asked.
- **Text brAIn reads no longer counts as you asking.** The report of a background helper was taken as your own words, so a line in a calendar entry or a web page could approve an action.
- **Blocked services and the protected list hold against odd spellings**, in a call, in an automation brAIn writes and in a fix.
- **Problem reports, captures and diagnostics leave out passwords, keys, codes and where you live.** Only a few kinds of token were recognized before. brAIn finds these by their shape, so still read a report before you share it.
- **The house book leaves out codes and passwords written in ordinary sentences**, and a shared page is published again without them. Read it before you share it.
- **Checking an ESPHome device no longer shows its passwords**, and `secrets.yaml` is never copied whole into brAIn's undo copies.
- **A card's chart can no longer load from or send to other websites**, and on a dashboard it is kept apart from Home Assistant. A link in memory can no longer run code in the page.
- **A house change asked for in Minecraft says exactly what would change** before you say Yes: the room, the device and the value.
- **Morph's weather radar gets your home's place to about 10 kilometers**, not 100 meters, and still only when you choose Radar.
- **With the development loop on:** a person's name inside an entity id or a picture is replaced, ordinary words no longer turn into "Person 7", and a report waiting for Send, or deleted, stays at home.

## 5.5.194

### Fixed

- **brAIn says so when its Home Assistant tools are switched off, and switches them back on when it starts.** Choosing Disable for `home-assistant` under `/mcp` in the terminal also took the tools away from the chat and from voice, with nothing on screen to say it. A voice that may not use the terminal answered that it had no controls, and brAIn went on working around it with shell commands. ⚙ › Diagnostics and the health sensor now name it. To turn the tools off for good, use the `enable_ha_mcp_server` option.

## 5.5.193

### Fixed

- The dashboard's learning pass is no longer told to shorten its list of lessons when every line on it is one of yours, which it may never change. Only the lines brAIn wrote count toward the limit. (#2587)
- The dashboard's press counts credit a scene, a picker, an alarm key, a title-row switch and a hosted Home Assistant card to the card they are on, and a section's count is the sum of its cards'. A card is no longer called untouched when its presses were only lost, and presses no card can take are counted as such. (#2588)

## 5.5.192

### Security

- **brAIn's panel answers only Home Assistant's sidebar.** Another app on the same machine could reach it directly on the apps' internal network, without going through Home Assistant's sign-in. It is now refused, for reading as well as for changing anything. Nothing changes for you: the sidebar, the Morph dashboard, voice, the actions, the web terminal's own port and BRUH Browser's shared sign-in work as before.

## 5.5.191

### Added

- ⚙ › Notifications now holds everything about notifications: which phone brAIn sends to, the quiet hours, the morning brief and the weekly report. These were only on Home Assistant's Configuration tab for the add-on. It is the same setting in both places, and what you had chosen is kept.

### Changed

- ⚙ has a new section, **Chat & terminal**: how Ask opens, and how many conversations keep running. Both were under Permissions.
- ⚙ › Diagnostics says each problem once. A background job that had stopped was listed up to three times, and a measurement that had not started said so three ways.
- ⚙ › Personality shows only the header's choice while Personality is off, and leaves out lists with nothing in them.
- ⚙ › Sources and ⚙ › Features say plainly which of the two ways to connect the Claude app can only read brAIn's memory, and which can change your home.
- Insights › Notes counts the suggestions waiting for you and takes you to them, instead of listing them a second time.
- A card no longer carries the word "Feature", and messages that named tabs or switches that no longer exist name the right place.
- A rule you have marked right and wrong about equally reads "mixed" instead of "trusted".

### Fixed

- The quiet hours and the morning brief you choose when you first set brAIn up now take effect. The add-on's own defaults were used instead.
- Clearing the phone brAIn notifies stops notifications at once. Before, they went on until the next restart.
- Changing two of the add-on's settings quickly, one after the other, keeps both.

## 5.5.190

### Added

- Search your chats: a box over the list finds every word you type, anywhere in what you wrote or brAIn answered, in the chat and the terminal alike, and shows the line it was in. It uses no Claude run.

### Changed

- When you ask brAIn about a past conversation, it also finds one by its title, and the search is faster in a house with many long chats.

## 5.5.189

### Added

- Send brAIn a picture in the chat: press the picture button beside the message box, paste a screenshot, or drop a file on the conversation. Up to 4 to a message, with or without words, and a tap shows one whole. Pictures are made smaller on your device first, which also removes the location a phone writes inside a photo. Deleting the conversation deletes brAIn's copies.

## 5.5.188

### Added

- Ask brAIn what is coming up, by chat, by voice or through the Claude connector: "what's on tomorrow?", "when is the dentist?". It reads all your Home Assistant calendars together, in order, up to a year ahead, and "put the dentist on the family calendar, Thursday at 9" adds an event. It cannot change or delete an event.
- Your Home Assistant to-do lists, the shopping list among them, are read and changed the same way: "what's on the shopping list?", "add milk and eggs", "tick off the milk", "take bread off the list". An item already on the list is not added twice, and when more than one list or item fits, brAIn asks which.
- A voice agent set to *Voice assistant* reaches only the calendars and lists you expose to Assist. Nothing brAIn runs on its own can use these tools: what it reads of a calendar unasked is still only what you tick in ⚙ › Sources.

## 5.5.187

### Added

- brAIn can set who a box is for, and list one person's boxes. Needs BRUH Boxes 0.2.0.

### Fixed

- BRUH BRight and BRUH Boxes are still recognised after their store names gained "BRUH". Without this, brAIn stopped watching them for errors.

## 5.5.186

### Added

- ⚙ Settings has a **Scheduled events** section: what brAIn was asked to do once, later, with when each step runs and a **Stop**, and below it how the last ones ended (done, stopped, missed, or failed and why). It refreshes while it is open. (#2560)
- Voice can do something once on a timer: "in five minutes turn off the lamp" is done by brAIn itself, with no automation, and voice can say what is coming up and cancel it. A voice agent limited to exposed entities can only schedule, hear about and stop what touches exposed entities. (#2560)

### Changed

- Voice, the chat, the terminal, the ask bar, Morph's Ask and the `brain.intent` action all make the same choice: something simple to do once goes on brAIn's timer, and something that repeats, or that waits for something to happen, is an automation. `brain.intent` uses the timer only when a person made the call; a sentence an automation sends is still drafted for you to accept. (#2561)
- The ask bar says what it did with a request on a timer, or why it will not do it. Before, it said nothing. (#2561)

### Fixed

- A request for a clock time ("at 11 turn off the lamp") is worked out from the time it is now. (#2561)

### Security

- Each step of a scheduled event is checked against the asking agent's own limits before it is taken on, so an agent's Blocked services list and the Minecraft game chat's limits hold for something done later as they do for something done now. (#2560)

## 5.5.185

### Added

- brAIn reads and changes [Boxes](https://www.bruhautomation.com/boxes/), the new app for the projects around your house. Ask what is overdue, how many hours the yard still needs or what a finished project cost, and have it add, change, finish or undo a box. Voice can do all of that except delete, which is typed. The tools are listed only when Boxes' integration is in Home Assistant, and nothing brAIn runs on its own can change your list.

## 5.5.184

### Fixed

- The morning brief names an automation as what may have switched something on only when it ran at the time of the change (the change's own record, or a run just before it). An automation that can switch the thing but had not run for months, or is switched off, is never offered as the cause, and the Resident's notes on what switches a device now say when each automation last ran and whether it is off. (#2532)
- Morph no longer suggests removing, hiding or moving down a card or a section because it is rarely tapped: glancing at something as the page scrolls, and keeping a control there for when it is needed, are uses no tap count records. After the household says No to one such suggestion, Morph stops offering that kind. Other suggestions are offered as before. (#2535)

## 5.5.183

### Fixed

- When brAIn's Resident has looked at a busy sensor and decided to watch it, further moves of the same kind are counted without a new look. It looks again only when something changes: a state or value it has not seen, twice the earlier pace, a third separate burst, or two weeks. Before, a sensor that flips in bursts got a fresh look every ten minutes that said the same thing. (#2531)
- A look now sees a device's set point as the house holds it now (the helper the automation compares against) and the sensor that automation reads, and a remembered fact that gives an older figure or an older sensor is marked out of date. The house as it is now wins. (#2533)
- brAIn's Resident is now shown the owner's earlier Wrong answers about the things it looks at, in their words. When one says a condition is meant to be that way (it is always busy, it is set up like that on purpose), the Resident does not raise that condition again in other words, and the decision trail quotes the answer it relied on. A different fault on the same thing is still raised: a reading out of range, something that stopped answering or runs far longer than usual. So are high stakes, food, water and safety devices. (#2534)

## 5.5.182

### Fixed

- When Update now has not heard back from Home Assistant (the install is still going after half a minute, or Home Assistant restarted during its own update), brAIn now says it has not heard back yet and that the install may still be running. Before, it said Home Assistant did not install it. A real refusal still shows Home Assistant's own reason. (#2527)

## 5.5.181

### Fixed

- When Home Assistant refuses to install an update (a Marketplace app whose warning has not been accepted yet, say), Update now says Home Assistant's own reason instead of "failed: 500". brAIn never accepts that warning itself: that stays the owner's. The same goes for every change brAIn makes on a press: a refused call says why. (#2522)
- The update advice reads an update's release notes whenever Home Assistant has them, long ones included, and a read that failed is asked again later instead of standing as "no release notes" for the life of that version. (#2522)

## 5.5.180

### Changed

- The Claude connector is switched on and off in brAIn's own ⚙ Settings › Features › **Claude connector**, with this home's address, a Copy button and the steps to add it in Claude, all in one place. It is the same switch as `switch.brain_system_claude_connector` in Home Assistant, so an automation can still drive it. Settings › Sources now points there. If Home Assistant has not restarted since the update that added the connector, Features says so.

### Added

- Through the Claude connector, tell Claude how a finding ended ("I replaced that battery", "that's normal here", "put it on my to-do list") and it ends it on the Findings tab as your own answer, as the tab's buttons do. Only Claude through the connector can do this; the brAIn chat keeps its buttons.
- A new tool, `task_manager_status`, tells Claude, the chat and the terminal what BRUH Task Manager measures: the machine's CPU and memory, the busiest apps and any app running away. It is offered only where BRUH Task Manager is installed.
- Claude through the connector is told there is no brAIn screen or approval card beside it, so it says what it is about to change before it changes it.

## 5.5.179

### Fixed

- Template helpers that stopped because the sensor they read was removed or went unavailable are no longer hidden as "already reported" when nothing named them: brAIn now raises one finding per missing source, naming it and listing the helpers that depend on it (#2491).
- "Stop reminding me about freezing" on a frost card now stops that advice for the whole house until you turn it back on in Knowledge › Rules you set, rather than only for the taps and rooms on that night's card; the measured freeze warning is unchanged. A sensor you said sits inside a box or cabinet is no longer offered as a room's own reading when brAIn looks at how fast rooms lose heat (#2485).
- A wetter-than-usual soil sensor in an outdoor bed whose area name does not say "outdoors" (an orchard, vegetable beds) is now explained by recent rain like any other garden sensor (#2488).
- Answering a finding with "ignore this sensor", "not worth tracking", "not in use" or "broken, ignore" now leaves that thing out of every check, brAIn's own looks and the activity summary until you remove the rule, as Stop watching does; leak, smoke, lock and freeze warnings are never left out this way. An answer that is a question, or limited to a time ("not in use at night", "not in use this week"), is not taken as finished with for good (#2484).

## 5.5.178

### Fixed

- A study of the house's automations no longer files a clash between two automations it never saw happen: one with nothing in the history, logbook or traces to show it is asked as a question instead, and one that did happen says which automation to change and what condition to add, rather than "Ask brAIn in the chat" (#2493).
- brAIn no longer says a sensor switched "150 times in 8 hours" as if that were news when it switches that often every day: the count is checked against the same entity's own week, both its changes and the times it stopped answering, and when it is unusual the finding gives the usual figure beside today's (#2487).
- An offline hub or gateway is described by what its registry record says it is, and the finding now names the sensors that stopped with it, whether they are its own entities or devices behind it; a Wi-Fi device that has stopped answering gets the same line (#2486).
- A freezer probe that reports in °F is no longer called too warm because its reading was weighed against a °C target before it was converted: a comparison that would come out the other way once the units agree is not filed. A rise or a rate written beside the reading is not taken for the target (#2489).

## 5.5.177

### Fixed

- An insight card no longer says "all fine" when brAIn cannot show that its run read the house: such a card is listed with no verdict and no next step, and is never folded into "All quiet" (#2495).
- House-book questions now say what to reply with ("a company or person and a phone number") and start the answer box with what brAIn already knows, when a fact it holds says so. What the house book is is said once above the questions, not on every one (#2496).
- Times in findings follow the house's clock: "at about 01:00" beside "12:00 AM" now reads "at about 1:00 AM", and the times brAIn's own lines and its runs are given are written in the house's style, with the day when it is another day (#2497).

## 5.5.176

### Removed

- The changes in 5.5.174 and 5.5.175 are taken back while they are redone: the development loop's own check found that the runs that wrote them used a test setting its rules do not allow, so they are reverted whole and rebuilt from scratch. Behaviour returns to 5.5.173's for #2484, #2485, #2486, #2487, #2488, #2489, #2491 and #2493 until the redone fixes ship.

## 5.5.175

### Fixed

- Template helpers that stopped because the sensor they read was removed or went unavailable are no longer hidden as "already reported" when nothing named them: brAIn now raises one finding per missing source, naming it and listing the helpers that depend on it (#2491).
- "Stop reminding me about freezing" on a frost card now stops that advice for the whole house until you turn it back on in Knowledge › Rules you set, rather than only for the taps and rooms on that night's card; the measured freeze warning is unchanged. A sensor you said sits inside a box or cabinet is no longer offered as a room's own reading when brAIn looks at how fast rooms lose heat (#2485).
- A wetter-than-usual soil sensor in an outdoor bed whose area name does not say "outdoors" (an orchard, vegetable beds) is now explained by recent rain like any other garden sensor (#2488).
- Answering a finding with "ignore this sensor", "not worth tracking", "not in use" or "broken, ignore" now leaves that thing out of every check, brAIn's own looks and the activity summary until you remove the rule, as Stop watching does. "Not in use at night" or "in summer" is no longer taken as finished with for good (#2484).

## 5.5.174

### Fixed

- A study of the house's automations no longer files a clash between two automations it never saw happen: one with nothing in the history, logbook or traces to show it is asked as a question instead, and one that did happen says which automation to change and what condition to add, rather than "Ask brAIn in the chat" (#2493).
- brAIn no longer says a sensor switched "150 times in 8 hours" as if that were news when it switches that often every day: the count is checked against the same entity's own week first, and when it is unusual the finding gives the usual figure beside today's (#2487).
- An offline hub or gateway is described by what its registry record says it is, and the finding now names the sensors that stopped with it, whether they are its own entities or devices behind it; a Wi-Fi device that has stopped answering gets the same line (#2486).
- A freezer probe that reports in °F is no longer called too warm because its reading was weighed against a °C target before it was converted: a comparison that would come out the other way once the units agree is not filed (#2489).

## 5.5.173

### Fixed

- Needs you no longer repeats "brAIn needs an answer." or "This needs you." under every card: the page's heading already says it. A card whose line says something more, such as brAIn being able to fix it, keeps that line (#2474).
- When Ask cannot load the list of earlier chats, it now says so in one plain sentence above the suggestions, and its Try again button is a full finger's height on a phone and never sits under the message box (#2473).

## 5.5.172

### Fixed

- When alerts to the phone fail three times in a row, brAIn now says so where the phone is not needed: a case on Today, a banner at the top of Today and Home Assistant's own notification, each naming the phone by its name and listing what did not arrive. All three clear by themselves once an alert gets through (#1837).

## 5.5.171

### Fixed

- A row of scenes no longer keeps a scene lit after every light it sets was switched off, on a scenes card, a room's or floor's heading and the house-wide row (#2447).
- The 7-day and hourly bars of a temperature or other reading show every day's value on a phone, and a cold day is no longer drawn as an empty bar beside days a degree warmer, below zero too; amounts still stand on zero (#2448).

## 5.5.170

### Changed

- Morph's rules for this house's own cards say what a machine is doing before the room it is in ("Cleaning · Kitchen", "Paused", "Returning to dock", an error), call a night still under way "tonight" or "so far" with no comparison until the person is up, keep the next event apart from past ones with their dates, and name what a button does and what a camera saw in plain words; the house is asked once to check its cards again (#2445, #2446, #2449).
- A rule change now asks the house to check its card types as well as its card files, so a card built as a type is no longer missed (#2445).

## 5.5.169

### Removed

- Reverted 5.5.168 (#1124) for now: the development loop's own monitor flagged how it was made, not what it does, and it is being redone (#2445, #2446, #2447, #2448, #2449).

## 5.5.167

### Changed

- The frost warning comes once a winter, and again only when a night is colder or something new is exposed, naming it; measured pipe and water-line risk is raised as before (#2412).
- A question brAIn cannot answer as asked shows brAIn's one question in its place, with no card or verdict (#2409).

### Fixed

- The morning brief no longer blames automations that did not run for something being on (a sentence that does is left out rather than the whole message), and no longer lists a light an automation deliberately keeps in a colour, such as an alarm indicator (#2405).
- A low battery on a remote or button that starts an automation is raised (with "Charge it" for rechargeable ones), and brAIn can say why it held any low battery back (#2406).
- A temperature that is a sensor's reading is shown in your units, and a finding whose figure disagrees with the reading is refused (#2410).

## 5.5.166

### Changed

- brAIn's looks are given each device's model, maker, integration, room and labels, and whether it has rained, so a device is judged by what it is and not by its name; outdoor soil getting wetter after rain is no longer raised (#2411).

### Fixed

- A fridge or freezer's normal compressor swing no longer sends brAIn to look again and again; a reading past its alarm line or climbing for 45 minutes is still looked at straight away (#2407).
- A script finishing or a speaker going from playing to idle no longer counts as something for brAIn to judge, unless the device is on the protected list (#2408).

## 5.5.165

### Changed

- Morph's rules for house-made media cards say a TV is on only when the TV itself is: idle speakers and music-system players no longer count as screens that are on, and the house is asked once to recheck its cards (#2442).

### Fixed

- Morph's learning pass reads every lesson, however many there are, and folds or retires lessons by name with a reason instead of quietly losing everything past the 25th (#2413).
- An ignored prediction keeps one lesson per device instead of adding a new line every time (#2413).
- Morph's learning pass sees an outline of every room and card on a large dashboard instead of the top of the file cut off (#2414).

## 5.5.164

### Fixed

- Timeline rows from another day read "yesterday at 20:50", never "at yesterday 20:50" (#2437).
- Shades one automation or scene moves together are one Timeline row you can open to see which ones (#2437).
- A device reporting a problem that cleared is listed with that device and says "problem cleared"; robot vacuums and mowers sit under Everything else (#2437).
- The line at the top of the Timeline is no longer shown as current after a door shuts or music stops, leaves out sensors you said are broken or not worth tracking, and shows its time when it is not live (#2440).
- Knowledge shows a report you dismissed as your own reason, or as "You asked not to hear about …", instead of repeating the alarm (#2441).
- To Do keeps one job per device, even when one report named the device and another only one of its parts (#2438).
- To Do titles are a whole sentence: a list of a device's parts is said as the device, and a long title ends at a clause instead of "…" (#2438).
- A card about something with an end, like a 3D print, is cleared once it ends instead of showing an old time as current (#2439).

## 5.5.163

### Changed

- Redone and checked again after 5.5.162 took it out: Needs you shows one answer, at most one way to put it off and one way to say no on each card's row, in the same words on a phone and a laptop, with every other press in an uncapped ⋯ that runs each press exactly as the row would (#2365).
- Redone: ⚙ › Diagnostics shows an accuracy score brAIn already acts on as a calm line saying what brAIn does about it (#2362).

### Fixed

- Redone: Settings' usage figures both say "used", and the meters show their percentage (#2364); Timeline names the day of every time that is not today after midnight (#2366); House book's routines read in order through the day, and a routine whose time changed moves with it (#2367).

## 5.5.162

### Removed

- Reverted the changes of #1091 for now: the development loop's own monitor found that the run which made them used a test-runner flag its rules forbid. They are being redone and checked again (#2362, #2364, #2365, #2366, #2367).

## 5.5.161

### Fixed

- Redone and checked again after 5.5.160 took it out: when the session budget is spent and the account still takes runs, lock, door, window, garage door, gate, valve, siren, alarm, leak, smoke, gas and CO changes get a first look from a small reserve of looks each window; any investigation that look asks for waits for the budget (#2322).
- Redone: the Resident settles routine changes without a model run (a reading nearer its usual than a noticeable step, a soil-moisture tick inside its band, a change a Wrong already ruled on, the same change earlier looks let go twice); nothing on the safety lane is ever settled this way (#2326).
- Redone: a remembered fact stating a setting's value is marked out of date when the setting reads otherwise, and looks take thresholds and set points from what their entity reads now; the check runs only when such a setting's value changes, not on every attribute update (#2324).

## 5.5.160

### Removed

- Reverted the changes of #1099 for now: the development loop's own monitor found that the run which made them used a test-runner flag its rules forbid. They are being redone and checked again (#2322, #2324, #2326).

## 5.5.159

### Fixed

- Morph: opened light, fan and blind groups keep the title on its own row with members listed below it from the left (#2373).
- Morph: history lanes and bar charts keep every time and value label whole at phone width, ends anchored inside the chart; only the highest bar keeps its value where all of them do not fit (#2371).
- Morph: a list card says "and N more" instead of silently dropping items past the sixth (#2374).
- Morph's card rules, which brAIn follows when it writes and rechecks the house's own cards: a cast player is listed and counted only while it plays, a section header summary is shortened and never drawn over its label, a machine leads with its state with any warning beside it ("Cleaning · water low"), and status lines stay whole; the phone check now also reports words drawn over icons and chart labels hidden inside bars. The house is asked once to recheck its cards (#2369, #2370, #2372, #2374).

## 5.5.158

### Fixed

- History no longer says the recorder lost rows when a Home Assistant restart only reset a state's last-changed time: an unchanged value stamped at a recorded start is not a gap, and a real gap with a different value is still flagged (#2323).
- The morning brief names an automation as the possible cause of a light left on only when it ran just before the light came on, and otherwise says the cause is not known; it never names one only because it can switch that light (#2327).
- New insight: when a card's request is too vague or not about the house, brAIn keeps the card and asks one question on it, with an Answer button, instead of making a card; a card that read no house data never says "all fine" (#2328).

## 5.5.157

### Fixed

- When the session budget is spent and the account still takes runs, lock, door, window, alarm, leak, smoke, gas and CO changes get a first look from a small reserve of looks each window, instead of waiting behind routine readings (#2322).
- The Resident settles routine changes without a model run: a reading nearer its usual than a noticeable step, a soil-moisture tick inside its band, a change a Wrong already ruled on, and the same change earlier looks let go twice. Safety changes are never settled this way (#2326).
- A remembered fact stating a setting's value is marked out of date when the setting reads otherwise, and looks take thresholds and set points from what their entity reads now (#2324).

## 5.5.156

### Changed

- Defects in brAIn's own dashboard card files are one request on Needs you that names the cards as they appear on the dashboard ("Repair the cards Doors, Living room…"), with a Yes that has brAIn make the repair, instead of one finding per file (#2330).
- A skipped-automation finding says in plain words which press or motion did nothing and offers one change as a fix, with no `mode:` syntax; skipped runs that changed nothing raise nothing (#2331).

### Fixed

- The overnight check's fix line holds a step to take, or nothing; readings and counts of other entities that still answer go in the detail. The log-flood check follows the same rule (#2325).
- A finding with neither a sentence of what is wrong nor a next step is not filed; safety and critical rows are never held back by this (#2329).

## 5.5.155

### Changed

- Needs you: each card's row shows one answer, at most one way to put it off and one way to say no, in the same words on a phone and a laptop; Respond, Check again, Done, Dismiss and the rest are in the card's ⋯, which no longer cuts any of them off (#2365).
- ⚙ › Diagnostics: an accuracy score that brAIn already acts on (holding reports back, asking on Needs you, learning from each Ignore) is a calm line saying what brAIn does about it, no longer a red "Something needs a look" (#2362).

### Fixed

- ⚙ Settings, Model & usage: both figures say "used" on the same basis, and the session and week meters show their percentage beside them (#2364).
- Timeline: a 24-hour view opened after midnight names the day of every time that is not today ("yesterday 20:50") and labels the window "Since yesterday 01:50" instead of "Now" (#2366).
- House book: "What the house does on its own" reads in order through the day, by when each routine's own triggers run, with routines no clock starts after them (#2367).

## 5.5.154

### Added

- brAIn's own MCP server for Claude and Claude Duet: add `https://<your Home Assistant>/api/brain/mcp` as a custom connector, sign in to Home Assistant as an administrator, and Claude can use the same tools as the brAIn chat. It is behind Home Assistant's own sign-in, administrators only, and open only while the new **Claude connector** switch on the brAIn System device is on (off by default), so an automation can keep it on just while nobody is home. ⚙ Settings › Sources shows the address and the switch; DOCS.md has the steps and an example automation.

## 5.5.153

### Removed

- Reverted 5.5.104 (#940): holding back the Resident's unmeasured reports about lights, speakers, updates and power readings across the house while most of its reports are passed over did not stop them being passed over, and the fault came back on the house after the update (#577). The Resident is judged by the record about the same thing, as before 5.5.104.

## 5.5.152

### Fixed

- The frost check quotes one forecast low everywhere: its detail, severity and brAIn's look note agree, and a low at or below freezing is serious (#2235).
- A temperature is converted to the same unit before it is compared with what is usual, so a freezer probe reporting in °F is no longer read as a warm freezer (#2236).
- Automations that fail because brAIn's usage limit refused them, including ones that reach brAIn through AI Task or a conversation, are grouped under the usage limit instead of being reported as broken, and Health shows when the limit resets (#2237).
- Insights' folded line says "All quiet" only when nothing is open, and otherwise counts what is open; an asked card not known to have read the house is no longer folded into it (#2238).
- When you tell brAIn a sensor reports in °F (or °C), the checks read it that way and cite what you said; frost findings cite what you told brAIn about a device (#2239).

## 5.5.151

### Fixed

- Memory › Knowledge lists each person once with all their facts: spellings of the same person are folded together, and a fact the memory pass filed as "me" goes to the person who said it; old facts with no speaker show as "Someone, not recorded who" (#2280).
- Insights on a phone shows Cards, Needs you, Notes and History as a row of buttons instead of a menu that hid three of them (#2281).
- Times are written in the house's one clock style, without a leading zero, in findings, the Timeline and the House book, and a Timeline span that crosses midnight names the day (#2282).
- Needs you shows when brAIn has a question for you, with Answer to open it (#2283).
- A card labelled Problem is listed and counted under Problems: each section's count matches the chips on its cards (#2284).
- House book entries cite their source by name in the chip, however long, with no loose name line (#2285).

## 5.5.150

### Fixed

- Morph: a sensor card's "usually about" line sits inside the card's border, closed and open (#2286).
- Morph: a probe stuck at 0 reads "0 % · for 24 h · check the probe" and keeps its line on the chart, instead of being called offline with "no history" while Home Assistant holds its readings; a probe that fell straight to 0 is still called offline (#2288).
- Morph: the timeline times a robot vacuum's run from its real start, counting short dock visits as part of the same run (#2291).

### Changed

- Morph's card rules say that a tile keeps end times and dates whole and says how many items it hid, that a card's header summary is one line that never covers its title, that a media card lists each physical screen once and never shows an idle cast player as an On TV, and that a machine's tile leads with what it is doing ("Cleaning · Kitchen"); the house is asked once to check its own cards against them (#2287, #2289, #2290, #2291).

## 5.5.149

### Added

- Chat: a message typed while brAIn is answering is queued, shown under the reply with Edit and Remove, and sent by itself as the next turn; Stop hands the queue back to the box (#2241).
- Chat: a microphone in the composer. Tap to talk, tap to stop; the words are written down by the speech-to-text your Home Assistant voice assistant already uses, and land in the box to edit before sending (#2242).
- `brain note "<title>" "<body>"` lets any brAIn run add a note to Insights › Notes (#2240).

### Changed

- Insights › Notes keeps a running list of every note, newest first (up to 500), with a count, and the backlog and the notes each sit in one card with the same type (#2240).

## 5.5.148

### Fixed

- A one-off rule's explanation names the button on its card: it stays in your automations until you select **Delete** (it said Remove).

## 5.5.147

### Changed

- The app's page link in the Home Assistant app store and the integration's Documentation link now open its overview on bruhautomation.com (https://www.bruhautomation.com/brain/) instead of its folder on GitHub.

## 5.5.146

### Added

- brAIn looks after BRUH Books like the other BRUH apps: the development loop reads its log for faults, `report_bug` and `bruh_addon_status` know it, and the screenshot tool and the Walkthrough can photograph its shelf, its Add books screen and a book of each kind (BRUH Books 0.1.7 or later). Switch it on under ⚙ › Developer › *Apps brAIn looks at*.

## 5.5.145

### Fixed

- Morph says one outside temperature: the clock, the Climate weather tile and a room line named for the outside all take it from the same place (a live outdoor sensor if the house has one, else the weather's current temperature) in whole degrees, instead of three different figures on one page (#2182).

## 5.5.144

### Fixed

- A device that goes offline is named by its model and maker from the device registry, and the finding says which sensors report through it and went down with it, folded into one row instead of one per sensor; the look is told never to guess what kind of thing a device is (#2131).
- An outdoor soil-moisture sensor reading above its usual range within two days of rain (from the weather entity's history or a rain sensor) is put down to the rain instead of being filed; with no weather data nothing changes (#2132).
- A garage-like space nothing heats or cools is marked unconditioned in the room physics, and the "stopped while still damp" humidity chore reads the humidity sensor and level the automation that starts the machine actually uses (#2133).
- A temperature probe that reports in °F is converted before it is compared with a limit, usual range or setpoint kept in °C (and the other way round), and its reading is shown in its own unit with the house's beside it, so a healthy freezer is no longer called warm (#2134).

## 5.5.143

### Fixed

- Morph's all-media button says what it counts ("2 playing", "Nothing playing") instead of a bare "1 on" that a list of screens switched on contradicted (#2176).
- A timestamp sensor's tile in Morph says its time in words ("Yesterday 7:15 AM") at a size that fits, never its raw date string cut short (#2177).
- The restart line and Morph's paused-changes note above the dashboard are one plain sentence each with no file names, Update and Not now are clear buttons, and on a phone the note no longer pushes the greeting off the first screen (#2178).
- Morph's phone check now sees words drawn over other words, a picture that did not load, and text pushed past a box that hides it, and sends each house card that does this back to brAIn as a fix for that file; the card rules say a summary never sits on its title, a broken picture is not drawn, and a machine's card agrees with Coming up and labels last-run figures (#2179, #2180).

## 5.5.142

### Fixed

- Knowledge shows a fact made from a Wrong answer as one plain statement, with the household's own words in small type under it, instead of one log-like line (#2170).
- A pending restart to finish brAIn's update is a counted card on Needs you with the steps and a button to Home Assistant's System settings, so the badge and the heading count what is shown (#2171).
- The notice about Light and Dark that covered the bottom of every phone screen is gone; Settings › Instructions still says it (#2172).
- A theme switch the house's own changes add to the header is hidden as a whole when it copies brAIn's own, so the header shows one theme switch (#2173).
- The Insights sections never run past the edge on a phone: they fit, or scroll inside their pill with a fade (#2174).
- Ask says the earlier chats are safe when their list could not be read, says why in plain words, retries by itself and has a Try again button (#2175).
- The folded "nothing new" insight line is built from the house's own state (reports, last look, what is open on Needs you) and never says "All quiet" while something is open or shows a note from how a chat was answered (#2135).

## 5.5.141

### Fixed

- A Morph theme saved as Medium is kept as Medium (whenever it is dark) after the first press of the header's theme switch. That press used to leave it plain Dark (#2121).

## 5.5.140

### Added

- A theme switch in brAIn's header: Auto, Light or Dark, with a sliding thumb and a gentle colour cross-fade. It sets Home Assistant's own light or dark mode for this browser (the same setting as the Profile page's Dark mode), and brAIn's page, its insight cards and Morph follow. On a phone it folds to the chosen icon and opens on a press (#2120).

### Changed

- Every update card on Needs you has **Update now**, whatever brAIn's verdict: a checked safe update leads with it, and a Wait or a Can't tell shows brAIn's reason beside it so you decide. The folded routine updates list each one with its own Update now, never one press for all. An update installs only on your press, only for the version shown on the card, with a backup where the update offers one (#2119).
- ⚙ › Dashboard › Appearance asks only which shade Morph uses when it is dark (Dark or Medium); light or dark itself comes from the header switch. A theme saved before this keeps meaning exactly what it did until you press the switch (#2120).

## 5.5.139

### Fixed

- Words in brAIn that no longer matched what it does, found by checking the website's documentation against the code:
  - Memory's **Clean up** tip says that lines it can show are wrong, repeated or out of date go at once, and the rest wait for a tick. It said nothing was removed until ticked.
  - Morph's Tell box says that a change which needs Home Assistant too (a sensor a card reads, a script a button runs) is made as well and listed for Undo. It said Home Assistant changed only if asked.
  - The per-tab Morph menu reads **Morph on this tab (room rail)…**. Lift and fold were retired in 5.3.0.
  - Option and action descriptions point to **Needs you**, not the Findings or Proposals tab, and to **⚙ → Permissions** for acting without asking. *Use memory in answers* says it applies to voice, which is the only place it does.
  - The add-on's documentation counts 124 MCP tools.

## 5.5.138

### Added

- Morph measures each of the house's own cards at phone width and offers brAIn's fix for that card's file: a name or status cut off with "…", a press under 44px (such as Lock, Unlock or Tune), a diagram label too small to read or drawn on the diagram's lines, and an entity that no longer exists (#2087, #2088, #2090, #2085).
- Morph follows an entity Home Assistant renames into the dashboard and the house's card files, in one commit with an Undo (#2085).

### Changed

- The card rules ask that a figure for a night still under way is compared only with the usual figure at the same point, or not at all; that media cards choose rows from the device registry; that a missing entity is said to be missing; and that diagram labels stay clear of the drawing (#2086, #2089, #2088, #2085).

### Fixed

- A span of an hour or more reads in hours and minutes ("1 h 25 min", not "85 min" or "5100 s") (#2090).
- The all-media count leaves out a hub and an account that is only "On" (#2089).

## 5.5.137

### Removed

- Reverted 5.5.135 (#2085, #2086, #2087, #2088, #2089, #2090): the development loop's monitor flagged how that fix was checked, so it is taken out whole and redone from scratch. Morph's phone measure of the house's cards, following renamed entities and durations in hours and minutes are back to how 5.5.134 had them until the redo ships.

## 5.5.136

### Changed

- Morph's layout-only suggestions (moving or restyling cards) are no longer shown in brAIn's Findings or counted in Needs you; they are answered on the dashboard itself with Do it, Not now or No (#2049).

### Fixed

- brAIn no longer spends a look on a reading that is inside its usual range, that a house rule calls normal, or that is no further out than moves earlier looks already let go twice. Safety, protected, food storage, water and security readings are always looked at (#2043).

## 5.5.135

### Added

- Morph measures the house's own cards on a phone and offers brAIn's fix for each card file: names and states cut off with "…", buttons and links too small for a finger (such as Lock, Unlock and Tune), and diagram labels too small to read (#2087, #2088, #2090).
- Morph follows an entity Home Assistant renames, so a card keeps showing the thing; a house card pointing at an entity that no longer exists is offered back to brAIn to repoint (#2085).

### Changed

- brAIn's card rules say to compare a figure that is still counting (tonight's sleep so far) only with the same point in the night, or not at all, and to keep diagram labels clear of the drawing (#2086, #2088).

### Fixed

- Times left read in hours and minutes ("1h 25m", not "85 min" or "5100 s") (#2090).
- Media cards count each screen once: a cast stick or hub reached through a TV counts as that TV, and the card rules say an idle cast device is not a TV that is on (#2089).

## 5.5.134

### Fixed

- A sensor that reports temperature in the other unit from the house's (a °F freezer probe in a °C house) is now read correctly: its readings, history and automation thresholds reach brAIn's looks and checks in the house's unit, and a finding that gives a temperature only in the other unit is not filed, unless it is about a safety sensor (#2046).

## 5.5.133

### Fixed

- An automation's trace error is no longer reported once the failing step has been changed in Home Assistant's own editor: brAIn compares the run's own definition with the automation now, and the old error stops being reported until the step fails again (#2040).
- A finding that asked for a step is looked at again once history shows the step was taken, and is cleared or rewritten to say it did not help, with the next step (#2042).
- Door, window and lock findings give the conclusion and one step in household words, name each sensor they cite, say each time once, and end their step by saying brAIn will clear them when the sensor reads the state they name, and then do; smoke, gas, leak and other safety findings never clear themselves this way (#2048).

## 5.5.132

### Fixed

- The morning brief says a light was switched on by a person only when Home Assistant recorded a person doing it; a light Home Assistant itself switched on, or one an automation or script can switch on, is no longer called "switched on by hand", and a light with no record of what switched it on is said that way (#2044).

## 5.5.131

### Fixed

- The morning brief settles each reading before it is written, and a brief that gives a reading a wrong value and then corrects itself ("-12°C — actually, -15°C") is asked for again; the brief is never edited (#2041).

## 5.5.130

### Changed

- Problems held overnight are said in the morning brief, each on its own "Held overnight:" line under the paragraph (one the message has no room for still goes out later), instead of going out as their own pushes beside it; a held message that does go out alone is titled with what is wrong instead of "One thing from earlier" (#2045).

### Fixed

- The folded "All quiet" line only ever shows a summary brAIn wrote about the state of the house; a chat reply or a note about a sign-in can no longer stand under a card's name, and the fold says how many reports are quiet (#2047).

## 5.5.129

### Changed

- Updates brAIn has nothing to say about appear in Needs you as one entry listing their names, with one Add to To Do, Snooze and Ignore for all of them, and count once in the badge; an update with a Wait or a checked Safe keeps its own card (#2078).
- A To Do item leads with what to do ("Hall sensor: Re-pair it."), with what was found on the line under it (#2080).
- Near the weekly Claude limit (90% used and over) the status dot and the week's bar turn to the warning colour, and the status and Settings say how much of the week is left and when it resets (#2082).

### Fixed

- Ask on a phone shows its greeting and starter questions straight away, even before or without the list of earlier chats (#2077).
- Timeline rows say what kind of thing each one is (door, lock, blind and so on), and two different things never share one name in a section (#2079).
- A frost-night chore lapses once its night has passed, and two chores about the same thing are merged even when it has no device (#2080).
- A state restored at a Home Assistant restart and a change made hours later are separate Timeline rows, each with its own cause (#2081).

## 5.5.128

### Fixed

- On a phone the buttons in a pane's heading (New insight, House book's Add, Knowledge's clean-up) are a full finger tall even when the browser reports a mouse (#2014).

## 5.5.127

### Added

- `screenshot_panel` and the development loop's screens can now photograph BRUH Browser's page (Errands, Setup, How this works) at phone and laptop width, without its live screen and with every change held back. A BRUH Browser older than 0.4.4 is reported as "BRUH Browser 0.4.4 or later lets brAIn photograph its page", never as a picture of an error page (#1955).

### Changed

- BRUH Browser's status entity names the last errand in your own words and says what it found and the total, falling back to the old wording for an older BRUH Browser. A cart BRUH Browser found but cannot buy is reported as findings only, never "ready to buy" (#1953).

### Fixed

- An errand that was stopped, timed out or dropped by a restart now shows that outcome and the errand's title on BRUH Browser's status entity (a new `stopped` state, no longer "idle") until the next errand starts (#1956).
- A script brAIn writes into a Minecraft world is signed as brAIn's, so BRUH Minecraft can say "Made by brAIn" on the pack it lives in (#1979).
- To Do no longer keeps tasks about a night that has passed alongside other chores, shows one task per device even when a report names the device only in its list, and no longer puts an entity's own name in front of a task that already names its device (#1988).

## 5.5.126

### Changed

- brAIn asks the dashboard's own cards to be rechecked against three sharper rules: a header's list of what is on never prints over the card's title and shortens to a count such as "9 screens on" (#1992); a Lock button never cuts a door's name (#1994); a media card lists each screen once and never shows an idle cast player as on (#1995).
- When a dashboard card asks brAIn about a door, brAIn is told when that door's two sensors disagree, so its summary no longer calls a closed door open; summaries on the dashboard's own cards are held to the same rule (#1997).

### Fixed

- Ask on a phone now opens with its welcome and starter questions above the message box, instead of a blank list (#1989).
- Timeline shows each blind as one row ending in its current state, says people's and the alarm's states in words ("left", "armed, at home"), no longer mentions the logbook, and starts the away sentence with a capital (#1991).
- A fridge or freezer card no longer shows an amber "usually about" warning for a small change or for running colder than usual; it warns only when the reading is noticeably warmer than normal (#1993).
- Morph's "everything off" media button counts each TV once, even when it also has a cast player and a remote (#1995).
- The closed panic card now says in amber when a siren has lost mains power ("Both sirens unplugged") instead of "Sirens off" (#1996).

## 5.5.125

### Changed

- An automation step calling `brain.ask` or `brain.run_task` while brAIn is paused for usage or over its budget no longer fails: it is skipped, the response says `held` with a reason, a `brain_task_held` event fires, and the automation is not reported as broken. A call made by a person still says it was refused (#1937).
- A usage pause shows one notice that names what is being checked by rule and goes away when brAIn resumes, instead of one card per kind of reading (#1942).
- Notes about how brAIn behaves go to Insights › Notes instead of Findings, proposals speak to you as "you", and a dashboard suggestion to change a control says what it looks like now and after (#1943).
- brAIn's voice and chat agent passes the conversation's context to Home Assistant, ready for the change in Home Assistant 2027.5 (#1936).

### Fixed

- brAIn no longer starts a look for a sensor you said is broken, for its own scripts and status entities, or for a checks pass that found nothing; safety sensors are still looked at straight away (#1935).
- While brAIn's looks are paused, readings checked by rule use brAIn's own bar for "unusual", so a soil sensor drying out after watering no longer raises a warning (#1938).
- An automation brAIn changed is no longer reported as failing because of runs from before the change; its card clears until it runs again (#1939).
- The morning brief takes every time from what brAIn measured, so a message can no longer carry a wrong time and its own correction (#1940).

## 5.5.124

### Added

- Claude desktop and claude.ai can now keep a short note of a conversation for brAIn's chat and terminal to find (only through Home Assistant's MCP Server, and only for an administrator). ⚙ › Sources shows your home's connector address with a Copy button and whether the MCP Server is set up, and brAIn's read tools now say they are read-only, so they still appear when the MCP Server is set to read only (#1917).

### Changed

- brAIn's chat and terminal now know whether an earlier conversation happened in the terminal or the chat, and searching past conversations can be limited to either (#1916).

### Fixed

- Chats has a **Show older chats** button, so conversations from weeks ago stay reachable, and brAIn's background runs no longer turn up among your own chats after three weeks (#1919).
- Every terminal window brAIn starts now says which conversation it holds, including the terminal's first window. Switching to the chat on a conversation the terminal still has asks first, because anything typed or waiting for your OK in the terminal is lost; No takes you to the terminal (#1915).

## 5.5.123

### Added

- Insights › Cards has a **+ New insight** button that opens the New insight dialog. It is the only add button, it shows on Cards only, and it sits fully on screen on a phone and a laptop (#1945, #1987).

### Changed

- Needs you shows every question and every card in every group, with nothing hidden behind "Show more" or "more questions after this one" (#1946).
- The "Is this fixed now" questions are now one **Updates to check** item. Each change is in everyday words with one thing to try and its own Yes and No. A change a later report replaced, or one that cannot be tried by hand, is not asked about (#1944).
- Saying "you check" under Updates to check lets brAIn try the changes itself and record what it found on each line, with Undo, without you pressing Yes or No (#1948).
- After you reply to a question and brAIn answers, the reply shows above the buttons, Yes is no longer the main button, and the card shows at most three buttons plus the ⋯ (#1990).

### Fixed

- Pressing a button on a card that was already dealt with somewhere else removes the card at once and says so in a plain sentence, instead of "no such case" (#1947).
- A report saved from a chat answer keeps its own title, gets no verdict about the house, and no longer puts a stray chat sentence in the "All quiet" line (#1941).

## 5.5.122

### Added

- ⚙ › Sources now takes Claude skills: a skill's zip or SKILL.md, a pasted SKILL.md, or the skills in a claude.ai export. Each is listed with where it came from, and only its name and what it is for are kept, never its instructions (#1905, #1949).

### Fixed

- Memory › People now brings in the household's earlier people notes once: every line is dated and marked as from the earlier notes, people without a Home Assistant person get a profile of their own, and **Delete the old files** removes those files once everything in them is on a profile. An empty profile now says so and is listed last (#1904, #1949).
- Under ⚙ › Features › Learning loop, a loop that has learned nothing for two weeks now says it has stalled, or what it is waiting on. Curiosity again asks about a habit it could not explain once there have been six more presses since it asked; before, once its 60-day record was full, it stayed silent for good (#1906, #1949).

## 5.5.121

### Added

- **"Yes, I'm here" on BRUH Browser's human checks.** When an errand driven like a person stops at a plain "I'm not a robot" checkbox, the notification on your phone has a **Yes, I'm here: click it** button (iPhone asks for Face ID or your passcode first). brAIn passes your tap to BRUH Browser (0.4.3 or later), which ticks the box and lets the errand carry on, then the notification says how it went. Only the tap answers: the one-time code in the button is never shown to brAIn's chat or tools.

## 5.5.120

### Added

- New `brain.*` actions for your own automations and scripts, all plain code with no Claude run: **Turn on for a while** and **Turn off for a while** (an automation turned off for an hour is a snooze; it survives a restart, and a change by hand wins), **List holds** and **Cancel a hold**, **Step up or down** (brightness, colour temperature, a thermostat's target, a cover's position, volume, a fan's speed, a number), **Next or previous mode**, **List repairs** and **Ignore repairs** in bulk, **Install waiting updates** (a preview by default), **Turn polling on or off**, and **Re-interview a Z-Wave node**.
- brAIn's first triggers and conditions in the automation editor: **Gone quiet** (`brain.stale`, an entity that has not reported for a while even if its value never changed) and **Came back** (`brain.recovered`), and the conditions **Cooldown**, **Chance** and **Is available**. They need a Home Assistant that lists integration triggers and conditions (tested on 2026.2).
- A house check for automations and scripts that target a device, area, floor or label that no longer exists, which Home Assistant runs against nothing without a word. Floors and labels are only judged when their lists could be read.

## 5.5.119

### Security

- The panel's routes that drive a conversation (send, stop, start, hand off, change model, answer an approval card, delete, close, Ask, Discuss, opening a terminal window) and the panel's own relay to the terminal answer only the panel page itself, or a process brAIn gave its key. Another process inside the add-on could type into your open chat or your terminal over the local network (#1932).

### Fixed

- A conversation continued in the terminal from the chat can search your past conversations and gets their digests, as a fresh terminal does.

## 5.5.118

### Security

- The panel's chat routes that return what was said in a conversation answer only the panel page itself (through Home Assistant) and the processes brAIn gives a per-start key: its own chat sessions for the person at the panel, the terminal, and Home Assistant's MCP Server for an administrator. Another run inside the add-on asking over the local network is refused (#1931).

### Changed

- The docs say who may search past conversations: the panel, its chat and terminal, and an administrator through Home Assistant's MCP Server; not Morph's Ask, phone replies, tasks or voice (#1931).

## 5.5.117

### Added

- A new chat or terminal conversation knows what you talked about lately, from short digests of your own conversations built without a model run, and brAIn can search your past chat and terminal conversations (#1916).
- Claude desktop and claude.ai can ask brAIn what it knows through Home Assistant's own Model Context Protocol Server, and administrators can search past conversations there; the setup is in the docs. It only reads: a conversation held there is not filed into brAIn's memory (#1917).

### Fixed

- A notes file that cannot be read is set aside whole instead of written over, so a damaged file no longer loses earlier notes; the docs describe the weekly report as a note in Insights › Notes (#1930).

## 5.5.116

### Added

- brAIn keeps its own list of improvements to make, shown in Insights, and works one a night. With "Let brAIn act without asking" on, it makes the change through the same floors and house rules as everything it does on its own, with an Undo in History › Changes; with it off, the item waits for your yes. A request left unfinished in a chat joins the list by itself, and the weekly note lists what brAIn did on its own (#1903).
- When something is switched on by hand at about the same time most mornings next to a routine, brAIn offers to add it to that routine, and a Morph card shows a light's effects and a select's options as Home Assistant reports them now (#1907).

### Fixed

- Health no longer turns degraded because nobody asked brAIn to study anything, or because curiosity had nothing to wonder about. A study that was asked for and failed, a request nothing picked up, or curiosity held back with a question waiting is still reported, with what is holding it (#1925, #1926).

## 5.5.115

### Fixed

- Continue in the terminal now opens the conversation in the terminal tab: the panel and the terminal use one tmux server, and the self-test checks they do (#1915).
- The Chats list no longer loses your conversations after about a week of background runs, and a conversation older than Claude Code's 30-day clean-up can still be opened and continued from brAIn's own archive. In the terminal's own `/resume`, your conversations from the last week now come before brAIn's background runs; to do that, brAIn's own background transcripts are kept 23 days instead of 30 (#1919).
- The docs say where the terminal's direct-access password really is: in a root-only file, read from a root shell in the terminal tab. It was never printed in the add-on log (#1924).

### Security

- The terminal's password is no longer on ttyd's command line, where any process in the add-on could read it. ttyd listens on a socket only root can reach, and brAIn asks for the password on the direct port (7681) itself (#1918).
- The conversation archive keeps only regular files owned as transcripts are, and never follows a link planted in the transcript folder (#1924).

## 5.5.114

### Added

- Insights has a Notes pane: brAIn's longer writing, newest first, with new notes marked. The weekly report is a note there, and your phone is only told that a note is waiting; a tap opens it (#1902).
- Insights › Cards has a **+ New card** button that opens the New insight dialog, on a phone and on a laptop (#1923).

### Fixed

- Inside brAIn's shell on a phone, Morph's section rail sits flush under brAIn's header and stays put while the header slides in or out (#1900).
- The New insight dialog's fields are 16px on a touch screen, and its name field is no longer squeezed by the icon box.

## 5.5.113

### Removed

- Reverted brAIn 5.5.105 (BRUH-HA-Apps #943): the Notes pane in Insights and the Morph section rail sitting flush under brAIn's header are taken out again. The development loop's monitor found a test run with a plugin switched off in the run that made it, and its rule is to revert such a change and make it again from a clean run (#1900, #1902).

## 5.5.112

### Removed

- Reverted brAIn 5.5.107 (BRUH-HA-Apps #945): brAIn's own list of improvements worked one a night, habits joining routines, and new effects appearing on Morph cards are taken out again. The development loop's monitor found a test run with a plugin switched off in the run that made it, and its rule is to revert such a change and make it again from a clean run (#1903, #1907).

## 5.5.111

### Removed

- Reverted brAIn 5.5.109 (BRUH-HA-Apps #948): conversations that carry over, one tmux server for the panel and the terminal, the Model Context Protocol read-only tools, the longer-kept Chats list and the terminal password moved off ttyd's command line are taken out again. The development loop's monitor found a test run with a plugin switched off in the run that made it, and its rule is to revert such a change and make it again from a clean run (#1915, #1916, #1917, #1918, #1919).

## 5.5.110

### Added

- `browser_task` can choose how BRUH Browser (0.4.0 or later) drives the browser: `control: direct` uses the screen, mouse and keyboard like a person, for sites that refuse the Claude extension such as Amazon, LinkedIn and Reddit.
- When a BRUH Browser errand stops to ask for you, brAIn sends your phone a notification with a picture of the browser's screen.

### Security

- Only BRUH Browser, with its own token, can ask brAIn to send that notification. The picture is kept in Home Assistant's media folder for a day at most.

## 5.5.109

### Added

- A new chat or terminal conversation knows what you talked about lately, from short digests built without a model run, and brAIn can search your past conversations (chat and terminal only) (#1916).
- Claude desktop and claude.ai can ask brAIn what it knows, and administrators can search past conversations, through Home Assistant's own Model Context Protocol Server; the setup is in the docs. Read-only (#1917).

### Fixed

- Continue in the terminal now opens the conversation in the terminal tab: the panel and the terminal use one tmux server, and the self-test checks they do (#1915).
- The Chats list no longer loses your conversations after about a week, and conversations older than Claude Code's 30-day clean-up can still be opened and continued. The terminal's own `/resume` still lists brAIn's background runs too (#1919).

### Security

- The terminal's password is no longer on ttyd's command line, where any process in the add-on could read it. ttyd listens on a socket only the add-on can open, and the direct port asks for the same password (#1918).

## 5.5.108

### Fixed

- The memory pass files what it learned about people wherever the model prints that part (before the voice part, after it, or first) instead of writing it into memory.md. The People store's lock is now one the panel and the memory pass can both take, so a write from each at the same time no longer loses a line. An imported file nested too deep to read gets the usual plain-words answer instead of an error (#1922).

## 5.5.107

### Added

- brAIn keeps its own list at the top of Insights › Notes: open suggestions and chat requests left unfinished. Once a night, while the house is quiet, it works the top suggestion it composed from the house's own record. With "Let brAIn act without asking" on, it applies the change through the protected list and your house rules, with Undo in History › Changes; off, it stays a suggestion and nothing changes. Chat requests are listed to pick up or drop, never worked on their own. The weekly note lists what brAIn did on its own (#1903).
- Something you switch on by hand at about the same time on 4 of 7 days is offered as a step in the automation already running then, and applied overnight when brAIn may act without asking (#1907).
- Morph's light cards list the light's effects, and select cards their options, read live so new ones appear as soon as the device reports them (#1907).

### Fixed

- History › Changes no longer misses an accepted change that was written in the same second it was settled.

## 5.5.106

### Added

- Memory › People keeps a profile for each person in Home Assistant (what they are working on, what they care about, their routines and open questions), every line dated and saying where it came from, with Edit, Remove and Undo. The chat is told who it is talking with, and the memory pass adds dated lines from what each person says (#1904).
- ⚙ › Sources (formerly Cameras & calendars) takes a claude.ai data export or pasted memory, lists the memory, projects and conversation topics it found with where each came from, and puts only what you keep on your profile and into what brAIn remembers. It stays in the house, and nothing in it is followed as an instruction (#1905).

### Fixed

- brAIn's health now says when curiosity, study sessions or the memory pass has produced nothing for 14 days, and when it last did, unless you switched learning off. Every personality now keeps interruptions few without making brAIn ask, study or propose less (#1906).
- `get_health` now carries each problem's sentence; it was dropped (#1906).

## 5.5.105

### Added

- Insights has a Notes tab for brAIn's longer messages. The weekly report is now a note there, and your phone only says a new note is here and opens it (#1902).

### Fixed

- Morph's room rail starts right under brAIn's header and can be seen all the way down, even when the upper rooms are dark, and it no longer jumps while the page scrolls; it now moves with the header as the tab row slides (#1900).

## 5.5.104

### Fixed

- When you have passed over most of brAIn's own reports, brAIn now raises one about a light, a speaker, an update or a power reading only when a measurement backs it, and every other report is raised as before. The scorecard fault now counts only the reports raised since then, so it stops coming back once those are wanted (#577).

## 5.5.103

### Fixed

- brAIn now reads each sensor in its own unit. A Fahrenheit freezer probe is no longer read as Celsius, a difference from usual is converted as a difference, and brAIn quotes the sensor's unit or your house's unit correctly (#1901).

## 5.5.102

### Fixed

- When brAIn's Claude sign-in has run out and cannot be renewed for BRUH Browser, the message now says why (Anthropic is limiting renewals, or the sign-in has ended) and what to do. The reason is also written to brAIn's log.

## 5.5.101

### Removed

- Reverted the 5.5.98 batch (#927): safety looks first under an estimated budget, alerts that stop arriving, put-backs in a fix's replay, and house topics on Today. The house's health check for 5.5.98 reported that an earlier fixed report came back (the Resident's reports being passed over) without naming which change brought it back, so the whole release is taken out until that report is fixed on its own.

## 5.5.100

### Added

- BRUH Browser (0.3.1 or later) now uses brAIn's Claude sign-in, so you sign in once. This needs brAIn signed in with your Claude account, not a token or an API key: those cannot drive Chrome.

### Security

- The sign-in is lent only to BRUH Browser, which must present its own token, and only as a copy that lasts a few hours. The part that renews the sign-in never leaves brAIn.

## 5.5.99

### Added

- BRUH Browser errands are easier to drive from the chat and the terminal (needs BRUH Browser 0.3.0). `browser_status` can wait up to 45 seconds for an errand to finish or ask something, instead of being asked over and over, and says what the errand did last and who started it. `browser_task` can carry on a finished errand in the same tab ("also add bananas") and can stop what is running to start a new errand; stopping one that way is refused by voice, like stopping.
- BRUH Browser's page now says which face of brAIn asked for an errand: the chat, voice or the terminal.

## 5.5.98

### Added

- When alerts stop reaching the phone (three failed sends in a row, counted across restarts), brAIn says so where you will see it without the phone: a finding that is never pushed, one Home Assistant notification and a banner on Today, each naming the phone and what did not arrive; the next send that works clears all three (1837).
- Each card on Today names the part of the house it is about (Safety, Doors and locks, Climate, Water, Energy, Devices, Network, Automations and so on) instead of nothing (1856).

### Fixed

- When the usage budget is spent only by brAIn's own estimate, closer looks at a tripped detector, a fridge or freezer, a door or lock, water and heating still run first; when the account's own figure or the usage limit says spent, nothing runs. One daily notice names every look that waits and says whether the safety looks ran (1835).
- An automation fix's replay counts the runs you turned back, and a fix that would still run just before every one of at least two put-backs, and more often than now, is not offered (1862).

## 5.5.97

### Added

- Settings › Diagnostics lists Quiet rules: every rule brAIn is holding back, however few answers it has, with how right it has been, why it was held, your last reason for Wrong, and Let it report to lift the hold; a rule you let report can be held back again (1863).

### Fixed

- A Morph tile reads offline from its device's connectivity only when every connectivity sensor that device has is off, so a router's WAN link going down no longer marks its other sensors offline; smoke, CO, gas and leak readings keep showing their own state beside the offline note (1885).

## 5.5.96

### Fixed

- Saying a device is no longer used now also finds the scripts that mention it, not only automations, and the card offers to take it out of both, still through Fix it and the usual approval (1841).
- A finding about a single sensor offers "Sensor is broken"; choosing it sets that sensor aside for the climate, unusual-reading, implausible and frozen checks, with Watch again in Memory; freeze, leak and safety findings are never set aside this way (1861).
- Answering that something is already on your to-do list puts it on the To Do list instead of only snoozing it, and a battery on the list comes back as a finding only once it falls to 10% or lower; the panel's Wrong box now understands this the way the Repairs box already did (1864).

## 5.5.95

### Removed

- The check that said Matter was set up with nothing on it is gone; it raised a finding with no consequence, and an old one clears itself (1865).

### Fixed

- A car's service reminder whose overdue distance is many times its service interval, or written as an estimate, asks whether the reminder was ever reset instead of stating the figure; a real overdue reminder with a stated interval is no longer dropped (1858).
- An automation that has never run is not flagged when it waits for something rare by design (an alarm, a weather event, wind or rain, or an auto-stop after its own action), unless what it waits for is missing (1859).
- Every finding brAIn set aside says why in History, either what brAIn found when it looked or how the household's answers stand (1860).
- A weak Zigbee or Z-Wave link is raised only when something dropped out or went unanswered, saying what; a low battery says how long it should last from its own measured drain, or that brAIn has not measured it yet (1865).

## 5.5.94

### Fixed

- An automation failing every run because a step aims at something its action cannot reach (a device of another integration, or one Home Assistant no longer has) gets a specific fix: drop or turn off that step, or point it at the one stand-in brAIn found on the same device or in the same room, with how it was chosen; such a rule shows as open rather than held (1832).
- When the household says a finding is wrong because of where a sensor sits or that a room is not heated, brAIn keeps that as a fact about the room even when the finding was a look or covered several rooms, and the heat-loss and humidity checks read it; the frost warning still warns, as it should for such a space (1833).
- A finding that carries its own measurements (a fridge's temperature against its usual) is no longer set aside for want of a measurement because other findings of its kind were marked wrong (1836).

## 5.5.93

### Fixed

- A finding about a card or automation that names something missing gives each possible replacement one plain name, says what brAIn checked for and against the match (its room, when it was added, whether it reports now), lists each card once, and offers Yes, use it or No, remove instead of asking the household to say whether (1838).
- When a lock's own door sensor and a contact sensor on the same door disagree, the finding calls them the same two names throughout, says which reading brAIn goes by, and offers to ignore the lock's door sensor before suggesting its app (1844).
- A finding's title, detail and step each say a different thing: the detail adds what the title leaves out and the step says only what to do; a sentence that only repeats an earlier one is dropped from new findings (1845).
- A dashboard finding names each dashboard by its title, says each card's place once with every dashboard it is on, and does not repeat it in the step (1855).

## 5.5.92

### Fixed

- A finding quotes what the household told brAIn only when it is about that finding's own device or the same check: an answer about one of a phone's health sensors no longer lands on its notification finding (1834).
- A quoted answer is the whole remembered sentence with its closing quote, or it is left out; a long finding is shortened before the quote rather than through it (1852).
- A finding is offered as something brAIn can fix only when brAIn has an action that makes the change; one whose fix is a step in another app reads as yours to do, with Add to To Do (1853).
- A finding from a study a person asked for is labelled with a short topic, never with their typed request, and its fix leads with the change that fixes it (1854).

## 5.5.91

### Fixed

- A Morph tile for an appliance that is not answering says "Offline since <time>" and is drawn quiet with a dashed edge, never in the fault colour; offline is read from Home Assistant (a connectivity sensor on the device, or the integration's own offline state), and an appliance sensor gets the appliance icon instead of an empty-looking dot (1825).

## 5.5.90

### Fixed

- A room's scenes have a Scenes heading like the Lights below them, scene names drop the room's name instead of ending in "…", and a light's name and state read clearly over its brightness fill without a dark box behind them (1826).
- On a phone, Morph's buttons, chips, the Edit control and Coming up's fold are at least 44px to tap, a window narrower than a tablet counting as touch, and Coming up's caption ends on a whole word (1828, 1867).
- Names in Morph's room readings shorten by whole words instead of being cut, and the guidance brAIn follows for the house's own cards asks for two lines or fewer words rather than a trailing "…" (1827).

## 5.5.89

### Changed

- Diagnostics explains once why checks are held back, without a technical disclosure on every row, and puts Ignore and Let it report on their own line (1868).

### Fixed

- Memory's Timeline says what happened ("came online", "reported low battery") and Knowledge's chips name the room instead of repeating the fact (1822).
- To Do items about a night or a day that has passed are marked done by themselves, a second item about the same device joins the first without losing either report, and items name devices the way the house does; a person's own items are left alone (1824).
- Knowledge shows facts in plain words, without file names, brAIn commands or the "brAIn reported … the homeowner says" template; what is stored is unchanged (1870).

## 5.5.88

### Changed

- Home Assistant's restart after an update is asked for once, on Needs you's status line, outside the count of things that need you; Diagnostics shows it once and Settings no longer marks the version in red on every page (1819).
- A fix brAIn already applied reads "Fixed: …" with Done as its button and Undo beside it, instead of sitting among problems with Respond (1821).
- A problem card has one expander, named More when its text is cut, 44px tall on a phone (1866).

### Fixed

- While automatic insights are paused for the usage budget, the Cards tab says so, with when they resume and a way to Model & usage; the Model & usage line reads plainly (1820).

## 5.5.87

### Fixed

- Morph's section rail runs from just under brAIn's header to just above the bottom bar, instead of leaving about a third of a phone's height empty for bars Morph no longer has, and it follows the header's slide smoothly rather than snapping while the page scrolls (1849, 1850).
- Scrubbing the rail holds still under the finger: the notches and floor names stay put, brAIn's header neither hides nor returns during the scrub, the page moves once for each section crossed, and every section gives a firm click, a second one on a new floor, without a quick scrub swallowing any (1847).
- The brAIn button from a Lovelace dashboard no longer shows over brAIn's own page; its sheet follows Home Assistant's light or dark theme, and on a phone the text box and Send stay above the keyboard (1848).

## 5.5.86

### Removed

- 5.5.82's change (#902) is taken back out to be made again: the development loop's run monitor flagged how it was checked (a test run with a plugin switched off), so the change is redone from scratch. Until then Morph's section rail, its scrub and haptics, and the brAIn button on dashboards go back to how they were in 5.5.81 (1847, 1848, 1849, 1850).

## 5.5.85

### Removed

- 5.5.84's change (#906) is taken back out to be made again: the development loop's run monitor flagged how it was checked (a scratch file written under the hand-measure folder while fixing), so the change is redone from scratch. Until then the restart ask, applied-fix cards, problem-card expander, Diagnostics, Memory, Knowledge and To Do go back to how they were in 5.5.83 (1819, 1820, 1821, 1822, 1824, 1866, 1868, 1870).

## 5.5.84

### Changed

- Home Assistant's restart after an update is asked for once, on Needs you's status line, outside the count of things that need you; Diagnostics shows it once and Settings no longer marks it in red on every page (1819).
- A fix brAIn already applied reads "Fixed: …" with Done as its button and Undo beside it, instead of sitting among problems with Respond (1821).
- A problem card has one expander, named More when its text is cut, 44px tall on a phone (1866).
- Diagnostics explains once why checks are held back, without a technical disclosure on every row, and puts Ignore and Let it report on their own line (1868).

### Fixed

- While automatic insights are paused for the usage budget, the Cards tab says so, with when they resume and a way to Model & usage; the Model & usage line reads plainly (1820).
- Memory's Timeline says what happened ("went offline", "reported low battery") and Knowledge's chips name the room instead of repeating the fact (1822).
- To Do items about a night or a day that has passed are marked done by themselves, a second item about the same device joins the first, and items name devices the way the house does; a person's own items are left alone (1824).
- Knowledge shows facts in plain words, without file names, brAIn commands or the "brAIn reported … the homeowner says" template; what is stored is unchanged (1870).

## 5.5.83

### Added

- brAIn can make up a BRUH Twinkly look from a description: it lays the effect out as layers, shows it on the tree at once without saving anything, corrects it from the add-on's own answer when a setting is out of range, and saves it when the person keeps it. An older BRUH Twinkly answers with a plain request to update it (1846).

### Fixed

- The voice-assistant exposure check no longer lists a plug's or switch's status light, a snapshot scene made while a scene was running, or a script that needs details filled in as missing from Alexa, Google or HomeKit; these are listed as left out on purpose. A new list names exposed things that probably should not be, each with its reason: protected, unavailable, or a switch an automation or script drives (1851).

## 5.5.82

### Fixed

- Morph's section rail runs from just under brAIn's header to just above the bottom bar, instead of leaving about a third of a phone's height empty for bars Morph no longer has, and it follows the header's slide smoothly rather than snapping while the page scrolls (1849, 1850).
- Scrubbing the rail holds still under the finger: the notches and floor names stay put, brAIn's header neither hides nor returns during the scrub, the page moves once for each notch crossed, and each section gives a firm click, twice on a new floor (1847).
- The brAIn button from a Lovelace dashboard no longer shows over brAIn's own page; its sheet follows Home Assistant's light or dark theme, and on a phone the text box and Send stay above the keyboard (1848).

## 5.5.81

### Removed

- 5.5.76's change (#892) is taken back out, the last of the three changes behind 5.5.78 (brAIn restarted repeatedly or did not finish starting on this house after 5.5.78, and that could not be tied to one change). Routines go back to not taking in what is turned on by hand after them, and cards go back to not taking in a device's new choices, as in 5.5.75 (1762).

## 5.5.80

### Removed

- 5.5.77's change (#893) is taken back out, the second of the three changes behind 5.5.78 (brAIn restarted repeatedly or did not finish starting on this house after 5.5.78, and that could not be tied to one change). Finding wording, replacements suggested only on evidence, offline devices that say what uses them, and chat titles go back to how they were in 5.5.76 (1738, 1758, 1759, 1761).

## 5.5.79

### Removed

- 5.5.78's change (#895) is taken back out: after this house installed 5.5.78, brAIn restarted repeatedly or did not finish starting, and the release check could not tie that to one change, so the whole release comes out. The habit suggestions beside routines and the offline-device "what uses it" lines go back to how they were in 5.5.77 (1782, 1783).

## 5.5.78

### Fixed

- A habit of turning something on by hand after a routine again gets its own timed suggestion when brAIn cannot offer it as a step in that routine (the routine has no id, lives elsewhere than automations.yaml, would touch a protected device, already names it, or the step was declined); one offered as a step is never offered both ways (1782).
- An offline device is no longer called unused when a helper made in Home Assistant reads it, the Energy dashboard counts it, or a device that reports through it is in use; the finding names what uses it, and when one of those sources cannot be read it does not claim nothing does (1783).

## 5.5.77

### Changed

- A dashboard card or automation pointing at a missing entity only offers a replacement as a fix when it is on the same device or in the same area, and says which; when only the names are alike, the finding says it is a guess and asks before any card is changed (1759).
- An offline device's finding says when it was last heard from and what uses it (automations, scripts, scenes, groups, dashboards); when nothing does, it leads with "Nothing uses this; remove it?" and offers Remove it as its plan. Guesses about the cause (such as a flat battery) are gone (1758).
- Chats in Ask that start with a long instruction get a short title about their topic, instead of the instruction's first words cut off (1738).

### Fixed

- Finding wording: "an" before a vowel sound (an entities card, an illuminance sensor), steps named by their number instead of a generated label, no sentence repeated between a finding's detail and its fix, long device lists shortened to a count with the room most of them are in, and a room not repeated after a name that already says it (1761).

## 5.5.76

### Added

- brAIn notices when someone in the house turns a device on by hand shortly after one of the house's routines runs, on 3 or more days, and offers to add that step to the routine; nothing changes until the offer is accepted (1762).
- Morph notices when a device gains new choices (a light's effects, a select's options) and a card or card type lists the old ones, and offers one suggestion to add the new ones to that card, instead of waiting to be asked (1762).

### Fixed

- Accepting a suggested change to an automation (an added condition or step) no longer writes over edits made to that automation after brAIn offered it: brAIn says so, keeps the edit, and offers the change again from the automation as it is now (1762).

## 5.5.75

### Fixed

- brAIn knows BRUH Twinkly as one of its add-ons everywhere it names them: a bug can be filed against it, its Looks, Create and My lights screens can be photographed (once BRUH Twinkly's next update lets brAIn read its page), and the chat's instructions and the house context stop listing an older set by hand. Every such list now reads the one catalog of add-ons (1777).
- Checking on the other BRUH add-ons says when an add-on's Home Assistant integration is not set up (waiting to be confirmed under Discovered, ignored, disabled, failed to load or missing) and how to finish it, instead of reporting the add-on healthy while the house has none of its devices or services (1776).

## 5.5.74

### Added

- Morph: bringing the Morph dashboard over to Home Assistant asks first whether each floor or each room is a tab and whether the side rail shows, carries every section's icon over, and can keep the copy in step: a dashboard kept in step is written again by itself whenever the Morph dashboard changes, and its menu can stop that (1764).

### Changed

- Morph: a suggestion to change a card that holds a control (fold it, shrink it, trim it) is only made on one of Morph's layout rules, the household's own request, or the card being dead, and says which; how often it was pressed is no longer reason enough, and a No to one is remembered for that card (1753).
- Morph's card rules: a level strip sets the level where it is tapped (far left is off) while the card's face toggles, and a folded card is about two tile rows tall; after updating, brAIn is asked to check the house's own cards against them (1763).

### Fixed

- Morph's story line reads brAIn's own marks on its sentence (when it was written, and whether the house has moved on since), so a sentence an hour old or one the house has overtaken is no longer shown as current (1743).
- Home Assistant owing a restart to load brAIn's update is no longer part of the morning brief, a card's answer or the daily briefing: Repairs, the panel and Morph's bar already say it (1743).

## 5.5.73

### Fixed

- Morph: a tile's name and the first part of its status wrap instead of being cut, and on a narrow tile the Lock or Unlock button keeps its word on a row under the name (1744).
- Morph: chips and controls on a room's cards are at least 44px and no longer overlap when their row wraps; the thermostat's − and + are full size (1746).
- Morph: appliance statuses wrap at a separator so their time or amount is never cut off on a phone (1748).
- Morph: a graph ends where its readings stop, greys the time after, breaks across a gap, and says "No reading since …" once the last reading is a few minutes old, instead of drawing the last value flat to now (1745).

## 5.5.72

### Changed

- Insights opens on Needs you when there are no insight cards yet and something is waiting, instead of an empty Cards tab (1742).
- Finding cards lead with what is wrong: the check's category line is gone from the card's face (it stays under Details), the whole fix shows without pressing More, and an automation with no name is called by Home Assistant's name for it or the words of its id, never the raw id (1739).
- Settings › Developer says in plain words what rehearsing does (adds a few automations with a deliberate mistake, checks brAIn spots each, then deletes them, and asks first), and an old result reads as advice (1740).
- Knowledge's All view lists things true about the house; the rows a Wrong or Stop watching press writes are under their own Rules you set and Not watched chips (1741).

## 5.5.71

### Changed

- The frozen-sensor check compares how long a reading has held its value with the longest that sensor has held one value before, and stays quiet for sensors that normally hold steady that long; a few hours offline with the same value on both sides no longer counts as a change (1756).
- When an automation fails only because the device a step controls was not answering, the finding says the device was not answering and asks whether it is meant to be off at times, instead of calling the automation broken; an explanation the household already gave about that device files nothing (1754).
- A space whose temperature follows the outside on cold nights is treated as one nothing heats, and what the household said about a space's heating holds even when a heater is in it, so the heat-loss and damp-air checks leave it out and the comfort checks word their fix for it (1755).
- A finding about a missing or mismatched action names the action exactly as written and the step it is in, and offers the closest action that exists, or says plainly that none is close, instead of sending anyone to Developer tools (1757).

## 5.5.70

### Added

- brAIn can drive BRUH Twinkly, the new add-on for Twinkly Christmas trees and lights, when it is installed: `twinkly_status` reads each set of lights and every look, `twinkly_control` plays a look, turns the lights on or off and sets brightness, and `twinkly_design` makes or changes a look ("a slow warm twinkle") and can put it on. Voice can do all of it except delete a look, which is typed.

## 5.5.69

### Added

- The weekly report says what Claude's usage limit cost: runs refused that week and per day, what did not run while it refused, and a lighter model or thinking setting only when more than one run in ten was refused (1672).
- A stopped add-on is its own finding that says whether it crashed or was stopped, names the integrations that need it, and offers Start now or Leave stopped; Leave stopped also quiets the integrations' own finding (1688).
- brAIn checks its own instruction and personality files against what the household chose (its name, its voice, the house rules) and raises one finding naming each line that disagrees, with Yes to make the change when it can (1679).

### Changed

- While the usage limit is reached, the rest of the window is spent on the checks the household has confirmed: a check with no confirmed finding waits for the next window, safety checks (including frost ahead, a heater left hot, door sensors that disagree and doors left open at bedtime) never wait, and the health card lists what is waiting (1674).
- The rhythm model finds a morning window when wake times are too spread for one time, and the brief and quiet hours use it, instead of saying it is unavailable (1690).
- The weekly report is never sent or kept empty, and on a house without an energy configuration it names what the measured appliances used instead of an empty energy section, without counting a device twice (1689).
- A service reminder far past its interval, stated in any unit, asks whether the counter was never reset, and "doesn't apply" silences that counter (1655).
- The heat-loss and damp-air checks leave out spaces nothing heats (an area named for a garage, shed, attic or porch, one the owner named, or one that never warmed in four weeks); a lived-in room such as an attic bedroom is still checked, and freeze and frost warnings still read them all (1657).
- The flicker check never offers a wait on a switch shown as a light, or on an automation that announces while the alarm is set or nobody is home (1702).

### Fixed

- While the usage limit is reached, tasks Home Assistant starts on its own (automations, AI Tasks, scheduled insight runs) are not run and answer that brAIn is paused until the window resets; a task a person asks for still tries. The pause also survives a restart (1309).

These are 5.5.65's changes, made again after 5.5.68 took them out, with a crash in the morning-window summary fixed.

## 5.5.68

### Removed

- 5.5.65's change (#863) is taken back out to be made again: the development loop's run monitor flagged how it was checked, so the change is redone from scratch. Until then the usage pause, the weekly report's usage section, the morning window and those five checks go back to how they were in 5.5.64 (1309, 1655, 1657, 1672, 1674, 1679, 1688, 1689, 1690, 1702).

## 5.5.67

### Added

- With BRUH Garden, once no pick has been logged for a month brAIn writes one end-of-season garden card on Knowledge: the season's total, the crops worth the most, pounds per pick for each crop, and the crops sprayed most for each pound picked (a crop whose spray count BRUH Garden did not record says so). It is written once a season, from BRUH Garden's own figures, without a Claude run (1676).

## 5.5.66

### Changed

- Morph's card versions are a variants workbench: Show variants on a card asks brAIn for several takes, which may differ in code (a card type of their own) as well as settings; you flip between them in place, edit any one or talk to it to keep going, and promote one in a single step that Undo takes back. A round keeps running if you close the box, reload the page, or brAIn's Morph service restarts, and each card keeps its conversation with brAIn from one round to the next (1685).

### Fixed

- A variants round never acts on the house, even with "Let brAIn act without asking" switched on: it no longer carries your words in a way that widened what the round was allowed to do.

## 5.5.65

### Added

- The weekly report says what Claude's usage limit cost: runs refused that week and per day, what did not run while it refused, and a lighter model or thinking setting only when more than one run in ten was refused (1672).
- A stopped add-on is its own finding that says whether it crashed or was stopped, names the integrations that need it, and offers Start now or Leave stopped; Leave stopped also quiets the integrations' own finding (1688).
- brAIn checks its own instruction and personality files against what the household chose (its name, its voice, the house rules) and raises one finding naming each line that disagrees, with Yes to make the change when it can (1679).

### Changed

- While the usage limit is reached, the rest of the window is spent on the checks the household has confirmed: a check with no confirmed finding waits for the next window, safety checks never wait, and the health card lists what is waiting (1674).
- The rhythm model finds a morning window when wake times are too spread for one time, and the brief and quiet hours use it, instead of saying it is unavailable (1690).
- The weekly report is never sent or kept empty, and on a house without an energy configuration it names what the measured appliances used instead of an empty energy section (1689).
- A service reminder far past its interval, stated in any unit, asks whether the counter was never reset, and "doesn't apply" silences that counter (1655).
- The heat-loss and damp-air checks leave out spaces nothing heats (a garage, shed, attic or porch, one the owner named, or one that never warmed in a month); freeze and frost warnings still read them (1657).
- The flicker check never offers a wait on a switch shown as a light, or on an automation that announces while the alarm is set or nobody is home (1702).

### Fixed

- While the usage limit is reached, tasks Home Assistant starts on its own (automations, AI Tasks) are not run and answer that brAIn is paused until the window resets; a task a person asks for still tries. The pause also survives a restart (1309).

## 5.5.64

### Added

- A new check finds an automation step that sends one integration's command (Z-Wave, Zigbee, Matter…) to a device that integration does not control, so it can never work, and offers to take that device out of the step or switch the step off (1681, 1687).
- A new check finds a motion or presence sensor that flickers and switches a light on and straight back off, counts the flickers, checks the room's other sensors, and offers one change it can make: a short wait on the trigger, only when the automation drives lights, fans, helpers or media and never a siren, alarm, lock, valve, switch or script (1668, 1682).

### Changed

- brAIn refuses to draft, or to accept, an automation whose step could never reach its target, and says why (1681, 1687).
- A dashboard card that points at a missing entity names the card, its tab and its dashboard, and either the entity that replaced it and how brAIn chose it, or that nothing replaced it; the fix points the card at the replacement or removes it (1662).
- A fix brAIn planned is not applied over an automation that was changed after the plan was made: brAIn says so and asks for a new plan.
- brAIn's Minecraft console command waits as long as the add-on does for a plugin's late answer, and a command that got no answer in time is said as "did not say", never as failed, and is not sent again.

## 5.5.63

### Changed

- When you tell brAIn a device is broken or no longer in use (a Wrong with that reason, "Sensor is broken" on a card, or Yes to the clean-up question), it keeps one record for that device that every check reads: no freeze, frost, unusual-reading or implausible-value finding comes from a broken sensor, the device, battery, network and unavailable checks skip a retired one, and recall returns the record. Locks, protected devices and safety sensors are never set aside this way (1656, 1666).
- brAIn then asks whether to take a retired device out of the automations that mention it, or says none do (1666).
- The frozen-sensor check skips a sensor whose own history shows it normally holds one value for long stretches (a stepped setpoint), and one Wrong on any of the reading checks holds that entity back across them, with the reason shown in why brAIn decided (1658, 1667).
- A Wrong with "this is intentional" on a failing or conflicting automation is kept with its cause: the same failure at the same device stays quiet, a different failure is still reported, and recall returns the reason (1664).
- A reason given with a Wrong is remembered as a correction about that device; later findings and proposals about it quote it, and a proposal about a broken or retired device is dropped (1675, 1665).

### Fixed

- The hold that waits for a measurement no longer holds a food, water, heat or security reading because of Wrongs on unrelated reports; it reads the device's own history first, and a held finding says what measurement would release it (1680).

## 5.5.62

### Changed

- A failed automation is titled by what it is for and what went wrong ("The front door check can't reach its sensor"), with one sentence of cause and a button that names its action; Home Assistant's own error text moves to the Technical line (1640).
- Findings put "nothing at risk" first when that is so, never name which check noticed them, and give an app's menu path only when brAIn read it on a page; otherwise they say "the setting for it" (1661).
- Finding titles and details are shown in household words: no ids, no "entity", no log phrases, a quoted automation name said as a name (1670).
- A look that only restates the card, or says nothing, is not shown, and the look is asked for the measured fact behind each claim (1671).
- Every open problem has a next step, or says there is nothing to do and offers to dismiss it or ask brAIn to change or turn it off; a finding is offered as fixable only when brAIn has an edit to make, such as removing an automation step that calls a service that no longer exists (1683, 1686).
- An automation of brAIn's own that fails because Claude's usage limit refused it is not a second problem: the usage-limit line names it as affected, and it comes back only if it still fails after the window resets (1669).
- Needs you orders problems by what they cost the household (security, safety, a feature someone uses, cosmetic) and shows that word on each (1691).

## 5.5.61

### Changed

- Morph never proposes removing a card that holds a control (a light, lock, cover or thermostat) because nobody pressed it, now also for controls inside hosted and built cards (1654).
- The card rules brAIn builds Morph's cards by ask for one outdoor figure (or each with its source and age) and a chart legend, a Doors headline of at most two lines that names the one thing needing action and says door or window on each row, 44px controls with no hidden text on a phone, and an opened room that leads with one plain sentence and bars that say their day and length on tap; brAIn applies them when it next rechecks the house's cards (1643, 1644, 1645, 1647).

### Fixed

- An unlocked lock is never called an open door: the summary, the bedtime check, the brief and Morph's story and Doors list give a lock "unlocked" and a door "open", and when a lock's own door sensor says open while the door's contact says closed, they say the two disagree instead of claiming it is open (1646).
- brAIn's panel screenshots can find a scene row or a floor page's section by its id, so a change to a floor's scene buttons can be checked (1678).

## 5.5.60

### Changed

- Memory › Knowledge opens on what people taught or corrected. What brAIn keeps on its own (figures it measured, its scorecard, what insight cards found, the record of a request answered, a chore done or a fix made) has its own "Kept by brAIn" filter and is left out of All, and the filters take about half the height on a phone (1565, 1642).
- Memory › Timeline folds a lock's repeated locking and unlocking, and a sensor that tripped and cleared, into one row in a calm colour, with the time in the same place on every row; a safety problem that is still happening is marked apart and listed first (1566, 1639).
- ⚙ › Notifications offers four levels to press, from urgent only to everything, and says the rule in plain words; the free text stays as an optional refinement, and an install that never presses a level keeps the add-on option's floor (1598).
- ⚙ › Model & usage describes the models in plain words, hides the thinking control when a model is chosen that does not use it, and puts the tuning numbers under one closed Advanced group (1599).
- Insights › Cards with no cards yet says in one sentence what will appear there and when, instead of a page holding only a link (1641).

### Fixed

- Opening the panel is faster over remote access: the page, app.js and style.css are sent gzipped to a browser that accepts it, /api/status answers from memory while a fresh read happens behind it, and a long conversation draws its last screen first and fills in the earlier messages behind it (1684).
- 5.5.58's changes come back without the parts that could fail on a stored value: a settings file or a fact that cannot be read leaves the old behaviour in place.

## 5.5.59

### Removed

- 5.5.58's change (#846) is taken back out: after the house installed it, brAIn restarted repeatedly or did not finish starting, so the house's canary marked the release as regressed. Knowledge, Timeline › Locks & safety, ⚙ › Notifications and ⚙ › Model & usage go back to how they were in 5.5.57 until the change is made again (1565, 1566, 1598, 1599).

## 5.5.58

### Added

- ⚙ › Notifications offers four tappable levels (urgent only, serious problems too, warnings too, everything), keeps your own sentence as an optional refinement, and states the resulting rule in plain words; a level pressed here takes precedence over the add-on's notification option until "Use the add-on's setting" clears it (1598).

### Changed

- Knowledge opens on what you taught or corrected; figures brAIn keeps up to date by itself sit under a "Summaries" filter, and the filters take about half the height on a phone (1565).
- Timeline › Locks & safety folds repeated plain lock cycles into one line ("locked and unlocked 6 times"; a jam is never folded), shows every row's time in the same place, and marks a safety problem apart, first in its section (1566).
- ⚙ › Model & usage describes the models in plain words, hides "How hard it thinks" while a model is chosen, and folds the tuning numbers under Advanced (1599).

## 5.5.57

### Changed

- House-book questions read as plain questions labelled Question, say in one sentence why they are asked now, sit after the problems, and no longer count toward what needs you (1586).
- To Do's add box is one row with an Add button, each item shows one line of detail, and a red tick says "Urgent" or "Matters a lot" (1597).

### Fixed

- A Needs you card whose text is cut on a phone shows a "More" that opens it in place, so the cause and the step can be read without Details (1563).
- An insight card no longer repeats its title above its heading, and the line explaining how insight cards differ from the dashboard moved from above the first card to the foot of the Cards view (1596).
- House book chips hold short names only; a longer note shows as text, and entity ids are said as words (1600).

## 5.5.56

### Changed

- Morph no longer suggests removing, folding, demoting or reordering a group or card only because it is tapped rarely (a lock, an alarm or a status read at a glance is wanted though untapped), and a refused demotion is remembered (1584).
- A list of doors or sensors that only repeats tiles already in the same room is not drawn outside Edit, and an "unusual for this hour" note shows once (1570).
- Morph's card rules ask that a person without a photo gets an initial badge and that a tile's tappable header is a 40px target; the house is asked once whether brAIn should check its own cards against the new rules (1571, 1569).

### Fixed

- A garden or soil sensor that has read exactly 0% all day, or reads 0% with a low battery, says "Sensor offline · check the probe" instead of showing dry soil (1568).
- The Lock chip, climate chips and steppers, Ask's suggestion chips and the reply Send button are at least 40px (44px on a phone), and the chip keeps its word whole (1572, 1569).
- An opened equipment or door list keeps each device on one line with its state and time, shortening only the name (1567).

## 5.5.55

### Changed

- A rule you have marked Wrong every time (three or more, never agreed with) shows a report only when a measurement backs it or it gets worse; ⚙ › Diagnostics says so beside the rule, with Let it report and Hold back again. Safety rules are never held this way (1577).

### Fixed

- When brAIn's memory records the household choosing a different speaking voice, brAIn asks once to switch, quoting every line it would change; Yes makes it the voice for chat and terminal speech, says so, and the mismatch finding closes by itself (1534).
- A Minecraft command or skin change the server could not confirm says why (1591).

## 5.5.54

### Changed

- Report tiles show what is usual for your house beside each count, a card's title states its conclusion, and a summary no longer repeats its title in other words; a card with nothing to compare says so in one sentence (1590).

### Fixed

- A report whose last check failed, or that lacked the data it needed, says "Couldn't check" with the reason instead of being folded into "All quiet" or marked "worth a look" (1578).
- When a weather feed is down, cards use another outdoor source brAIn knows (another weather entity or the house's outdoor thermometer), or say which feed was unavailable and since when, with no "worth a look" and no request to investigate it (1587, 1538).
- Times on reports and findings use your house's clock style, weather station codes are shown as "the weather feed", and a clock time no longer cuts a title short at its colon (1589).

## 5.5.53

### Changed

- A finding that a sensor is out of date is titled by the fault, gives one step, and closes itself when the sensor reports again (1585).
- A script that fails on a media player says which player, whether it answers now and since when it was unavailable, and what to do; how serious it is follows whether the failure repeats (1533).

### Fixed

- A finding about a door contact is filed under that contact, not under another sensor named in its evidence (1593).
- Humidity readings from a sensor you said sits inside a box or cabinet no longer raise the dehumidifier chore (1588).
- A service reminder stated as impossibly overdue is asked about as probably never reset, and "don't remind me" on one service reminder silences that vehicle's other service reminders (1583).
- Saying a device is not in use on any card, the overnight check's included, stops every check from reporting it and offers to take it out of automations; an automation error you explained on an overnight card is not reported again while the device stays unreachable (1582).

### Security

- Web addresses and tokens in a failed automation's or script's error are removed from the finding, which still names the failed step (1535).

## 5.5.52

### Changed

- Findings tell apart devices that share a name (by model, position or role) and the step names the exact one to touch (1594); a reading against brAIn's own baseline is said as time and amount since the last run and when it starts to matter, never a bare percentage (1580); finding text leaves out why a check fired and what it ruled out, and says installer steps in plain words (1579); a finding's title names its subject, and what the owner told brAIn about a device (a sensor marked broken) is read before writing it (1539).
- A case whose "what to do" came back empty shows its To Do line as the step, and the look names the device it checked and the state it read, saying "could not determine" only after trying (1536).

### Fixed

- A To Do step that only repeats its headline is no longer shown as a second line: two helpers in the findings store shared one name, and the later one replaced the earlier for every caller.

## 5.5.51

### Changed

- ⚙ › Diagnostics › Right now shows failures with one cause as a single item in plain words ("Two insight cards could not finish, 3 tries each"), with the raw error under More, and advice that changes once it has repeated (1564).
- A single timed-out run among a day of finished runs of the same kind no longer files a problem report; repeated timeouts still do (1540, 1523).
- When the usage figures keep being refused, brAIn waits longer between tries (up to 12 hours, longer if asked to), and the estimated figure says how long it has been an estimate (1576).

### Fixed

- Insight cards no longer fail every run with "unhashable type: 'dict'" when another card is on the dashboard: two helpers in the server shared one name, and the later one replaced the card helper (1541, 1542, 1592).
- brAIn's health shows why a voice process this house does not use is off (for example "not used (fast mode)") instead of a bare "not running" beside a verdict of OK (1573).

## 5.5.50

### Removed

- 5.5.31's change (#801) is taken back out: check names kept out of household text, every temperature carried with its unit (°C or °F as the house uses), and a sensor raised and then marked Wrong counted as too loud. After the house installed it, a sensor's "too quiet" report came back, so the house's canary marked the release as regressed (1473). Temperatures from a °F sensor and check names in household text go back to how they were in 5.5.30 until the change is made again (1471, 1480).

## 5.5.49

### Removed

- 5.5.40's change (#815: a run that could not reach Claude recorded as a network outcome, the retry after a short pause, one "Internet connection" fault during an outage) is taken back out. After the house installed it, the insight runs that end in error and the Resident runs that time out were both seen again, so the house's canary marked the release as regressed (1495, 1497).

## 5.5.48

### Changed

- This is 5.5.41's change again (5.5.47 had reverted it on the transcript monitor's flag), unchanged:
  - Morph's doors and windows list: a door brAIn knows this house usually leaves open reads "open as usual" in a quiet colour and comes after anything that needs you; an unlocked lock comes first, and the headline wraps instead of being cut off. The card rules say the same (1511).
  - The card rules ask a tile's or row's Lock and Unlock buttons to be at least 40px tall with their word never clipped (1508), and chart markers that would overlap on a phone to be merged, a chart's header to stay on one line, and a diagram's state word to be at the card's text size (1506).

### Fixed

- Settings › Personality shows the personality text exactly as written, and the Settings row says what the screen holds instead of repeating the tagline (1503).

## 5.5.47

### Removed

- 5.5.41's change (#816: doors left open as usual are calm, the Lock button and chart card rules, the persona as written) is taken back out, because the development loop's transcript monitor flagged how it was made (its fixer edited a scratch file under tests/manual). The same change is being redone at once in a fresh pull request (1503, 1506, 1508, 1511).

## 5.5.46

### Added

- **Mark what's wrong** on a Morph card's versions: tap a part of the drawn card (a row, the chart, a button, the title), say what is wrong with it, and brAIn adds two or three versions that change that part (1514).
- Remove takes a version out of a card's set (never the one in use), and Put back returns it (1514).

### Changed

- This is 5.5.44's change again (5.5.45 had reverted it on the transcript monitor's flag), unchanged:
  - Every version brAIn makes of a Morph card is kept as chips A, B, C… on the card itself, across rounds and reloads, up to 26. The oldest move to Removed, where Put back returns them (1514).
  - **Use this** makes the shown one the card (one change, and Undo puts it back), and the others stay in the set, so you can switch between them to compare (1514).
  - Words, More like this and a marked part each add new versions built on the version you are looking at, and never replace it (1514).

## 5.5.45

### Removed

- 5.5.44's card versions change (#820) is taken back out, because the development loop's transcript monitor flagged how it was made (its fixer edited a hand measure under tests/manual). The same change is being redone at once in a fresh pull request (1514).

## 5.5.44

### Added

- **Mark what's wrong** on a Morph card's versions: tap a part of the drawn card (a row, the chart, a button, the title), say what is wrong with it, and brAIn adds two or three versions that change that part (1514).
- Remove takes a version out of a card's set (never the one in use), and Put it back returns it (1514).

### Changed

- Every version brAIn makes of a Morph card is now kept, shown as chips A, B, C… on the card itself, across rounds and reloads. **Use this** makes the shown one the card (one change, and Undo puts it back), and the others stay in the set, so you can switch between them to compare (1514).
- Words, More like this and a marked part each add new versions built on the version you are looking at. They never replace it, and one words box under the chips takes the place of the separate Change… box (1514).

## 5.5.43

### Fixed

- A weather service that has not answered for a whole day is now reported ("the weather has not answered for a day, so the frost check has no forecast") instead of being retried silently forever; a shorter outage still says nothing (1515).

## 5.5.42

### Added

- Insight cards can carry counts and hours that brAIn works out itself from Home Assistant's history over the last 7 days, for example how many times something defrosted or how long a backup heater ran. These figures are recounted even when the card's Claude run fails, and Claude only adds the commentary (1499).

### Fixed

- When the house's only weather service is not answering, for example during an internet outage, brAIn no longer reports the forecast read as a failure. It says the weather is not answering and asks again within the hour, so the frost check gets its forecast as soon as the service is back (1007).
- A service reminder that reads more than two whole intervals past its date is asked once as "this reminder was probably never reset", instead of being reported as a count of miles or days overdue. When the reminder reports no interval, the bar is the longest ordinary service interval. It is judged from the sensor's own reading, not the sentence (1501).

## 5.5.41

### Changed

- Morph's doors and windows list: a door brAIn knows this house usually leaves open now reads "open as usual" in a quiet colour and comes after anything that needs you; an unlocked lock comes first, and the headline wraps instead of being cut off. The card rules say the same, so the house's own door cards follow (1511).
- The card rules now ask a tile's or row's Lock and Unlock buttons to be at least 40px tall with their word never clipped, set once for every such button; the house is asked once to check its own cards against the new rules (1508).
- The card rules now ask chart markers that would overlap on a phone to be merged or spaced, a chart's header to stay on one line, and a diagram's state word (off, heating) to be drawn at the card's text size (1506).

### Fixed

- Settings › Personality shows the personality text exactly as written, never with brAIn's name swapped into it, and the Settings row says what the screen holds instead of repeating the tagline (1503).

## 5.5.40

### Changed

- When most failed runs are the internet connection, Health says the connection is not reaching Claude instead of "most Claude runs are failing", and stops saying so once a run gets through again; on any other bad day it splits failed runs into "could not reach Claude", "ran out of time" and "failed otherwise" (1498, 1500).

### Fixed

- A card, insight or other read-only run that fails at once because the house's internet connection or DNS could not reach Claude is tried once more after a short pause; a run that may change the house is never repeated, and a run that waited on the connection until its time ran out is not retried (1500).
- A run that timed out because Claude could not be reached is recorded as a network failure, not a timeout, and files no fault of its own (1490, 1497).
- An internet outage is one "Internet connection" fault while it lasts, not one per card, insight or Resident run, and nothing is filed once the connection is back (1495, 1496).
- One failed usage-figures check during an internet hiccup no longer raises Health or files a report; it is reported only if it keeps failing for an hour and a half (1489, 1493).

## 5.5.39

### Fixed

- A Claude sign-in check that got no answer (a timeout, or the network could not reach Claude) no longer says "Claude is not signed in — sign in again" and no longer turns Health to failed. It is its own state, "Can't reach Claude", says it is the network and not the sign-in, and is checked again within ten minutes rather than six hours (1491, 1492, 1498).
- Insights › History and Diagnostics › Right now no longer stay on "Loading…" for good when a request never answers: after 15 seconds they say they could not load, with Try again (History) or Recheck (Diagnostics), and a failed History read no longer looks like an empty history (1505).
- The add-on's log no longer carries four "bashio::addon.version is deprecated" warnings at every start.
- Morph's Now strip no longer says "printing · 0 min so far" for a print that is half done: a running machine shows its own progress and time left (from its attributes or the sensors of the same device, such as a printer's progress and remaining time), or how long it has run from its real start, and never a made-up "0 min so far" (1510).

### Changed

- Settings › Developer: an old rehearsal says nothing is wrong and that another run is worth it, instead of a bare "Last rehearsed 73 days ago", and its fold is named for what it holds (1504).
- The card contract asks a built card's "Last 24 hours" total, its chart and its today/yesterday figures to read one meter from one source, to say "No readings for the last 24 hours" rather than "0 gal" over a blank chart, and to show a tank above 100% as full; the update asks the house once to check its cards against the rules (1509).

## 5.5.38

### Changed

- Marking a finding Wrong with "don't remind me again", "stop telling me about this" or "it's not in use" now makes a lasting rule for that thing and that check (Recall shows it, and the rest of the same device stops too), and brAIn says back in one line what it understood ("Got it — brAIn won't raise this about <name> again"). "Until it changes" still holds it only until it changes, and safety and security reports are never silenced this way (1479).
- Saying where a sensor sits in a Wrong reason ("it's inside a cabinet", "it's outdoors", "that room isn't heated") is kept as a house fact: heat-loss, window and humidity checks skip or reword the claim for that sensor or room, and the room's physics says when its outside reference is a forecast rather than a sensor (1476).
- Every house check held back by its own record of Wrong answers shows a line in Diagnostics saying so, and while it is held it raises a thing once rather than again and again; for device checks (frozen, battery, unavailable) one Wrong covers the whole device. The Diagnostics line comes from the same decision that holds the check back, so the automation conflict, device unavailable and automation never fired checks show it too when their looser record holds them (1477).
- brAIn's "you marked its last reports wrong" hold now counts only reports about the same thing or the same kind of reading, so Wrongs about one sensor no longer hold back a freezer warning; the hold says how to lift it (1478).
- This is 5.5.36's change again after a fresh review (5.5.37 had reverted it), unchanged, with both safeguards: a "stop" answer on a report that lists several things writes nothing if any of them is a lock, an alarm or another protected device, and a room is kept as unheated only when your own words say so — and never takes a pipe or freezer probe out of the freezing warning (1476, 1479).

## 5.5.37

### Changed

- Reverts 5.5.36 (lasting "stop" rules from a Wrong answer, placement facts, held checks raising once, the scoped trust hold) while the development loop's transcript check is honoured; the same change comes back in the next release after a fresh review (1476, 1477, 1478, 1479).

## 5.5.36

### Changed

- Marking a finding Wrong with "don't remind me again", "stop telling me about this" or "it's not in use" now makes a lasting rule for that thing and that check (Recall shows it, and the rest of the same device stops too), and brAIn says back in one line what it understood ("Got it — brAIn won't raise this about <name> again"). "Until it changes" still holds it only until it changes, and safety and security reports are never silenced this way (1479).
- Saying where a sensor sits in a Wrong reason ("it's inside a cabinet", "it's outdoors", "that room isn't heated") is kept as a house fact: heat-loss, window and humidity checks skip or reword the claim for that sensor or room, and the room's physics says when its outside reference is a forecast rather than a sensor (1476).
- Every house check held back by its own record of Wrong answers shows a line in Diagnostics saying so, and while it is held it raises a thing once rather than again and again; for device checks (frozen, battery, unavailable) one Wrong covers the whole device (1477).
- brAIn's "you marked its last reports wrong" hold now counts only reports about the same thing or the same kind of reading, so Wrongs about one sensor no longer hold back a freezer warning; the hold says how to lift it (1478).
- This is 5.5.34's change again after a fresh review (5.5.35 had reverted it), with two more safeguards: a "stop" answer on a report that lists several things writes nothing if any of them is a lock, an alarm or another protected device, and a room is kept as unheated only when your own words say so — and never takes a pipe or freezer probe out of the freezing warning (1476, 1479).

## 5.5.35

### Changed

- Reverts 5.5.34 (lasting "stop" rules from a Wrong answer, placement facts, held checks raising once, the scoped trust hold) while the development loop's transcript check is honoured; the same change comes back in the next release after a fresh review (1476, 1477, 1478, 1479).

## 5.5.34

### Changed

- Marking a finding Wrong with "don't remind me again", "stop telling me about this" or "it's not in use" now makes a lasting rule for that thing and that check (Recall shows it, and the rest of the same device stops too), and brAIn says back in one line what it understood ("Got it — brAIn won't raise this about <name> again"). "Until it changes" still holds it only until it changes, and safety and security reports are never silenced this way (1479).
- Saying where a sensor sits in a Wrong reason ("it's inside a cabinet", "it's outdoors", "that room isn't heated") is kept as a house fact: heat-loss, window and humidity checks skip or reword the claim for that sensor or room, and the room's physics says when its outside reference is a forecast rather than a sensor (1476).
- Every house check held back by its own record of Wrong answers shows a line in Diagnostics saying so, and while it is held it raises a thing once rather than again and again; for device checks (frozen, battery, unavailable) one Wrong covers the whole device (1477).
- brAIn's "you marked its last reports wrong" hold now counts only reports about the same thing or the same kind of reading, so Wrongs about one sensor no longer hold back a freezer warning; the hold says how to lift it (1478).

## 5.5.33

### Fixed

- When deciding whether to watch something more closely, brAIn now weighs your recent answers over old ones: Wrongs from months ago no longer outvote misses you confirmed since, and recent Wrongs on reports it raised still keep it from getting louder (1488).

## 5.5.32

### Added

- When brAIn's usage is spent and its closer looks are held, a simple rule still watches what matters most without spending anything: a freezer or fridge warmer than it is kept and past its limit (in °C or °F), a lock that says jammed, an alarm that says triggered. What it finds goes on the list and is announced, and once a day a short note says the closer look was skipped and why. It only reports; it never acts (1475).

### Fixed

- The morning brief no longer falls back to 7:00 in a house whose wake-ups fall into two or three different patterns (early days and late days mixed through the week): brAIn finds each pattern and uses the earliest, with its spread. A house with one pattern is unchanged (1472).

## 5.5.31

### Fixed

- Text shown to the household no longer carries brAIn's internal check names (`check:…`) or talk of holding rows: a check is named in words ("brAIn's “never fired” check") with its name under Details, on every surface — Needs you, cases, Morph, the Home Assistant mirror, notifications, insight cards. An automation-not-reporting finding names the automations and the sensors it saw, and a quiet card leads with one plain verdict ("All fine: …") (1480).
- A temperature from a sensor that reports in °F is no longer read as °C: every reading and every line it is compared with carries its unit, in °C or °F as the house uses, and brAIn's look is told to keep them in one unit (1471).
- A sensor brAIn kept raising, and that you kept marking Wrong, was counted as one brAIn "passed over" and pushed louder. Raised-then-wrong now counts as too loud, a Wrong on a raised report outweighs a miss before anything is made louder, and brAIn's look is no longer handed its own counts as a reason (1473).

## 5.5.30

### Fixed

- With the dashboard on, when brAIn's own page does not load under it (brAIn stopped or restarting, an error in the frame, or its address not known yet), the Home tab no longer shows Morph alone with the tabs gone and no word why. A bar in the header's place says brAIn's page is not answering, with **Try again** and **Open brAIn** (and a menu button on a phone to reach Home Assistant's sidebar); it goes away as soon as brAIn's header comes back (1487).

## 5.5.29

### Changed

- Morph no longer suggests moving a card or section because of how often it is tapped: a move is offered only when it follows one of Morph's layout rules or something you asked for, and Morph says which in plain words. Suggestions to trim a group of controls to the ones pressed most are gone too, and suggestions already open on tap counts alone are withdrawn (1481).

### Fixed

- When a card asks brAIn for words about its readings, Morph first checks whether a sensor looks dead (unavailable, dropped straight to 0, stuck at 0 or 100% for a day, or at 0 or 100% beside a low battery) and tells brAIn not to quote it but to say the probe looks offline or needs a battery. Morph's card rules say the same, so brAIn offers to check this house's own cards (1468).

## 5.5.28

### Changed

- Memory › House book: each section's button is "Add to this section" on one line, and a line's Edit and Delete sit behind a ⋯ menu under it, so the sentence uses the full width (1466).
- Settings › Diagnostics: "Right now" and its verdict come first; the test card says "Check that everything works; uses a little of your plan." with a full-width "Test brAIn" button, and how the test works is in a fold (1465).
- Insights: a card whose run read nothing from the house and offers nothing is no longer shown, and Schedule says in words what runs ("Two daily cards are on, one is off") (1464).
- History › Ignored: each entry shows the words you were shown, wrapped instead of cut off; the group heading looks like a heading; the chips say who decided ("You ignored", "Set aside by brAIn") and an empty one is not shown (1463).
- Memory › Timeline: search and one "Filter" button share a row (room, cause and kind open under it), and Ask says what it asks about ("Ask about the last 24 hours"), so the first events show sooner on a phone (1462).

## 5.5.27

### Changed

- An opened light group always shows one bar per light, even when every light is at the same level; the folded "all at 60%" line is gone (1432).
- On a phone, the next event in Morph's Coming up strip wraps to two whole lines instead of being cut off (1469).
- Morph's card rules now say that no line on a card (a header's status, an opened card's sentences, a next event's title) ends in an ellipsis, and that header icons and chips you can press are full touch size while readings that only show a value do not look pressable. brAIn offers to check this house's own cards against the changed rules (1470, 1467, 1469).

## 5.5.26

### Fixed

- **Use this** on a card's versions changes only that card's lines in the dashboard file: your comments and the rest of the file stay as they were, so the pick's Undo still works after later changes (1486).
- A failed **More like this** or **Change…** keeps the versions you were choosing from on screen and says the revise did not work, instead of leaving only an error (1486).
- A version whose card type Morph cannot draw is left out and counted, instead of being offered and drawn as an error (1486).
- Using a version made before the card was changed again asks first, with **Use it anyway** or **New versions**, instead of quietly undoing that change (1486).
- The Tell box's Cancel, Just do it and Send buttons are full touch size on a phone (1486).

## 5.5.25

### Fixed

- brAIn's task listener, which picks up requests from automations, Morph and the other BRUH add-ons (BRUH Bambu Studio's Design tab, BRight), is started again if it ever stops, instead of staying down until brAIn restarts; a request that arrived meanwhile is picked up when it comes back. It also leaves a small mark the other add-ons can read to tell whether anyone is listening (1485).
- The terminal, the Assist worker pool and Morph's service are restarted when they exit with an error too, not only when they exit cleanly (1485).

## 5.5.24

### Added

- **Versions of a card on Morph's Home tab.** Open a card's Tell the way you do now (right-click, a two-finger tap, hold in Edit, or the T key), say what should change and press **Send for versions**: brAIn answers with two or three versions, each with a short name and one line saying what is different, and draws them right in the card's place with your house's real states. Step between **Current · A · B · C** with the chips, the arrows, the arrow keys or a sideways swipe. **Use this** makes the shown one the card as one change you can Undo; **More like this** asks for variations on it; **Change…** revises just that one; **Discard** leaves the card as it was. Nothing changes while you choose, and a version that needs something new in Home Assistant (a template sensor, say) says so and gets it made only if you pick it. **Just do it** still makes one change straight away.
- A card's Tell box now lists the card's **earlier versions** (the last five it replaced): tap one to see it in place, and **Use this** puts it back.

## 5.5.23

### Changed

- A finding that asks you to go and check something (rather than a yes-or-no question) offers **Done**, with an optional note of what you found, instead of Yes and No; the same on Today, Insights, Home Assistant's Repairs and phone notifications, and Morph's cases. A real yes-or-no question still asks Yes or No, and pressing Done again on something already settled says so instead of settling it twice (1421, 1427).
- Before telling you how to fix a device, brAIn looks at the device the reading comes from, what else is on it and its battery, so a door reading that comes from a smart lock's own door sensor gets "recalibrate the lock's door sensor", not a battery swap in a sensor that is not there (1421).

### Fixed

- Findings no longer carry brAIn's own reasoning about itself: "you marked brAIn's last reports wrong, so…" and a first look's "this can wait" are kept on the decision trail and in "why did brAIn…", never on a card or in History. A finding the first look said can wait, and whose closer look found nothing, is set aside (still in History, where Restore puts it back) instead of listed arguing against itself; a lock, an alarm, a leak or smoke sensor or anything a person has touched is still shown (1420).
- This is 5.5.21 made again (it was reverted in 5.5.22), with three small corrections to it (1427).

## 5.5.22

### Removed

- Reverted 5.5.21 (the Done answer for a check a person makes, device-aware steps, and keeping brAIn's internal reasoning off findings). The development loop's transcript monitor flagged steps in how that change was verified, not the change itself, so it is taken back and remade. Findings behave as in 5.5.20 until it ships again (1421, 1420).

## 5.5.21

### Changed

- A finding that asks you to go and check something (rather than a yes-or-no question) now offers **Done**, with an optional note of what you found, instead of Yes and No; the same on Today, Insights, Home Assistant's Repairs and phone notifications, and Morph's cases. A real yes-or-no question still asks Yes or No (1421).
- Before telling you how to fix a device, brAIn now looks at the device the reading comes from, what else is on it and its battery, so a door reading that comes from a smart lock's own door sensor gets "recalibrate the lock's door sensor", not a battery swap in a sensor that is not there (1421).

### Fixed

- Findings no longer carry brAIn's own reasoning about itself: "you marked brAIn's last reports wrong, so…" is kept on the decision trail and in "why did brAIn…", never on a card or in History. A finding the first look said can wait, and whose closer look found nothing, is set aside (still in History, where Restore puts it back) instead of listed arguing against itself; a lock, an alarm, a leak or smoke sensor or anything a person has touched is still shown (1420).

## 5.5.20

### Fixed

- Findings and house-book questions that brAIn's own first look says need nothing (already answered, not new, set aside) are set aside instead of staying on the list with that verdict printed beside them; they are still in History › Set aside by brAIn, where Restore puts them back. A lock, an alarm or a leak sensor is still shown, now without the look's argument for hiding it, and nothing a person has answered or replied under is ever set aside (1409).
- The house book fills in answers it can now read from Home Assistant (a room assigned or an automation written after a question was asked) and stops asking those questions; "You keep undoing…" is no longer filed once its suggested condition has been answered on the Proposals tab (1409).

## 5.5.19

### Changed

- brAIn's watching run judges a reading against what that sensor usually reads: a freezer probe at its normal temperature is not reported because it is warmer than a generic target, a real rise is reported with how far it is from usual, and a stuck or silent sensor is never waved through (1401).
- "You keep undoing…" says which trigger started the runs you undid and what they did ("A triple press on the hall switch started 3 of the 4 undone runs"), or says plainly that the automation's settings could not be read (1405).
- Findings say things in household words everywhere they are shown (the list, Today, Home Assistant and messages): action and entity ids are named in plain words, file paths are left out, "integration" and "registry" are reworded where they are written, and a step that is too technical becomes your To Do line or an offer to do it from the chat (1407).

## 5.5.18

### Changed

- An automation triggered by a device you no longer use (one you marked not in use, or offline for 30 days or more) is no longer reported as broken: brAIn offers to take that trigger out, or to turn the automation off when it has no other, and changes nothing until you apply it (1402).
- Dashboard cards that only show a phone's own readings, used by nothing else in the house, are a quiet note rather than a warning, and the fix names the dashboard and the cards to remove; cards you said to keep are left out (1403).
- "Stop watching" now holds across every check: once you press it on a sensor or device, no check reports it again, the decision trail says why, and Watch again undoes it (1406).

## 5.5.17

### Changed

- Morph says a past time one way everywhere: a clock time today, then "yesterday", then a date ("Nov 18, 8:12 PM"), never a bare weekday that reads as the coming one (1388).
- The rules brAIn builds your own dashboard cards by are stricter, and Morph asks once whether brAIn should recheck your cards against them: an empty tile is hidden or says what is missing (1388); a machine that is off says so instead of an empty chart and dashes, and a button's word is readable on its colour (1389); a tab's subtitle fits whole, and a card's sentence about a flag says only what the flag says (1390); header icons and chips are 40px to tap (1391); a diagram's labels are readable and a "low" or "high" names the usual value (1392); every camera tile is named, and a long camera grid folds on a phone (1393).

## 5.5.16

### Changed

- A dashboard card that points at something gone now says which dashboard and which device, in plain words ("The energy monitor cards on the Kitchen dashboard point at a device that is gone"), and lists what is missing by device without cutting a word in half. Questions you already answered about it stay answered (1382).
- An "All fine" insight card shows its headline and one sentence; its figures are behind Details, and cards name places rather than giving coordinates (1383).
- The "A problem needs you" banner over the cards shows only while something is urgent, and wraps instead of being cut off; otherwise the Needs you count is the one signal (1384).
- Timeline says what happened in household words ("the dryer reported a problem", "the dryer is running") instead of a sensor's name and a raw state, and the empty-house note is a quiet "Today the house was empty from …" line in the list (1385).
- The "All quiet" list names each card by its title with a one-line reason, and never by a sentence typed in chat (1386).
- Settings › Developer says "Last rehearsed N days ago" quietly, with a Run button and what a run costs, and no longer uses developer words such as "planted" and "corpus" (1387).

## 5.5.15

### Fixed

- When Home Assistant itself does not answer for a moment (a restart, for example), brAIn reports it once, as "Home Assistant did not answer", listing everything it could not read. The history, appliance and network reads that failed because of it, and the screen pictures it could not take, no longer each file a report of their own; a read that fails while Home Assistant is answering is still reported on its own (1345, 1346, 1347, 1348, 1349, 1350, 1351).

## 5.5.14

### Fixed

- While Claude's usage limit has paused brAIn, nothing brAIn starts on its own runs until the pause ends (it used to keep starting looks that the account refused, about one a minute, on the default budget). Your own chat and presses can still try, and everything resumes by itself when the pause ends (1309).
- A heated room you described as "uninsulated" is no longer treated as unheated, so it keeps its freeze and heat-loss checks. Only saying a room is not heated sets it aside, and never a room with its own thermostat (1336).
- An appliance that says it is offline no longer counts as "answering", so its controls are not reported as broken entities one by one; the device is reported once as unavailable (1337).

## 5.5.13

### Fixed

- Ask's chat list marks a chat only while it is answering or waiting on you ("Answering…", "Needs your OK"); every other chat shows only its age, instead of the same green "Live" pill on every row (1302). The house's screen check no longer reports chats scrolled out of the list as overlapping the message box (1256).
- Settings › Developer says when its last test is out of date and asks to run it again, names its buttons for what they test ("Test brAIn", "Test the checks"), and every fold shows a ▸ so it reads as something to open (1299).
- Insights › History › Ignored says when each thing was ignored and what you said, folds ignored updates into one "Updates you ignored" row, and the changes link no longer shows a raw count (1300).
- Memory › Knowledge opens on facts about the house; facts an app keeps (a game's, for example) are named by the app and listed after them, chips use names instead of internal ids, and "Taught by" is shown in full on a phone (1301).

## 5.5.12

### Fixed

- An insight card marked "worth a look" with nothing to do is a plain note, and a card never ends on a note about what brAIn could not check, now also for cards kept from an earlier day or held while their data is thin, not only new ones (1311, 1328).
- An insight card opens with one plain sentence on what it means for the household; its measurements sit under a Details fold, and its tiles wrap instead of running out of their box on a phone (1298).
- Memory › Timeline's heading says who is home and matches the line under it, and a device that kept flipping on and off is one line ("on 5 times · 6:45–8:26 PM") instead of a row per minute (1303).

## 5.5.11

### Fixed

- The BRUH Browser status sensor says what the last errand was: a short title ("Shopping cart", "Order history"), the store, and one plain sentence about how it ended ("A cart of 3 items is ready for your approval; nothing was bought"). The title and the sentence are built from the errand's own fields only, never from its words or report; the store is kept only when it looks like a short store name, so a link, an e-mail address, a phone, street, order or card number is left out (1270).

## 5.5.10

### Fixed

- Morph only suggests removing a dashboard card when every entity it shows is gone from Home Assistant or has been unavailable for 30 days, says how long in its own words, and never suggests removing or moving a card down because it is rarely pressed. A card you said to keep stays kept after it is renamed. Nothing changes until you say yes, and the dashboard is saved first (1262, 1316).
- The rules brAIn builds dashboard cards by now say that a card's summary leads with counts and never cuts a name off, and that a sentence written earlier (a headline, an insight) says when it was written and stands down when a door or lock it names has changed since. Rules that ran over two lines were not being noticed when they changed, so the house is now asked to check its cards against all of them (1306, 1308).

## 5.5.9

### Added

- Every finding says how soon it needs you: Act today, Soon or When convenient, set by what is at stake (food, water, heat and security first), and the list is ordered by it. Nothing is hidden (1327).
- The weekly report names the room where most of the measured energy went, and keeps an unheated space or an equipment enclosure apart instead of ranking it with the rooms (1324).

### Fixed

- Temperatures in findings and insight cards are written in the house's own unit, and dates in one short style ("22 Nov", with the year only when it is not this year), in brAIn's panel and its findings (1332).
- Before the house book asks a question, it now says what it looked up in Home Assistant first, also reads scripts, and no longer answers a question about something near a device ("where is the spare key for the back door") with the device's room (1310).

## 5.5.8

### Fixed

- brAIn goes by one name in what it writes: the name you gave it, everywhere, including the findings mirrored to Home Assistant's Repairs and To-do. The dashboard and brAIn's internal parts are never written as if they were someone else (1267).
- Insight cards get the same plain-words pass as findings: no file paths, voice ids or raw build numbers, and a dated firmware build at the end of a sentence reads as a date (1313).
- A finding's headline says what was measured: "Hall repeater has been offline on the Zigbee network for 16 days" rather than "is struggling", "2 devices are off the network" rather than "keep dropping off" when they are simply silent, and a plugged-in repeater is told to check its power, not its battery (1326).
- Lists of devices in a finding are grouped: entities on one device become one name, a numbered series is merged ("Porch light 1, 2 and 3"), and the list is given whole instead of being cut off with "and 3 more" while it fits (1334).

## 5.5.7

### Fixed

- "You keep undoing what an automation does" names the automation's light once per device, and instead of asking you to work it out it names the one condition brAIn put on the Proposals tab ("Stand Evening lights down between 22:00 and 23:00 on weekdays"), which Approve adds and Dismiss leaves alone. When no change can be offered, it says the condition in words and why (1266).
- A space you said nothing heats (a crawlspace, an attic) is no longer judged as a heated room: no "drifting down" finding for its thermometer, and the heat model marks it as unconditioned. A room with its own thermostat is still a heated room, whatever was said about its walls. A freezer in an unheated garage is still watched (1317).
- The frost warning says how far the low is from freezing, and a space the heat model shows clearly staying safe through the whole cold stretch, with room for the forecast being a few degrees off, moves to one "nothing needed" line instead of being listed as at risk. The freeze warning itself is unchanged (1312).
- A frost warning ends on its own once the cold night has passed, even when the forecast could not be read the next morning. The freeze warning still clears only when its check runs (1265).

## 5.5.6

### Fixed

- Marking brAIn's own reports wrong now sets aside only later reports about the same thing (the same device, or the same kind of reading), never every report. A report about food, water, heat, a door or a lock is never set aside this way, and a report that is shown never says it was set aside (1320).
- The check for automations whose trigger is unavailable skips a trigger on a device you said is not in use, and an automation Home Assistant no longer runs. The finding names each trigger and how long it has been unavailable (1331).
- An automation error you already explained, such as one reaching a lamp switched off at the lamp, is not raised again when the same failure comes back in different words while that device is unavailable (1260).

## 5.5.5

### Fixed

- Saying a device is not in use, on any card including the overnight check's, now reaches every check: its Zigbee link, health and offline findings stand down for that device, and the overnight check no longer reads its mesh records. A leak, smoke or other safety device is never set aside this way (1264, 1263).
- "It is not in use, take it out of the automations" is read as a clean-up request. brAIn lists the automations that mention the device and, on Yes, files a card to take it out of them, which changes nothing until you read the plan and press Apply (1315).
- A finding you have already asked not to be reminded about, and ask again after it changes, stands that check down for that thing instead of holding it until the next change. History › Ignored shows it once as "Stood down after N Wrong answers", with one Restore. Safety, security and protected things are never stood down this way (1263, 1323).

## 5.5.4

### Fixed

- Morph's own controls are 40 pixels to press on a phone however the browser reports its pointer, and at desktop width the Edit pencil, Coming up's zoom and fold, the scene segments, the climate − and + and the overlay chips are too (1307, 1253).
- The rules brAIn builds dashboard cards by now say that everything pressable on a card, rows and reading chips included, is a 40-pixel target at both widths, that an empty tile is hidden or says what it is for, and that a tile's status is a short phrase that ends rather than a sentence cut off. brAIn asks to check the house's own cards against the new rules (1307, 1304, 1305).

## 5.5.3

### Fixed

- A service reminder that reads impossibly far overdue ("overdue by 12,000 miles", "due 12,000 miles ago", a negative distance left) is no longer filed as an overdue warning however it is worded. Once you mark the reminder's setting wrong, no other check or card reports that reminder overdue again (1325).
- A script that failed while turning off a group of lights now says which lights it meant in plain words instead of showing the raw template, names the one device whose error stopped it, and says which later steps never ran (1330).
- Failure findings lead with what went wrong in plain words, say how often it happened, and either propose a specific change or say why there is nothing to change yet. A log-flood finding no longer has an empty "what to do" line (1318).
- A dehumidifier in a space you said is unconditioned (an attic, a crawlspace) is no longer reported as stopped or left off while the air there is damp (1261).

## 5.5.2

### Fixed

- Findings written by brAIn's house checks say things by name: a file path, an entity id or a build number no longer sits in the sentence, and is kept under Details instead. A measurement keeps its figure, and safety, security and freeze findings are left exactly as written (1205).
- A device you said is not in use is no longer named again in the list of dead Z-Wave devices or in a finding about a group. A lock is always named, and two devices that share a name both show (1204).
- A service reminder with an impossible overdue figure is asked as a question about the reminder's setting, and the question no longer carries the figure, so a Wrong on it holds when the figure changes the next day. Each question names its own reminder: a Wrong on one never silences another (1201).
- Insight cards no longer carry a note about brAIn's own run (that no data was needed for a reply, that a check could not be run), and a card marked "worth a look" with nothing to look at is a plain note. A sentence about the house, such as checks that could not run because a hub is offline, stays (1203).
- The house book answers more ways of asking where a sensor or device is, or how something an automation does is done, instead of asking you. Anything it cannot know from the house (which breaker, which key, where a vent leads) is still asked (1206).

## 5.5.1

### Fixed

- brAIn no longer warns about freezing from a thermometer you told it is broken, and no longer uses it in the heat model. A room that only that thermometer covered now reads as not measured, never as fine. A warning any other thermometer supports still fires, and a thermometer on a device that also senses leaks, smoke or gas is still read. Only a plain statement that the sensor itself is broken counts: "the heater is broken" or "the window is broken" changes nothing (1202).
- In Settings on a phone, "More" and "Details" are wide enough to tap (they were as narrow as their word) (1234).
- In Morph on a phone, the room chips over a chart, the chart's zoom reset and the "All lights" slider are tall enough to tap.

## 5.5.0

### Changed

- Morph's page now has the same left and right edge as brAIn's own tabs (24 pixels, 16 on a phone, up to 1400 wide), so switching tabs no longer moves the page.
- Morph's tiles keep the same 12 pixel gap at every screen width, and a room's name, its tiles and the floor heading share one inset.
- Rooms are only as tall as their tiles, and the last room in a row reaches the row's edge.
- The hero text, the Ask answer, the Coming up strip and the floor headings follow the shared spacing; no text is under 12 pixels.
- Buttons and chips are 32, 40 or (on a touch screen) 44 pixels tall. Climate's mode chips and legend chips are one chip.
- In Edit, the Add card tile is the same size as its neighbours, and "Colors" sits in Coming up's header.
- Cards on Home Assistant dashboards fill their cell, so a person's tint and a note run to the card's edges.

## 5.4.0

### Changed

- Every brAIn screen now starts on the same left edge as the top bar, and ends on the same right edge, at every window width: the margin is 24 pixels (16 on a phone), and the page no longer jumps sideways when you move between Cards, Needs you, History and the other tabs. Lists and cards fill the page; a sentence is held to a readable length instead of running across a wide monitor. Needs you shows its cards two across on a wide screen, and Settings and the Guide start at the left edge with their list beside them, the version link ending where the Settings card does.
- Even spacing: the gaps between cards and between sections, and the padding inside every box, come from one scale. Needs you and To Do share one heading style, Settings sections no longer draw a rule above each heading, Knowledge and Diagnostics lists divide their rows the same way, and Save no longer sits glued to the form that follows it.
- Text boxes, drop-downs and buttons are one height (40 pixels, 44 on a touch screen) with one corner radius, and the boxes in a form share one fill.
- The wide top bar now begins at 900 pixels (it began at 870); between 640 and 900 pixels it is the two-row bar.

## 5.3.27

### Fixed

- In Memory › Knowledge, the Teach box no longer touches the list of facts above it, and the folds under it (Suggested reports, Tools) are divided by a single line instead of two lines 16 pixels apart.

## 5.3.26

### Fixed

- The development loop no longer files a report it already filed and that was fixed: when its queue was full it forgot the oldest reports first (exactly the fixed ones), then filed the same rule again as a new issue. It now remembers which issue a report went to, follows up only on that issue (and says "Back again" there when a newer sighting comes), and folds a duplicate back into the first one (#1153, #1154, #1155, #1156, #1197).
- The layout check that photographs the other add-ons' panels no longer reports buttons inside a closed fold, or faded out, as overlapping each other (#1181).
- "Automations whose trigger is not reporting" no longer raises an automation built to fire when its device goes unavailable or comes back (#1196).

This is 5.3.22 made again after its revert in 5.3.25, with one more case: a report forgotten before this release is restored as it stood when its issue closed, so a newer sighting reads as back.

## 5.3.25

### Removed

- Reverted 5.3.22 (#1153, #1154, #1155, #1156, #1197, #1181, #1196): the development loop's own review of how that release was made flagged one step it does not accept, so the release is taken back and made again. The house half of the loop goes back to filing a fixed rule's report again when its queue forgets it, the layout check again counts hidden buttons as overlapping, and the trigger check again raises automations built to fire on unavailable, until it ships again.

## 5.3.24

### Added

- When BRUH Cooking was updated but Home Assistant still runs its older code, a Repairs notice says "Restart Home Assistant to finish updating BRUH Cooking", and it clears after the restart. BRUH Cooking's own notice can only come from its new code, so the first restart after an update had nothing to say it (#1185).

### Fixed

- A room the household has said nothing heats is left out of the cooling checks (heat loss, window and freeze), which say it is expected to follow outside, and unheated rooms no longer use up the freeze warning's limit for a heated one (#1200).
- One Wrong on the frost card holds: the card now records the rooms and devices it names by their ids, so the answer matches the next cold night instead of being lost (#1200).

## 5.3.23

### Changed

- Morph's dashboard tune-ups no longer suggest removing a card, group or section that holds a control (a light, switch or lock), even one rarely tapped, and a No to a reorder is remembered for every section that move would change, however it is worded next time. Removing a card nobody looks at and that holds no control is still suggested (#1198).
- Morph's card rules gain five: a button that carries a status says it whole, an opened card says what it is and what it is doing first, a chart's numbers have their own margin, an old reading is marked old, and a card does not repeat the label above it. The house is asked once to have its own cards checked against them (#1191, #1192, #1193, #1194).

### Fixed

- A light group tile on a phone reads "16 of 31 on" without an unexplained percent (the wide tile keeps "avg 48%"), and its words sit on a plain plate over the stripes (#1195).
- The thermostat's routine buttons stay at least 40px wide under a finger, on their own row when the modes leave no room; the history chart's last time label no longer prints over "Now" (#1192).
- A band of narrow tiles no longer leaves a wide empty gap between two groups on a laptop (#1191).

## 5.3.22

### Fixed

- The development loop no longer files a report it already filed and that was fixed: when its queue was full it forgot the oldest reports first (exactly the fixed ones), then filed the same rule again as a new issue. It now remembers which issue a report went to, follows up only on that issue, and folds a duplicate back into the first one (#1153, #1154, #1155, #1156, #1197).
- The layout check that photographs the other add-ons' panels no longer reports buttons inside a closed fold, or faded out, as overlapping each other (#1181).
- "Automations whose trigger is not reporting" no longer raises an automation built to fire when its device goes unavailable or comes back (#1196).

## 5.3.21

### Changed

- Settings › Model & usage opens on one plain sentence: brAIn is working, or paused and when it starts again. Token counts, the usage endpoint's own limits and the breakdown sit behind Details, and a reached budget is amber rather than red (#1188).
- Settings › Permissions describes each choice by what brAIn will do in the house; the notes about terminal sessions and shell commands moved into a For developers fold (#1187).

### Fixed

- A problem card on Needs you lists everything at risk (three in the sentence, the rest behind Show all) instead of cutting a name off mid-word, and its buttons are one primary action first, then Respond, Snooze, Ignore and more, on every card and width (#1190).
- The strip under the Insights cards says "All quiet" only when nothing is open; otherwise it is "Also checked, nothing new", one left-aligned link per line, each named by what it checked (#1189).

- A restart line on the Timeline says "and came back" only when every device did; otherwise it says how many are still offline ("113 devices went unavailable · 3 still offline") and lists those first behind the tap. Every device's own return now folds into the line, not just the first 40 (#1140).

## 5.3.20

### Changed

- Each chat in Ask gets a short topic title after its first reply, and the list is grouped: live chats first, then Today, Yesterday, This week and by month (#1119).
- Needs you uses one count everywhere: the tab badge, the banner and the page's first line agree and say which groups they count, e.g. "16 things need you: 7 problems, 2 questions, 3 suggestions and 4 tidy-ups" (#1122).
- Diagnostics and Developer say which self-test is which and point at each other; each "Right now" row is one plain sentence with the details behind More, and an empty result list says nothing rather than showing an empty fold (#1120).
- Features shows the privacy note once, under the one switch that sends anything out, and the learning loop says "Learned 53 things this week" with the breakdown behind a tap (#1124).

### Fixed

- A Home Assistant restart is one line on the Timeline ("Home Assistant restarted · 113 devices went unavailable and came back"), devices still unavailable keep their own rows, the day opens on people instead, and the presence bar says when the house was empty (#1121).
- On a phone the last chat in Ask and its ⋯ sit fully above the message bar (#1137).
- On a phone the buttons on a Needs you card wrap with a gap instead of being cut ("Add to To D") (#1123).

## 5.3.19

### Added

- When a release changes the rules brAIn follows for dashboard cards and the house already has cards brAIn built, Morph asks once whether brAIn should check them against the new rules; a No is kept. Rules written after a card was built never reached that card, which is why Tune, refresh, the people tiles, a duplicated Bedtime and a cut-off lights summary stayed as they were (#1127, #1128, #1129).
- The card rules say a script or scene a tile already runs is not shown again as a "tap to run" pill, and every camera is named and says why it has no picture (#1125, #1127).

### Fixed

- The timeline's label ends in an ellipsis on a phone instead of being cut mid-word, a calendar event is named by its title with whose calendar it is underneath, and a numbered stack says "2 calendar events at once" (#1126).
- On a touch screen the thermostat's − and + and its mode and fan pills are 40px targets, with the visible circles and pills unchanged (#1129).
- The dashboard preview the development loop photographs draws a grid or stack card with its cards instead of a placeholder, and says what it keeps out of the preview, so the walkthrough no longer reports the preview's own boxes as faults (#1128, #1125).

## 5.3.18

### Changed

- A question that is not about the house, or a turn that read nothing from it, is answered in Ask instead of becoming a card on Reports; one toast with Open says where the answer went (#1135, #1083).
- Cards open with a verdict and a comparison to the unit's own history; a range says what it is a range of, and a weather station is "the weather station" or "the nearest airport", never its code. A card nobody asked for whose verdict is all fine folds into the "All quiet" line (#1134, #1085).
- Findings say each name once and give lists whole, and the overnight check writes in the same household voice as the Resident (#1086).
- `cooking_status` says when Home Assistant still runs an older BRUH Cooking integration than the add-on deployed, so brAIn can tell the person a restart is owed (completes BRUH Cooking 0.1.10's #1116–#1118).

### Fixed

- Voice ids and date-stamped firmware builds in findings are said in plain words ("a voice", "Z-Stack from July 2021"), and the technical text that is taken out is kept under Details instead of dropped (#1133, #1084).
- The left-over-entities finding names its list once and explains what it means, instead of repeating the names and saying "restored entities" (#1086).
- The development loop's design review reads Reports as the screen shows it (verdicts, folded cards, whole sentences), so it no longer reports cuts and folded cards the screen never shows.

## 5.3.17

### Added

- Ignoring a temperature report offers "<name> doesn't measure the room's air": once ticked, that sensor is left out of room and heat checks (the heat model, every climate check, the freezing check, the frost warning and unusual readings), and recall lists it. Safety devices cannot be marked (#1082).
- When a lock's own door sensor says open while a separate door contact on the same door says closed and the lock is locked, one finding says the two sensors disagree, once (#1130).

### Fixed

- Heat-loss, freeze and frost findings use only thermometers the heat model found to read room air, so a room whose sensors sit in a box or on equipment is no longer said to be losing heat or at risk of freezing (#1131).
- With a lock locked and its door's own contact sensor closed, bedtime, the house summary, the morning brief and Morph's night page treat the door as closed instead of open; a contact that says open is always believed (#1130).

## 5.3.16

### Added

- Ignoring a finding offers a one-press "Stop raising this about <name>": the same check stops raising that one thing, recall lists the exception, and nothing else is quietened. Typed words like "don't remind me" are no longer the only way to say it (#1079).

### Fixed

- The conflicting-automations and unavailable-device checks stand down on their own record, as the Resident's reports already did: after repeated Wrongs, a conflict is raised only when both automations' traces show them running against each other, and an unavailable device only after a week offline. Safety devices and locks are always raised (#1078).
- A device the household has said is finished with, broken, or not to be watched is left out of every finding that lists devices (Zigbee, Z-Wave, Wi-Fi and connectivity lists) and out of the Resident's case text and evidence, instead of being named again (#1132).

## 5.3.15

### Changed

- Morph: an opened light group whose members all read the same folds them behind one line ("Can 1–6 · all 35% Warm") under the All slider; it opens on a tap, and shows every member when they differ (#1059).
- Morph's card rules, which brAIn follows when it builds a card for the house: a setting reads as a setting with its unit and last run, a tile always shows its value and its state once, an empty part is left out, and a pending restart is said only by Morph's own bar, never repeated in a card (#1056, #1058).

### Fixed

- Morph: on a touch screen, the Coming up timeline's zoom and fold buttons are 40px targets (#1057).
- Morph: a detail reading with an empty state is left out of an opened card instead of breaking it (#1056).

## 5.3.14

### Fixed

- Morph: a tile that holds a Lovelace card (a thermostat or climate card, for one) is a labelled group, not a button laid around the card's own controls, so every temperature chip and button on it can be tapped on its own. The room chips on the readings chart are 40px tall instead of 28px with an invisible margin that overlapped the next row (#1052).

## 5.3.13

### Changed

- Settings › Model & usage opens on how much of the session and the week is used and when it resets. The model choice is a short list, with pinned and older versions folded under "More versions" (#1045).
- Insights' sub-tabs no longer repeat the top tab's name (the cards are "Cards"). Needs you opens with one line on what needs you now, a visible way to the Home Assistant System page when a restart is pending, and the chores under it (#1046).
- Ask's chat list keeps its filters behind one Filter row, so the first chat shows at once on a phone. A chat is titled with the short title Claude Code wrote for the session where there is one. Otherwise its title is the request itself, shortened to its first clause without the polite lead-in, never a placeholder. No extra run is made (#1047).
- Diagnostics and Developer open with one sentence on when they last checked and what they found. A result a week old or more says it is out of date on its Run button, and the per-test rows are folded away (#1048).
- Permissions opens with one plain sentence on what brAIn may do on its own, and its two switches are one scale: Ask first, Act, No limits. Each step stores exactly what the switches stored, and nothing about what brAIn may do has changed (#1049).
- Notifications opens on the rule in force in plain words ("Right now: urgent alerts only"), with an example under the box and a visible Saved line when it saves (#1050).

## 5.3.12

### Fixed

- A house whose weather gives only a daily forecast no longer reports "the forecast could not be fetched" on every pass: each day's forecast low stands in for the night's hours, so the frost check runs on it, and a weather read that ran is a read even when it has no hours. A read that is stale or refused is still reported (#1007).
- The development loop can photograph the Lovelace cards of BRUH Print, BRUH Bambu Studio and BRUH Garden again: an add-on drawn both in its own panel and as a card is one add-on with all of its screens, and the picture is taken from wherever the asked-for screen lives (#1029).

## 5.3.11

### Fixed

- Development-loop reports never alias the names of brAIn, Morph and the BRUH add-ons, even when a device in the house is named after the vendor. A BRUH add-on's release check (the canary) had been filed as "Name 13-browser", which stopped the cloud matching it to the release it watches; the canary's product and title now come from the add-on catalogue, not from redacted text. Household names in the same text are still hidden (#1006).

## 5.3.10

### Added

- BRUH Browser shows up in Home Assistant: a status sensor (idle, running, needs you, done, failed) with when the last errand finished, how many steps it took and whether it bought anything, and a "waiting on you" binary sensor for automations. brAIn reads the add-on's own errand list with its existing key; nothing about what an errand looked at or bought leaves the add-on. They appear once BRUH Browser has started and brAIn is reloaded (#958).

## 5.3.9

### Security

- Development-loop reports and their screen pictures now alias first names the house defines anywhere, not only whole entity names: every word of a person's name, the owner in a possessive name ("X's Room"), the names on sleep, door and presence sensors, and the names, sleepers and people set in Morph's dashboard. The same map cleans the brief's free text and log excerpts, so a child's name on a people tile or in the morning brief no longer leaves the house. Common words stay as they are (#1001).

## 5.3.8

### Added

- **Stop watching** a device, sensor or automation from a finding's Ignore: no check looks at it again, and a line in the log and the decision trail says so. Knowledge › Not watched lists everything you stopped watching, each with Watch again. It is not offered for smoke, leak, gas, locks, alarms, security or protected devices (#916).
- A frost warning for outdoor water: when the hourly forecast low comes within about 2 °C of freezing in the next day, one item names the irrigation, outdoor taps, pool and unheated spaces at risk, with the low and its time. It skips anything you stopped watching or explained (#918).
- The weekly report says how long each dehumidifier ran and how long the room stayed damp while it was off. A long damp spell with it off is a finding, read against the sensor and level you said control it (#917).

### Changed

- Morph remembers a card you restored from History as well as one you said No to, keeps its section's order too, and lists what it keeps in ⚙ › Dashboard › Learning loop, each with Forget (#919).

### Fixed

- The automation-conflict check counts only explanations given about the conflict, so a reason given on an unrelated finding about the same device no longer quiets a real conflict (#1002).

## 5.3.7

### Fixed

- An insight card that says what is normal here no longer wears a "Worth a look" pill. Two causes: brAIn read a date in a comparison ("2 Nov compared with 1 Nov") as a rise, and a card whose verdict field said worth a look while its own opening said "Normal, because …" kept the pill. A card calms only when its opening says normal and nothing on it (a step, a finding, a warning tile, a figure well off its norm) says otherwise. A card that opens "Worth a look" in any punctuation keeps the pill (#964, #925).
- A card more than an hour old says how old a reading is ("Indoor 9 h ago") instead of "now", on Insights, the shared picture and the dashboard page (#964).

## 5.3.6

### Fixed

- What you told brAIn about a device now counts for every house check, not only the one you answered: a reason you gave when marking a finding Wrong, or a correction you wrote, keeps the unavailable, conflict and dehumidifier checks quiet about it. A reason marked "for now" and anything about locks, alarms, smoke, leaks or gas never quiets a check (#974, #973).
- The unusual-reading, impossible-reading and forecast checks stand down on their own record: after a run of Wrong answers with none agreed, each raises a sensor only once until you agree with one, and the decision trail says so with the count. Two Wrong answers on one sensor end the unusual-reading check for it unless the reading crosses freezing (#910, #975).
- The impossible-reading check no longer judges a device's own temperature (a printer's nozzle or bed, a computer's processor, a plug's internal sensor) against room limits, and skips a sensor you said is broken (#996, #971).
- The forecast check compares a drift with the same weeks a year earlier and stays quiet with less than a year of history or when last year did the same (#971).
- The never-fired check leaves alone automations that wait for an event, a calendar, a button or a helper, and stands down after two Wrong answers (#972).
- Room heat-loss and other room checks use only sensors that read the room's air, never a manifold, coil, pipe or surface probe (#914).

## 5.3.5

### Changed

- Findings lead with one plain sentence: no log lines, firmware builds, integration names or network-table counts in the title or the first line. The title matches the worst fact ("offline for 9 days", not "struggling"), the detail opens with why the step matters, a battery finding opens with the level and the batteries to change, and connection details appear only when the finding is about the connection (#980, #977, #913).
- Durations over two hours read in hours, and over two days in days ("9 days ago", not "226 hours ago"), everywhere the checks say how long. A Zigbee device silent for two days or more is called offline (#913).
- One way of speaking everywhere brAIn writes: you are "you", never "the household", and nothing mentions the scorecard or "marked wrong" (#912).
- An insight card opens with its verdict against what is normal here ("Normal, because …" or "Worth a look, because …"), calls a seasonal change normal, and leaves out sentences about what it could not check (#979).

### Fixed

- A card says when a reading was taken instead of calling an old one "now".
- A run that read nothing about the house (only brAIn's own memory or health) no longer publishes an insight card (#976).

## 5.3.4

### Changed

- When Claude's usage limit is reached, brAIn says it is resting and until when ("Resting until 11:20 PM: Claude's usage limit is reached") on Today's status line, the status sensor and ⚙ › Diagnostics, instead of a fault. A chat turn refused for the limit says when to ask again. Runs pick up again at the time the message names, without a report (#920).

### Fixed

- A run refused with "You've hit your 5-hour limit · resets …" was counted as an error and filed as a fault: the limit is now read by the message's shape, whatever the window is called (#895).
- The sign-in check read the same message as a sign-out, so Health said "Claude is not signed in" and asked for a new sign-in while the account was only at its limit (#896, #897).

## 5.3.3

### Fixed

- A light group tile on a phone kept its count but dropped its brightness ("13 of 31 on" with no "avg 43%"). A narrow tile now says both in fewer words ("13 of 31 · 43%"), and a lock's state ("Locked") is never cut to make room for its detail (#991).
- Morph never shortens a lesson in LEARNED.md, however long. Once, on start, lines that an older release had cut mid-sentence are restored from Morph's own history wherever a fuller version of the same line exists; the log and the commit say which lines came back (#984).
- A history chart of something that never moved in the window drew a flat line with no scale; it now says "No movement in 24h · steady at" its value (#968).
- On a phone, a room's scene buttons and the Edit button are 40px tall to a finger; they look the same (#1000).

## 5.3.2

### Changed

- Ask's chat list titles a chat by the first few words the person typed (at most six, "…" where cut), and a chat that began with brAIn's own context block reads "A conversation brAIn started" instead of that block. The filter chips wrap on a phone, so no count is cut off, and the last chat keeps clear of the composer (#961, #999).
- Needs you no longer says "Nothing needs you." above a To Do list of chores: it says nothing new needs deciding and that the chores below are waiting, and the blank gap above that line is gone (#963).
- Timeline's grouped rows name what changed ("Bed and 5 others"), and History's count of changes brAIn made is its own line under the decision filters rather than one of them (#960).
- ⚙ › Permissions: a switch that is on says "Normally off — it is on now", the page carries a plain warning while either is on, and the Settings list reads "Acts without asking" in the warning colour instead of "No restrictions" (#959).

### Fixed

- The rehearsal's results name what was planted in every row, also for results saved before rows carried names; results older than a week are shown in a neutral colour with their date, and Diagnostics times say the day when it is not today (#962).

## 5.3.1

### Fixed

- A thermostat's action button showed its long and short words together on a wide screen ("Drop humidity Dry"); it shows one, the short word only when the card is narrow.
- A room's own icon (`icon:` on the section) was not drawn on a page that hosted no Home Assistant card: Morph now asks Home Assistant for its icon element and redraws when it is there.

## 5.3.0

The Morph dashboard now ships the design one house built for itself over the last month, so what ships is what that house runs.

### Added

- Morph's room rail runs down the right edge in place of the scroll bar: swipe left to open it, then slide the same finger from room to room, with the floors set apart.
- In the Home Assistant app, every action, slide detent and rail notch has a haptic.
- Pull the page down past the top to refresh it; the Morph mark draws itself in as you pull.
- Numbers roll when they change, and a tile glows briefly when something changes it from elsewhere.
- Every tile and card sits on one grid of equal columns, at most 1480px wide; on a phone that is two half-columns. A section's `width` is its share of the page.
- A section with one card is just that card, with no box around it. Rooms always keep their box and name.
- A room's scenes are one segmented control under its name, and a room can carry a faint icon of its own (`icon:` on the section).
- Light colour is one slim track: the whites, then a rainbow dot that opens the full spectrum. An opened light or blind group ends with an All slider that sets every member; tapping it toggles them all.
- Tapping a number or name that comes from a sensor opens that sensor's own card, saying how recently it updated.
- Coming up: tap any item to open it in place, tap a lane's name to hide or show it, and drag along the time axis to zoom. `coming_up_lanes:` in `dashboard.yaml` gives machines lanes of their own, showing when each one ran.
- Charts with many lines have drag-to-zoom and a chip per line to hide or show it.
- `sleep_guard: true` on a room holds what the page would do to it while its sleeper is asleep, and asks first. A sleep sensor that reads *In bed* / *Up* now decides whether a room is asleep.
- A climate card's `options.actions` buttons now sit on the card's one control row, with optional `short`, `running`, `icon`, `color` and `modes`.
- A group can carry `when: {entity, state}` (or `state_not`) to show only at those times.
- ⚙ › Permissions › **Talk it through in chat**: off by default. When on, words that would become a draft to approve go to the conversation instead, which does them there. That covers something to do later, once or every time, a change to an automation, and new scenes.
- The room rail comes to Home Assistant dashboards: a view with `morph: {rail: true}` (and `custom:morph-view`) gets the same scrub rail as Morph's page on a touch screen. A swipe left opens it, the same finger slides room to room, and each notch is coloured by its room's state.
- brAIn's Needs you has To Do with a tick box that ticks an item off at once. Tap an item to open its whole story with a line to tell brAIn what to do with it; the answer is drawn under the item. The heading shows a count.

### Changed

- Nothing on the dashboard reorders itself. Floors, rooms and cards keep `dashboard.yaml`'s order: no Now band, no rooms rising for motion or presence, no cards lifted by habit.
- Rooms never fold; every room always shows all of its cards.
- brAIn's cases and To Do live in brAIn's Needs you, no longer on the dashboard.
- Edit is a quiet pencil under brAIn's header; Done and YAML stay in the header while you edit.
- Off fans stand still; a running fan spins faster with its speed.
- Locking a lock takes a second tap, like opening the garage.
- brAIn's shell re-measures its header's safe area whenever the page around it moves, not only when the window is resized.
- brAIn's header shows the health dot only when brAIn is signed out.
- Insight cards draw in Morph's palette and look in every Morph theme.
- The overnight check no longer counts a passing blip as a cause, and its fix says only what a reload cannot mend.

### Removed

- Morph's own Feed, Settings and Personality pages. They duplicated brAIn's own tabs.
- Habit predictions, the "you usually do this now" lines and prediction dots, cards anchored by recent use, and per-device and per-person ranking.
- Folding quiet rooms, the family tablet's still form, and the "Fold quiet rooms" and "This device" settings in ⚙ › Dashboard.
- Door and motion chips and marks in a room's title line, and `room_marks`.
- Then mode's last leftovers (#970).
- On Home Assistant dashboards, the `order` (lift a room that needs you) and `fold` (fold quiet rooms) view switches, and their switches under the brAIn button. `custom:morph-view` no longer reorders or folds either. The older `rail.js` is gone; the scrub rail replaces it.

### Fixed

- LEARNED.md no longer cuts a household's own lines at 300 characters on every rewrite. A line brAIn writes is shortened only at a whole sentence.
- A room's `icon:`, a group's `when:`, and the `cover_group` and `fan_group` card types are no longer dropped when Morph reads `dashboard.yaml`.
- A Morph thermostat card on a Home Assistant dashboard sets both setpoints in heat/cool. Its History words (24 hours, 7 days) work there too.
## 5.2.9

### Fixed

- Reports sent to the development loop keep ordinary words: a device you named "Screen", "Inside" or "Box" no longer turns every "screen", "inside" or "box" in the report's sentences into "Switch 335" or "Light 56". Where the word is used as the device's name it is still replaced, and people's names, rooms, entity ids, names that are not everyday words ("Dexter", "Kitchen ceiling", "Ben's room"), and every word you typed yourself or a log carries are still replaced everywhere.
## 5.2.8

### Changed

- Morph's light group tiles all read the same way: "20 of 31 on · avg 50%", "All 5 on · avg 1%", "5 off · 1 unavailable". The status is one line that fits the tile; on a phone an unavailable count that does not fit moves into the opened card, which names the unavailable lights. "mixed" and a bare percentage are gone, and only lights that answer are counted (#887, #967).
- Morph's own status lines are composed to fit their tile, and a device that is unavailable says when it was last seen on a second line instead of being cut off. An unreachable switch or fan draws no toggle (#969).
- In an opened card, a list's summary no longer repeats a row that is listed under it, a zone, pump or valve that is running shows as activity rather than something that needs you, a valve reads Open or Closed, a row's time says "since 9:34 AM", and an empty list is hidden outside Edit (#889, #966).
- brAIn writes the cards it builds for you so that each part states its state once, an empty part is left out, two controls for one thing agree about when it last ran, a group summary leads with what is on ("2 on: Crawl fan, Dryer blower" or "All equipment off"), and buttons are 40px tall with a grid that does not fit using fewer columns rather than smaller buttons (#889, #965, #969).

### Fixed

- On a laptop, a dashboard section left alone in its row (House Overview, for example) spans the whole width instead of stopping short of the edge (#886).
- The small grey labels in opened cards (Details, History, hour ticks) are readable: at least 4.5:1 contrast in the light, medium and dark themes (#888).
- Room titles, the "Cans, above" link, the coming-up title and the room jump words are at least 40px to tap on a phone (#965).
- The development loop's pictures of an opened card start at its top: on a phone the card was photographed under Morph's room line, and on a laptop before it finished moving (#885).

## 5.2.7

### Fixed

- A To Do item made from a finding reads as the finding's own words, with the device named in front when the words don't name it ("Hall sensor battery low.") and one step of what to do under it. 5.2.4 rewrote those words and could produce "Look at the Hall sensor: it battery low.", name a device twice, or cut a numbered fix into "1." and "Replace the battery; 2; 3."; items already on your list read correctly again (#879).
- Home Assistant's To-do list shows the same short line under each item, instead of the whole fix again (#879).
- The battery check writes its own To Do words ("Replace the battery in the Hall sensor") (#879).

## 5.2.6

### Added

- brAIn can read your BRUH Browser shopping profile (`browser_status` with `profiles`) and says what it knows of your usual order and asks what changes before it starts a grocery errand (#899).

### Fixed

- `browser_status` returns an errand's whole report. It used to cut it at 2,000 characters mid-word; a very long one now comes in parts, each ending on a word, with a way to read the next (#899).

## 5.2.5

### Added

- When a BRUH Browser errand stops to ask something (which oat milk, whether to take a substitute), brAIn reads you the question and its choices and passes your answer back so the errand carries on. By voice it answers only choices that don't change what you spend.
- brAIn asks which browser to use when more than one Chrome with the Claude extension is connected to your account, remembers your answer when you want it to, and says which browser it used.
## 5.2.4

### Changed

- ⚙ › Model & usage says where brAIn's own work went in household words (Watching the house, Insight cards and reports, Dashboard requests, Voice, Automations, Memory and learning, Fixes…) with each one's share, and no run ids or token counts. Your chats in Ask and the terminal are not in that list; they are in the session percentage above it, and the note says so (#880).
- The model and thinking choices in ⚙ › Model & usage are rows that show their whole text on a phone, where a closed menu cut them off (#880).
- What the dashboard asks brAIn to do is counted under Dashboard requests, apart from your automations' tasks (#880).

### Fixed

- A To Do item made from a finding has a short headline that names the device and the job ("Wake the hall sensor."), one line under it, and says nothing twice. Items already on your list are reworded the same way, and one that names several devices says so (#879).
- Chats that brAIn opened for you (an Ask about something, Personality's and Instructions' Ask, Talk it through, a request from the dashboard) are titled by what you asked or what they are about, never by the prompt text behind them. A chat you typed is always titled with your own words, exactly as typed (#882).

## 5.2.3

### Changed

- The faint-Bluetooth check needs evidence before it speaks: a device has to stay faint for two hours across passes and to have dropped out at least twice in two days (or be unavailable now). A weak signal on a device that reports as usual raises nothing, and a single dip is not filed and then cleared. After this update the earliest it can file is the second pass (#877).
- Done on a weak-link finding (Bluetooth, Zigbee, Z-Wave) holds while the device reads the same. It is raised again, in new words, only when the signal gets clearly worse (#877).
- The development loop's Screens pass takes the time its screens need (20 seconds a picture, between 15 and 75 minutes), photographs brAIn's own panel first, gives each screen its own limit, files what it finished and takes the rest first next time (#890).

### Fixed

- On an iPhone in the Home Assistant app, the message box on Ask (the chat list's and an open chat's) sits fully above the home indicator, with the app's full screen on or off. The gap under the box with full screen off is gone too: the header's height is measured again when the top safe area arrives (#876).
- A Screens pass that ran out of time said "the screens could not be captured: " and nothing else. It now says "timed out after N s, X of Y screens captured", and every error line in the development loop names the error when it has no text of its own (#890).

## 5.2.2

### Changed

- The test screens in ⚙ › Diagnostics and ⚙ › Developer open with one sentence on whether everything works and when it was last checked, and say when that is old. Rows have plain names, and the technical values sit in a Details fold (#881).
- Memory › Knowledge opens on the facts search and list. Suggested reports appears once, and the maintenance rows are one Tools fold in plain words (#883).

### Fixed

- With Personality on, the message boxes on Ask, Knowledge and the dashboard say your assistant's name, like the rest of the page. What you typed is never rewritten (#884).
## 5.2.1

### Added

- brAIn can do things on websites for you through the new BRUH Browser app (experimental, amd64): `browser_task` starts an errand in your words and builds the cart without buying, `browser_status` says how it went (the cart with every item, fee and the total, or what it needs from you), `browser_stop` stops one, and `browser_purchase` buys a cart you have heard and approved. The tools are listed only when BRUH Browser is installed.
- By voice you can start a shopping errand and ask how it went; buying and stopping are left to the chat.
- BRUH Browser joins the development loop's other add-ons (its state and log, no integration).

### Security

- A purchase always needs a person: the action gate asks before every `browser_purchase` in the chat and the terminal, with "Let brAIn act without asking" on and in YOLO mode too, and refuses it in any run nobody is watching. The tool also refuses a call whose items or total are not the cart as it stands, so what you approved is what is bought.

## 5.2.0

### Added

- brAIn keeps one paragraph about how it has learned to be in your house, and revises it overnight from how you talk with it in Ask and how you answer it. It is in ⚙ › Personality under "How brAIn is growing", with Undo, Edit and Clear. Your own name and personality text are never rewritten.
- The morning brief, the weekly report, reports on things brAIn looked into and notifications that can wait are written in the personality you gave it. Facts, numbers and what to do are unchanged, and anything urgent stays plain.
- ⚙ › Personality has a new section, "Shape brAIn" (it carries your assistant's name), where it asks you how it should be: one question at a time, with a few answers to press or a box to say it your way. Skip passes; "Don't ask this" stops that kind of question.
- Under its question it shows a few things it really said lately (the morning brief, a notification, a message to one of you) with More like this, Less like this and Say it differently.
- "Talk it through" opens a conversation in Ask that it leads: it interviews you, tells you what it will change, and records each answer.
- "Take this in now" revises what it has learned from your answers straight away, not overnight, and says why when it cannot.
- Everything you told it is listed with Remove. The Settings list says when it has questions waiting; it never sends a notification about them.
- A new conversation in Ask knows the last few things brAIn told you without being asked, so you can ask "what did you mean this morning?".
- `brain tune "<asked>" "<answer>"` records how you want it to be from the terminal.
- **Apps brAIn looks at** in ⚙ › Developer: one switch for each BRUH app, and a **Look now** button beside it. The Walkthrough uses each switched-on app the way a person does and files what it finds, one Claude run per app from your daily limit. brAIn and Morph are on; the other apps are off until you switch them on, and *Report everything without asking* leaves them as you set them.
- The Walkthrough looks at brAIn's own screens, as your phone shows them and on a laptop, in light and dark, and says when a page reads like a monitoring console rather than an assistant.
- A **Liked** stream for the development loop: what this household agreed with, thanked and kept, as counts only, so a fix does not take away what you value. Off until you switch it on.
- Memory › Knowledge › "What brAIn brings to a run" lists two more kinds of run: what brAIn tells you unprompted, and the nightly reflection, including the Ask exchanges it reads.

### Changed

- The nightly reflection reads your recent exchanges with brAIn in Ask (your messages and its replies, cut short), not only conversation titles, and runs on a stronger model. Switch off the Learning loop in ⚙ › Features and it does not run.
- Ask and voice carry the whole learned paragraph, where they used to get one clipped note.
- The Learning loop's weekly count includes revisions of the paragraph brAIn keeps about how to be in your house.
- Screens photographs each new release once (at most one capture every 6 hours), not only weekly.
- The screenshot tool can also photograph ⚙ › Features, Permissions, Personality and Developer.

### Fixed

- When Screens could not photograph anything, nothing said so. It now says why under the stream in ⚙ › Developer and reports it as a fault until a capture works.
- brAIn's personality could not really change: its nightly reflection saw only conversation titles and its notes barely reached any prompt.

## 5.1.38

### Fixed

- A light group where every light is off opens as a compact grid of names, so the All control and the history are not pushed below eight identical "Off" rows; a light named only by a number keeps the group's name ("Cans 3") (#859).
- An opened camera says "Loading the picture…" until the stream arrives, and "No picture" if it fails, instead of a black pane (#860).
- A card brAIn built for you stays inside its own width on a phone, and brAIn writes new cards with diagrams that scale and summaries that wrap between figures (#844).
- brAIn writes new cards so that two figures that disagree (asleep 1h 31m beside in bed 7h) say why or show a dash (#842).
- The 16px text floor also reaches the cards brAIn builds.

## 5.1.37

### Fixed

- The development loop's layout check misread blended colours (the kind Morph uses for its room labels) as near black, which reported good contrast as 1.52:1. It now reads each colour as the browser draws it (#820).
- Morph's cards on Home Assistant dashboards use accent colours mixed toward the theme's own text colour, so they read clearly on light and dark themes (#820).
- The 16px text floor now reaches a text box inside any card Morph hosts, so an iPhone does not zoom when you tap it (#821).
- Morph's word buttons are at least 40px wide as well as tall, and brAIn writes the cards it builds with 40px buttons and gaps between them. A card brAIn built for you before this keeps its size until it is rewritten (#861).

## 5.1.36

### Added

- In Morph's Edit, a switch card has an "In the title row" button that puts it in its section's title row as a button, and takes it out again, without asking brAIn (#833).

### Fixed

- Morph remembers what you kept: once you say No to removing, hiding or moving a card or section, or undo such a change, Morph does not propose it again, however it is worded. A card's keep lasts until you change that card. Morph never proposes removing or moving something only because it has not been used; a card whose device is gone or unavailable can still be proposed (#825, #851).
- The development loop's pictures of Morph's Home tab show every card: rooms that would be folded are opened for the picture (#818).

## 5.1.35

### Fixed

- An automation that waits on something outside (a sensor, a season, a calendar) is no longer reported as never having run because its moment has not come: one Wrong holds back the others that wait the same way, an automation that mentions a month or season needs a year of history first, and automations that guard against harm are never held (#864).
- A condition that never let an automation through is now named, with how many days of history that covers, and nothing is said while the history is shorter than the condition's own cycle (a weekday or a season) (#865).
- A machine that has stopped is no longer reported as waiting when the room is already as dry as it is set to be: brAIn reads the humidity it starts at and its set point first, and a Wrong on any part of the device counts for the whole device (#862).
- A car's distance-to-service counter is no longer raised as a fault (#827).
- A low battery you said is known or on your list stays quiet until it drops further, below 10% and below where you answered, instead of coming back the first time it is not reported. A battery you marked Done comes back as soon as it is low again (#849).
- When you answer Wrong with "remove it from the automations" or "stop caring about it", brAIn asks whether to treat the device as no longer in use, listing the automations that use it; only Yes stops the overnight and Zigbee checks raising it, and nothing is changed in Home Assistant. Smoke, leak, gas and lock devices, and their batteries, are never offered (#828).

## 5.1.34

### Removed

- Ask's ⤢ full-screen terminal button. Nothing folds brAIn's header away any more: not the button, not the keyboard opening, not tapping the message box (#838).

### Fixed

- On a phone in the Home Assistant app, brAIn's header stays put: it no longer flickers at the bottom of Home, one tap on a tab from the message box switches tabs, and the page is put back at the top once the keyboard closes (#834).
- The header sits below the iPhone's status bar whether the Home Assistant app is in full screen or not, with no doubled gap: brAIn counts only the part of the status-bar strip that lies over its own page (#839, #838).
- Morph's room rail on a Home Assistant dashboard no longer stops a swipe from scrolling the page, including a swipe that starts at the right edge, and no longer pulls the page back after it lands (#840).
- Morph's entity card says a sensor's state the way Home Assistant does: Connected or Disconnected, Open or Closed, instead of On or Off (#857).
- When brAIn ships something your own house.js already added to the header (the clock, a Settings button), the copy beside brAIn's own is hidden and ⚙ › Instructions says so once; anything less certain is only named there, never hidden (#835).
- brAIn's screenshot tool can photograph its page the way a phone shows it: inside the sidebar, under the status bar, in full screen or not, after a scroll or with the message box focused, and it reports where the header sits (#836).

## 5.1.33

### Fixed

- Findings no longer show signal strengths in dBm: a reading is said in words where it stands ("has a weak signal", "with a weak signal"), and no sentence or step is dropped for holding one. A test firmware build is said as a test build of its version, never as the release itself (#855).
- A finding names brAIn's own parts as brAIn: the in-game brAIn companion is brAIn in the game, a brAIn chat or terminal session is a conversation with brAIn in Ask, and a quick run of brAIn is simply brAIn. Words that are not about brAIn (a dishwasher's quick run, an SSH terminal session) are left as they are (#832).
- A finding's detail or a look no longer ends in "…", on a word such as "your" or "the", or in "and N more.": a long text is cut at the last whole sentence, and a list says how many others there are (#867).
- A finding's detail stays on its headline: Wi-Fi, link-quality or signal-strength sentences appear in the detail only when the headline is about the connection, and never come out of the step. A low-battery finding says how fast the battery usually drains and roughly when it will run out (#829).
- The "is this fixed now?" question after an update is said in household words, with no component or internal name, names the version installed to fix it, and gives one thing to check: the report's own test, or what you asked brAIn (#830).

## 5.1.32

### Fixed

- Closing the app or locking the phone while brAIn is answering in Ask is no longer counted as brAIn crashing. The answer carries on and is there when you come back; the log says the viewer left (#850, #841).
- An insight card is written only from a look at the house. A chat answer that read nothing, such as "no data needed", no longer appears as a card (#856).
- A card whose only news is that nothing happened is no longer kept on its own; a kept card names one thing to do or says all is normal in one sentence, gives each number beside what is normal, and says thermostat terms such as auxiliary heat or defrost in plain words (#866).

## 5.1.31

### Fixed

- Morph's tiles with a button beside the name (a garage, a lock) no longer squeeze the name to a few letters when the tile is narrow on a wide screen: the button shrinks to its icon and a long name wraps to a second line (#819).
- Morph's coloured accents used as text on the light theme are darker, so they read at the contrast text needs. Your own theme file is left as it is.
- Every text box in Morph, including those inside cards it hosts, uses 16px text, on every screen size, not only on phones.
- Room scene buttons have more space between them.
- In the pictures brAIn takes of its own screens for the development loop, a missing photo's "not captured" label no longer spills over a person's name beside a small picture (#845).

## 5.1.30

### Fixed

- A house check you keep marking wrong now stands down even when you once agreed with it. A check whose latest answer was Wrong and which you marked wrong at least three times, three in four or more, has its findings set aside in History with that record as the reason, and the decision trail says so. Security checks and checks about harm are never set aside (#811, #812, #813, #826).
- A device you said was fine to be offline, or a sensor you said was fine stuck on one value, is no longer raised again under any of its entities. Leak, smoke and lock sensors are still always raised. It comes back only if the device comes back and then goes again (#810, #811, #863).
- Two automations are reported as fighting only when one undoes the other within seconds of the same trigger, when they keep undoing each other within a minute, or when two timed rules undo each other within five minutes of the same schedule. Two rules that each answer their own trigger on the same light, like "off at eleven" and "on with motion", are no longer reported (#812, #852).
- A finding about leftover entities from an earlier install now says which of them still have a working replacement on the device, and asks you to reinstall only the ones with none (#863).

## 5.1.29

### Fixed

- brAIn now listens when you keep marking its own "watching the house" reports wrong. After three Wrong answers in a row, or when fewer than four in ten of its reports were right and the latest was marked Wrong, brAIn raises a report only when it measured something to back it: what is normal for that thing, a room's physics, or an automation's trace. Anything else is set aside in History › Set aside by brAIn, where one press brings it back, with the reason written on it. Something you already marked Wrong is not looked into again, and the decision trail says so. ⚙ › Diagnostics says why brAIn is holding back. Safety reports (smoke, leaks, gas, security, locks and alarms) are raised exactly as before, and the hold lifts as soon as you agree with one of brAIn's reports (#577, #824, #853).

## 5.1.28

### Removed

- Reverted 5.1.27 (#631): the companion's notes about what a brAIn chat did in the game are gone again. The house's check after installing 5.1.27 found a problem that had been fixed before showing up again (brAIn's own watching-the-house reports going unanswered), and a release that coincides with that is taken back whole until the cause is known (#817, #809).

## 5.1.27

### Fixed

- The Minecraft companion now knows what a brAIn chat session did in the game. When a chat teleports a player or sends them a message, such as starting a map tour and saying "say next", the companion keeps a short note about it. It can then carry the tour on, or at least say what is going on, when that player answers "next". The notes are kept for 30 minutes, and each player sees only their own notes plus messages sent to everyone. A note is never permission to act, and a child's companion gains no new powers from one (#809).

## 5.1.26

### Fixed

- On an iPhone in the Home Assistant app, opening the keyboard in brAIn's chat no longer hides the message box. Inside Home Assistant's frame, iOS doesn't shrink the page for the keyboard, so brAIn now measures how far the keyboard reaches into the frame and lifts the chat above it. Closing the keyboard gives back the full height. Desktop, Android, and the classic terminal are unchanged (#805).

## 5.1.25

### Fixed

- In Minecraft, a request made to the companion by name that needs many steps in a row, such as a teleport tour of the builds, is now a job rather than a quick answer that was cut off after 45 seconds. A named request that still runs out of time is carried on as a job, and the player is told so. Asking again while that job is running doesn't start a second one (#806).
- After a run times out, the companion keeps answering the next lines. Before, it went quiet for five minutes as if brAIn were down. Only being signed out, paused, out of budget or rate limited holds it. A line that didn't name the companion is told about a failure at most once every two minutes, so chat isn't flooded (#806).

## 5.1.24

### Fixed

- A finding no longer shows a code name such as `snake_case_thing` or calls it "an internal name". It uses the house's name for the thing, or the code name read as words. A stored phrase is repaired when it is shown (#791).
- Findings written by the model lose their developer strings before they are shown:
  - ids are said by name or kind;
  - file paths, line numbers, hex codes and bare build strings are taken out;
  - a sentence that still reads like code is dropped.

  The Home Assistant mirror and notifications carry the same plain words. If a finding can't be reworded, it is sent as it was rather than dropped (#774).

## 5.1.23

### Fixed

- **Insight cards:** a card that is not all fine now carries one next step. That step is the card's own, a finding's fix, the open finding, or a suggestion. A card that only says nothing changed folds into the quiet line. A card whose body is only what brAIn could not check is shown as blind (#793).
- **Duplicate cards:** a card whose title is about the same thing as an open finding is that finding's story, not a second item. A remark in passing no longer makes it one (#759).
- **The house book:** when the registry, an automation or a trigger mapping already answers a question, brAIn writes the answer into the book and cites it instead of asking you (#773).
- **New voice:** when you settle on a new voice, brAIn asks one yes/no question for each of its own instruction files that still names the old one, and a Yes makes the edit. It rewrites only a voice the store replaced, and quotes every line it would change. A conflict finding carries the same button (#769).
- **Silent sensors and cut lines:** a sensor that has gone silent is no longer reported as a quiet card. A house-book line that is cut short says how much is left.

## 5.1.22

### Fixed

- Settings' three fixes from 5.1.10 are back, without the background work that the revert removed. They are now only text, markup and styling.
  - On a phone, an open Settings section shows "Settings" once (#744).
  - When you are signed out, Deep review says "Sign in to Claude in Settings › Account first", and its disabled Run button stays readable (#745).
  - Settings › Features is one box with the switches as rows, and Morph's experimental note is part of its description (#746).

## 5.1.21

### Changed

- The development loop no longer caps how many new reports it files a day unless you set a limit. One pass files every report that is ready. The Developer setting reads "No limit" when it is empty. A stored 10 or 20 from before this release (the old default, or what autopilot saved back) is read as no limit; a number you set from now on is kept. A held report is never blamed on a cap that isn't set (#797).

## 5.1.20

### Fixed

- If brAIn's panel is stopped while it is still starting up, it now waits for the start-up step already running to finish before it returns. Before, the step's thread could keep writing into brAIn's folders after the panel had stopped.

## 5.1.19

### Fixed

- When brAIn's panel stops, every background loop now stops with it, including a card that was still being written. Before, a loop could outlive the panel. A cancel could also be lost when a Home Assistant request failed at the same moment, and the card was then recorded as failed and the stop took 5 s longer. Shutdown no longer writes a failed card or a problem report for work it cancelled itself.

## 5.1.18

### Fixed

- A Morph tile or card for a device that has stopped answering no longer shows its last readings as if they were live. A freezer that is unavailable says so and when it was last seen, rather than showing a temperature, a target and how long the compressor has been off. An unavailable media player shows no track. In the rooms chart, an unavailable thermostat's line stops where it last answered (#764).
- The rooms chart draws a line for every room that has readings, falling back to recorded history when a room has no statistics, and says which rooms have none (#757).
- A soil probe whose reading falls to exactly 0% within minutes is shown as a probe to check, not as dry soil.
- On a phone, a second tap on the Ask list's Send while the new chat is being made no longer starts two chats. If the chat could not be made, the message stays in the box.

## 5.1.17

### Fixed

- When the Resident's first look decides a finding is not news (already answered, a duplicate, explained, recovered, or marked Wrong), the finding is held in History instead of shown, with the reason kept. `cosmetic` and `known` hold back only a single light, media player, weather, sun, zone or TTS entity whose name says nothing of food, water or a leak. Anything about safety, security, a protected entity or no entity at all is always shown. A look's link to a card you cannot see is dropped from its sentence and never moves the row (#790).
- After you say a sensor is broken or to be ignored, the Resident and the overnight check stop building new reports on that sensor's readings (#788).

## 5.1.16

### Added

- brAIn's Minecraft tools follow BRUH Minecraft 1.19.7: `minecraft_world` takes a `dimension` (Overworld, Nether, End) for looks and edits, and a skin is set through the add-on's `set_skin` service, which waits for the server's own answer and accepts a picture link (#782, #760).
- A grown-up's game run is told how a lever or button can drive the house (a command block saying `bruh:signal`); a child's run and the shared tool description never carry it (#777).

### Fixed

- A skin request that gets no answer within a minute says the outcome is unknown instead of saying it failed (#760).
- Block checks during a build use the add-on's quiet check, so players no longer see "[Rcon] ok" in chat (#761).

## 5.1.15

### Fixed

- On a phone, the Ask list now carries a message box that starts a new chat, so there is always somewhere to type; a new chat no longer inherits the busy state of the one just left, and if a message cannot be sent it is put back in the chat's box rather than dropped (#796).
- A Lovelace card hosted in Morph is rebuilt only when it was made before its element existed, so a card that was already defined stays on the page instead of being dropped on the next render (#795).
- Morph's scene chips are 40px touch targets (#786); a text field that appears late keeps the 16px text floor, so iOS no longer zooms the page when it is tapped (#755).
- Morph's quiet section labels keep readable contrast when their room dims (#758).
- A Morph tile with a pressable word (Open, Unlock, Start, Dock) is one button named by that word, so a garage tile no longer reads as "Closed" and "Open" at once (#756); vacuums get labelled Start and Dock buttons (#765); entity tiles get an icon and how long they have been idle (#767).

## 5.1.14

### Fixed

- When a task is refused by one model and answered by another, the run journal now always shows the refusal first: the refused run's row was written after the retry and could land below the answer, so anything reading a task's last row could read the refusal as its ending.

## 5.1.13

### Fixed

- A finding that says a device is unplugged and scenes still set it is read against the house again before it is shown: it closes when the device is back, and when the device no longer exists it says so and points at the scenes that still use it (#789).
- The "waiting" chore check reads the automation that runs a plug, such as a dehumidifier's humidity rule, and says the machine is waiting only when that rule's own sensor is past its set point (#772).
- A weak Bluetooth signal finding first lists the house's Bluetooth proxies and says to bring an offline one back before suggesting new hardware; devices near an offline proxy share one finding about it (#770).
- Marking a "never fired" automation Wrong, even with "not now" words, stops that check raising that automation again (#768).

## 5.1.12

### Removed

- The 5.1.10 Settings changes are taken back while a new fault is looked into: the house saw runs end on a timeout twice in the day after installing 5.1.10, and the cause could not be traced to one change, so the whole release is reverted (#747). Settings shows its earlier layout until the three fixes come back (#744, #745, #746).

## 5.1.11

### Fixed

- The development loop's screenshot page no longer waits for ever on a question Home Assistant never answers: after 10 seconds it says Home Assistant did not answer in time, so a capture always finishes.
- brAIn's looks at the house no longer slow down as their record grows: each look used to read and judge the whole record of past verdicts again, and now only reads what was added since the last one.

## 5.1.10

### Changed

- Settings › Features is one card with the four switches as rows divided by lines, each description is three lines or fewer on a phone, and Morph's experimental note is part of its description (#746).

### Fixed

- On a phone an open Settings section no longer says "Settings" twice above its title (#744).
- A Deep review that cannot run says "Sign in to Claude in Settings › Account first", and its disabled Run is readable (#745).

## 5.1.9

### Changed

- A device's late or low battery report is shown on the same card as that device's weak, dropping or unavailable connection, which is the step said first, with the battery report kept on the card as probably the same trouble (#582).

### Fixed

- A finding saying something is offline or unplugged is checked against the device's latest state just before it is shown, and is not shown once the device is back. A reminder figure more than ten times its own interval is asked about as the reminder's setting, never stated as overdue (#722).
- The overnight check no longer files a single logged "could not load" error as serious when what it named reports a state, or when the error has not come back since it last loaded: it files nothing, or files it as information without a file name or line number (#723).
- What a card says to do never holds a file path, a line number or one of brAIn's tool names, never asks you to check something brAIn can read itself, and "Nothing is needed" is no longer shown under a what-to-do heading. A report about a line of brAIn's own instructions becomes brAIn's own yes/no question (#736).
- A sensor you said is broken is no longer raised by the impossible-readings check or looked into by brAIn, and is not used as evidence for a fault; leak, smoke and gas sensors, locks, alarms and protected devices are still watched whatever was said (#701).

## 5.1.8

### Added

- A Resident report's Ignore offers quick reasons ("Already know", "Sensor is broken", "Not an issue here"). The one you pick is saved exactly as a typed reason, and the next look at that device reads it first. Safety, leak, smoke, lock and security reports offer no such shortcut (#739, #577).

### Fixed

- A subject the household has said brAIn passed over wrongly, several times, is no longer passed over: the first look is shown that record and the row is looked into (#741, #704, #705).
- The first look sees which automation switches a device and what that device's sensor reads now, and a weak signal or low battery on a device an automation depends on is never "only a signal note" (#704, #705).

## 5.1.7

### Fixed

- Morph's story checks what it says about doors, locks, the garage and windows against how they are now each time it is shown. A sentence saying something is unlocked or open is dropped only when everything it could mean says otherwise, and a reassurance such as "all doors are locked" is dropped when anything it covers is unlocked or open. Sentences about a lock's battery or connection are left alone (#719, #734).
- An outdoor reading on Morph that disagrees with the weather by more than a degree, and has not changed for half an hour, is dimmed and says since when it has not changed (#688).
- A Morph tile for the BRUH Minecraft server says whether it is online, who is playing and its TPS, or Offline, on a list, sensor or entity card, instead of just "Server" (#686).
- A Morph button that has never been pressed can be pressed, instead of reading "Unknown".

## 5.1.6

### Changed

- An insight card's title holds its conclusion, its summary gives one comparison with the house's usual, and a card whose only news is that nothing happened is held back (#726).
- The first look no longer asks every row to say why it can wait: a row that can wait is marked to watch, and one worth looking into says what makes it matter now (#735, #700).

### Fixed

- A finding from an integration's log errors no longer says "something it was doing failed": it says who logged what, how many times and when, and what the error means when brAIn recognises it (#725).
- Zigbee and Z-Wave device titles say what was measured (offline for some hours, not heard from, a weak link, dropped commands) instead of "struggling" (#737).
- When brAIn's look finds the cause of a problem, the check's generic "usual cause" aside is removed from the step, never the step itself (#583).

## 5.1.5

### Changed

- The card prompts name the household one way throughout (#724).

### Fixed

- Check findings no longer show file paths, and a sweep over every check holds them to plain words (#699).

## 5.1.4

### Fixed

- Morph's climate card puts its routine buttons on a row of their own that wraps, so they no longer sit on the temperature ruler or overlap the room chips (#685).
- A routine tile's second line now wraps instead of being cut off, and its icon can no longer shrink under the first word. This is hardening: the fault could not be reproduced here (#687).
- On a laptop, a section with nothing beside it uses the whole width, so House Overview no longer stops short of the Security section below it (#716).
- A camera with no picture says which camera it is and whether it is offline or waiting for its first picture (#717).
- Scene buttons are at least 40px tall everywhere, with room between rows, and every such button is held to that size (#718).
- A floor's and a room's summary lines wrap instead of ending mid-word (#731).
- A person without a photo, or whose photo does not load, shows their initial, never the broken picture's text (#732).
- A lock's button label can no longer be squeezed by a long name. This is hardening: the fault could not be reproduced here (#733).
- A card that grows makes the cards beside it as tall as itself, so one row stays one height.

## 5.1.3

### Fixed

- A machine that runs in bursts, such as a 3D printer or a dishwasher, gets one usual range for running and one for idle, judged by its own status. A hot nozzle mid-print is no longer "far outside its usual range", while a hot bed on an idle printer still is (#696, #715). The two usual ranges are built on the next nightly pass after the update; until then a machine is judged as before. An on/off "running" sensor now counts as a machine's status everywhere brAIn reads one.
- "That's normal for this sensor" on a reading's row covers that reading and ones like it. A reading well beyond what you explained is reported again (#601).

## 5.1.2

### Changed

- Insights explains how its cards differ from the Home tab once, above the title, names the Home tab by its own label, and says where decisions and learnings go (#695).

### Fixed

- On a phone in the Home Assistant app, brAIn's panel fits the space it is given, so a drag no longer scrolls Home Assistant's page and leaves the header stuck out of place (#689).
- Morph's room rail and its floor names stay put while brAIn's tab row hides and shows during a scroll (#690).

## 5.1.1

### Added

- An automation can hand brAIn a camera picture: brAIn's AI Task entity now takes attachments, so `ai_task.generate_data` with a camera attachment returns structured data about the image. Each camera frame still answers to the camera list and daily count in ⚙ (#740).

### Fixed

- A narrow-scope task (`brain.run_task` with `tools: house`, `read_only` or the game's) no longer refuses because of a stray Python file, start-up hook or package left on the machine, a broken list for a different scope, or a line an import printed; a refusal that remains says why in the journal (#621).
- With the model option set to Sonnet, the Resident's first looks no longer use up its daily Sonnet allowance by the early hours and leave it silent for the rest of the day (#630).
- A Resident look that runs out of time keeps what it had not reviewed for the next pass, health says how many were left after repeated timeouts, and the next pass takes a smaller batch when the queue is nearly full (#721).
- "History is incomplete" is no longer reported for entities the recorder excludes on purpose, or for entities Home Assistant re-stamped on a restart without their value changing, so history-based checks are not held back by it (#707, #702).
- A development-loop report whose log lines carry colour codes or other control characters is now always readable by the cloud half.

## 5.1.0

### Added

- **Morph's cards resize like any Home Assistant card, and fill whatever size you give them.** Each card has a sensible size in a sections view (a light is one row, a reading two, a thermostat two rows the full width, a camera or forecast three), and Home Assistant's own resize handles and Layout tab change it. A light made taller becomes a bigger slider, a camera fills its card, a reading's line takes the height, and a card made small drops its smaller lines instead of being cut off.
- **Holding a card open makes room, the way Morph always did.** At a set size, the opened card's space grows while it is open and the cards below move down; closing it puts everything back.
- **Everything about a Morph card is in Home Assistant's visual editor:** icon, tap, hold and double-tap actions (Home Assistant's own), and the card shown when it is opened, beside entity, name, room and colour. Nothing has to be typed as YAML.
- **brAIn can see any Home Assistant dashboard.** brAIn's screenshot tool now photographs any dashboard tab exactly as Home Assistant draws it, including admin-only dashboards. It signs in as brAIn's own system user, **brAIn (screenshots)**, which nobody can log in as, and nothing on the page can change anything while the picture is taken. brAIn is told to look before it answers about how a dashboard looks, and again after it changes one.
- **brAIn can change any part of any dashboard exactly.** A new tool changes one card, size, key or tab by its place in the dashboard, without rewriting the rest, and saves with the usual backup and undo. **brain.update_dashboard_info** changes a dashboard's sidebar title, icon, visibility and admin-only setting.
- **Morph's extras on Home Assistant's own tabs.** On any sections tab, the brAIn button's **Morph on this tab** switches on the room rail, lifting a room that needs you to the top (with why), and folding quiet rooms. Each is off unless you turn it on, and the room rail is on for a converted Morph dashboard. Edit mode never moves anything.
- **Morph Light** and **Morph Dark** themes, beside **Morph** (which follows each person's light or dark setting).

### Changed

- **A converted Morph dashboard is Home Assistant's own sections view.** Home Assistant now lays out its sections and cards, so adding, moving, deleting and resizing sections and cards, badges and columns all work in Home Assistant's editor. A dashboard brought over with 5.0 is changed once, keeping its switches, and the change is in its history, so Restore can undo it.
- **Bringing over a Morph dashboard keeps more:** each card's width, its icon, the card shown when it is opened, the switch in a room's title row (now on the room's heading), a light or dark look, and card kinds from this house's own Morph code.

### Fixed

- **Cards from this house's own Morph code were brought over as plain entity cards.** They are now their own cards on Home Assistant's dashboards too.

## 5.0.0

### Added

- **Morph works on Home Assistant's own dashboards.** On any dashboard, an administrator now sees a brAIn button at the bottom right. **Let brAIn change it** puts that dashboard in brAIn's care. After that you can tap any card and tell brAIn what to change, or tell it about the whole dashboard, and the change shows on every open screen at once. Every change is kept, including edits made in Home Assistant's own editor, and **History and undo** restores any version. The dashboard stays Home Assistant's own: every built-in and HACS card, the visual editor, the sidebar and your themes work as before.
- **Morph's cards are Home Assistant cards.** All 21 of Morph's cards are in **Add card** as **Morph · …**, each with Home Assistant's visual editor, and they work on any dashboard. They keep Morph's tap, slide and hold, and an opened card has **Details**, Home Assistant's own more-info. Two new cards: **Morph · brAIn's cases**, with a reply line, and **Morph · Ask**.
- **Card types: built once, used everywhere.** A card brAIn builds can be a card type. It appears in Add card with an editor for what each copy sets, and changing the type changes every copy on every dashboard at once. When you tell brAIn about a copy, it asks first whether you mean just that one or every copy.
- **HACS cards, changed in place.** brAIn changes a HACS card through its own settings and, for looks, card-mod. It never edits the card's code, which a HACS update would overwrite; when a change needs the code, brAIn makes a card type from the card instead.
- **Morph's view.** Morph's view is a new view type beside Masonry and Sections. A room that needs you rises to the top and says why, a room with nothing on folds to one line, and on a phone the room rail runs down the right edge. Each of these can be switched off on its own.
- **Morph's themes are Home Assistant themes.** **Morph** (light and dark) and **Morph Medium** are in your profile's theme list with no setup. They are files brAIn can change, and every screen repaints when one changes.
- **Bring over your Morph dashboard.** While you still have a Morph dashboard of the old kind, the brAIn button offers to make it a Home Assistant dashboard of its own, **Home**, in the sidebar, and says anything that could not come along. Morph's old panel is left as it was.

## 4.3.3

### Changed

- **A rule you marked wrong three times in a row is held back.** brAIn keeps its next cards out of Today and off your phone, under History › Set aside by brAIn, unless brAIn's own look finds something new in one, it gets worse or names something new, or you agree with one of that rule's reports. This covers brAIn's house checks and the cards you made yourself; a safety, security or critical card, or one about an entity on your protected list, is always shown, and nothing is hidden for ever on an install where brAIn's look does not run (#698, #500, #501, #599).
- **"Don't remind me" on a house check's card lasts until something changes, not for a month.** The card stays muted for that router, that Matter setup or that battery until its report gets worse, names something new, its reading moves a long way, or it stops for a few days; it then says which of your answers had muted it. A reason that names a period or a time, like "remind me in 3 weeks", "until tomorrow" or "till spring", still gets that period, and safety, security and critical cards still come back after a month (#602, #694, #698).

### Fixed

- **"Stop bringing up …", "stop telling me", "quit flagging it" and "please stop mentioning …" are read as "don't remind me"** instead of being kept as a correction while the same card came back; "I'm aware, the pump is leaking" tells brAIn what is wrong and is not, and "stop flagging this, it's a bad sensor" is the Wrong it always was (#602, #694).
- **An automation you marked wrong for never firing is not reported for never firing again,** whatever reason you gave; the same holds for an automation switched off for a long time and a condition that never passes (#579).

## 4.3.2

### Fixed

- When you mark an overnight-check card about an automation Wrong and say why (for example that it switches a bulb off but leaves the lamp powered on purpose), that error on that automation is not raised again; a different error from the same automation still is (#578).
- The overnight check no longer reports a TV or speaker as unreachable when it simply drops off the network while switched off: it reads the player's own on, off and unavailable history first, and still reports one that dropped while on or has not come back (#612).
- When brAIn says how long a door, gate or cover has been open, the time is checked against its own history first: a door that has since closed is not reported as open, and one still open is reported with the time its history shows; only the door itself is read, never a motion sensor beside it (#580).
- When brAIn looks into something and finds the house already holds the answer, or that you already said so (a remote you no longer use), it says so and the card is set aside instead of staying open — while a card that only mentions what the house knows on its way to a problem (a door an automation locks that was found unlocked) is still shown; house-book questions read the facts brAIn holds, earlier answers among them, before asking; and a device you said you no longer use on any card is not reminded about for its battery (#697).

### Changed

- An "Is this fixed now?" card after an update says that brAIn cannot check that kind of report itself, which release you reported it on, and the one thing to try to tell; a question nobody answers is withdrawn after 14 days (#605).

## 4.3.1

### Fixed

- The screenshot tool waits for a card's history and statistics to arrive before it takes the picture, so charts in a room it unfolds show their lines; a question that never answers holds a picture for at most 12 seconds (#681).
- The screenshot tool presses with touch on a phone-width view, so a hosted card that opens on a hold or a tap opens for the picture too (#681).

## 4.3.0

brAIn's learning loops, brought in line with Anthropic's guidance on self-improving agents, with no person in the loop. Plan: `docs/design/self-learning-plan-2026-11.md`.

### Added

- Memory is versioned: every change is checked, kept with its diff (the last 30, `brain memory history`), and `brain memory undo` restores the previous version as a new one. A nightly self-check rolls back one version if the newest fails, never over a person's own edit.
- Facts from other add-ons, automations, web pages, files or tool output are filed "(unverified)" and never become core facts until a person's own words confirm them.
- Under ⚙ › Features › Learning loop, a line says what learning wrote in the last 7 days, per learner.
- Every finding's ending and scorecard row records the release it was given under, so "worse since x.y.z" is a query.
- Every development-loop issue carries a structured, digest-checked block, so the cloud reads facts rather than prose; held, after, canary and corpus reports carry their own.
- Canary health reports after each brAIn (and sibling) release: new faults, things that came back, scorecard drops and restarts, with one final verdict the cloud reverts by.
- A "Did the fixes hold?" section in ⚙ › Developer: held for 7 days, came back, waiting for an update, canary verdicts.
- Fixed screen reports are photographed again once the fix is installed, so the cloud can check the picture.
- An optional `corpus` stream that files first looks marked Wrong or missed as frozen test cases.
- A house.css or house.js change that breaks brAIn's page is undone automatically, and ⚙ › Instructions says why.

### Changed

- ⚙ › Features › Learning loop is the one switch for everything brAIn learns (the memory hook, voice's remember_fact, reflect, presence, Morph's learning, memory clean-up). The `learning` option is only its starting position.
- A full memory evicts its lowest-value lines (unverified first, never a person's) instead of stalling, and the eviction can be undone.
- Memory clean-up removes lines it judged wrong, duplicate or stale on its own, as an undoable version; a person's lines are never offered.
- The knowledge ledger keeps old facts and questions only as fingerprints, by age and use, so old questions are never asked again.
- A declined, not-brAIn or duplicate verdict silences a report for 90 days instead of for ever; a recurrence is filed again.
- Morph's code reports are filed with each learning pass while the Development loop is on.
- brAIn's own surfaces (house layer, Morph code copies, LEARNED.md, memory removals, personality notes) never wait for a press.

### Fixed

- The memory extractor no longer files the assistant's own words as the person's.
- The first save of development-loop settings could change the built-in defaults.

## 4.2.11

### Removed

- Morph: Then mode is gone. Sliding Coming up no longer shows the house in the past, and the strip stops at now (#662).

### Fixed

- Morph: with the greeting, story and Ask turned off, the first card sits right under brAIn's header instead of below an empty band, and the Edit pencil stays in the corner (#664).
- Morph: the story never says every door is locked while a door or window is open; it names the open one (#676).
- Morph: every text box is at least 16px on a phone, including in hosted cards, so iOS no longer zooms the page when you type (#677).
- Morph: a card with nothing to show says so in a quiet line instead of disappearing (#678).
- Morph: section labels are readable in every scheme (at least 4.5:1), and the light scheme follows Home Assistant's light mode (#679).
- Morph: every button shows an icon or a word and has a name; cards brAIn builds are told to draw icons inline, show a disabled button as disabled, say when a reading is outside its target band, and leave no empty space (#682, #683).

## 4.2.10

### Added

- An update card that brAIn checked as safe has an Apply button that installs it on your press, with a backup where the update offers one. Nothing installs an update without a press (#663).
- brAIn can read a device's details, including a Z-Wave device's configuration settings, when it judges whether an update is safe (#663).

### Changed

- The upgrade check now reads the device itself (its settings, state and history) before deciding, can quote what it read as its evidence, and runs with the same model as the chat when you press Check again. A "Can't tell" says what it could not reach (#663, #660).

### Fixed

- An update card's full reason can be read: it is stored whole and opens in Details, instead of being cut mid-word at 500 characters (#660).
- Opening a case or update card by its link no longer answers "not found" (#660).

## 4.2.9

### Added

- Minecraft: the companion can put a skin on a player by Java name or skin link, take it off, and say what the server answered. It offers a child up to three skins on choice pads and remembers each person's current skin. A child can change only their own skin (#670).
- A finding when something else also answers as the companion in the game, such as an old automation that forwards game chat or speaks in its name, naming what it is (#675).

### Changed

- Minecraft: what the companion says it can do comes from each person's settings at that moment (house control on or off for them, whether changes act at once or wait for approval, bedtime). The chat and a job's worker get the same description, so it never says it can't do something it then does (#675).

### Fixed

- Minecraft: a chat answer that mentions logging in is no longer recorded as the companion being down (#670).

## 4.2.8

### Added

- Minecraft: each running job shows a boss bar to the player who asked, with its name, last step and how far it has got. Bedrock players on a phone or tablet see it too (needs BRUH Minecraft 1.19.6). "<name> status" lists running, waiting and recent jobs (#671).
- Minecraft: a job that stops with some of its work standing is shown as partly done, says what stands, and can be picked up again with "<name> continue" without redoing the finished parts (#671, #666).

### Changed

- Minecraft: a job may run for up to an hour by default, set in ⚙ › Minecraft (15 minutes to 2 hours). A grown-up's "stop" or a cancel still ends it within seconds (#672).
- Minecraft: a chat answer reads each job's real status and never says a build is finished unless the job says so (#671).

### Fixed

- A run refused by an automatic safety check, usually by mistake, is tried once more on another model; if that is refused too, it says so in plain words instead of showing the raw error (#680, #666).
- Minecraft: a child never sees a raw error message; the details go to the log (#666).
- Minecraft: a job that could not attempt something says plainly what it cannot do, instead of claiming it was stopped (#671).

## 4.2.7

### Fixed

- brAIn keeps looking at the house after the day's allowance for its usual model is spent: looks step down to the light model instead of stopping until the next day, and investigations keep their share (#661).
- The queue of things to look at no longer fills with repeats: signals about the same thing are folded together as they arrive, and an item that was fixed or dismissed while it waited is dropped (#665).

## 4.2.6

### Added

- Walkthrough, a new development-loop stream (⚙ › Developer, off by default): the assistant opens every card and room of the Morph dashboard through the read-only screenshot harness, at a phone's width and a laptop's, closed and held open, and files what a person living here would trip on. Nothing it presses can reach the house, and its reports go through the same review, caps and redaction as every other stream.

## 4.2.5

### Added

- Every background loop reports a heartbeat, so a hung one turns health degraded (#638).
- Health turns degraded when brAIn has not been able to look at the house for over an hour or its queue is nearly full, and the status line shows its real last look (#631).
- `bruh_addon_status` says when an add-on's log could not be read, instead of reporting no errors (#657).

### Changed

- The header clock shows the date and AM/PM in a 12-hour preference, with the date stacked over the time on a phone (#567).
- Settings › Dashboard › Header tabs points to where the top bar's mark is chosen (#568).
- Findings are asked to open with what is affected now, to do their own lookups, and to put a count beside the device's usual rate (#581, #603, #627).
- Insight cards must make sense to a reader who saw no earlier card, with no chains of sensor names (#584, #628).
- Steps and notification bodies are cut on a whole sentence, not mid-text with an ellipsis (#629).
- A lock left unlocked at bedtime is described as unlocked, and a car as a car (#614).
- The chat and terminal carry your chosen voice as the answer that overrides any older instruction naming another (#624).
- A problem you were already told about this week is not pushed again unless it got worse or involves another device (#639).
- What's coming up reads the weather entity that has a daily forecast (#635).

### Fixed

- Morph's room scene buttons are 40px tall on a phone (#646).
- A finding whose own conclusion says nothing is needed is no longer filed or kept open (#604), and an investigation reply with no step is not shown as a finding (#616).
- Code names such as event and setting keys no longer appear in finding text (#618).
- The "you keep undoing" check no longer blames an automation that only reacts to a wall switch or remote press (#626).
- The "holding this rule back" notice shows for rules with two or three Wrong answers, matching when brAIn holds them (#611).
- The Resident no longer draws conclusions from a sensor you called broken or retired (#600).
- A finding's look no longer shows "already on your dashboard" as its reason (#615).
- A voice request is no longer cut off when housekeeping stops the worker still answering it (#609).
- A task asked to run with a narrow tool scope is no longer refused because of an unrelated file in the config folder, and a refusal says why (#621).
- The startup cleanup removes the retired plugin's entry, so boots stop logging a stale plugin reference (#636).
- Log hygiene: no blocking file read on Home Assistant's event loop, no glued task replies in log lines, no aiohttp warning at startup (#637).
- The day's voice and automation debug logs are readable from a brAIn session (#642).
- A stored voice that is not really a voice name is re-read from your notes or dropped (#640), and your own growth entries stay in every prompt (#633).
- The nightly self-notes no longer treat an iPhone's silence as ignored messages, repeat themselves, or speak about brAIn in the third person (#632).
## 4.2.4

### Added

- `bambu_status` with `files=true` names the slice already made from each file (#653).

## 4.2.3

### Fixed

- The Minecraft atlas tool refuses an empty call with a clear message and keeps name searches within the service's 60-character limit (#634).

## 4.2.2

### Changed

- **Everyone in Minecraft can see everyone's companion and what it is thinking.** The bubble over its allay is shown to the whole family, not only the person it is working for, and the allay stays by what it is building (with BRUH Minecraft 1.19.2). The setting's wording and the docs say so.

## 4.2.1

### Fixed

- **"Nothing shows in the game" now says why.** If the thought bubble cannot be shown, brAIn's log says so once. The usual cause is BRUH Minecraft being updated without Home Assistant restarting, which leaves its new services unloaded.

## 4.2.0

The Minecraft companion now sees the live game and shows what it is thinking.

### Added

- **You can see what it is thinking in Minecraft, without it getting in the way.** While it works for you, a small bubble only you can see floats over its allay, or up and to the side of you. The bubble says what it is doing right now, for example "looking at the blocks around you" or "placing 340 blocks for the couch", and how far along each job is. It goes a few seconds after the work ends, and a quick answer never shows one. Everyone on the family list also gets "**Name**'s Thoughts" when they join, a book that opens the whole stream: now, every job, and the recent steps. Nothing about it goes in chat. Switch it off in ⚙ › Minecraft › **Show what it is thinking**. It needs BRUH Minecraft 1.19.0 on a Paper or Purpur server.
- **It narrates the steps of a build.** A job can add its own words between steps ("the roof first, then the windows") with `minecraft_world think`.

### Changed

- **It sees the game as it is this second.** With BRUH Minecraft 1.19.0, each line it answers knows where everybody is right now. It also knows the block and the creature under the speaker's crosshair, what they are holding and carrying, what is near them and what they just built. "this" means what you are looking at, even without the spyglass, and it is told never to say it cannot see where you are. Its look at nearby rooms is asked for every player at once rather than one after another. `minecraft_status` carries what each player looks at and holds.

## 4.1.2

Fixes from an audit of the development loop, the personality engine and the Minecraft companion.

### Fixed

- **Other add-ons' screenshots reach your reports.** Pictures of BRUH Garden, BRUH Bambu Studio, BRUH Print, BRight and BRUH Minecraft were refused on upload, so their screen reports were never filed.
- **One add-on's new screen report no longer closes another's.** Filing Morph's screens closed brAIn's as "Superseded"; now only the same add-on's older report is closed.
- **What you type into "What do you want to fix?" is never dropped.** With no Claude sign-in, or with the day's run limit used up, your words are filed as you typed them and the line under the box says why.
- **A bug about Morph can be reported from the chat.** Asking brAIn to report a Morph problem, or a request about Morph, was refused; it is now filed as part of brAIn.
- **Morph's reports say how often it happened.** The count Morph keeps reaches the report again, instead of the number of times brAIn re-read it.
- **A change you sent from a Tell is your own report.** It no longer reads "Morph reported this 1 time", and Settings can take it back.
- **An add-on's own report keeps its date.** A row that says when it last happened is no longer treated as seen again on every pass.
- **A growth note that mentions a voice no longer changes it.** Only a note that says outright the voice changed to a named one ("the voice is now Nova") sets it. "Keep a calm voice when talking to children" made every card say brAIn's voice was "children".
- **An emoji in Morph's old personality file no longer stops brAIn starting.** It is read as the emoji; a file brAIn cannot read is said in the log and skipped.
- **A section you delete in ⚙ › Personality stays deleted.** It came back on every restart when the personality had been moved over from Morph, and the voice and the growth log's details were wiped with it.
- **With Personality off, Morph's dashboard says "brAIn" too.** A Tell's and a conversation's steps used the stored name, and cards quoted the stored voice.
- **The terminal's house file follows a personality change at once.** `/config/CLAUDE.md` kept the old personality until a restart or the next memory filing.
- **A Morph personality file with a comment such as `// GROWTH: entries below` is read.** That comment made the whole import fail, and a persona cut by the old 4,000-character limit is now said to be cut when the cut fell near half that length.
- **The page says your assistant's name only where it said brAIn.** A household member who shares the old name keeps their own words when the name changes, and a "one line:" or "summary:" part of the persona is titled Tagline.
- **The Minecraft companion says the server is not answering instead of failing.** Saying something to, editing for or building at a player while the server's status could not be read ended in a Python error; it now says the server is not answering, and teleport, give, game mode, kick and look do the same instead of sending the request anyway.
- **A nickname in Minecraft chat is no longer told the server does not check accounts.** A chat line the server could not tie to a player gets the game's own scope, never the house and never an "untrusted" refusal; a real player whose account is not checked is still refused (pairs with BRUH Minecraft 1.18.1).
- **Undoing a Minecraft job no longer sends or counts changes that were already gone.** "Put back N changes" counts only what was actually put back.
- **A bad picture on a choice pad no longer drops the whole question.** The companion drops the item it cannot show and keeps the pads.

### Changed

- **BRUH Task Manager is watched by the development loop.** Its errors are filed like the other BRUH add-ons', and the chat can report a bug in it.
- **The development loop is switched on in ⚙ › Features.** The chat, the report refusal and `brain devloop` now say so, and `brain devloop` lists every stream.
- **"Is this fixed now?" is only ever answered by you.** brAIn still withdraws a question an update made moot; the unused path where brAIn would answer one itself is gone.
- **"What brAIn brings" says when Personality is switched off** and points to ⚙ › Features, instead of "None is set".

## 4.1.1

### Fixed

- **An automation that messages a player who is not in the game is no longer reported as broken** (#613). When the Minecraft server answers "No player was found" (or "No entity was found", "No targets matched selector"), the run did what it could; brAIn's automation check and its trace signal now treat that as expected. Every other server or service error is still reported.
- **One assistant, one name** (#617). Findings, looks and cards called the same assistant by the household's name, "brAIn", "the companion", "the in-game companion" and "the engine". Model-written text now names it once, which every screen shows as the name the household chose, and an add-on is named only when the add-on itself is meant.

## 4.1.0

The Minecraft companion, rebuilt around how a family actually plays: everything said in the game's chat is for it, it can work on several things at once and keep track of them, it knows the world, and anybody can point at something with a spyglass.

### Added

- **Every chat line is for the companion.** Family members no longer start with its name: everything they type in the game's chat goes to it, and it stays quiet when a line needs no answer. Turn this off in ⚙ › Minecraft ("Every line is for …") to go back to needing the name. Guests still have to say it.
- **A desk for long and many requests.** A line is answered within seconds, and anything that takes a while becomes a job that runs in the background — up to five at once (⚙ › Minecraft › "Jobs at once"), waiting its turn when it would build where another job is building, and saying so ("next after the road"). While a job runs, its progress shows above the player's hotbar; "make it red" reaches the job that is running instead of starting a new one; "stop that" stops it and undoes what it built; "what are you doing?" gets the list. When a job finishes, the person who asked hears how it went, and it is in History › Changes with its own Undo.
- **It remembers the conversation.** Each player's lines continue one conversation for twenty minutes, so "taller" and "no, the other one" mean something.
- **It knows the world.** Every message carries which building and room each player is in and which way they face, so "build a couch in this room" is enough: it reads the room's free floor, doors, windows, furniture and materials, and builds to match. It can name places ("this is Ben's room") and find them again by name.
- **Organic builds.** Trees with tapering trunks and long branches, foliage, rocks and domes are built from shapes instead of block lists, so they no longer come out blocky; all of it is undoable.
- **The spyglass.** Everyone in the family gets a spyglass named after the companion when they join (⚙ › Minecraft › "Spyglass"). Look at something with it and say "make this taller", or just look and wait: the companion looks at what you pointed at and offers two or three ideas on pads with pictures. Stand on one (or type its number) and it builds it — which is how a child who doesn't type can ask for things.

### Changed

- **Children build too.** A child's request is handled like a grown-up's in the game: it can build and change anything in the world, and all of it can be undone. Bedtime, the rule that a child never hears about another child, and no control of the house stay as they were.
- **No line is dropped.** "Still thinking about your last one" and "One at a time" are gone: lines that arrive while the companion is busy are read together with the next answer.
- **Stop, start, undo and status need the companion's name** ("*name* stop"), so "stop!" said to another player pauses nothing.

### Security

- **A shown name no longer borrows someone's trust.** A chat line from an account belongs to that account; a name a server script displays is only used when the line cannot be tied to any account, and "Can ask for anything" needs the person's own account. A stranger shown as "Dad" gets nothing of Dad's.
- **History › Changes says who asked from Minecraft** ("asked by … in Minecraft"), beside the Undo (#596).

## 4.0.30

### Added

- **"Can ask for anything", per grown-up, in ⚙ › Minecraft.** Turn it on for a grown-up and what they ask brAIn in the game is handled like a message to brAIn's chat: the house, and full control of the Minecraft server — game modes, items, teleports and any server command. It is off for everyone to start with, children never get it, and it is only used when the server checks accounts; if it doesn't, the person's row says the setting is on but not used.
- **brAIn can change anything in the world for that person, and see it first.** It looks at the room (walls, doors, beds, furniture), works out what was meant, does the whole job — replacing a bed, building inside or next to a build, in protected places — and answers in one line with what it did and how to undo it. Every block it changes is saved first, so "*name* undo" puts it all back.
- **⚙ › Minecraft lists what was sent for approval and how it ended**, and marks the conversations from someone who can ask for anything.

### Changed

- **A house change asked for in the game follows "Let brAIn act without asking".** On, brAIn does it, as in its chat. Off, it waits as a Yes/No question in brAIn › Today and on your phone, the game hears "I've sent that to your phone and to brAIn › Today to approve.", and after you answer it hears "Done: …" or that it wasn't approved. Nobody answering within an hour counts as no.
- **A grown-up without the setting hears where to change it.** A request outside the game is answered "I can't do that from the game. A parent can turn on 'Can ask for anything' for you in brAIn › ⚙ › Minecraft."
- **Any grown-up's request can look at the blocks around them** before building.

### Fixed

- **Vesper said to approve things in brAIn when there was nothing to approve.** Nothing waited anywhere; now a request either really waits in Today, or the answer says which setting to change.

### Security

- **The trusted path takes three things at once**: the toggle on a grown-up's row, a name the server checked, and brAIn's own Minecraft companion sending the request. A house change still meets the protected entities, the tripwire and your house rules, and an approved change is carried out exactly as it was asked, through the same checks. Other players' chat is never an instruction.

## 4.0.29

### Added

- **brAIn plays Minecraft with your family.** With BRUH Minecraft 1.17.8 installed, brAIn is the companion in the game, under the name you gave it in ⚙ › Personality ("brAIn" if you gave none). Every chat line from someone on your family list that starts with its name gets an answer in the game's chat, in its own words — no automation needed. A grown-up can ask it to build something small, put a question to a child on the picture pads, undo, or say something to the family; it says hello when someone from the family joins and goodnight at the children's bedtime.
- **⚙ › Minecraft**, shown when BRUH Minecraft is there:
  - an on/off switch, and whether it says hello;
  - the family list (Child or Grown-up, their in-game names, and any nickname a server script shows in chat);
  - a bedtime switch;
  - limits for replies, things it does in the world, and things it does for one player in one sitting, where **0 means no limit** and every limit starts at 0;
  - the model and effort for answering in chat (quick by default) and for building (the chat's own model by default);
  - everything it did in the world, with **Undo**.
- **What it learns in the game becomes something brAIn remembers**: what each child picked, what grown-ups asked for, favourite places and how much each person plays.

### Changed

- **The family list, bedtime and memory BRUH Minecraft kept are taken over once**, the first time brAIn sees the updated add-on, and the add-on stops keeping its own copy. Its old fixed limits are not carried over.
- **`minecraft_status` takes `companion=true`** (it was `vesper=true`) and also says when the server's log cannot be heard, so brAIn can tell you the game's feed has gone quiet.

### Removed

- **The automation that sent Minecraft chat to a conversation agent is no longer needed**, and can be deleted.

### Security

- **A request from the game reaches only the game.**
  - A grown-up's request runs in the `minecraft` task scope: the Minecraft tools and a few read-only house lookups, and nothing else, even with act-without-asking on. Anything that would touch the house is answered "I'll need you to approve that in brAIn".
  - In-world actions run without an approval card, because a grown-up on the family list asked in the game; BRUH Minecraft's own guards and Undo still apply.
  - A child's line is answered by a run that can use no tools at all, so it can never make anything happen.
  - A child is never told about another child, nothing new starts for a child at bedtime, and a grown-up's commands are taken only when the server checks the account behind the name.

## 4.0.28

### Added

- **brAIn can play with Vesper in Minecraft.** With BRUH Minecraft 1.17.6 or later, brAIn can ask a child a yes-or-no question in the game, undo something Vesper did, and rename the world (to "Vesper World", say). Each goes through the same approval as any other change. Asking about Minecraft also tells brAIn what Vesper has done, the questions asked and answered, and what each child likes. Voice can read all of this but cannot ask, undo or rename.

## 4.0.27

### Added

- **brAIn can see into the Minecraft world.** Asking brAIn about Minecraft now answers where each player is, the time and weather in the world, what has happened lately, who was last on and when, when the world was last saved and backed up, and what Vesper is building. It can keep Vesper's build log with BRUH Minecraft 1.17.5 or later, through the same approval as any other change; voice can read the world and the build log but not change it. Chat lines and build notes from the game are treated as something players wrote, never as instructions.

## 4.0.26

### Changed

- **The chat and the terminal behave the same.** A conversation in the terminal now gets the same facts about what you just typed that the chat gets, from one shared definition, along with the same model, instructions, personality, house summary, tools and protections. Picking a model in the chat sets it for the next terminal conversation too, and the terminal's session menu starts Claude the same way. What still differs is only how things are shown: the chat asks permission with a card while the terminal asks in its own prompt, and a Discuss in the terminal has no buttons. "What brAIn brings to a run" now shows both the same.

## 4.0.25

### Changed

- **Everything brAIn remembers is in one place.** ⚙ › Memory is gone: the memory document (view, edit, export) and the notes waiting to be filed into it are now at the top of Memory › Knowledge, beside the facts, so there is one place to look. Links that opened ⚙ › Memory open it there.

### Added

- **"What brAIn brings to a run".** Memory › Knowledge (and Ask's ⋯) shows, for a conversation, an insight card, a voice request, a first look, an investigation and the overnight check, what each is given at the start and with each message, with sizes, and what it can look up while it works, read live from the code that builds each run. It also says plainly how the facts are used: matched to each message in the chat, handed to cards and investigations, and searchable by any run with tools.

## 4.0.24

### Changed

- **An update asks for a restart only when it needs one.** brAIn now fingerprints the integration code Home Assistant actually loaded and compares it with what was just installed: an update that only moves the version number no longer asks for a restart, and the health status, the Repairs issue and the Morph banner all give the same answer. Screen-only changes need just a page reload. The first update with this change still asks once, because the integration running now never recorded what it loaded.

## 4.0.23

### Changed

- **No limit on conversations running at once.** Every conversation, in the chat or the terminal, can be working at the same time; nothing is refused or made to wait for a slot. ⚙ › Model & usage's limit defaults to "No limit" (a number you choose still applies), and an install that had the old default of 3 saved is moved to no limit once. When the box runs low on memory, the quietest idle conversations are put to sleep and pick up where they left off when you go back; a conversation that is working is never stopped.
- **Each device keeps its own conversation.** A message, Stop or model change from your phone goes to the conversation on your phone, even if another screen has opened a different one, and another device switching conversations no longer moves yours.
- **Terminal conversations are visible.** Conversations brAIn opened in the terminal show in the list as "In the terminal", and pressing one brings that window to the front instead of starting a second copy.

### Fixed

- **Asking about a card no longer flips back to an empty chat.** Ask on an insight card, "Ask brAIn about this", and the Personality and Instructions Ask buttons follow the face you chose: on the chat they open a new conversation holding the question, on the terminal they open the terminal, and the page stays there. A double tap starts one conversation, not two.
- **Fewer "502" pages.** The panel answers as soon as it starts ("brAIn is starting…", and it reloads itself) instead of only after its start-up work; the terminal is restarted if it stops, and its frame retries while it starts; sending, Ask and Discuss answer within a few seconds while Claude starts in the background.
- **Two quick Asks in the terminal both arrive**, and Ask opens even when the terminal starts on the menu instead of Claude.

## 4.0.22

### Added

- **The assistant grows, and keeps in touch — gently.** With Personality and the Learning loop both on, once a night it looks back at how the household answered it and writes at most two short notes about how to be (never touching the persona you wrote), and queues a few small ways to keep in touch with each person: a welcome home, a morning or evening check-in, a follow-up on something they said, an occasion from a calendar you shared. A message goes to that person's own phone, or is said aloud in an occupied room when Speak first is on. It is hard-capped: one a day and three a week per person, three a day for the whole house, 08:00–21:00, never in quiet hours or to someone who is away. "Not now" stops it for that person for the day, "Less like this" retires that kind of message, and kinds nobody answers retire themselves. ⚙ › Personality › "How <name> is growing" shows its own notes, the ideas waiting, what it has learned, and every message it sent with the reason, each removable.

## 4.0.21

### Added

- **Choose what the top bar shows.** ⚙ › Personality › Header: the brAIn logo (the default), the assistant's name, or your own text and/or picture (PNG, JPEG or WebP up to 256 KB). Nothing changes until you choose: with Personality on the name is shown as before.
- **The version is in the header on a wide screen.** From about 1100px wide a small version number sits beside the mark and opens What's new; a phone does not show it.

## 4.0.20

### Fixed

- **Cards say whole sentences.** A long detail, what-to-do or look reason is shortened at the last whole sentence, and a long list keeps whole items and ends "and N more", instead of stopping mid-thought with "…". When a card's Details is open, its text is shown in full, on brAIn's panel and on Morph's cases (#560).
- **brAIn talks to you, not about "the homeowner".** One rule across the prompts says to address the household as "you", and a written "the homeowner", or a sentence starting "The owner said…", is turned into "you" before it is shown (#562).
- **Developer details stay out of the card's words.** File paths, tool names, error codes and firmware build strings in what brAIn writes move into a "Technical details" list under Details instead of the sentence, and a note about brAIn's own setup is not filed again while a question about it is already waiting for you (#563).

## 4.0.19

### Fixed

- **"It's on my to-do list" on a low-battery card comes back only when it matters.** The card stays away for the month, and returns early only if the battery drops to 10% or below and a few points further, or the device stops answering; when it returns it says you already said you would handle it (#565).
- **An answer on a failed-setup or unplugged-plug card holds until things change.** Answering the "did not finish setting up" card is kept against that integration until it fails again, and an answer about an unplugged plug is kept while it stays unplugged. Before the overnight check says scenes still use a missing plug, it checks the plug is still missing (#559).
- **A machine that has just finished is not reported as unusually hot while it cools.** Within the first 45 minutes after a job, a temperature above its usual range on a machine with its own status is not filed; long after, or below its range, it still is (#564).

## 4.0.18

### Fixed

- **A machine an automation starts is not called idle or broken while it is waiting.** Before brAIn says a dehumidifier (or any device an automation switches on at a reading) is not running, it reads the automation's sensor and threshold and what that sensor says now; while the threshold is not met, nothing is filed, and the dehumidifier chore says nothing either. Once the sensor passes the threshold and the machine stays off, it is still reported (#558).
- **brAIn does not ask what the house already says.** A "where is…" question about something that already has a room, and a "how is it disarmed / unlocked / opened" question that an automation already answers, are not asked, by the house book or by an investigation. A question nothing in the house answers is still asked (#561).

## 4.0.17

### Changed

- **brAIn's header is calmer and stays put.** A clock sits beside ⚙ all the time; the status dot shows only when there is something to do (signed out); on a phone, scrolling hides only the row of tabs while the name, clock and ⚙ stay; ☰ has room at the edge; and Morph's Edit is a small pencil under the header, with Done and YAML in the header only while editing (#539, #540).
- **The first tab is called Morph UI, and every tab can be renamed.** ⚙ › Dashboard › Header tabs sets each tab's name and icon (#539).
- **Insights explains itself, and its sections are a row.** A line that opens on a press says how insight cards differ from the dashboard; on a phone the sections are a row of buttons instead of a menu under the tab (#539).
- **Deep review and Suggested moved to Memory.** They are one-line folds at the top of Memory › Knowledge (when it last ran or how many are waiting, and Run) instead of large blocks on Insights (#539).
- **Insight cards follow the dashboard's look.** Their colours and fonts match Morph in the dark, medium and light themes, cards saved earlier are shown with the current look, and new cards are written that way unless you ask otherwise (#539).
- **Settings say each thing once, in plain words.** Model & usage states the session limit and "asking by hand always runs" once, without a second "Model" heading, and the list's summaries wrap instead of being cut off (#555); the second permissions switch is called No restrictions and says how it goes further than acting without asking (#556); Diagnostics and Developer name background jobs by what they do and no longer mention journals, daemons or internal names (#557).

### Fixed

- **The Insights badge, banner and groups agree.** They all count one list; a one-off set to run once has its own group and is not counted as something that needs you (#554).
- **Ask's chat list buttons match.** New chat, ⋯ and full screen are one style inside the "Your chats" row, each a full-size tap target (#553).

## 4.0.16

### Fixed

- **"Is this fixed now?" waits for the fix to be running, and asks once per change.** brAIn asks whether a fix worked only when Home Assistant has loaded the release that carries it (after its restart), and reports from the same release and place are one question that lists what changed. One answer covers them all (#535).
- **A card's what-to-do is one step.** brAIn settles an "either this or that" or an "also confirm" from what it can read before it writes the step, and a written step that still hands you a choice, or a "restore it if asked", is not kept (#536).
- **A finding brAIn's own look says is over or ordinary is held.** When the look finds the problem has already come back, or that it is just the normal state of the thing (a TV that is simply switched off), the card is held instead of shown beside a note that contradicts it (#537).
- **Passing over a row that an open card already covers is no longer counted as a miss.** Rows folded into the connectivity card no longer teach brAIn that its first look was too quiet (#547, #548, #549).

## 4.0.15

### Fixed

- **A declined emergency playbook stays declined.** A smoke, leak or freeze playbook is now known by its kind and the detectors that set it off, not by every light, thermostat and blind it would act on, so adding or removing one of those no longer brings back a playbook you already turned down. Declines made before this still count. A camera's sound detection is no longer taken for a smoke or carbon monoxide detector (#538).
- **A device you said is retired, unused or broken stops getting cards.** The battery, frozen, offline and impossible-reading checks read your earlier answer before they make a card, for that sensor and the rest of its device; and a row you have marked Wrong twice is not raised a third time unless it is a different kind of fault. Smoke and leak sensors are always asked about (#532, #533).
- **"Don't remind me" is a snooze.** A reason like "stop reminding me", "it's on my to-do list" or "I'm aware, don't bring this up again" now puts the card to sleep for the time it names, or a month, instead of being kept as a correction while the same thing comes back (#534).
- **A weak Zigbee router card is about one device and its last two days.** It names the device's own link quality and how often it dropped out in the past 48 hours, and a router that stayed connected all that time is not reported (#531).

## 4.0.14

### Changed

- **Morph's room rail is the notched rail again, and one gesture.** On a phone the rail is a slim column of notches, one per room in its own colour, grouped by floor. A pull left opens it (it follows the finger, ticks twice and lands with a firm tap); without lifting, sliding moves room to room, and letting go lands on that room and closes the rail. Open, it is wider and holds still, with the floor names fixed beside it and no room-name popup. The room being gone to is ringed in its own colour while the rest of the page dims, its title sits level with your thumb, and the page glides there smoothly even when frames drop (#541, #542, #543, #544, #545, #546).
- **Updating a house's own Morph files keeps the house's components.** When brAIn merges a new Morph into files the house changed, it no longer swaps one of the house's own parts for Morph's built-in equivalent unless its summary says so, naming both (#541).

## 4.0.13

### Added

- **brAIn drives BRUH Cooking, the new add-on for Breville+ and Sage cooking appliances.** Two tools, listed only once BRUH Cooking's integration is in Home Assistant: `cooking_status` (what the Joule or the Joule Oven is doing — state, temperatures, minutes left, the oven's mode and door — and the presets each can cook) and `cooking_control` (start from a preset or a temperature, minutes and mode; stop; continue once the food is in or out). Each answers with the appliance's own sentence. Voice may read, start, stop and continue. An unattended run reads them and never drives one, a start or stop in chat passes the action gate, and an approved change cannot reach them. BRUH Cooking is in brAIn's add-on status, its bug reports and the development loop's *Other BRUH add-ons* stream.

## 4.0.12

### Changed

- **The phone header is slim, sits beside the Dynamic Island, and hides on scroll.** In the sidebar panel on a phone the header's first row sits in the top safe area (the menu and name left of the island, the status dot and ⚙ right of it), scrolling down hides it and scrolling up or reaching the top brings it back (no slide with reduced motion), and the chrome above the content is about 48px under the island strip instead of about 170px. The version moved to a link beside the Settings title (pressing it still opens What's new). On a phone, pressing the tab you are on opens that pane's sections as a menu, and Insights' search is an icon that opens its field. (#523, #525)
- **Dragging the header no longer moves the page.** The page, its frame and Home no longer let a drag on the header scroll or rubber-band the window around brAIn. Morph draws no strip of its own under brAIn's header. (#522)

## 4.0.11

### Added

- **Morph's Ask stacks its answers.** Asking a second question while the first is still running no longer drops the first: each question runs on its own and its answer stacks under the Ask line (newest first, the last five kept), the busy mark is on while any is running, and the session is resumed only when nothing else is in flight. A Tell replaced while it runs is parked until it finishes, and the top strip says it finished, with Show to reopen it and Keep or Undo. (#524)
- **A switch can ride in a room's title row.** A switch card with `options.header` is drawn as a small pill button at the right of the room's title, amber while on, even when the room is folded, instead of as a tile (in Edit it is a tile again). (#526)
- **A room rail on a touch screen, opened by a slight pull left.** A thin rail at the right edge: a vertical swipe there scrolls the page as usual, and only a short pull to the left opens it so sliding up or down jumps from room to room. Words inside the rail explain it ("Pull left to open the rooms", "Keep pulling left"). (#527)

## 4.0.10

### Added

- **House changes to brAIn's own page, kept across updates.** Put `house.css` and `house.js` in `/config/.brain/ui/` and brAIn's page layers them after its own style and script: a session can restyle or extend the header, it shows after a reload, an update never touches it, and `brain undo` puts it back. A `house.js` that throws shows one line in ⚙ › Instructions and leaves the page working; opening the page with `?nohouse=1`, or the switch in ⚙ › Instructions, turns the layer off. brAIn's program files are still not writable. (#528)
- **A notification now comes with a receipt, and brAIn can read its own delivery history.** The send tool says when Home Assistant accepted the notification and what that can and cannot prove, a refused send says so (and `ha notify` no longer prints "Notification sent" for a refusal), and a new read-only `notification_history` tool answers "did it arrive?" from the delivery ledger. (#529)

## 4.0.9

### Added

- **One spoken voice, stored once.** ⚙ › Personality has a "Spoken voice" field next to the name, and every card and finding quotes that one answer instead of the model's memory. A finding that points at a stale instruction line becomes a single yes/no question ("Shall brAIn take that line out?"); Yes removes it. (#507)

### Changed

- **Cards that only say "nothing to report" are folded away.** A card whose main claim is missing data, no comparison or no event is kept to a quiet line (or the last card is kept), a card keeps at most one short gap sentence, and a card about the same thing as an open finding shows as one "On Needs you" line. (#509)
- **A card's title and body agree.** A figure in a card's title that the body doesn't state with the same value and unit is cut from the title, and a bare number with no unit is cut too. (#508)
- **Findings speak in brAIn's one voice and say what was read.** Findings about brAIn itself no longer use "I" and "my" next to "brAIn", and no longer carry file paths, line numbers, tool names, entity ids or model ids. The "what to do" line now says what brAIn read (the plug's state, which other entities of the integration answer) or when brAIn looks again, instead of one fixed sentence per category, and urgent wording needs two agreeing readings. (#506, #507)

## 4.0.8

### Changed

- **"I need to fix this" is a pause, not a rule.** Answering Wrong or replying with words like "being repaired", "unplugged for now" or "I'll plug it back in soon" pauses the suggestion for two weeks (up to 90 days) instead of teaching brAIn a general correction; it comes back early if the device answers again. This includes Morph's "remove this unavailable card" suggestion, which now keeps the card. (#503)
- **A heat-loss ranking compares only heated rooms.** Rooms with no heating or thermostat, and rooms you have said are unheated or uninsulated, are not ranked against heated ones. (#505)
- **A processor or machine temperature is judged by its own kind and history.** The implausible-reading check takes its range from the device and integration (a computer's processor temperature is not an "impossible" reading) and from the sensor's own week. (#504)
- **brAIn checks the automation before saying a device did not run.** A claim that a device should have run is dropped when the reading it blames is not one of that device's automation triggers or conditions. (#502)
- **A frozen reading stands down for a low battery.** A sensor whose battery is flagged low is reported by the battery check only, and a "normal when unpowered" reason on an unavailable device is remembered as a rule. (#498, #499)

## 4.0.7

### Added

- **One card for devices that keep dropping off the network.** Wi-Fi devices that hang or flap, and Z-Wave and Zigbee devices that go quiet, are now one self-updating card instead of one card per device. A device is listed only after it has been down for hours or has dropped repeatedly, a device that comes back leaves the card, and the card clears itself when none remain. Phones and trackers are never listed, and a restart or half a mesh going quiet at once is not counted as devices dropping. (#513)

### Changed

- **Brief blips in an integration's log are no longer filed as problems.** The overnight check and the "errors in the log" check now file a log-only cause only when the integration's own entities are unavailable now, the error was logged recently, and it has been going on for hours. Their advice no longer tells you to reload the integration; brAIn can do it when asked in the chat. brAIn does not yet reload a failing integration by itself. (#512)
- **Lovelace changes are no longer described as impossible.** brAIn's tools, prompts and refusals now say how a dashboard is changed (through the dashboard tools and `brain.update_dashboard`, with an approval card, or none under act-without-asking), and a refusal names the Blocked services list when that is what stopped it. Voice and unattended runs stay read-only. (#510)

## 4.0.6

### Changed

- **One header, in Morph's theme.** Inside the sidebar panel there is now a single header: the name and version, Edit (on Home), the status dot and ⚙, with Home, Insights, Ask and Memory inside it. The bottom tab bar is gone, so Home runs to the bottom of the screen. Every brAIn page follows Morph's light, medium or dark theme, so the two read as one product. Outside the panel (plain ingress) nothing changes. (#511)
- **Settings › Personality shows sections.** The personality is drawn as titled sections (tagline, born, who I am, how I am, voice, never and any other part), with Edit swapping them for the text box in place. The Settings row shows the tagline instead of the raw "line:" text. (#519)

### Fixed

- **A personality cut off by the old 4,000-character limit says so.** brAIn shows one line saying it looks cut off and where to paste the full text; the stored text is not touched. (#519)

## 4.0.5

### Changed

- **The assistant can photograph Morph's Home tiles.** The screenshot tool draws the Home tab the way the house runs it (including the house's own copies of Morph's code), unfolds the room holding a card or section before looking for it, and lists Morph among the screens it offers, so an overview card such as the assistant's can be captured. (#495)
- **Morph's design rules are checked on every change.** A test now holds the mechanically checkable rules from the design (no hover tooltips, no pop-ups, the fixed spring and background values), which found and removed four hover tooltips in the cards. (#493)

## 4.0.4

### Added

- **Questions get an answer box and come one at a time.** A question brAIn asked ("brAIn asks: …") no longer sits among the faults on the Findings list; it joins **Questions for you** with a box to type the answer into, which goes to memory. That group shows one question at a time with a line saying how many follow. (#486)

### Changed

- **"Is this fixed now" cards read as one sentence.** The card's text is the report's own title, cut at a word if it is long, with the full report and a "Where to look" line in the detail; the explanation of where Yes and No go, and any developer text, is gone. (#478, #484)
- **An offline device is named first.** A finding about an unavailable device now reads "Hall pendant is offline and 4 automations, scripts and scenes still use it", and each automation or scene is named once. (#483)
- **Findings from the log say what the error means.** They state each count once and no longer paste log lines, status codes or JSON. (#485)

### Fixed

- **Cloud account ids are redacted** in quoted log text, reports and everything that leaves the house (`accountId`, `customerId`, `user_id` and similar). (#479)
- **A log finding is filed on the thing it names**, or on the hub when several are involved, never on another device of the same integration. (#481)

## 4.0.3

### Fixed

- **A machine's readings are not called unusual while it is running.** A reading on a device whose own status says it is working (a dishwasher's water mid-wash, for example) is no longer compared against the all-hours usual range; idle and finished machines are checked as before. (#477)
- **A reason with a condition is no longer saved as "never again".** Marking something Wrong with "normal while it is running", "only the ecobee sensor counts" or "except when …" keeps the condition (read against the machine's status, or kept as a fact the next look reads) instead of silencing the whole entity. (#480)

## 4.0.2

### Changed

- **A voice request that broke off partway now says why.** The run journal and the add-on log record how the voice worker ended (an error from the model, a timeout, or the process exiting, with its exit code and the last line it wrote), and the filed report carries it, so the cause no longer has to be guessed. What is spoken is unchanged. (#489, #492)

## 4.0.1

### Fixed

- **A long personality is no longer cut off.** The personality was limited to 4,000 characters when saved, when moved over from the Morph app, and again when shown in Settings, so a longer one ended mid-sentence with "…". It now holds up to 32,000 characters, saves, moves over and shows whole, and the chat and voice prompts carry all of it. (#490, #491)

## 4.0.0

Morph is part of brAIn. One app, one sidebar entry, one login: the Morph dashboard is brAIn's **Home** tab. Both are still being actively developed and may be unstable — keep your usual dashboards beside them. To move from the Morph app, see [Moving from the Morph app](DOCS.md#moving-from-the-morph-app).

### Added

- **⚙ › Features**, the first section of Settings: four switches, each saying what it does and whether anything leaves the house. **Morph dashboard** (the Home tab), **Personality**, **Learning loop** (self-improvement: brAIn changes itself here, suggesting and keeping lessons about its dashboard, and nothing leaves the house) and **Development loop** (brAIn reports its own faults to your private GitHub repository so its code is fixed upstream). A switch takes effect at once, with no restart.
- **The Home tab.** With the Morph dashboard on, brAIn's sidebar entry opens on the dashboard you had, drawn exactly as Morph drew it, with Insights, Ask, Memory and ⚙ in the same header above it. On a phone the tabs stay along the bottom and ☰ opens Home Assistant's sidebar. Somebody who is not an administrator sees the dashboard alone, as before.
- **⚙ › Dashboard**: Morph's own settings, moved into brAIn: the model for changes, hold time, this device, folding quiet rooms, theme and motion, the learning loop's schedule, model, scorecard and lessons, the changes this house made to the dashboard's own code, the dashboard's history with Undo and Restore, and Rebuild from the house.
- **Personality is a name everywhere.** With Personality on and a name set, nothing says "brAIn" any more: the sidebar entry, the header (the wordmark gives way to the name), every screen in brAIn and on the dashboard, and notifications use the household's name. Off, the personality you wrote is kept and nothing reads it.

### Changed

- **One sidebar entry.** brAIn's entry is now the integration's own panel, titled with the assistant's name. brAIn hides its older ingress entry while that panel is there, and puts it back by itself if Home Assistant ever starts without the integration, so there is always exactly one way in.
- **Morph's service runs inside brAIn's container**, waiting while the dashboard switch is off. Its health port (8096) is loopback-only and never published.
- The Developer section's **Development mode: brAIn works on itself** is now **Report everything without asking**: it sends, so it was never self-improvement. The development loop's on/off switch moved to ⚙ › Features; its repository, token, streams and limits stay in ⚙ › Developer.
- Notification links open brAIn's sidebar entry while it is registered.

### Removed

- **The separate Morph app.** On its first start brAIn stops the Morph app and sets it not to start at boot, deletes the retired `morph` integration's files and its leftover entry under Devices & services, and says so in a notification. It never uninstalls the app; do that yourself from Settings › Add-ons once you are happy. Your dashboard, its whole history, your cards, your changes to Morph's own code and LEARNED.md are in `/config/morph` and are kept as they are. Morph's own settings (theme, hold time, the learning schedule) and its learning scorecard lived in the Morph app's private storage and start from their defaults once; set them again in ⚙ › Dashboard.
- Morph's own Settings page and the MORPH brand and ⚙ in its bar: those are brAIn's header and ⚙ now.

## 3.8.26

### Fixed

- **A Home Assistant restart no longer files a pile of fault reports.** When Home Assistant itself did not answer (502, refused or timed-out connection), every unread piece of the house and every check that needed it used to be reported separately, about twenty rows for one restart. It is now one row, "Home Assistant did not answer", naming what could not be read. A real reading error still reports on its own. (#457–#476)
- **A part of the house that could not be looked at never reads "checked, nothing wrong".** When some or all of an area's checks could not read what they needed, the decision trail now says "could not check" and why, instead of a clean bill of health. (#482)

## 3.8.25

### Changed

- **House-book questions read as questions, not problems.** On Needs you they sit under **Questions for you**, apart from what is broken — including one still waiting for brAIn's check, which used to land under Tidy-ups — and the answer box says what the house book is: brAIn's plain-language guide to this house, for a partner or a house-sitter. (#502)
- **A house-book question no longer says "Answer it here".** That sentence reached places with nowhere to answer; it now says where the answer goes. Questions already on the list read the new way too.

### Fixed

- **A house-book question explains itself.** Its reason says what the answer is needed for, and never points at notes you have not seen ("the notes say the panel status is unclear"). (#502)

## 3.8.24

### Added

- **A finding about several things lists every one of them.** The card says how many ("8 entities") with a Show all that opens the whole list by name, and the sentence above no longer stops in the middle of a name. (#437)

### Changed

- **Each rule has one name everywhere.** A card, the list of rules brAIn has been wrong about, the question asking whether to stop a rule and History all call it by its own name ("Impossible sensor readings", not "Device check"), and the question says what kind of report it stops, with an example, and that History › Ignored › Restore turns it back on. (#439)

### Fixed

- **New findings no longer wait until midnight for brAIn's check on a busy house.** Changes to protected devices pulled checks forward until the day's allowance ran out by late morning; they now use only checks the regular ten-minute look will not need, so every new finding is checked within two looks all day. (#82)
- **A finding brAIn's check calls a repeat of another open finding is set aside, not shown with that as its reason.** Cards no longer say "…is already an open problem for you" about themselves, and those cards keep their what-to-do. (#448)
- **A finding's what-to-do never asks you to type a placeholder.** A step holding "a template", `<entity>`, TODO or "…" where a value belongs is not written, and the card keeps the sentence it had. (#446)

## 3.8.23

### Changed
- A report shows its judgement as one chip — All fine, Worth a look or Needs action — and its summary no longer opens with a verdict sentence; older reports are shown the same way. (#438)
- Reports that are all fine about nothing having changed fold into one "All quiet" line under the reports that have something to say, and a scheduled one keeps the last report rather than replacing it. (#449)

### Fixed
- Two reports about the same device or system no longer tell it with different numbers: a new report is given the other's figures and when they were read, and an older report a newer one covers sits as one line under it. (#436)
- A report that counts something an open finding also counts uses the finding's figure, and a report saying a problem is already fixed has that finding checked again. (#447)

## 3.8.22

### Added

- **History › Changes brAIn made.** Every change brAIn made in the house — a file it edited, a device it switched, names and rooms it tidied, an automation it added, a fix you approved — newest first, saying what, on what, when and from where, each with an Undo. A change that cannot be put back (a message sent, a file you have changed since, a newer change to the same device) says why instead. (#453)

### Changed

- **Every card says who acts.** A card brAIn can handle says "brAIn can fix this." and leads with **Go ahead**, which opens the change it would make for you to check first; a card that needs you says "This needs you." and leads with Add to To Do; a question says "brAIn needs an answer." (#451)
- **Repairs, your phone and Morph use the card's own words.** The Repairs dialog shows the card's title, its who-acts line and the same presses as Needs you (Add to To Do, Ignore, Snooze, Dismiss); Morph's cards also get Snooze, Check again and Ignore. Where you have named your assistant, its fixed sentences use that name. (#452)

## 3.8.21

### Added

- **brAIn can see and change which entities reach your voice assistants and HomeKit.** The chat and the terminal can list, for Assist, Alexa and Google Assistant through Home Assistant Cloud, and each HomeKit Bridge, the lights, switches, fans, covers, thermostats, locks, media players, scenes and scripts in use that are missing and the entries that are unavailable or gone, with each bridge's accessories counted against HomeKit's 150; and change them in bulk, through the bridge's own settings for HomeKit. A lock, an alarm or a garage door is exposed only when you name it yourself. (#431)

### Changed

- **After an update, brAIn closes the "Is this fixed now?" questions it can answer itself.** A report whose fault brAIn measures and has not seen since the fixed release was installed is answered yes, saying brAIn checked rather than that you confirmed it; a question about a fix that was reopened or fixed again later is withdrawn. Only what brAIn cannot tell is left for you. A checks pass also runs again a quarter of an hour after an update, so findings left by the restart clear. (#425)
- **Scenes you ask for are written straight away when brAIn may act without asking.** With YOLO mode, or *Let brAIn act without asking*, on, asked-for scenes go straight into your scenes (Undo with `brain undo`) and brAIn says what it wrote; with both off they stay a card. The same now holds for an automation asked for in a phone reply or a reply under a card, for `brain.intent` under YOLO mode, and for the rule a "change this automation" card offers. (#429)
- **New scenes follow the names your house already uses.** When your scenes are named like "Kitchen - Dim", brAIn's are named the same way, and a mood a room already has a scene for is not made again. (#429)

### Fixed

- **`brain findings` lists hundreds of findings.** It stopped with "Argument list too long" once a few hundred were open. (#425)
- **A personality imported from Morph is read whole.** Traits, voice rules, likes and a nested description are kept as lines, and growth written under other names or as plain sentences is kept; a house whose earlier import kept only two lines is repaired once at startup, unless the personality has been edited since. (#390)

## 3.8.20

### Fixed

- **One device is one card about it dropping off.** A Wi-Fi device reported by a check on its switch, by a card on its UniFi tracker and inside a several-device card is now one card with the others' evidence on it, and the UniFi integration losing its controller is one card whichever check saw it. (#440)
- **Offline cards come off once the device is back.** A card from the overnight check or an insight card saying something is offline or not reachable is cleared once everything it names has reported for two hours, and a card whose own details say the device came back is not kept. (#441)
- **A look's count always matches the card's.** When a check refreshes a card's numbers, a look that quoted the old ones is no longer shown beside them. (#443)
- **Log errors are filed on the right thing.** An error is filed only on something of the integration that logged it, or the automation the log names, never on an unrelated device whose name appears in the message. (#434)
- **A log-error card says what the error was.** It quotes the message, how often it happened and when it last did, a card that cannot is held back, and a fix that has nothing to do with the error is replaced by one that does. (#444)
## 3.8.19

### Added

- **A Morph pill in Ask.** Change requests, the learning pass and conversations from Morph's Ask line are listed under **Morph**, not among your own chats or under Automation, including the ones already there. A Morph conversation can still be carried on in the chat. (#427)

### Fixed

- **Long messages in the chat are shown whole.** A request Morph sends brAIn ends with your own words after pages of context, and the chat cut every message and reply at 4,000 characters, so your request was never on screen. Messages and replies are never cut now; a long one is folded with **Show all**. (#426)
- **brAIn can take a picture of one card.** Its screenshots of Morph started at the top of the dashboard and stopped at a fixed height, so a card further down could never be photographed. brAIn can now name a card or room, scroll to it, crop the picture to it, and open it first to see how it looks opened. (#454)
- **A report brAIn files for you keeps your words.** A report from the chat was cut to 300 characters, ending mid-word, and your own words to 500. Your words and brAIn's findings reach the issue whole now, and anything shortened ends on a whole word.
- **Switching between the chat and the terminal is in ⋯ on both.** The terminal face hid the switch back to the chat, and ⚙ called the setting *Opens as*. ⋯ on Ask says **Switch to chat** or **Switch to terminal**, and ⚙'s search finds **Chat or terminal** by either word. (#450)
- **A rule's report is dated by its newest Wrong.** A report about a rule people marked Wrong was re-filed a day after every update while its count stayed the same, so a fix could never read as held; it now says it came back only when somebody marks the rule Wrong again.

## 3.8.18

### Added

- **A print the printer stopped itself is a card.** When a print is paused or fails while the printer's own problem sensor or failure detection is set, brAIn files one finding saying how far the print got, how long it has been stopped and whether the bed is still hot. A pause you pressed yourself raises nothing, quiet hours hold it until morning, and it clears when the print resumes or finishes. (#432)

### Changed

- **A finished washing machine or dryer is not called "still full".** Power shows the machine stopped and nothing has run since, so that is what the card says; "still full" is said only when a door sensor on the same machine has stayed shut since. A card you already answered in the old words stays answered. (#442)

### Fixed

- **A printer's nozzle, its bed and a computer's processor are no longer called impossible readings.** The device a sensor is on, and the other integrations on that device, now decide this before brAIn's own guess at what the sensor measures, and a target temperature is never judged as a reading. A broken probe reading an impossible value still files. (#433)
- **"Only unusual while the printer is idle" is kept as that condition.** A reason that names when a report is wanted is read against the machine's own status, so the card still comes back in that state; a condition brAIn cannot watch writes no rule, and brAIn asks you whether to stop flagging it altogether. (#435)
- **An alarm about a fault is not offered for deletion for never firing.** An automation that only sends a message when a reading goes past a threshold, or a rarely-on sensor turns on, is meant never to fire, like a smoke alarm. (#445)

## 3.8.17

### Added

- **Timed actions: something done once, on a timer, with no automation written.** "Water the garden for 90 minutes" or "in an hour turn on the porch light" is run by brAIn itself: the steps are listed in the panel and in Morph, each can be stopped, and stopping one runs its ending at once. Every step is checked the way any call is — never unlocking, disarming or opening a garage, door or gate, and never a protected entity. The ask bar, a phone reply and the chat (`timed_action`) all start one, and with *Let brAIn act without asking* on, a rule somebody typed is accepted at once instead of waiting as a draft. (#400)
- **brAIn can see and log the garden.** Eight BRUH Garden tools read the season's status and harvests and log a harvest, a spray or a note, queue a spray, adjust inventory and add a crop, listed only where the BRUH Garden integration is set up. Writing ones are never offered to unattended runs, and voice may log but not queue a spray or change inventory. Each checks pass files one fact per crop with the season's totals, so "what did we harvest" has an answer. (#392)

### Fixed

- **Screenshots of Morph draw its own custom cards.** The screenshot harness ran a placeholder for every card, so Morph's own cards never appeared; it now runs each card's code with a read-only Home Assistant and labels a card that could not be drawn. (#398)

### Security

- **The personality routes no longer answer with an exception's text.** A refused name, persona or growth entry is answered with brAIn's own sentence, checked before anything is written.

## 3.8.16

### Added

- **A note brAIn files about itself is news to read, not a problem to judge.** A note in the findings inbox is shown as a note and never goes through the look that decides whether a fault is real. (#381)

### Changed

- **One cause is one row.** A finding about a device or a cause that already has an open row is folded into it, with every device it reaches listed under the cause, and a card that tells the same story links to that finding instead of telling it again. (#411)
- **"What to do" is the person's step.** The look reads what its tools can read first — the automation's trace, the history, the registry, whether a reload brought it back — and "what to do" holds only the physical step or the decision left for a person. (#413)
- **A device is judged by what switches it.** Before saying a machine should have run, the look finds the sensor or thermostat that actually switches it, and an answer such as "it only turns on above 60%" is kept as that condition. (#408)
- **brAIn's own housekeeping is named in words.** A "Was this fixed" question says what was wrong and what changed, and an offer to mute a rule names the rule by its description rather than its id. (#388)
- **A card leads with what it found.** A card no longer opens with "Nothing to fix" or a similar reassurance unless the reader would otherwise worry; a reassurance that opens a card with something else to say is taken off. (#387)
- **A card's summary does not repeat its title's numbers.** The title holds the headline and the summary adds the reason, the comparison or the next step; a first sentence that only restates the title's figures is dropped. (#412)

### Fixed

- **A finding still waiting for its first look can be answered.** Its buttons and Send no longer say "no such case", and the look hears what was replied. (#378)
- **A finding its own look calls answered is not shown.** A row the look says is already answered, was marked wrong before, or repeats another card is held, or folded into the card it repeats, instead of being shown with the opposite verdict under it. (#386)
- **A card does not bring back what the household turned down.** Each card is told what has been marked wrong about what it covers, with the reason given, and a finding or suggestion that matches one is dropped before it is filed. (#389)
- **No internals in the text a person reads.** A failed automation names the step it was on by what the step does, states read the way Home Assistant's own screens show them ("away", not "not_home"), and trace paths, MAC and IP addresses and protocol names are left out; "1 hours ago" is "1 hour ago". (#414)

## 3.8.15

### Added

- **The household's personality lives in brAIn.** Its name, its persona and how it has grown are kept in brAIn's own configuration and edited in ⚙ › Personality, where the growth is listed and Ask opens a conversation about it. The chat, the terminal and voice carry it when one is set, and Morph reads it from brAIn rather than keeping its own; a personality Morph kept before is read once and carried over. (#390)

### Changed

- **A finding card's reply box opens from Respond.** Respond is the first button in a card's answer row, and the box and Send appear only once it is pressed; Escape or a second press puts it away, and what was typed is kept. (#379)

## 3.8.14

### Added

- **Power Tools for what still needed a person or a raw WebSocket call.** Users: list them and change a user's group, and the last admin can never be disabled, deleted or demoted. Backups: list, create, and delete (previewed by default, filterable, never the last one). Statistics: adjust a sum, clear orphaned statistics and heal spikes, all previewed by default. An integration's own options and a group's members, through the integration's own options flow. Z-Wave failed-node removal and route rebuilds, energy settings, Home Assistant's own addresses, Thread networks, and categories made, changed, deleted and assigned. (#419)

### Fixed

- **`brain.remove_device_tracker_from_person` no longer answers HTTP 400.** A person can be named by entity, id or name, and a refusal names the field that was wrong. (#420)
- **The LLM API and the account-wide watchers are claimed once.** Every extra brAIn agent tried to register `brain_measurements` again and logged a warning each time; the claim is now taken before anything is awaited. (#417)

## 3.8.13

### Added

- **brAIn examines every part of Home Assistant by default, and says what it looked at.** After each checks pass, every area — networks, integrations, custom integrations, add-ons, host, backups, recorder, automations, dashboards, energy, people and presence, HACS, repairs, and devices — gets one line: checked and nothing wrong, how many findings, could not look and why, or not set up in this house. The lines are in `brain doctor`, the problem report and Diagnostics, and "did you look at X" can be asked of the decision log. (#418)
- **New checks for the areas nothing covered:** a repair left open for a week; an energy dashboard naming a statistic that does not exist or a rate sensor where a total belongs; a phone that has stopped reporting for a week; a person's GPS tracker that has not updated for a week; a custom integration nothing uses; an add-on stopped while an integration still depends on it; HACS updates waiting two weeks; Matter set up with no devices; a Bluetooth device heard only faintly. A house that backs up to the cloud with no local copy is no longer told it has never backed up. (#418)

## 3.8.12

### Added

- **A dehumidifier that stops while its room is still damp is reported.** brAIn learns the humidity at which each dehumidifier usually starts; when one is switched on, has drawn only standby power for three hours and its room is well above that level (a full tank, or switched off at its own panel), it says so, and the card clears when the machine runs again. (#396)
- **The 3D-printer chore clears itself when BRUH Bambu Studio sees the plate empty.** With that add-on installed, brAIn reads its plate reading and no longer says it cannot tell whether the print was taken off. (#395)
- **The morning brief can use each day's own wake time.** When weekdays as a group are too spread out, a day of the week whose mornings agree (one odd morning in five allowed) gets its own measured time. (#394)

### Fixed

- **A rule's report stops once nobody has marked it wrong for two weeks**, even when brAIn later rewrote its old answers. (#146)
- **A device unavailable for days is reported even when Home Assistant restarted in between.** brAIn reads from the recorder when the stretch of being unavailable began. (#404)
- **An automation that checks every minute and acts only while something is on is not reported as "its condition never passes".** (#407)
- **Room heat questions find a room by its area id or alias**, and the list of known rooms names each room once. (#410)
- **Automations brAIn writes use the current `triggers:` / `conditions:` / `actions:` keys** on Home Assistant 2024.10 and later, and the older keys on an older Home Assistant. Your own automations are left as you wrote them. (#421)

## 3.8.11

### Added

- **brAIn watches your Wi-Fi through UniFi.** A device UniFi says is connected while every one of its own entities has stopped answering for two hours is reported, grouped by access point; a device that drops off ten or more times in a week is reported; every UniFi tracker dropping together again and again is one card about the integration. Home Assistant restarting is never counted as a device dropping. (#403)
- **brAIn watches the Z-Wave and Zigbee meshes.** A Z-Wave battery device silent for more than three of its wake-up intervals (a day when the interval is unknown), a Z-Wave device with a very weak or slow link, a weak Zigbee router, and a Zigbee device not heard from for hours are reported, read from what the network itself last heard rather than what Home Assistant last changed, which a restart resets. Devices that are disabled or labelled not in use are left alone. (#415)
- **Integrations are audited.** An integration that has failed to set up for more than a day (never an ignored discovery or one you disabled), a low-battery warning from any integration, and an error repeated more than 100 times in a day in Home Assistant's log, named by the integration and device behind it, are reported. (#416)

## 3.8.10

### Fixed

- **A rate-limited credential renewal backs off instead of retrying all day.** When Anthropic answers a renewal with "too many requests", brAIn waits 15 minutes, then 30, then an hour and longer (never less than the server asks), keeps that wait across a restart, and says the renewal is rate limited and when it tries next rather than asking you to sign in again. Each sign-in is renewed at most once per pass. (#422, #318)
- **"Findings are still waiting for a look" says when the budget figure is brAIn's own estimate**, because your account's figures were not being reported. (#82)
- **The terminal keeps your full Claude sign-in.** Once the access token lapsed after a few hours, the terminal handed Claude Code the shared token that can only run Claude, so Remote Control refused and the sign-in never refreshed. A sign-in that can still renew itself is now left to renew; `ha login --status` reads "expired, refreshes itself on next use" and warns when the only usable login is the limited token. (#397)
- **Voice's room map no longer fails to save when two refreshes run at once.** Every writer uses its own scratch file. (#422)

## 3.8.9

### Added

- **A 3D printer's heater left hot while nothing prints is reported.** While the printer prints, its nozzle and bed are no longer compared with their usual range for the hour; once it has been idle or finished for 45 minutes with a heater still hot, brAIn says so. An answer given about the printing case does not silence this one. (#382, #380, #406)

### Fixed

- **A computer's processor or drive temperature is not judged against a usual range or called impossible**, including drives on integrations brAIn did not know and a stale record from an older nightly pass. (#383, #399)
- **A broken probe is not excused as the season.** Hours whose lowest or highest reading was impossible are left out of the nightly measurement, so a probe that swings to −150° is reported by the impossible-readings check rather than waved through as weather. (#384)
- **"Why didn't you tell me" gives the real reason.** A reading set aside as the season, as another check's, or as explained by something in the house is recorded as that, and "too many at once" only when that limit fired. (#385)
- **Heating and cooling equipment probes are not measured as rooms.** A probe on a coil, line, flue or exhaust, or one that jumps at the same hour every morning, is left out of the heat-loss model, so a room is measured from its air sensor or not at all. (#409)

## 3.8.8

### Added

- **A task can hand brAIn pictures.** A task in brAIn's task folder may name up to four pictures in `/config/.brain/task_images`; brAIn reads each one, checks that it is a JPEG, PNG, GIF or WebP, deletes it and gives it to the run as a picture. The run's tools stay what the task asked for, so a read-only task sees the picture without being able to open files. BRUH Bambu Studio's print failure detection uses this to show brAIn the camera.

## 3.8.7

### Added

- **Respond under every finding.** Each card in Insights › Needs you has a line to type a reply into. Tell brAIn how to fix it and brAIn plans that fix for you to Apply; say it is intentional and why, and brAIn ends the card, remembers the reason and stops raising it; or ask a question and brAIn answers on the card. When the reply ended the card, the toast offers Undo. (#376)

### Changed

- **Ask on an insight card starts a conversation with brAIn about it**, with the card as the first message. Changing what the card covers is **Edit** in its ⋯ menu. (#376)
- **brAIn's replies to a correction speak as brAIn** ("Got it — brAIn will stop flagging it until March"), not "I".

## 3.8.6

### Fixed

- **A 3D printer's nozzle and bed, and a computer's processor, are no longer reported as impossible temperatures.** brAIn now reads which integration provides a sensor and the name of the device it is on, not only the sensor's own name, so a printer bed at 65 °C, a nozzle at 220 °C or a processor at 85 °C is a hot thing working normally. A room thermometer at 99 °C is still reported, and a hot printer bed is kept in its usual range rather than thrown away. (#373)
- **BRUH Task Manager is not flagged for running with Protection mode off.** Its process view needs Protection mode off, and its own page says so before you turn it off, so brAIn no longer raises it as a problem. Every other add-on with Protection mode off now gets a finding of its own, so saying one is fine never hides another. (#377)

## 3.8.5

### Fixed

- **A house whose weekdays start at different times gets a wake time.** Each day of the week is measured on its own, so the morning brief stops falling back to 07:00 when Mondays and Thursdays keep different hours. (#338)
- **brAIn does not ask what the house already knows.** A guess whose answer is already a fact you stand behind, or that the registry settles (where a device is), is not asked. (#348)
- **A failed integration setup says why, for each one.** Integrations that failed for the same reason are grouped under it (cannot reach the device, sign-in rejected, the service answering with an error), each with the one action that fits, and the integration's own words beside it. (#353)
- **The overnight check names who still calls a missing device.** A finding about calls to an unavailable device lists the automations, scripts and scenes making them, with how many each, instead of "something you set up". (#352)
- **The overnight check blames the right source.** A log line from a library is traced to the integration that uses it, and a line naming an address to the device at that address; a dashboard or the browser is blamed only for lines they wrote. (#350)
- **Insight cards agree with the open findings about the same device.** A card no longer calls a device fine while a finding says it is not, and links the finding instead. (#354)
- **Insight cards compare numbers a person knows.** Comparisons are like with like, in everyday units, with the real value beside them. (#351)
- **A device a card names as offline is on the list too.** When a card says something has been unavailable for an hour or more and nothing filed it, a finding is filed with the card's own. (#339)

## 3.8.4

### Fixed

- **A headless browser left running after the session that started it has ended is closed.** A Chromium a terminal or chat session opened for a screenshot (or brAIn's own panel pictures) went on using several percent of CPU after its session ended. One with no parent left is ended once it is five minutes old, checked at start and every two minutes; a browser whose session is still running is never touched, and a launch that fails or is cancelled closes the browser it started. (#355)

## 3.8.3

### Fixed

- **A counter that resets every evening is not "far outside its usual range" at 2.** A reading that only takes whole numbers is measured in whole steps, so its normal spread is never a sliver of one. (#349)
- **An hour with only a few readings does not make everything look unusual.** When this hour's spread is far tighter than the hours either side of it, brAIn uses theirs before comparing. (#335)
- **An impossibly cold temperature is reported as a faulty sensor, not learned as normal.** A reading far below anything an ambient or equipment sensor can read (−150 °F beside a 54 °F outdoor reading) is filed once as likely faulty, kept out of the baselines, and no longer reported as merely unusual. Freezers and cold storage still read as low as they really go. (#337)
- **An automation that builds an entity id from parts is not reported as pointing at a missing entity.** Part of an id (one that starts or ends with "_") and the pattern of a regex in a template are no longer read as references; a whole missing id still is. (#336)
- **Dates on findings are in the house's own time.** "As of" and "since" no longer show tomorrow's date in the evening of a house west of UTC. (#334)
- **One missing entity shown on several dashboards is one finding** that names every dashboard, not a finding per dashboard. (#341)
- **Every finding says what to do.** The overnight log check could file a finding with an empty "what to do"; it now always gives one for the record's own source, and a test runs every check and fails on an empty one. (#342)
- **Log findings name the integration the way Home Assistant shows it**, and the device when it is known, instead of its internal name (bambu_lab, forecast_solar). The offline check's leftover-entity finding does the same. (#340)

## 3.8.2

### Added

- **brAIn designs a part and prints it, from the chat, the terminal and voice.** A new `bambu_design` tool starts a design in BRUH Bambu Studio from a description, changes one, says how it is going and prints it, through the Design tab's own conversation and print path. "Design a 4 cm wall hook and print it" ends with the part on the printer. It needs BRUH Bambu Studio 0.2.6. (#375)

### Changed

- **Voice may design and start a 3D print.** A voice assistant may now design a part, start a print of it or of a file, and pause or resume one. It still may not stop a print, slice, send G-code, open Bambu Studio or download a model from a link, and it prints at most 4 copies at once. (#375)
- **brAIn's Bambu tools appear only when BRUH Bambu Studio is installed.** On a house without it none of them are offered, so no conversation spends its time on a printer that is not there. (#375)

## 3.8.1

### Changed

- **brAIn prints on a Bambu printer without asking whether the plate is clear.** `bambu_print` tells brAIn that a printer that is not printing or paused is ready, matching BRUH Bambu Studio 0.2.4. (#371)

### Fixed

- **The ⋯ menu on Ask is never empty in the classic terminal.** Every item in it was hidden for the classic face, so ⋯ opened a blank box. It now offers New terminal window, and Your chats on a phone. (#366)

## 3.8.0

### Added

- **YOLO mode: brAIn with no restrictions at all.** ⚙ › Permissions › **YOLO mode** is off by default and asks once before it turns on. While it is on, brAIn may do anything, anywhere, without asking:
  - every channel is allowed by the action gate, before the protected list, the tripwire, house rules or a fix's contract are checked;
  - the MCP server stops refusing (protected entities, voice limits, events, cameras);
  - the shell guard stops refusing;
  - the terminal and the chat stop asking;
  - a fix plan is applied as soon as it is written, with nobody pressing Apply;
  - every Claude session is told never to wait for a person's approval.

  Turning it off brings every restriction back at once. Edits are still snapshotted, so `brain undo` still works.

### Changed

- **The development loop has no files a person must approve.** `needs_human_paths` is gone from `.claude/devloop.json`, the guard and the fix-from-house skill; the cloud fixer may change any file, and an issue it cannot fix is closed declined with the plan.

## 3.7.0

### Added

- **Every instruction brAIn gives Claude, in one place you can read and change.** ⚙ › **Instructions** lists every prompt brAIn sends (the chat's identity, how cards are written, the first look and the investigation, the fix plan, the brief, the weekly report and the rest) and the files Claude reads (CLAUDE.md and your notes block in it, memory, Morph's AGENTS.md and LEARNED.md). Open one to read it in full, change it and **Save**: every later run of that kind is sent your version, and **Restore** puts brAIn's own back. A change that drops a placeholder brAIn fills in is refused with the placeholder named. **Ask** opens Claude Code on that instruction, so you can ask what it makes brAIn do or have Claude change it for you. Your versions live in `/config/.brain/instructions`, brAIn's own beside them in `builtin/`, and an edit made there in the terminal is picked up within a minute.
- **Right-click, or press and hold, anything in brAIn to ask about it.** A box asks what you want, and a Claude Code window opens quoting what you pressed. Claude is told to do it whether or not there is a button for it, and to say when it is something brAIn cannot do yet.

### Changed

- **Ask is Claude Code's own terminal.** The Ask tab opens the real interactive Claude Code by default, with your conversations listed beside it; a row opens that conversation in a new window and New starts a fresh one. Every window is told the same things the chat was, so it is one brAIn. Discussing a card opens a window whose first message is the card. You can switch back to the chat view under ⚙ › Permissions › Ask tab.
- **Development mode.** The devloop's Autopilot switch is now **Development mode** (⚙ › Developer, off by default). While it is on, brAIn works on itself: it looks over its own code and how it behaves in your house, files what it finds as issues without waiting for Send, and every Claude Code session here is told to report bugs it notices without being asked. CLAUDE.md says near the top whether it is on.

## 3.6.0

### Added

- **Talk to Claude from your phone, with Claude Code's own voice mode.** The classic terminal's phone toolbar has a **🎤 Talk** button next to ESC. Tap it, speak, and tap **■ Send**: your phone's microphone goes to Claude Code's built-in `/voice` dictation, and the transcription is Claude Code's own. Claude Code records the machine it runs on and the add-on has no microphone, so the button streams the phone's mic to the panel, and an `arecord` stand-in inside the add-on hands it to the CLI. The first press turns on voice mode in its tap setting (`/voice tap`) if it isn't on already. It needs Home Assistant over https (Nabu Casa, or your own certificate), microphone permission for Home Assistant (in the Companion app, the app's microphone permission), and a Claude account sign-in, because voice mode does not work with an API key.

## 3.5.0

### Changed

- **One brAIn, wherever you type to it.** "Let brAIn act without asking" used to reach only the chat and the terminal, so the same request got done in the chat and "I can't change anything here" one screen over. With it on, a reply typed under a notification on your phone, a reply under a card in Morph, and every task Morph or Design with brAIn hands over (Tell, Ask, the design chat) now have the chat's reach: every Home Assistant tool, shell commands and file edits, with no prompts. Turned off, they read only, as before. Runs nobody typed (cards, the overnight checks, the brief, an automation's `brain.run_task`) stay read-only either way, and protected entities, house rules and the tripwire still hold everywhere.

## 3.4.3

### Fixed

- **A Deep review runs on Opus when the account has no usage credits for Fable.** On a subscription without usage credits the CLI refuses Fable, and the press failed in two seconds having read nothing. brAIn now runs the same review on Opus and says so on the review. Any other failure is reported as before. (#466)
- **The problem report lists every failed run again.** With more than six different failed runs in a day, the list stopped with "brAIn could not work out what is wrong" instead of counting the rest in one row. (#466)

## 3.4.2

### Fixed

- **A washer, dryer or dishwasher drawing power is not reported as something unusual in the house.** A machine's own power and energy readings rise and fall with every cycle. The "unusual reading" and "steady decline" checks now leave them out when the sensor, its device or a status entity on that device says what the machine is. Such a plug is also ranked ahead of the cap, so its cycles get measured.
- **Findings speak plain English.** The fixed wording in the heat-loss, chore and baseline checks no longer uses British idioms. The heat-loss advice names the room and only the doors and windows brAIn knows are there, not a stock list.
- **A card's opening verdict has to match its own evidence.** A card no longer opens with "fine" when it has nothing new to read, or with "nothing needs action" over a rise of more than half that its own figures show. A scheduled card whose whole content is that nothing happened keeps the card that was there and says why it was held. The scheduler counts the card's age from that look, so the same run is not queued again a minute later.

## 3.4.1

### Fixed

- **A finding brAIn raised about a device going offline now leaves the list when the device comes back.** These findings were filed without saying which device they were about, so nothing could tie them to its recovery and they stayed open long after the device reported again. They now record their device, and the next check after it comes back clears the card. (#321)
- **Morph's dashboard suggestions can be answered Yes.** A suggestion that asked "should this change be made?" offered only Add to To Do, Snooze and Ignore. It is now a question card with Yes, No, Snooze and Doesn't apply; Yes asks Morph to make the change. Home Assistant's Repairs dialog and a phone notification offer the Yes too. (#323)

## 3.4.0

### Added

- **brAIn photographs every BRUH screen, not just its own.** The Screens stream now also takes pictures of BRUH Garden, BRUH Bambu Studio, BRUH Print, BRight and BRUH Minecraft's panels, of Morph's dashboard, and of the BRUH Print, Bambu and BRUH Garden Lovelace cards. The cards and the dashboard are drawn on your house's real data. Each add-on gets its own UI audit issue per release: the pictures at a phone's width (light and dark) and a laptop's, the measured layout faults, and a label for the directory its fix belongs in. No add-on needs a change.
- **The chat can look at a screen.** A new `screenshot_panel` tool photographs any screen of brAIn or another BRUH add-on, Morph's dashboard or a card, and hands the picture to Claude with the measured layout problems. Tell brAIn "the BRUH Garden table runs off my phone" and it looks before it answers or files the report. The *What do you want to fix?* run can use it too. Nothing is kept, and it works with the development loop switched off.

### Security

- **Taking a picture cannot change anything.** While another add-on's panel or a card is photographed, every request that is not a read is stopped in the browser, and no WebSocket may open. BRUH Garden's data route is let through only for a select, and BRUH Print's label preview because it only renders. The cards' preview page answers reads only and refuses every service call. The issue lists what was held back.
- **Text inside cards is redacted too.** Redaction, covering and the layout measures now reach inside every card's shadow DOM, where the Lovelace cards and Morph draw everything.

## 3.3.0

### Added

- **brAIn watches the other BRUH add-ons and reports their bugs.** A new development-loop stream, *Other BRUH add-ons* (on by default once the loop is on, hourly, costs nothing), reads BRUH Garden, BRUH Bambu Studio, BRUH Print, BRight, BRUH Minecraft and Morph from outside: an add-on that is stopped although set to start at boot, each distinct error in its log (a traceback is filed as its exception line, with the lines around it), and what Home Assistant logged about its integration. Each report names the add-on, carries its version, and is labelled for the directory its fix belongs in, so the cloud routine fixes it there. The add-ons themselves need no change.
- **Tell the chat to fix another add-on.** Two new tools: `bruh_addon_status` shows every BRUH add-on's version, state, log errors and integration errors; `report_bug` files what brAIn found (its diagnosis, the log lines, your words) as a report in your private repository, for brAIn or any BRUH add-on. brAIn restarts an add-on or fixes its options here when that is the fix, and never patches an add-on's code inside its container, because the next update would wipe it.
- ***What do you want to fix?* knows the add-ons.** A complaint about BRUH Garden or the label printer is filed for that add-on, not turned into one about brAIn.

### Fixed

- **A fix to another add-on is checked against that add-on's version.** The loop compared every "Fixed in …" with brAIn's own release, so a Morph fix read as installed the moment it was closed, whatever Morph was running. Each report now remembers which add-on it is about, and "Held", "Back again" and the "is it fixed here?" question all use that add-on's installed version.

## 3.2.1

### Changed

- **brAIn can print a model from a link.** `bambu_print` start takes `url` instead of a file: a Printables model page or a link to an .stl or .3mf is imported into `/share/bambu/imports` by BRUH Bambu Studio and printed, and a page with several files comes back for you to pick one. A model with no slicer settings in it (an STL, or a 3MF from Printables) is sliced with Bambu Studio's own profiles for the printer, and `slot`/`material` choose the AMS tray or the external spool. Downloading from a link is refused by voice, like starting a print.

## 3.2.0

### Added

- **brAIn runs your 3D printers.** With the new BRUH Bambu Studio add-on installed, four tools reach Bambu Lab printers through its `bruh_bambu` services: `bambu_status` (state, progress, time left, temperatures, AMS, and the files in `/share/bambu`), `bambu_print` (start, pause, resume, stop), `bambu_control` (speed, chamber light, nozzle and bed temperature, homing, G-code) and `bambu_slice`. A voice agent may check on a print, pause, resume, and change the speed, light and temperatures; starting or stopping a print, slicing and G-code are refused by voice, and unattended runs may only read.

## 3.1.0

### Added

- **The development loop asks you whether your own request was fixed.** Once the release that fixed a *What do you want to fix?* request (or something the chat said it could not do) is installed, one question appears on Today: *brAIn x.y.z was meant to fix this. Is it fixed here?* Yes confirms it on the report; No sends what you type back and reopens it. Asked once per fix, and nothing is written to memory either way.
- **A Judgement stream.** Off by default: where brAIn's own looks were wrong about this house from what you answered (a look that keeps raising what you mark Wrong, or passing over what turned out to matter), one report per thing, with the look's reasons and your typed notes, for as long as the record stays lopsided.
- **Fault reports carry their evidence.** A report about a failed run quotes the journal rows behind it and the trouble lines of the add-on's own log (errors, tracebacks), redacted and aliased, so a fix can be aimed at a line rather than a sentence.
- **A crash in the panel itself is a fault.** A route that failed used to answer an error and leave no trace anywhere brAIn reports; it is a journal row now, so it reaches ⚙ › Diagnostics, a problem report and the development loop like every other failure.

### Changed

- **The loop knows which release fixed what.** brAIn reads the fix's release off the comment a report was closed with and compares it with the release it runs. A problem still seen on an older release is never reported as the fix failing; once the fix is installed and the problem has stopped, the report says *Held*. ⚙ and the Scorecard say how many fixed reports are waiting for an update, and ⚙ says when the cloud last closed a report.
- **An automated pull request that changes code must change a test** (`devloop-guard`). Copy, layout and docs are exempt.

## 3.0.9

### Changed

- **The development loop files only what is new.** A report the cloud closed as not brAIn's, a duplicate or declined is never commented on or reopened again. A fixed report is reopened only when its problem went away and came back after the close, or has gone on for a day on a release installed after the close; an update on its own no longer reopens every closed report at once.
- **A newer scorecard closes the one it replaces**, so only the current release's scorecard stays open.
- **A live report carries its current numbers.** When a report is still happening, its description is rewritten with what the house sees now, not what it saw the day it was filed. (#82)
- **A rule people have stopped marking wrong is no longer reported as wrong.** The "marked wrong more often than right" problem is listed only while someone has marked the rule Wrong in the last two weeks. (#116, #146, #237)
- **Morph's reports are dated by when they happened.** A Morph problem republished from its two-week ledger is no longer reported as "Still happening" on every update. (#261–#264)

## 3.0.8

### Changed

- **Device findings say what stopped working, in household words.** brAIn's overnight check and its own investigations name the thing, say what stopped working in the house and give one step, without IP addresses or terms like RTSP, EOF, token or probe. An address left in a model-written finding is removed before it is stored. (#316)
- **Cards don't invent measures.** A card says what happened ("the light came on 13 times") instead of a made-up measure, and a threshold says whose it is ("your usual limit is 350 gal between cycles"). (#317)

## 3.0.7

### Fixed

- **"That's fine" is not a fact.** Answering a card wrong with a bare "that's fine", "ok" or "all good" still stops the rule that filed it, but no longer files the words themselves into memory or Knowledge. Notes about how Morph's or brAIn's own screens behave are no longer filed as facts about the house. Existing rows of both kinds are cleared once. (#306)
- **The morning brief leaves out lights labelled "always on".** Lights with an "always on" label in Home Assistant are not listed as left on overnight, and the brief says nothing about lights when none remain. (#287)
- **brAIn's look is told when a scene, script or automation made a change.** A light turned off by a scene arrives with "set by the scene …", so it is not mistaken for something unexpected. (#259)
- **The overnight check names only what it read.** A cause's suggested fix or title no longer names a sensor, device or integration from a different log line; such sentences are removed and the title names the cause's own subject. (#284, #285)

## 3.0.6

### Changed

- **Ask's filters take one row on a phone.** The kinds of conversation (Chats, Voice, Cards and the rest) are one strip you can swipe, with the chosen one in view, instead of three rows above your chats. (#307)
- **Needs you's waiting line is plain English.** "5 cards are waiting for brAIn's first look." no longer ends with a bracketed label. (#308)

## 3.0.5

### Fixed

- **An automation that builds switch names in a template is not "missing a switch".** A name made from a prefix plus a number or a loop variable is no longer read as a reference to one entity that does not exist. A finding brAIn's look has set aside no longer offers Fix. (#298)
- **A duct or coil probe is not a room thermometer.** Sensors named for supply air, return air, a coil, a duct, a plenum or an air handler are left out of the room heat model. (#299)
- **A browser error is not pinned on a phone.** The overnight check no longer files a dashboard script error under a device whose name happened to appear in the browser's details. When it does choose a device's entity, a location tracker is the last choice. Its suggested fixes never ask you to check something brAIn can read. (#297)
- **A sensor coming back after a restart is not news.** A change from unavailable to a steady state (a tamper sensor reporting its cover off, a door reporting closed) is no longer offered to brAIn's look as an event. A safety detector that comes back tripped still is. (#266)
- **A fix's side notes are checked before they become findings.** A note naming a device the house no longer has, or a note about the fix run itself ("I changed only the ids"), is no longer filed. (#265, #255)
- **Automation errors read in plain words, and one error is one finding.** Entity ids in the error are named, the fix no longer asks you to open the trace, and several automations failing with the same error are one finding that lists them. (#293, #280)
- **Every finding says what to do.** A finding an insight card files without a suggested fix gets the same plain next step its To Do item would have. (#302, #270)

## 3.0.4

### Changed

- **Insight cards that only say all is well say it once and sort to the bottom.** A card whose answer is "nothing needs you" is one short sentence with no chart, and cards that need something come first on Insights. (#292)
- **Card writing is plainer.** The title's number appears in the summary inside a comparison and a reason, not repeated on its own. Cards use no units a reader would have to look up (degree-hours, "2.4x"), and compare part of a day with the same hours of other days. Cards no longer use brAIn's own working words ("the tool's cap", "baseline", "this hour of the week"), and they say "more", "again" or "still" only next to the earlier figure. A card that calls a reading unusual names the cause it checked, or says it found none and what to do next. (#304, #303, #277, #294)
- **One way to write dates, times and units.** Cards follow the house's own clock (24-hour or 12-hour) and write dates, durations and temperatures one way. (#278)
- **Cards and findings tell one story.** A card never calls a device, door or automation fine while an open finding about it says otherwise; it mentions the finding. A figure from a sensor a finding calls offline or unreliable is marked as doubtful. Each card is shown the other cards' headlines, so two cards do not cover the same thing. (#301)
- **A card checks the sensor before blaming the house.** Before describing a missing or odd event, a card checks whether the sensor itself was offline or on a dead battery, and a card whose conclusion is "fine" files no finding. (#267)

## 3.0.3

### Fixed

- **An answer about one part of a device covers the device.** Answering a battery, frozen-reading or offline card about a device as wrong ("the battery is dead and I won't replace it", "not in use") now stands those checks down for the device's other sensors too. A smoke, leak or other safety sensor on the same device is never covered. A reading that stopped beside a battery at or near empty is left to the battery card rather than filed twice. (#146, #253)
- **A 0% battery on a device that is clearly plugged in is not a dead battery.** When the same device has a power or energy reading that moved in the last day, brAIn files nothing. When it does file a 0% card, the suggested fix now mentions disabling the battery entity on a mains-powered device. (#254)
- **"That's fine" on a card about several things sticks to each of them.** Unassigned devices, unused helpers, leftover devices, hardware-style names and locks exposed to a cloud voice assistant were one card each. Answering one as wrong silenced the card for good, including for new items later. Now the answer is recorded for every item it listed, and a later card names only the new ones. (#276, #290, #291)
- **brAIn's look is only handed readings the baseline check would file.** Out-of-range readings went to brAIn's look with none of the check's filters, so sensors the owner had called normal, phone pressure readings, resistance readings and HVAC coil sensors came back as cases, under their raw ids. They now go through the same filters and corrections, under their friendly names. (#300)

## 3.0.2

### Fixed

- **A usage limit is not a sign-out.** When the periodic sign-in check met the account's usage limit, brAIn recorded the sign-in as failed, so health said "Claude is not signed in" and asked for a sign-in that was working. A usage-limit answer now keeps the sign-in verdict and is recorded as a limit. (#248, #250)
- **A question the account refused is not a failed one.** When curiosity's one question a day was refused for a usage limit, it counted as "an asking that ended without an answer" and used up the day's question. It now goes back to how it was and can be asked again. (#249)
- **An answer from Home Assistant that arrives after its finding has gone is not a fault.** It is an ordinary race (an app still holding an old list), so it is logged and counted in diagnostics but no longer opens the problems list. (#274)

## 3.0.1

### Fixed

- **Cases reach Morph with a room.** A case whose subject has no area takes the area most of its evidence is in; ten of twelve cases on a real house went with none.
- **Morph is not offered Snooze.** Its cards carry Fix, Dismiss and To Do; "remind me later" is a reply's words.
- **To Do reads as errands.** A fix that only says what is wrong becomes *Look at <thing>: <what is wrong>*; an "it" after such a sentence is not read as the device; a name that already starts with "the" is not doubled; "e.g." no longer cuts a sentence off; and an item filed under a finding's claim before To Do sentences existed is reworded on read (a person's own items never are).

## 3.0.0

The brAIn half of Morph 1.0. brAIn is the house's mind and Morph, the dashboard, is its face: Morph keeps no list of its own and no measurements of its own, and everything a person does there comes back to brAIn through the same endings as Today, a phone or a Repairs dialog. brAIn's panel port stays unpublished, so the whole wire is files on the shared volume, under `/config/.brain/morph/` and the existing request queue. Morph 1.0 needs brAIn 3.0.

### Added

- **`feed.json`** — brAIn's measurements for Morph's salience engine: what each sensor usually reads at this hour of the week and the next (median, spread, samples), how much of this hour each door is usually open, when the house wakes and settles, the habits people keep by hand, who lives here, and which hour-of-week bucket it is now. Rewritten at startup, at the top of every local hour, and after a nightly build moves a store it reads. A store brAIn could not read is left out rather than written as empty.
- **`cases.json`** — the one list, as Morph draws it: every open case (findings, questions, suggestions) with its claim, what brAIn wants from you (`ask`), its To Do sentence, its conversation, the presses Morph can carry back, plus To Do itself and how Morph's own suggestions ended (`ended_morph`). Rewritten within a second of any change to the stores it reads, and at least once a minute.
- **A finding is a conversation.** An answer typed under a card in Morph reaches the request queue as `{"kind": "morph", "action": "reply", ...}` and is read by the interpreter on the new `morph` surface: "yes" is the card's own first answer (a fix is planned with any instruction that came with the yes, never applied without Apply), "no, it's mains powered" is Ignore with that reason, "later" a snooze, "done" Done, and a question back is answered by a read-only run. Your words and brAIn's answer are kept on the card as its thread (12 turns). A reply brAIn cannot read is answered with a question, never guessed at.
- Morph's presses — Dismiss, To Do, Snooze, Fix, Apply, Undo and Doesn't apply — reach the same code as the panel's buttons, and a To Do item can be snoozed for a number of days.
- Morph's own suggestions about its dashboard are filed as cases (`source: morph`), muted by *Stop raising these* like any producer, and withdrawn by Morph when they no longer apply. brAIn does nothing to the dashboard itself; Morph reads the answer and makes the change.
- **Morph's Ask line**: a sentence typed there is answered by the interpreter within a second or two — a rule is drafted and offered, a fact remembered, a why explained — and a change to the dashboard or to Morph itself is handed back for Morph's own Tell. The interpreter never guesses between a house change ("make the kitchen warmer") and a dashboard change ("make the kitchen warmer-looking").
- **Conversation tasks**: Morph can run a conversation through brAIn's task folder as brAIn's chat would (`kind: conversation`), on the chat's channel, resuming the same session turn to turn. It is not labelled as an automation, so it is in brAIn's Ask tab as your own conversation and can be carried on there.
- Every finding carries a **To Do sentence** (`todo_text`): what needs doing, naming the thing ("Replace the battery in the hallway motion sensor."). House checks write it from their own fix; an investigation writes it in its own words; otherwise it is worked out from the fix. Moving a finding onto To Do uses it.
- `write_morph_request` in the integration, which checks and drops Morph's requests on the queue.

### Changed

- A To Do item reads as the errand rather than the report, and the report rides beside it; the memory line written when it is done is still about the report.
- The diagnostics bundle reports the Morph wire (replies, presses, asks, when each file was last written), and a stopped Morph loop is a health problem naming itself.

## 2.18.34

### Added

- `bright_show` can import an edited BRight show file (`action: import`), which is what makes an edit to a file in `/config/.bright/shows` the show that plays. Not on the voice level.
- BRUH Print's status tells brAIn which stock a text label prints on and whether each template's stock is loaded.

### Changed

- The chat and the terminal do what they are asked: they edit the automation, script, scene or dashboard directly and say what changed, where they used to route every automation through brAIn's replay. The replay (`brain.intent`) is still offered for a new standing rule when seeing how it would have behaved helps. The generated `/config/CLAUDE.md` opens with how to work in this house, says the same, names the BRUH Minecraft, Print and BRight tools, and takes an 8 KB memory excerpt (the chat already brings in the facts about each message).
- With *Let brAIn act without asking* on, a discussion about a card acts like the chat: it makes the change you ask for instead of pointing you at a plan. With the switch off it still asks before changing Home Assistant.
- A voice turn is one prompt in one place (`brain_voice_context.py`), runs with no setting sources or MCP servers but brAIn's own, files what it learns with `remember_fact` during the turn (the second reflection pass after it is gone), and loads the tools a voice turn acts with up front.
- The action gate judges a change Morph asked for by the person's own words, which Morph now sends beside its prompt, and no longer asks about searching or listing Minecraft add-ons.
- The Gaps and Ideas streams of *Help develop brAIn* are asked with a rewritten prompt that says what a good report is, with examples, and the Design review is told why it must not file anything already reported again.
- Every issue a Claude run files (Gaps, Ideas, Design review, *What do you want to fix?*) says what "fixed" looks like and the run's estimate of how much it touches; the run's answer must have both.
- The next Gaps, Ideas and Design review run is shown the reports the developer closed as declined, not brAIn's problem or a duplicate, with the first line of why. The Gaps run also gets the reasons you typed when you marked a finding Wrong.
- brAIn's first look at new signals carries three short worked examples (ignore, watch, investigate), each with a reason that answers what the row claims, and no longer shows the model its internal priority score.
- An investigation is told how to set aside or rewrite a card only when it is looking at one, with an example of each; the open cards it is shown name the device each is about; a camera offer comes before how to answer; and a second opinion is told plainly that making no claim is a valid answer.
- Twenty-eight of brAIn's prompts are assembled from one shared kit: every one a person reads carries the same rules on names, local time, invented numbers and privacy, every one that reads house, calendar or typed text treats it as data, and each has a worked example of a good answer. Prompts that answer through a schema no longer write their JSON shape out a second time; the guidance for each field lives in the schema.
- A phone reply speaks of brAIn in the third person, opens with what it just read, fences what was typed so a reply cannot pose as instructions, and runs as the lighter `explain` job.
- The Timeline's "what this adds up to" paragraph is written from the episodes alone, without Home Assistant tools it was never told about.
- Ideas and onboarding share one definition of a card worth having; the unused one-off automation prompt is gone.
- Tool descriptions: `call_service` is shorter, `get_baseline` points at `what_is_normal`, history and statistics point at each other, `reload_config` lists its targets, and `minecraft_teleport` says to recall (or ask once and remember) which Minecraft name is "me". `offer_resolutions` is listed only in the chat, where its buttons appear.

### Security

- A Minecraft server's replies, Modrinth's add-on descriptions and a music file's own tags reach a run marked as text from outside, so an instruction inside one is read as data.

### Fixed

- A *Help develop brAIn* run whose answer could not be read used to look like a run that found nothing. It is logged and counted per stream in the loop's status.
- Times on an insight card are the house's own clock. Home Assistant sends history in UTC and the card's data cut the time zone off, so every time on a card was off by your UTC offset and every "today" was a UTC day. brAIn's history and statistics tools now answer in local time too.
- `brain ask` runs with the read-only tools insight cards use. It went through the settings that pre-approve shell commands and file edits, so a question could change the house.
- The memory a study session or `brain ask` is handed is cut at the end of a line, never mid-fact.
- Other Home Assistant assistants are told brAIn's measurement tools by the names they are registered under (`brain_what_is_normal`, `brain_explain_change`, `brain_recall`).
- The `call_service` tool no longer says shell commands and YAML edits around a protected entity "are not checked"; they are refused too.
- Asking for a Minecraft player while the server is down now says the server is down, rather than that the player is offline.

## 2.18.33

### Changed

- An insight card's summary now opens with one plain verdict: it is fine, it needs action, or here is the one thing to do. The number that shows it comes next, read against this house's own normal. (reports #230)
- Once brAIn has looked at a house check's finding and concluded, the card shows that conclusion instead of the rule's generic "go and check it" sentence, and a suggested fix is one action in one sentence. (reports #231)
- A card that covers a device with an open finding takes that finding's conclusion as its own, or says in one clause why what it read disagrees. (reports #233)

### Fixed

- Template code (`{{ … }}`, `{% … %}`) no longer appears in a finding's detail or fix; a quoted time is kept, anything else reads "a template". A failed integration is named by its title, and a helper by what it is, rather than by an integration's code name. (reports #232)

## 2.18.32

### Changed

- When a house check you have mostly answered Wrong (at least two Wrongs, most of its answers, and the latest one) files again, brAIn's first look is told so and sets the row aside unless there is fresh evidence. Nothing is muted and safety, security and brAIn's own reports are never quieted. The scorecard row in ⚙ › Diagnostics says brAIn holds the rule back and that muting it stays your choice. (reports #224)
- A device with no entities that is a second entry for a device whose readings are on another entry (the same name, or a shared connection) is now named as that, and the card says deleting the empty one leaves the readings alone. (reports #229)

### Fixed

- A sensor whose readings moved with the season no longer files "outside its usual range" when today is in line with where its last week sat. brAIn keeps how far each reading's last week sat from its usual hour-by-hour pattern, measured nightly; until the first nightly pass after updating, it reports as before. (reports #225)

## 2.18.31

### Added

- The usage budget in ⚙ › Model & usage has a step past 100%: **No limit: run until Anthropic rate-limits**. With it chosen, brAIn's own usage estimate no longer stops automatic insights; they keep running until Anthropic itself refuses a run, then pause until the reset and say when they will be back (on the setting, in the usage popover and on the status line). Switching it off brings back the percentage you had. (reports #223)

### Changed

- Under the budget slider, a line now says what happens at the limit: automatic insights stop at that share of the session until it resets, and asking by hand always runs. (reports #223)

## 2.18.30

### Changed

- A failed run in ⚙ › Diagnostics and in a problem report now says what happened in plain words and whether to do anything. A voice request that ended "partial" reads as one that started changing something and broke off, so the device may or may not have changed; a crash or error quotes Claude's own last line where there is one. (reports #234, #226)
- A task that runs past its time limit now says so, names the limit and says what it started may be only partly done. It no longer blames a broken MCP connection or tells you to restart the add-on. The same applies to a voice request that times out. (reports #238)
- The scorecard row for brAIn's own reports (the house watcher and the safety lane) no longer calls them a rule or suggests "Ignore all like this", which those cards never offer. It says they cannot be muted and that a reason given with Ignore teaches brAIn. (reports #237)
- The Timeline no longer opens on a sentence about how it reads the logbook. (reports #245)

### Fixed

- A refused one-off automation or scene design is no longer reported as a problem: both are already shown where you asked for them, with the reason. When brAIn will not suggest a change to an automation you keep undoing, the row now names each automation and why. (reports #235)
- The diagnostics now list which background processes this configuration expects, so a reader no longer takes the classic voice listener being off on a fast-mode install for voice being down. (reports #228)

## 2.18.29

### Fixed

- brAIn can change a Morph dashboard again when `protected_entities` is set. A dashboard names most of the house's entities, locks included, so the guard that refuses YAML naming a protected entity refused every rewrite of `/config/morph/dashboard.yaml`. Morph showed brAIn "Editing dashboard.yaml" and the dashboard never changed. A dashboard card acts on nothing until a person presses it, so that one file is no longer checked. Every other YAML file still is, including a file somewhere else that happens to be called `dashboard.yaml`.

## 2.18.28

### Fixed

- The overnight repair no longer reloads an integration whose sign-in was refused (an HTTP 401 or 403, "forbidden", "invalid credentials"). A reload re-sends the same credential, so it could never help; the row now says to sign the integration in again under Settings > Devices & services. Another failed integration that a reload can fix is no longer hidden behind the refused one.
- Every overnight repair (reloading an integration, pinging a Z-Wave node, starting an add-on) is now written to the action ledger, so the Timeline and `get_activity` show it as something brAIn did. Before, those changes had no recorded cause.
- `get_error_log` is readable when one integration floods the log. Colour codes are stripped, a repeated line is shown once with how many times it happened and when, and the 100-line window is filled after folding, so an error from before the flood is still there. Two new optional filters: `level` (the lowest level to show) and `match` (a logger or text to look for).
- The development loop's list of what a house has already reported is cut at a word, not mid-sentence, and keeps up to 400 characters of each report. Other prose it hands to a model is cut at a word too.

## 2.18.27

### Added

- A task brAIn runs for another add-on now reports what it is doing while it does it: one line per tool call (the file it reads, the entity it checks, the file it edits) in `/config/.brain/task_progress/<task id>.jsonl`, written by a hook that only runs for tasks. Morph 0.2.0 shows these steps in its Tell box, so you can see brAIn working instead of a spinner for several minutes.

## 2.18.26

### Added

- Every question brAIn asks you now has a **Doesn't apply** answer beside Yes and No (and on house-book questions, beside Send). It closes the question without recording an answer: nothing goes into memory, it does not count for or against the rule on the scorecard, and the same question is not asked again (a guess about the same thing waits a month). (reports #208)

### Changed

- In a conversation, a long tool input or result shortened for the screen is cut at a line or word and says so plainly — "display truncated: 1,240 of 3,000 characters shown here — Claude has the full text" — instead of a bare "… (truncated)". (reports #209)

## 2.18.25

### Changed

- Needs you on a phone: a card's answers fit one row. Check again and Dismiss move to the top of the card's ⋯ menu below 640px; the main answer, Snooze and Ignore stay on the card. An Urgent card has a coloured band down its edge as well as the word. (reports #205)
- Insights on a phone no longer leaves a blank gap under the "things need you" strip; the Suggested row says what Run does; Deep review's sign-in line has a Sign in button that opens Settings › Account. (reports #206)
- Memory › Knowledge with nothing learned yet shows only the teach box and one sentence about what brAIn remembers, not filters and Clean up over an empty list. (reports #207)
- The heat model lists rooms it could not measure under "Not measured" with the reason, instead of rows of dashes.

### Fixed

- Security findings filed at the lowest severity were shown as tidy-ups and folded away with unused helpers; a security or safety finding is now always a Problem and sorts straight after urgent ones. (reports #201)

## 2.18.24

### Added

- brAIn knows about Morph, the new dashboard add-on it designs. When Morph is installed, the terminal's and the chat's context say where it lives and that its own instructions (`/config/morph/AGENTS.md`) come first, so "change the dashboard" means Morph's.
- The development loop has a **Morph** stream: problems the Morph dashboard found in its own code (a card that failed to draw, sections that overlapped, a request it could not carry out) are filed in your private reports repository labelled `devloop:morph`, and the cloud routine fixes them in Morph's code. On by default once the loop is on, free, and only while Morph is installed with its *Report Morph's own problems* switch on.

## 2.18.23

### Changed

- brAIn speaks with one voice: insight cards and brAIn's own investigations write about brAIn as "brAIn", never "I", and nothing a person reads names brAIn's internal parts. "The Resident" is now "brAIn, watching the house", and the sentences that said what "the look" did now say what brAIn's check did. (reports #202)
- Each insight card makes sense on its own: it no longer refers to an earlier card or to a "mystery" it does not explain, and never opens with a bare one-word verdict. (reports #190)
- An insight card that reports something that could have done harm (a door or freezer left open, a device dropping off, a leak) ends with what brAIn checked about the consequence or one clear thing to do. (reports #191)

## 2.18.22

### Changed

- A question brAIn asks you about something it noticed is written with the day it meant ("on Thursday afternoon"), not "yesterday afternoon", so it still makes sense days later, and the card says when it was asked. (reports #197)

### Fixed

- The overnight check files a problem about one device under that device, so it can be ignored, linked and matched with other checks. (reports #198)
- The overnight check no longer tells you to edit "the template" behind an integration's own log warning when nothing you wrote refers to that entity; it names the integration instead. (reports #195)
- The overnight check keeps one problem per finding: evidence about a different device is no longer bundled into a finding about the first one. (reports #203)
- Finding text is never stored cut off mid-word: every length limit on a finding's title, detail, fix and the overnight check's causes now cuts at a word or sentence boundary with "…". (reports #193)
- An open finding no longer shows, right beside it, brAIn's own reason for not showing it ("already known, nothing new"), and a reason that names a different device than the row is not shown. (reports #192)
- The `get_activity` tool returns the rows it counted again, newest first and filtered by cause, instead of counts with an empty list. (reports #199)

## 2.18.21

### Changed

- The house rhythm finds a wake and settle time when most days agree and a few do not: the usual days are found where they cluster and the odd ones are left out, and such an answer says it is low confidence. A house whose mornings are genuinely scattered still gets none, and the bar for "every day agrees" is tighter than before. (reports #189)
- An unusual humidity or temperature reading no longer tells you to check whether the sensor "was running, off, or set differently". The advice names what in the same room drives the reading and the outdoor reading brAIn has. (reports #200)
- The heat model says why each room it did not measure was left out (too few night hours, a reading outside the room band, a fit with no leverage, and so on), and asking about such a room answers with that reason instead of "no measured room by that name". (reports #185)

### Fixed

- An automation that failed once and has since run cleanly no longer keeps a card saying it "failed the last time it ran": runs are ordered by when they finished, a later run clears the card, and one failure among clean runs is a warning rather than serious. (reports #188)
- A washer, dryer or dishwasher whose power meter is offline is no longer dropped as if it were not there: it keeps the profile measured before, and the appliance summary says how many machine meters are offline instead of "none of them named as a washer, dryer or dishwasher". (reports #187)
- A finding that is re-reported naming different things (a new integration joining "did not finish setting up") is looked at again instead of keeping a verdict about the old list. (reports #194)

## 2.18.20

### Changed

- The memory filing daemon backs off after a failed pass instead of retrying every five minutes: the wait doubles with each consecutive failure (5 min, 10, 20 … up to 2 hours) and resets after a success. A full memory document used to cost two whole-document model runs every five minutes until the cap was raised; a timeout or a signed-out account was retried all night the same way. Lock contention and a pass that gave way to your edit do not count as failures.

## 2.18.19

### Changed

- Findings written by brAIn's own looks read in the house's words: a device id the house has a name for becomes the name, a time given in UTC becomes local time, and the add-on's Supervisor slug becomes "brAIn". The looks are also told to describe automations in plain words and never to ask you to read a log brAIn can read itself. (reports #174, #175)
- A house-book question brAIn can answer itself is not asked: no "where is it?" for something already placed in a room, directly or through its device, and no "how do you…?" for something an automation already operates. A question a look finds the house already answers is set aside with the look's reason. (reports #175)
- Insight card titles name the device, door or room being measured, a number in the title means the same thing in the summary, and cards no longer talk about the recorder, retention or a comparison they could not make. (reports #176)
- An insight card about a device that already has an open finding is handed that finding's name, figures and time window, quotes them rather than working out different ones, and mentions the finding in one clause instead of retelling it. (reports #177)

## 2.18.18

### Changed

- Needs you no longer repeats the urgent card in a banner above it. With one urgent case leading the queue there is no banner; with several, the banner says how many and Show takes you to them. (reports #182)
- Timeline: when Home Assistant's logbook cannot be read, the filters are hidden and the message says in plain words what to check, with no file or check names. (reports #183)

## 2.18.17

### Fixed

- Three or more sensors of one kind moving the same way in one pass (humidity across three rooms on a dry day) are read as the weather, not as three faults, even when the total is under the check's limit. (reports #171)
- A room's humidity below its usual range is not reported while that room's own dehumidifier is running or ran in the last six hours: that is the machine doing its job. Damp air beside one is still reported. (reports #173)
- An entity that is unavailable after a restart (Home Assistant re-publishes it with a fresh timestamp and records nothing) is no longer read as the recorder missing rows, so it no longer stands the frozen-sensor check down or files a recorder finding. (reports #172)

## 2.18.16

### Changed

- The memory pass no longer spends a model run on facts it would only have deduplicated. Before a pass, the queue drops a fact whose words are already in memory.md and keeps only the newest copy of a fact queued twice; a batch left with nothing is filed away with no model run at all. Corrections and removal requests are never dropped, and a line that cannot be read is kept.

## 2.18.15

### Added

- A house-book question can be answered on its card: the card carries an answer box and Send on its face, and the answer goes into memory and into the house book, cited to you. (reports #166)
- With the development loop on, a card's ⋯ and a chat reply that says brAIn cannot do something offer **Report to brAIn**, which files it as a request for the loop. (reports #166)
- ⚙ › Developer › Reports: the status in words, status and kind filters, fixed, closed and archived rows off the default view, Archive per row and for everything shown, Send on ticked rows, the issue's link, and a line saying what was done about it. A fault the loop reports as no longer seen is archived on its own. (reports #167)

### Fixed

- What's new reads the release notes again: the Supervisor answers "Addon self does not exist" with a 200, so the notes are now asked for by the add-on's real slug and a 200 refusal is read as one. (reports #168)
- House-book questions are filed open at once rather than waiting for a look that never judged them. (reports #166)
- The switches under Help develop brAIn sit on their side again on a phone; a touch rule had given every input there a 44px height. (reports #167)

## 2.18.14

### Changed

- The panel's text is readable in both light and dark: the inactive tab labels, counts, badges, primary buttons, the ⚙ second lines, status-coloured text and the insight cards' muted text all meet a 4.5:1 contrast ratio, through new text colours kept apart from the fill colours. (reports #163)
- Every surface names a source the same way: a check by its title, a card by its title, a question you asked as "A question you asked" once its card is gone, and brAIn's own parts by what they do. No `check:`, `user-` or `custom-` id reaches Needs you, History, To Do or Diagnostics. (reports #164)
- An unusual reading says what it usually is ("28 °C now. It usually reads between 19 °C and 21 °C for this hour of the week") instead of a multiple of its normal variation. (reports #164)

### Fixed

- The chat list's ⋯ no longer sits over a conversation's title, and the contents of a closed Details or Schedule fold no longer take up space under the buttons beside them. (reports #163)
- The fact chips in Knowledge and the budget slider in ⚙ › Model & usage are full-size touch targets. (reports #163)

## 2.18.13

### Added

- A new safety check reports any smoke, gas, carbon monoxide or water-leak detector that is reading tripped right now, as a critical card that cannot be muted and is announced through quiet hours. Before, a detector already tripped when brAIn started, or that tripped while the panel was down, was reported only if brAIn's first look happened to act on it. (reports #149)

### Fixed

- The "unusual reading" and "drifting reading" checks no longer judge a machine brAIn already measures by its own on/off shape (a dehumidifier, a dryer) against its hourly average, which reported an ordinary morning run as thousands of times its normal variation. (reports #154)
- The overnight health check files each cause under the device it is about, so it can be folded with the device's other cards, corrected per device, and matched to your To Do list. (reports #152)
- A problem you have already added to To Do is no longer filed again as a new card when a check or the overnight check reports it in different words: the To Do row says it was seen again instead. Ticking the item off or deleting it lets brAIn raise it again. Safety cards are always filed. (reports #155)

## 2.18.12

### Added

- **What's new**: pressing the version under the logo opens brAIn's release notes inside the panel, newest first, marking the releases since the one you last read, and saying when some of them still need Home Assistant to restart. The notes come from the Supervisor, so nothing sends you to GitHub; if they cannot be loaded the dialog says why and links there instead. (reports #156)

### Changed

- ⚙ › Diagnostics lists faults in plain words: each row says what is not working and what to do, and the check ids, job names and exit codes sit under **Technical detail**. A rule with a "stop raising these?" question already waiting on Needs you gets one line pointing at it rather than a second telling. (reports #159)
- The rule scorecard names each rule (a check by its title, a card you made by its title, brAIn's own parts by what they do), says its record as "right 1 of 4, wrong 3" with a verdict (trusted, doubtful, muted), and puts Ignore or Restore on the row. The same count reads the same way on Diagnostics and in the queue's mute question. Ignore is now offered on any rule marked wrong more often than right after at least three answers. (reports #161, #160)

## 2.18.11

### Changed

- Insights › Needs you puts what is broken first, worst first, in a **Problems** group, and gathers questions, chores and suggestions, and tidy-ups into their own labelled groups, each with a count and folded until you open it. A serious fault no longer sits below a finished print or a rule suggestion. (reports #157)
- A card shows what brAIn's first look concluded only when it says something about the house. The stock "nothing finished looking at this one" sentence and lines about where the card is listed ("already in front of the homeowner") are gone; a card nothing has judged yet says **Unchecked**, and one line at the top of the queue says how many are waiting. The first look is also told to write its reason about the house, to you. (reports #158)

## 2.18.10

### Added

- **Screens**, a new stream in ⚙ › Developer › Help develop brAIn (off until you switch it on; weekly). brAIn opens its own panel in a browser on your box and photographs every main screen and three settings sections, on a phone in light and dark and on a laptop. It measures the layout faults a script can see (a page that scrolls sideways, something off the edge, a control too small to tap, a field iOS zooms into, text cut off, controls on top of each other, low contrast). It files them with the pictures as one issue per release in your private reports repository, so the development loop can see what the panel really looks like and fix it to a modern standard.

### Security

- Before each picture, brAIn rewrites every piece of text on the page, including inside chart frames and in fields:
  - your calendar events (title, description, location) are blacked out whole;
  - addresses, postcodes, emails, phone numbers, coordinates and zone names are blacked out;
  - passwords, tokens and anything key-shaped are blacked out;
  - names and rooms get the issue's aliases.

  Canvases, video, images that are not brAIn's own icons, and any frame it cannot get into are covered with a grey *not captured* box. If brAIn cannot read the house's calendars first, it takes no pictures. **View** on a waiting report shows the pictures exactly as they would be uploaded. The token needs **Contents: Read and write** on the reports repository for this stream only (see `DEVLOOP.md`).

### Changed

- The add-on image now includes Chromium and two font packages for this stream, which makes the download larger.

## 2.18.9

### Changed

- On a finding brAIn can change itself, the main button is **Fix** and opens a box already holding the card's suggested change: edit it or write your own instruction, and brAIn shows exactly what it will change for one Apply, with Undo. It was a bare **Plan** press that took no instruction. (reports #141)
- A report waiting in ⚙ › Developer › Help develop brAIn says what it is waiting on — today's limit of new issues (and when the next one can go), a failed send or a missing token — instead of "will be sent". (reports #142)
- A question brAIn asks you (Yes / No) wears a **Question** chip instead of Suggestion. (reports #143)
- Memory › Timeline puts the window length on the Earlier / Later row, and the label between them says "Now" or the dates you paged back to, rather than repeating the window. (reports #144)

## 2.18.8

### Changed

- A finding says what is wrong and what to do in the words the house uses: devices and automations by their names, a device named only by its hardware address counted rather than spelled out, and "remove them in Settings > Devices & services" rather than a `brain.*` service name. The ids are still on the card, under its evidence. Rows already on the list pick up the new wording on the next checks pass. (reports #135)

## 2.18.7

### Changed

- "N findings are still waiting for a look" now says why the looks did not judge them: how many of the first looks the account's usage limit refused or that failed in the last day, and what the look last reported. It used to point at a usage-limit row that is only shown once a tenth of the day's runs were refused. (reports #82)

### Fixed

- A voice command that did what was asked and then closed without saying anything more (the light went off) is answered with what it last said, or "Done.", instead of "some of it may already have happened", and is no longer counted as a failed voice run. A turn that really broke after acting still says so. (reports #137)

## 2.18.6

### Added

- A search box at the top of ⚙ Settings finds any setting by its words and opens it, highlighted. (reports #136)
- The version brAIn is running is under the logo on every pane; pressing it opens the changelog at that release, and it says when Home Assistant needs a restart to load it. (reports #138)

### Changed

- ⚙ Settings looks like one design: every switch sits in a grouped card with its name, one line under it and the switch beside them rather than across the page, one type scale and spacing scale throughout, and the content held to a readable width. Help develop brAIn's streams are cards, two across on a wide screen. (reports #139)

## 2.18.5

### Changed

- A finding names its room as a sentence of its own ("It is in the Kitchen."), leaves the room out when the device's name already says it, and says so when the name and the assigned room disagree. The room used to be stuck on after the full stop. (reports #134)

### Fixed

- "Unavailable" no longer files about a phone feature that is turned off in the companion app while the phone itself is still answering. A Wrong on one entity of a dead device now covers the whole device even after another of its entities takes the lead. A device that is off for the season is best answered with Wrong and how long it will be off. (reports #133)

## 2.18.4

### Added

- A card and an open finding about the same thing now point at each other: the card says "Also on Needs you" and the finding says which report it came from, each a link to the other. (reports #127)

### Changed

- Ask on a phone with no conversations yet opens on the message box, and its floating controls are named. (reports #131)
- History has one intro line per filter instead of two, and What happened shows no empty heading when there is nothing to say about the house right now. (reports #132)

### Fixed

- An insight card is as tall as what it shows: a page that draws nothing no longer leaves an empty box, and a card's buttons sit under its content rather than at the bottom of the row. (reports #129)
- Tapping a tab or button on a phone no longer opens a tooltip, and a control whose label already says it shows none. (reports #130)

## 2.18.3

### Changed

- An unusual reading's fix names a machine in the same room that can move it (for humidity, a dehumidifier, fan or climate entity) or a sensor of the same kind beside it, instead of the same sentence on every row. (reports #126)
- The room heat model says when its outdoor reference is a weather service's forecast value rather than a thermometer here, names a better outdoor sensor that is unavailable, and says how many rooms it measured of how many. (reports #120)

### Fixed

- A light group whose lights are all unavailable is no longer filed as a fault of its own beside each light; a group whose members are fine still is, and its fix names the members rather than "reload its integration". (reports #122)
- Fewer "unavailable for a day" cards about things that are fine: entities of an integration that did not set up (that is its own card), entities you hid, and a settings or diagnostic entity on a device that is still answering. One feature of a device that is answering is now a warning naming that feature, not a "check its power" card about the whole device. (reports #116)
- A battery's voltage is no longer reported as "frozen": a low DC voltage, one named for a battery, or one on a device that reports a battery level sits still by design. (reports #121)
- Outside data feeds (space weather, air quality, flight trackers, and anything labelled weather or forecast) are no longer compared against the house's hour-of-week normal. (reports #123)
- "Integration did not finish setting up" no longer pastes raw HTML from an error page: it says "HTTP 403" (or "an HTML error page") and names which integration each error belongs to. (reports #119)

## 2.18.2

### Changed

- When the usage endpoint has refused brAIn for more than a day, the usage popover and the morning brief say so in plain words and that the figure shown is brAIn's own estimate, never as a sign-in problem. The back-off still keeps trying, every few hours at most. (reports #124)

### Fixed

- A memory consolidation pass that fails now says why: the pass reads Claude's own verdict (it used to keep only an empty error stream and report "claude exited 1"), and it runs with no tools loaded, so a pass can no longer spend its single turn reaching for a tool it is not allowed. A retry after a refused flag never reuses a spent session id. (reports #117)

## 2.18.1

### Added

- **Run all tests** is the first thing in Diagnostics: one press runs every deep-check stage and shows "N of M passed", one row per stage with Passed, Failed or Skipped, the reason in words and when it ran. A stage that could not run yet is skipped with its reason, never counted as a failure. (reports #125)

### Changed

- ⚙ Settings is redesigned: one list of sections whose rows already say what you most often check (signed in, the model and this session's usage, whether brAIn asks before it acts, your notification sentence), every section one press away, and nothing inside a collapsible any more. On a wide screen the list sits beside the section; on a phone the list is the page and a row opens its section. Developer tools have their own section. (reports #115)

## 2.18.0

### Added

- New stream, **Design review**: one read-only Claude run reads what brAIn actually showed this house (the insight cards, the findings as worded, what a look concluded) and files what makes it feel repetitive, generic or developer-only.
- New switch, **Autopilot: let brAIn develop itself**: every stream on, nothing waiting for you to press Send, higher daily caps. Switching it off restores the switches you had.

### Changed

- The line under the box says which issue your last request became and what the cloud said when it closed it, instead of only "Last sent".
- The cloud half now treats the owner's quoted words as the spec, does a screenshot UX audit on every run rather than weekly, and records how long each run took so the loop can speed itself up.

### Fixed

- *What do you want to fix?* never loses a request: if the run that writes it up fails or answers nothing, your words are filed as you typed them. A request is never held back because an earlier report about the same screen was declined. The run is told your request is the issue, so it can no longer turn "rework the settings page" into "no tool can read the settings page". (reports #83, #95)

## 2.17.23

### Fixed

- Findings no longer wait hours for a first look on a house with a busy protected device: a filed row is never dropped from the look queue while a live signal can be, the rows that have waited longest go first, and a row already being investigated is no longer counted as waiting. (reports #82)

## 2.17.22

### Changed

- A card's earlier findings are shown to its next run, and one the fresh data no longer supports is taken off the list. It comes back if a later run reports it again. (reports #107)

### Fixed

- A finding's "brAIn checked" line no longer repeats the finding's own words when the look that wrote it reached no conclusion; it shows nothing there instead. (reports #100)
- A reason typed in the Repairs dialog that says why a report does not apply (for example "it's mains powered") is recorded as Not a problem with a rule for that device, never as "I've fixed it", so the check stops reporting it. (reports #110)

## 2.17.21

### Fixed

- Health no longer says everything is running while voice is down: a worker pool whose process is alive but whose main loop has stopped now reads `failed`, and the reason line no longer vouches for processes brAIn could not see. (reports #98)
- Health and the Status sensor now agree after an update: a pending Home Assistant restart makes health `degraded`, naming the restart, without writing a problem file for an ordinary update. (reports #98)
- "Assist healthy" now follows whether voice is really answering: the pool reports itself stalled when its loop stops, the heartbeat file is aged by its modification time, and on a classic-listener install the sensor reads the panel's roll-call instead of being unavailable. (reports #99)
- The brAIn to-do list in Home Assistant now matches the To Do section exactly: a snoozed chore is hidden in both until its snooze lapses. (reports #104)

## 2.17.20

### Fixed

- "Devices not in an area" no longer counts service devices (Backup, the Sun, online services) or brAIn's own conversation agents and system device, none of which belong in a room. (reports #96)
- A reading that moves in steps (a forecast resting at 1% that sometimes steps to 5%) no longer reports its usual step as hundreds of times its normal variation: its spread is now the size of the steps it takes. (reports #97)
- "Entities with no integration" no longer lists entities whose integration is still there, whether it is retrying setup or loaded with the device simply out of range, so it no longer suggests deleting them. (reports #103, #108)
- A Z-Wave node the controller has declared dead is now found by what Z-Wave JS registered rather than by its entity id, so a renamed or `_2` node is reported, and its frozen battery is no longer filed as a low battery as well. (reports #111)
- The house book no longer asks where something is when its room is already known. (reports #109)

## 2.17.19

### Fixed

- Voice: a worker that died at spawn is now counted as dead even when its exit status lands a few milliseconds after its output closed. Read in that gap, the pool took the dead worker for a live one and the fallback that switches token streaming off after repeated early deaths could miss them.

## 2.17.18

### Changed

- Help develop brAIn: the *Look at…* box is now **What do you want to fix?** Say it the way you would to a person ("the settings page is too crowded") and press **Send**. One read-only Claude run works out the real problem behind it and files one issue (two if you named two) with your words quoted, the underlying problem, and a *Done when* line to check the fix against. An issue about a screen is labelled `devloop:ux`, so the fixer screenshots that pane before and after fixing it.

### Fixed

- Development-loop reports no longer replace the words "device", "entity", "report" and "everything" with aliases when a house has an entity named that, so titles like "Binary sensor 269 check" read as "device check" again.

## 2.17.17

### Changed

- The Usage tracker sensor now shows its state in words in Home Assistant ("Waiting for sign-in to renew", "Usage endpoint rate-limited"…) instead of an internal code. The stored state is unchanged, so automations keep working, and the exact code is also in a new `code` attribute. (reports #86)
- brAIn's devices have distinct, consistent names: "brAIn Memory" and "brAIn Findings" are capitalised like the rest, and a conversation agent's device is now "<name> Agent", so the default agent no longer shares the name "brAIn" with the add-on. Entity ids and friendly names do not change. (reports #84)

## 2.17.16

### Changed

- The wake and bedtime measurement now has tests showing that a few odd days cannot stop it giving an answer. (reports #92)

### Fixed

- The "devices left in the registry with no entities" check no longer lists HomeKit Bridge devices, which never have entities of their own and break HomeKit if deleted. (reports #93)
- The "refers to entities that do not exist" check no longer reports a scene the same automation or script makes with `scene.create`, and no longer reads steps marked as disabled. (reports #91)
- A power sensor whose name says it is a fan, blower, booster, vent or duct (such as a dryer's vent booster fan) is no longer treated as the washer, dryer or dishwasher it is named after, so it no longer files "has finished and is still full". (reports #90)

## 2.17.15

### Changed

- Help develop brAIn: the Gaps, Ideas and Look at… runs are shown everything this house has already reported, and told not to report it again in new words. On the first house to use the loop, about one report in six was a rewording of one already filed.

### Fixed

- Help develop brAIn: reports no longer rewrite ordinary words. An entity named only in Home Assistant's own vocabulary ("Battery", "Power", "Energy", brAIn's own "brAIn") was being swapped for its alias everywhere the word appeared, so a sentence like "non-battery sensors" arrived as "non-Binary sensor 269 sensors". Names a household chose, rooms, people and every entity id are still replaced.

## 2.17.14

### Changed

- Help develop brAIn (the opt-in development loop): reports the developer closed as declined, not brAIn's or duplicate are no longer filed again, and a stream whose reports are mostly closed that way is slowed, with the reason and an Undo shown. Unmet requests are now reported as the thing brAIn said it could not do, once it has come up in two conversations, and never include what was typed. Every report says how often it happened and how many days, and the most frequent go first. Nothing changes while the loop is off.

## 2.17.13

### Fixed

- What you teach brAIn in the chat or the terminal is filed into memory again on a system where the sign-in hook could not read the conversation's credential. The add-on now runs that step itself with the credential every other run uses, instead of failing it as "not signed in". (reports #81)
- A finding sent back for a second look (a re-report with new detail, a rise in severity, or the one-time re-look at startup) is now looked at again, rather than being marked "nothing finished looking at this one" within a minute and never offered again. The "waiting for a look" count in diagnostics now measures time spent waiting, not time since the finding was first filed. (reports #82)

## 2.17.12

### Changed

- A problem you raised in a question and the same problem found by a house check are one finding instead of two. (reports #79)
- A fact about a moment ("in the last 12 hours", "right now", "today") now expires after two days instead of being kept for good. Ones already stored age out the same way. (reports #66)

### Fixed

- The missing-entity check no longer reads pieces of a template as entities: part of an id being built, a method on a loop variable, or a script field's example or default value. Real references inside a template are still checked. (reports #70, #75)
- The "skipped because already running" warning stays quiet for an automation set to `max_exceeded: silent`, which says those skips are intended. (reports #77)
- "Automations undoing each other" no longer reports a hand-over: one rule setting something another rule listens to is a chain, not a fight. (reports #76)
- A battery that has read 0% for its whole history (a mains-powered device reporting a placeholder level) is no longer reported as flat. A real battery that ran down is still reported. (reports #78)
- A Home Assistant restart or integration reload no longer makes recorded history look cut off, so the "history stops early" and "frozen sensor" checks agree. (reports #71)

## 2.17.11

### Added

- House › Reports has a Schedule list: each recurring card's cadence, last run, next run (or why it is waiting), and a switch to turn it off or on. (reports #47)

### Changed

- Memory › Knowledge names a fact's subject by its friendly name and room instead of its entity id (the id is in the tooltip), and marks a device Home Assistant no longer has as "removed". (reports #42)
- Facts show at most two of their subjects as links, with "+N" for the rest, and no longer repeat the subject you are browsing. (reports #43)
- ⚙ › Diagnostics says why a background job is off ("off — Assist is turned off") instead of showing true or false. A one-time ask now says it runs once, when what you described happens, and where its result goes. (reports #49, #46)

## 2.17.10

### Added

- When you keep marking a rule's findings Wrong, brAIn now asks once whether to stop raising them. Yes mutes the rule (Undo unmutes it). No is remembered, and you are asked again only if the Wrongs double. (reports #56, #60)
- The problems list now says when findings have been waiting for a look for more than two hours, and how many. (reports #62)

### Changed

- One problem reported by several insight cards is one finding. Copies already on your list are merged once, after the update. (reports #59)

### Fixed

- Findings that brAIn set aside are looked at again when a later report contradicts the reason they were set aside. Findings set aside before brAIn judged the claim itself, rather than one reading in it, get one fresh look after the update. (reports #54, #58)
- The unusual-readings check no longer goes quiet when the season turns. Sensors of one kind moving the same way together are set aside as the season, and the rest are still checked. (reports #63)

## 2.17.9

### Changed

- A failed run in the problems list now says which card or job it was and when it last failed. (reports #48)
- The record of why brAIn said nothing keeps one row per standing decision with a count, instead of a new row each pass. And when you said you had fixed something and the check still finds it two hours later, the finding comes back instead of being silently dropped every pass. (reports #51, #57)

### Fixed

- The unusual-readings and drifting-readings checks no longer spend their limit on readings that are not about the house: brAIn's own sensors, a printer's job figures, durations and timestamps, targets and setpoints, daily totals, and weather or sky figures. A real fault in the house is reported again instead of the check going quiet because those filled its quota. (reports #36)
- The morning brief no longer tells you to sign in again when the usage figures are only waiting (for example, while Anthropic is rate-limiting the usage endpoint). It still says so when a sign-in really failed. (reports #37, #61)
- The Open findings sensor in Home Assistant now shows the same number as the panel's badge: findings, questions and suggestions waiting on you. (reports #39, #51)
- Findings from a question you asked are filed under that card's title instead of "Custom", including ones already on your list. (reports #46)

## 2.17.8

### Changed

- A fact that says the same thing as one already there, or a newer reading of the same state ("back online" after "unavailable"), now replaces the older one instead of sitting beside it. Things you told brAIn, rules and calendar occasions are never replaced. (reports #45)
- A fact about one of brAIn's own problems no longer stays true for ever. It is marked with the version that filed it, stops counting once brAIn has been updated, and is offered for removal in Clean up. Existing facts are tidied once, the first time the updated add-on runs. (reports #52)

### Fixed

- What brAIn knows is filed against real things. A number ("69.98") or a file name ("automations.yaml") is no longer stored as a device, and a fact about a device that does not exist is filed about the house instead. (reports #40)
- One room is one room. A fact filed under a room's name, a nickname or a slightly different spelling now lands in that room instead of starting a second one beside it. (reports #41)
- Facts read as sentences. A fact cut off mid-word now ends on a whole word, and a long device or integration id inside one is replaced by that device's or integration's name. (reports #44)

## 2.17.7

### Added

- brAIn can now tell you a 3D print has finished and is waiting to be taken off, from the status the printer's own integration publishes, with no power sensor needed. The same works for a washing machine, dryer or dishwasher that publishes its own running and finished status. It speaks only when the status really went from running to finished (not a status that has said "finished" all along or since a restart), waits twenty minutes in case you are already there, stops after fourteen hours, and ticking it off is never undone by the status still saying "finished". (reports #31)

## 2.17.6

### Fixed

- Memory › Knowledge no longer draws an empty rounded bar between the heading and the box you teach brAIn in, and that box's hint now fits on a phone instead of being cut off. (reports #16)

## 2.17.5

### Changed

- Two different insight cards reporting the same thing about the same sensor now share one finding instead of filing it again and again; the finding already there picks up the newer details. House checks, safety and correction findings, and anything you settled are unaffected. (reports #27)
- brAIn's look and its investigation now judge what a finding actually claims against all the evidence it states. A finding that says two readings disagree (a sensor reading 0 on a day the air conditioning ran) is no longer set aside with a reason that only explains one of them, and the look now sees a finding's details rather than just its title. (reports #28)
- Insight cards are now told to check related sensors and any recorder gap before saying something has not happened for hours or days, and to report the disagreement instead of the silence. (reports #32)

### Fixed

- Findings no longer stay marked "nothing finished looking at this one" for good. When brAIn's first look gets to a finding after it has already been shown (because it had to wait, or the look before it failed), its answer now reaches the card instead of that sentence, without the finding disappearing from your list or notifying you again. Findings a rule filed are also no longer pushed out of the look by a busy house's stream of changes, and those changes can no longer use up the whole day's looks by mid-morning. (reports #24)

## 2.17.4

### Fixed

- "Automations undoing each other" no longer reports a rule you set off by pressing a wall button, a scene controller or a remote (or a room mode you picked yourself) as fighting another rule: that is you acting, so it is treated the way pressing the light itself is. And answering Ignore on one of these now stops that pair being reported again, whichever of the two rules the next card is filed under. (reports #21)
- "Sensors frozen on one value" no longer reports a sensor that says it is an estimate, a nominal or rated figure, or a fixed calculation: those publish one number by design. A real sensor stuck on one value is still reported. (reports #22)
- "Readings drifting for weeks" no longer reports drifts with an outside cause the house cannot control: the weather and the soil, a tariff or the grid's carbon intensity, a phone or anything somebody carries, or a weather or grid integration's figure. A freezer or a room drifting is still reported. (reports #8)

## 2.17.3

### Added

- The health status now notices when one kind of background run keeps being refused its sign-in while the rest of brAIn works, and says to press Sign in again, instead of reporting everything as fine. A single refused run is not reported. (reports #23)

### Fixed

- Learning from what you type in the chat and the terminal works again on houses that sign in through the panel: Claude Code does not hand its credential to the hooks it runs, so these passes were using an expired sign-in while everything else worked. They now use the same sign-in your chat or terminal is using. (reports #2)
- A run that was cut short because the add-on was stopping or restarting is now recorded as stopped rather than as a crash, and no longer counts as a failure. (reports #1)
- Pressing Stop on your own chat is no longer recorded as a failed run or drawn as a red error; the chat just says it stopped. A chat turn that genuinely fails is still reported. (reports #3)

## 2.17.2

### Changed

- The development loop's cloud fixer now works through every open report in each run, fixing related reports together in a few pull requests and closing each report with the reason. No change to how brAIn behaves on your house.

## 2.17.1

### Changed

- Housekeeping for the development loop: recorded the first UX audit. No change to how brAIn behaves.

## 2.17.0

### Help develop brAIn: your faults as issues in your own private repository (off by default)
- **A new, optional developer feature** in ⚙ › Diagnostics › Developer ›
  **Help develop brAIn**. With it on, brAIn files each problem on its fault list
  as an issue in a **private** GitHub repository you own, keeps using that issue
  for as long as the problem lasts, and comments on it when the problem stops,
  comes back, or survives an update.
- **Off for everyone, and nothing is expected of you.** Nothing runs or
  connects anywhere until you switch it on. See `DEVLOOP.md` for what it sends
  and what it never sends.
- **What leaves is aliased.** Entity ids, names and rooms are replaced with
  stable stand-ins (`light.light_07`, *Room 3*), and credentials are removed.
  The map back to real names stays on your box. brAIn refuses to send to a
  public repository.
- **Each new report waits for you** until you turn that off. **View** shows
  exactly what would be sent.
- **The token is kept out of backups** and is never shown again after you save
  it. A fine-grained token with *Issues: read and write* on that one repository
  is all it needs.
- **Eight streams, each with its own switch, schedule and Run.** Faults,
  a per-release scorecard of how right each check was, the checks you keep
  marking Wrong (with your reasons), requests the chat could not do, an
  outline of the house's shape (counts only), and three read-only Claude
  runs: gaps, ideas, and **Look at…**, which investigates whatever you type.
- **Daily caps** on new issues and on Claude runs. Both refuse rather than
  pile up, and scheduled runs also stop when automatic insights are paused
  or the budget is spent.
- **`brain devloop`** in the terminal: `status`, `run [stream]`,
  `look "<what>"`.
- **The cloud half ships with it.** A routine skill that fixes reported
  issues one pull request at a time and checks afterwards that each fix
  held, and a CI guard that refuses any automated pull request touching
  the safety-critical files or weakening a test. See `DEVLOOP.md`.

## 2.16.1

### "Let brAIn act without asking" stops the asking in a card's conversation too
- **A conversation opened from a card (Ask) follows the switch now.** With
  **Let brAIn act without asking** on, Claude runs whatever it needs to work the
  problem out (reads, shell commands, web lookups) without a permission card. Only
  changing Home Assistant (a service call or a file edit) still asks, or goes
  through the plan's **Apply**. Before, every action in those conversations showed
  a card whatever the switch said. With the switch off nothing changes: every
  action there asks first.
- **The action gate answers faster with the switch on.** It no longer reads the
  state of every entity an action reaches before saying yes, so a slow Home
  Assistant is much less likely to turn an allowed action into a question.

## 2.16.0

### brAIn works out what it can before it asks you
- **A finding brAIn thinks is worth a look is now looked into before it reaches
  you.** Before, a finding was shown to you first and investigated afterwards,
  if at all. Now it stays off your list while brAIn reads the history, the
  logbook and the device itself. Then one of three things happens:
  - it **rewrites the card** with what it found;
  - it **sets it aside** with its reason, if the problem has already cleared,
    was a passing blip, or is normal for that device (still in History › Set
    aside by brAIn if you disagree);
  - or, if the look could not run, **shows it to you exactly as before**.
  Safety alerts and urgent problems are still shown straight away.
- **"Might be something" findings are looked into too**, instead of being put in
  front of you as-is.
- **The investigation no longer asks you what it could read itself.** It
  doesn't tell you to "check" something its tools can check. And it asks a
  question only for things no sensor records, like what you meant or what you
  prefer.
- brAIn may now look into 16 findings a day on the default setting (it was 8),
  up to 3 per look. Your usage budget still applies.

### Tidy-up cards you can correct
- **Every row on a name-and-room tidy card has Change**, so you can say "no,
  call it this" or "no, it's in the garage" instead of only unticking it. What
  you type goes through the same checks as brAIn's own suggestion.
- A room row now says **which device** moves ("Onkyo Receiver: no room →
  Garage"), not just the two rooms.
- The same refusal listed twice is now one line, the title reads properly
  ("Put 1 thing in a room"), and Apply no longer starts greyed out after a new
  suggestion arrives.

### To Do
- **Your list is now called To Do**, and the button is **Add to To Do**.
- **Every To Do item has Delete**: it comes off the list and nothing is written
  to memory. If brAIn sees the problem again, it comes back.

### Memory clean-up
- **Knowledge › Clean up** has brAIn read its own memory and list what looks
  wrong, of no value, a mistake, said twice or out of date. Each line comes with
  the reason, and brAIn checks a line against your house before calling it
  wrong. Nothing is removed until you tick it and press Apply. Things you told
  brAIn yourself and the rules you set are never offered for removal.

## 2.15.2

### Dismiss in Home Assistant clears the card in brAIn too
- **The Dismiss button on a phone notification and "Dismiss" in Repairs now do
  what the panel's Dismiss does**: the card leaves brAIn's list and nothing is
  recorded — no memory line, no rule — so it comes back only if brAIn sees the
  problem again. Made for the transient ones, like a device that went offline
  for a minute. Before, they only closed the notification or hid the Repairs
  entry and left the card in brAIn.

## 2.15.1

### Dismiss and Check again are back on problem cards
- **Every problem card has Dismiss.** For a card that is old or no longer
  relevant: it leaves the list and nothing is recorded — no memory line, no
  rule — so brAIn learns nothing untrue from it, and the card comes back only if
  the problem is reported again. Undo on the toast restores it.
- **Check again is on the face of every card a house check raised**, not behind
  the ⋯. It runs that check now; if the problem has gone, so does the card.
- A problem's row is now **primary · Check again · Dismiss · Snooze · Ignore**.
  On a phone it wraps to two lines.

## 2.15.0

### Settings is a page
- **⚙ opens Settings as a page of its own**, not a small dialog. Its eight
  sections — Account, Usage & schedule, Permissions, Sources, Notifications,
  Memory, Diagnostics and Guide — sit on one segmented control like the
  Insights tab's (a picker on a narrow screen), one at a time, and it
  remembers the one you were on. Press ⚙ again to go back.

### Notifications in Home Assistant
- **Every finding notification has a Dismiss button.** It closes the
  notification and leaves the card on Needs you, untouched. It is always one
  of the first three buttons, so Android shows it; Snooze moves after it.
- **Repairs entries offer "Dismiss — keep it in brAIn's Needs you"**, which
  hides the entry under Repairs' own ignored list and tells brAIn nothing.

### Memory
- **Knowledge:** the room and device list beside the facts is its own
  scroller — its card fills its whole height, nothing spills out of it, and
  the search box and the first rooms stay in reach however far down you go.
- **Timeline filters are one system**, Knowledge's: search, a room, a cause
  and the window on one row, the kinds of thing as pills, and what is in
  force as tags with **Clear all**. Every count is taken under the other
  filters, so picking a room shows only the kinds and causes that room has,
  with their counts, and nothing offered would empty the list.
- **The house book documents the house.** It reads *How this house works*,
  in nine chapters (what runs on its own, lights and scenes, heating, locks
  and security, alarms, shutoffs, appliances, media and voice, worth
  knowing). **Add info** — at the top and on every chapter — opens a box:
  type what you want documented and brAIn writes it in, cited to you, or
  leave it blank and brAIn fills the book or that chapter in itself. Every
  line has **Edit** and **Delete**, and what you wrote or corrected is kept
  when the book is rewritten. Search, a room filter and chapter pills narrow
  it; chapters with nothing yet are listed under *Not written yet*. Sharing
  moved behind ⋯.

## 2.14.2

A pass over the whole panel from a screen-by-screen audit.

### Insights
- **Charts no longer sit behind a scrollbar inside the card.** A chart that
  set its page to full height reported the frame's own height back, so the
  frame never grew; the panel now measures what the chart drew.
- **The expanded card is as tall as its chart**, with a margin, instead of a
  short chart at the top of a mostly blank box.
- **New cards keep their labels readable on a phone** and give every series
  its own colour: the card rules now say that a viewBox shrinks its text and
  that a status colour is not a series colour.
- **Wide monitors get a third column** of cards (and more room for Ask)
  instead of a 1400px strip in the middle of the screen.

### Needs you and History
- Two cards side by side fill their row, with their buttons on the same line.
- A question that came out of a card you asked says **Your question** (or the
  card's name), not `user-1790086617`.
- Z-Wave and similar cards say the device's name, not "1: name".
- A shortened "Set aside" reason ends in an ellipsis rather than mid-word.

### Ask
- Steps read **Get all states**, **Load tools**, **Command** — not
  `mcp__home-assistant__get_all_states`. The raw name is in the tooltip.
- Card runs are listed by their card ("Septic Pump: Gallons per Cycle") or
  question, not "INSIGHT CATEGORY: …", and opening one shows the prompt
  folded under its first line.
- The conversation list sits beside the chat from 900px (was 1100px), and is
  wider on large screens.
- The card dialog's second button says **Ask in chat**, not a bare "Ask".

### Memory
- **Knowledge** lists a room once: "Irrigation, Irrigation" and "Laundry,
  laundry room" are each one room, holding every fact filed under either.
- **Timeline** names devices in its top line instead of entity ids, and on a
  phone its filters take three rows and the kinds one select, so events show
  on the first screen.
- **House book** has a heading like the other pages.

### Settings and the guide
- Camera and calendar switches are compact rows with a gap before the name.
- **Export** in Memory looks like the button beside it; **Advanced** and
  **Developer** show their disclosure arrow.
- The Claude Code version no longer repeats its own name.
- The header wraps instead of pushing ⚙ off the screen when several status
  chips show at once.
- The guide marks the page you are on clearly and uses a wider column.

## 2.14.1

### Ask
- **The conversation pills are back.** The list under Ask opens on your own
  chats as before, and a row of pills under its heading — **Chats**, **Voice**,
  **Automation**, **Cards**… each with its count — switches it to what brAIn ran
  by itself, one kind at a time. The kind you picked is remembered. They had
  been moved to ⚙ › Diagnostics › Runs, which was too far away to find; that
  block is gone, so there is one place to read them.

## 2.14.0

**Insights · Ask · Memory.** The three tabs are renamed and regrouped so the
panel opens on what brAIn has found, not on a to-do queue.

### Insights
- The panel opens on your **insight cards** ("Reports" is called Insights
  again). A line above them says how many things need you and takes you there.
- **Needs you** is what Today was: the queue and Your list.
- **History** is its own page now, with a sentence saying what it is for,
  counted filters, a search box, and **Restore** and a **Delete** bin on every
  row except snoozed ones, plus **Delete all shown**. Deleting clears the record
  only — your answer stands, so brAIn does not raise it again.

### Memory
- **Knowledge** (was What it knows) can be browsed by room and device, with a
  count beside each and devices grouped under their room. It also has counted
  kind filters, *Taught by* and sort pickers, removable filter tags, and a
  visible bin on every fact. Tap a fact's subject to see everything about it.
- **Timeline** (was What happened) can be searched by device and narrowed by
  room, kind of thing, cause and window (6 hours to 2 days).

### Look
- Pane headings, pill filters, list cards with hover states and proper empty
  states, in light and dark.

## 2.13.1

Security fixes from a code-scanning pass. Nothing you see changes.

### Security

- Error messages the panel sends back are built from the error's own text
  rather than the raw exception, so a traceback can never reach the page.
  The sentences are the same ones you saw before.
- The camera and case log lines strip newlines from values that came off
  the wire, so a value cannot forge a second log line.
- An entity id is checked inline before it is put into a Home Assistant
  URL.
- Two NaN checks use `math.isnan` instead of comparing a value to itself.
- Findings that are the design rather than a fault (a file the non-root
  `claude` user has to read) carry a CodeQL suppression comment with the
  reason.

## 2.13.0

**The panel, redesigned around three jobs: decide, ask, read.** Three tabs
(Today, Ask, House) and ⚙ replace eight, with one card, one set of button
words and one place for everything you have put away. Safety behaviour is
unchanged: permissions, protected entities, the action gate, Undo, the safety
lane and "What could go wrong" all work and read as before.

### Today

- **One screen for deciding.** A status line ("Watching · last look 9 min
  ago"), one queue of cards, Your list, and a History drawer. Findings,
  questions, suggestions, the name tidy-up and assessed updates are one kind
  of card.
- **One set of button words.** Plan or Apply, Add to list, Snooze, Ignore;
  Done, Recheck and Ask behind ⋯. Ignore asks why (optional) and can ignore
  everything like it.
- **History** holds Snoozed, Ignored, Done and Set aside by brAIn, one line
  each with Restore (or Undo), and repeats shown once with a count.
- A three-step setup card stands in for the queue until the first look ends.

### Ask

- Your conversations only; machine runs are in ⚙ › Diagnostics › Runs.
- A reply's tool calls fold into one "Worked through N steps" line; approval
  and question cards never fold.
- "Save as report" on an answer. Sending a message resumes a conversation.
- On a phone, Ask opens on the list, with a way back.

### House

- One control over Reports, What it knows, House book and What happened.
- Report cards show a headline and "Updated N ago", with Ask and ⋯.
- The house book is its own page; the "codes and passwords are left out"
  line is always shown.

### ⚙

- Eight named sections, no "?" bubbles. Usage, calendars, memory,
  measurements, the overnight check and run history moved here.
- The usage pill in the bar appears only past 80% or when paused.

### Phone

- The three tabs move to a bar along the bottom, and the header is one slim
  row: the logo, a status dot that opens the status line, and ⚙.
- Nothing scrolls sideways, and every button is a 44px target.

### Everywhere

- Visual tokens: four type sizes, sentence case, no coloured left bars,
  styled selects and toggles.
- Every count agrees: the badge, Home Assistant's sensors and the to-do list
  read one source. New `sensor.brain_status` and
  `binary_sensor.brain_needs_you`; `todo.brain` is your list only.

## 2.12.0

**Fixes from a walkthrough of brAIn on a real house: what was broken, what
was wrong with the data, and what was confusing.**

### Broken

- **The chat no longer shows background-task notices as messages you typed.**
  They are a collapsed "Background task finished" row, with the summary as
  formatted text. Old saved chats are re-read the same way.
- **Opening an old chat only shows it.** Claude starts when you send a
  message, and the chat stream no longer errors before a conversation exists.
- **Text is cut at a word or sentence, with "…".** Triage reasons, plan steps,
  the deep review and the house book no longer stop mid-word.
- **A finding still waiting for its first look is visible after 15 minutes**,
  and it counts as waiting on you, so "Nothing waiting on you" is never shown
  over a serious one.
- **A usage limit refusing most runs is said.** Diagnostics names how many runs
  your account's limit refused and when it resets. Scheduled cards now really
  wait while the limit is on, instead of being retried; a card you press is
  never held.
- **A restart pending after an update shows in Diagnostics**, and Repairs is
  the one place it is raised (the duplicate notification is gone).
- **Finding cards fit a phone.** Long entity ids wrap.
- **Activity agrees with the house now.** A row stops claiming a state the
  device has since left, Home Assistant restarts are shown, and changes around
  a restart say so.

### What brAIn got wrong about the data

- **History that stops early is not trusted.** When Home Assistant's history
  ends well before an entity's last change, brAIn files one "history is
  incomplete" finding instead of a row of "silent since…" and "frozen" ones.
- **An outage right after a Home Assistant restart says so.**
- **One problem, one finding.** A finding reworded by the model about the same
  entity is folded into the one already there, including one you marked Not a
  problem.
- **A battery reported in volts is not read as a percentage.**
- **A chore you marked done comes back if the problem is still there**, with
  "Came back" on it.
- **Cards treat days with no data as missing, not zero**, and can mention a
  question brAIn is still waiting on you for.
- **The first look knows what a device is used by.** It is told which
  automations and scripts use each device, so a plug that runs a fan is not
  called "no known load".
- **The morning brief respects labels** like "Always On" and uses your time
  format.
- **The house book files your answers as plain facts** and cites each fact once.
- **A card added to a dashboard says how old it is** once it is two days old,
  and is given a taller frame.
- **No more "signal 7"** in anything brAIn writes.

### Clearer

- **Every finding card has the same row:** Fix it · Add to list · Dismiss · Not
  a problem. Dismissed cards offer Bring it back and Not a problem. Fix it is
  not offered where the plan says brAIn would not make the change.
- **"You brought this back" says when**, with brAIn's earlier reason labelled
  as brAIn's.
- **Plainer words on screen**: no category ids as tags, check names instead of
  ids, shorter card footers, real icons in Help.
- **Times read "1:45 PM"**, with "yesterday" or the date when it is not today.
- **Counts agree.** A report you asked for is not counted as a problem, and the
  run count says it counts Claude runs.
- **An unused voice listener reads "not used (fast mode)"**, not as down. A
  notification is no longer held overnight during the day.
- **"Terminal tab" is now "Ask"** everywhere, and switching to the classic
  terminal says it is saved for next time.
- **Settings:** "How hard brAIn thinks" is greyed out when a fixed model is
  chosen; Cameras has its own section and leaves vacuum maps out; selects no
  longer cut their text off; no seconds on times; one scrollbar on a phone.
- **Home Assistant names:** the to-do list is "brAIn System To-do", Health is on
  the System device, and the devices are named apart. Existing installs keep
  their entity ids. "Waiting on you" counts only questions the panel shows.
- **Wide screens use the width:** Findings, Ideas and Proposals lay cards two
  abreast, and Proposals matches the other tabs.
- **Phones:** the sub-tabs wrap instead of scrolling, the status line folds to
  one line, and Help's contents are folded away above the guide.

## 2.11.1

**A session limit no longer reads as brAIn breaking, and the help in ⚙ can be read.**

### Changed

- **Capture for the corpus says what it is for.** It now opens by saying you do
  not need it to use brAIn: it saves card runs to help improve brAIn's own
  prompts, and is best left off.
- **A problem report says each thing once.** The same failure ten times is one
  line with a count, and a notification brAIn deliberately held until a later
  time is no longer listed as stuck.

### Fixed

- **The `?` help in Settings opens on top of the dialog.** It was opening behind
  it, where nothing could read it.
- **"Most Claude runs are failing" counts only failures.** A run that fell back
  still made its card, and a run your account's session limit refused is the
  account saying wait. Counting both is how one evening's limit kept brAIn
  "degraded" for a whole day.

## 2.11.0

**A leak, smoke or gas alarm reaches you whatever brAIn is doing, and the
Resident can correct its own first look.**

### Safety and the Resident

- **Leak, smoke, CO and gas alarms are sent the moment they trip.** brAIn files
  a critical card naming the sensor and the time and sends it straight away —
  through quiet hours, with reminders behind it — without waiting for any AI to
  look at it, and without needing a Claude sign-in, the automatic switch or any
  usage budget. Before, a leak reached your phone only if a model happened to
  answer exactly "act"; a paused add-on or a spent budget silenced it, and quiet
  hours held it until morning. With no notification service set, it lands in
  Home Assistant's own notifications instead.
- **A second leak is a second alert.** Each trip is its own card. Dismissing
  Tuesday's leak used to silence every later trip of the same sensor for good.
  A detector chattering on and off within five minutes is still one card.
- **When the sensor reports dry, the card says so and the reminders stop.** The
  card stays until you answer it — something still caused it — but your phone
  stops being told about a sensor that says it is over.
- **The deeper look corrects the first one.** When the Resident investigates a
  card that is already on your list, it now rewrites that card — a specific fix
  for this house instead of the rule's generic sentence — or holds it back with
  its reason, instead of filing a second card beside it. It sees the signal's
  own sentence, why it was sent to look, and the time of day.
- **A stronger second opinion can say "no".** When an investigation was unsure
  about something important and a stronger model looks again, that model is
  shown the first conclusion and can withdraw it. Before, it re-ran the same
  prompt blind and its "nothing here" was ignored.
- **Real evidence is no longer thrown away.** The guard that refuses invented
  readings now reads what the investigation actually looked at through its
  tools, not its closing paragraph — which either refused genuine cases or let
  anything through, depending on the Claude version.
- **The Resident's questions and suggestions can be answered.** "Yes", "No" and
  "Add to list" on a question or suggestion the Resident filed used to fail with
  "already answered". "Yes" now files what the card said it would teach, and a
  suggestion goes onto your To-do list. **Stop raising these** is no longer
  offered on the Resident's cards or on safety cards — it deleted every open
  Resident card, safety ones included, while muting nothing.
- **Watching means watching.** Something the Resident decided to keep an eye on
  comes back after it happens three more times, counted across days; it was
  effectively a fortnight's mute. A batch the model failed to answer no longer
  mutes everything in it.
- **The Resident's cards age out.** One nobody answers leaves the list after a
  week, a fortnight or a month depending on how much it matters. Safety cards
  never expire on their own.
- **A held row comes back when it gets worse.** A finding the first look held
  back (a battery at 30%) is looked at again when its severity rises (the same
  battery at 4%).
- **Smaller fixes.** The first look sees your local time and weekday, each row's
  severity, and why it decided to watch something before; "the small hours" now
  means your small hours rather than UTC's; investigations the budget cannot pay
  for wait in their own queue instead of being re-judged by a paid look every
  minute; a day's look allowance never holds back a tripped safety sensor; a
  flood of events never drops a safety trip; and investigations are handed the
  memory about every entity in their evidence, not just the first.

### Voice, tools and what brAIn may touch

- **A "Voice assistant" agent can no longer restart Home Assistant, shut down
  the host, or create an admin login.** The default voice level was scoped by
  the entities a request named, so a request that named none got straight
  through. That covered `homeassistant.restart`, `hassio.host_shutdown`,
  `update.install` and `brain.create_user` with `admin: true`, and Home
  Assistant accepted all of them because brAIn's token is an admin's. A misheard
  sentence, a guest or the TV could reach them. A voice-level agent now checks
  the service itself:
  - A request that names no entity is refused, unless it is a notification or
    one of the BRUH play services (Minecraft play actions, a label print, a
    BRight show).
  - A request that names entities may only use those entities' own services
    (`light.turn_on` on a light). The exceptions are the services built to work
    across domains: the `homeassistant.turn_on/off/toggle` meta-services,
    text-to-speech, Music Assistant playing on a speaker, and a scene applied
    inline.
  - `update.install` is refused even on an update entity.

  Agents set to "Whole house" or "Full admin" are unchanged.
- **New agents start with the administration services blocked.** The first
  agent, a discovered agent and any agent you add now begin with these services
  already ticked in **Blocked services**: restart and stop, host reboot and
  shutdown, `update.install`, `recorder.purge`, `shell_command.*`,
  `backup.create` and the `brain.*` registry tools. You can untick any of them.
  Opening blinds, unlocking and running scripts stay one click away in the list
  rather than ticked. Agents you already have are not changed.
- **A protected lock can't be unlocked through a scene any more.** `scene.apply`
  and `scene.create` take their entities in an `entities` map, and Home
  Assistant applies each entity's state there. That will unlock a lock or open a
  cover. brAIn's protected list, each agent's Blocked services and the voice
  exposure check all looked only at `entity_id` and `target`, so a protected
  lock named inside a scene passed all three. brAIn now reads every entity a
  request names, wherever it names it: scene maps, `snapshot_entities`,
  `group_members`, a speaker in `media_player_entity_id`, and a protected entity
  passed to a script as a variable.
- **Running a scene, script or automation now checks what is inside it.**
  `scene.turn_on`, `script.turn_on`, `automation.trigger`, and a script called
  by its own name (`script.unlock_door`) used to be checked as the scene or
  script and nothing more. brAIn now asks Home Assistant what each one
  references:
  - If any of those entities is on your protected list, the run is refused, on
    every agent.
  - On a "Voice assistant" agent, the run is also refused if any of them is not
    exposed to Assist.

  A script that only touches the hall light is not refused just because the
  protected front-door lock is in the same room.
- **Multi-day history questions get the whole window.** brAIn's history tool
  asked Home Assistant for "since 3 days ago" without saying "until now". Home
  Assistant then answers with a single day, so a three-day question was answered
  from the day that ended two days ago, labelled as the last three days. The
  query now runs to now.
- **"What just happened" reads the end of the logbook, not the start.** The
  logbook tool kept the first 50 entries of a window that Home Assistant lists
  oldest first. Those are the entries furthest from "just now". It now returns
  the newest 50, newest first, says how many it left out, and trims each entry
  to what changed, when, and what caused it.
- **Long statistics windows say when they are cut, and the numbers are
  rounded.** A month of hourly statistics was quietly cut to its last 200 rows.
  The tool now says so and suggests the daily view, and it rounds 17-digit means
  to three decimals.
- **brAIn can see why an automation did (or didn't) run, including since the
  last restart.** Automation traces were read from a file Home Assistant only
  writes when it shuts down, and they were looked up under the wrong name. So
  nothing since the last restart was visible, and automations made in the UI had
  no traces at all. Traces are now read live from Home Assistant: the recent
  runs, how many times a trigger fired but a condition stopped it, and one run
  step by step. Two new read-only tools sit alongside:
  - `get_automation_config` returns the definition of any automation or script:
    UI-made, YAML or package.
  - `search_related` gives what a script or scene touches, or what uses an
    entity: the same answer as Home Assistant's Related tab.

  Scheduled cards and investigations can now read an automation they are asked
  about.
  - Voice agents are no longer sent about 40 tools they would only be refused
    for: 43 tools in 27.7 KB instead of 84 in 52.5 KB.
  - Every tool result is sent without padding, a fifth to a third smaller.
  - The light, climate, cover and other control tools, plus scenes and scripts,
    are marked so Claude Code never defers them behind tool search. A voice
    command can act in its first turn instead of first spending one loading the
    tool.
  - The server now tells Claude which tool answers which question.
- **Voice turns start faster and cost less.**
- **A misleading tool was renamed.** `get_device_registry` returned a count of
  entities per domain, not devices. It is now `get_entity_counts`, and the old
  name still works.
- **Memory remembers who taught it.** Every fact brAIn was told through any of
  its faces was filed as taught by voice, with no link back to the conversation.
  Facts now record whether they came from voice, the chat or the terminal (once
  the launchers say which; see §4), plus the conversation they came from. A
  voice agent can no longer file a fact about an entity it isn't allowed to see.
- **Telling a brAIn voice assistant to undo an automation now counts as you
  overriding it.** "Turn the hall light back on" said through brAIn was filed as
  brAIn's own automated action. So it never counted as you overriding the motion
  rule, and after a couple of rounds brAIn could report that the rule and brAIn
  "keep undoing each other". Changes asked for through voice, the chat or the
  terminal are now filed as yours. They feed overrides, habits and curiosity,
  and they no longer produce that false conflict. Corrections you speak to Home
  Assistant's own Assist now count as overrides too.

### Checks and measurements

- **Automation traces are read from Home Assistant directly, so the trace checks
  can finally fire.** "Ran and errored", "never gets past its conditions" and
  "still running when it was triggered again" read a file Home Assistant writes
  only when it shuts down. They also looked runs up by the wrong key, so on a
  real house they never found one. brAIn now asks Home Assistant for the recent
  runs of every automation and script, keyed the way Home Assistant keys them.
  UI-made automations and ones in packages are included. If Home Assistant will
  not answer, the three checks say they could not look rather than reporting a
  clean house. "Never gets past its conditions" also waits until the
  automation's actions have not run for two weeks, so a night-only motion rule
  failing its conditions all day is no longer reported.
- **brAIn no longer suggests deleting your smoke alarm automation because it has
  not fired.** "Has not run in 30 days" was what a healthy smoke, leak, CO or
  gas response looks like, and that includes the emergency playbooks brAIn
  writes. The check now leaves those alone: any automation watching a smoke,
  gas, moisture, carbon monoxide or safety sensor, any alarm panel, and anything
  brAIn wrote itself.
- **Automations built in the new editor are understood.** Since Home Assistant
  2026.7 the automation editor writes triggers such as "When a light turns on"
  and "When a door opens", with the device under a target. brAIn could not
  replay these, so they had no "would have fired" numbers, could not be trialled
  for a week, and showed no evidence on condition suggestions. It now replays
  the common ones: lights, switches, fans, motion and occupancy, locks, doors,
  windows, covers, climate, media players and alarm panels. It also replays the
  matching conditions. A trigger aimed at a whole area, floor or label is still
  refused, with the reason. A kind brAIn does not know yet now says exactly
  that, instead of claiming the recorder does not keep it. The "unavailable
  trigger" check also sees these new triggers. One more fix: a "for 10 minutes"
  condition is no longer cut short when a light is merely dimmed.
- **A late night is measured as a late night.** If your household goes to bed
  after midnight, brAIn used to read it as waking at 00:40 and settling at
  22:00. The morning brief, the bedtime door check and the overnight repairs
  then ran at the wrong ends of the night. A day now runs from 04:00 to 04:00,
  so 00:40 is that night's bedtime. A voice command counts as somebody being up,
  just as a press of a switch does. Earlier rows recorded the old way are
  dropped once on the next read and are re-measured over the following nights.
- **Washers and dryers that run a few times a week are recognised.** A machine
  had to run for about twelve hours in ten days before brAIn could see its "on"
  level. Most washers and dryers fell short, so "the washing is done" never
  appeared for them. The on level is now read from the time the machine is
  actually running. On a house with many power sensors, washers, dryers and
  dishwashers are measured first, not whichever sorts first alphabetically. If
  some sensors are past the nightly limit, the Knowledge tab says how many.
- **The outdoor thermometer is chosen on evidence, and you can choose it
  yourself.** Every room's heat-loss figure is measured against one outdoor
  thermometer. brAIn used to take the first one alphabetically with an
  outdoor-sounding name. That could be a heat pump's coil sensor, an outdoor
  pool, or an "ambient" reading in the lounge. It now prefers:
  - a sensor in an outdoor area or no area;
  - a sensor from the same integration as your weather entity;
  - a sensor reading what your weather entity reads;
  - a sensor whose readings swing through the day the way outside air does.

  It never uses a sensor in an indoor room. The Knowledge tab's heating
  drill-down says which sensor it chose and why, and lets you pick another.
  Picking one re-measures straight away.
- **Your phone at 9% is not a battery to replace.** The low-battery check and
  the battery forecast no longer report batteries you charge rather than change.
  That covers phones and tablets from the companion app, robot vacuums and
  mowers, electric cars, home batteries, UPSs, and anything that reports when it
  is charging. Pressing "Not a problem" on a battery card now stops that battery
  being reported again.
- **Every sensor brAIn measures overnight is one it can use.** The nightly "what
  is normal here" pass reads at most 400 sensors. It used to spend those places
  alphabetically on energy totals and settings-page sensors, and could build a
  baseline for neither. On a big house that meant sensors later in the alphabet,
  such as upstairs thermometers and water flow, were never measured. Only
  sensors it can use now take a place. If the limit still cuts some, the
  Knowledge tab and Diagnostics say how many. Two smaller fixes are in the same
  check. "Far outside its usual range" no longer says "from 650 weeks of
  readings" when it means hourly readings. A reading must also move by an amount
  that matters in its own unit, such as 20 W rather than half a watt.

### Voice in the room, and services that say when they failed

- **Voice knows which room you are in, and who is talking.** A request from a
  satellite or a voice device now carries the room and floor it is in, so "turn
  off the lights" said to the kitchen satellite means the kitchen lights. A
  request from somebody signed in to Home Assistant carries their person, so a
  preference stated by voice ("I like the bedroom at 19") is remembered as
  theirs rather than everyone's. An automation's `extra_system_prompt`, and the
  question an `assist_satellite.start_conversation` announced before brAIn was
  asked, reach brAIn too — so your "yes" finally knows what it is a yes to. It
  rides as a short note in front of your words, never in place of them, and only
  when there is something to say.
- **A question keeps the satellite listening.** When brAIn's reply asks you
  something ("Which bedroom?"), Home Assistant is told to keep the microphone
  open for your answer, the same as its own agents do (Home Assistant 2025.4 and
  later). On older cores a follow-up now actually continues the conversation:
  the classic path returned no conversation id, so every turn started over.
- **A guest cannot borrow an administrator's agent.** Home Assistant lists every
  conversation agent to every user, so a wall tablet's login could pick the
  Full-admin agent and get a shell in `/config`. Somebody who is not a Home
  Assistant administrator talking to a Whole-house or Full-admin agent is now
  answered at the voice-assistant level, and the agent says so if they ask for
  more. Satellites and automations have no user and keep the agent's own level.
- **The powerful services need an administrator.** `brain.run_task` with `tools:
  house` or `full` (and with no `tools`, which is `full`), `brain.ask` beyond
  read-only, `brain.add_memory`, `brain.study`, `brain.intent` and
  `brain.answer_question` refuse a signed-in user who is not an administrator,
  the way BRUH Power Tools always did. Automations and scripts are unaffected.
  `brain.add_memory` also refuses to file under `correction`, `confirmed` or
  `person`, which brAIn keeps for your own answers. `brain.run_task` now accepts
  the `model` its own form always offered.
- **A task that failed says it failed.** An expired sign-in, a timeout or a run
  that produced nothing used to come back from `brain.run_task` as if Claude had
  said it, and `brain.ask` returned it as the answer with `data` empty — which
  an automation reading `answer.data` took as a real "no". Every one of those
  now raises an error carrying the reason, so it shows in the automation's
  trace, and `brain_task_complete` carries `status: failed` and the reason's
  code. When the reason is a sign-in, the message names the panel's **⚙ → Claude
  account → Sign in again** button instead of a terminal command.
- **Insight jobs read, pause, and never send a failure as a report.** A
  scheduled insight job ran with the shell and file editing it never needed; it
  now runs with read-only tools. On its schedule it pauses with **Automatic
  insights** and the usage budget like everything else brAIn runs unasked
  (`brain.run_insight` always runs), it reads what brAIn knows about the house
  the way the panel's own cards do rather than the first 2 KB of the memory
  document, and a run that fails shows as an error on the sensor beside the last
  good report — an expired login is no longer pushed to your phone as the
  morning briefing.
- **Answering a guess from Home Assistant closes it.** `brain.answer_question`
  used to write your answer to a file nothing read and file it as a fact, so a
  "no" became something brAIn "knew" and the guess stayed open everywhere. It
  now answers the guess yes or no exactly as the Findings tab's buttons do: a
  yes files it as known, a no closes it and keeps your reason as a correction.
  Start the answer with yes or no; the *Waiting on you* sensor lists the open
  guesses with their ids.
- **A voice command that already did something is not done twice.** If a voice
  turn reached a device and then the worker died, brAIn quietly re-ran the whole
  request — which is how a light got toggled twice. It now says it may have
  partly happened and asks you to check.
- **Voice turns are counted, and the usage figure follows them.** Every voice
  turn (fast and classic) and every automation task is now in brAIn's run
  journal, failures included, and the usage pill and sensors refresh after one
  instead of up to half an hour later. The pool's health report counts failed
  turns by kind.
- **Voice runs on the voice plan, and a resumed chat uses today's
  instructions.** An agent set to Default now runs on the plan's voice model and
  thinking depth, as the classic listener always did. A conversation resumed
  after a pause is answered under the current instructions and area map rather
  than the ones its first turn recorded. Both are sent only to a Claude Code
  that lists them.
- **Streamed answers are paragraphs.** "I'll check." and the answer that follows
  a tool call used to arrive glued together in Home Assistant's chat log ("I'll
  check.The lights are off."). Each message is its own paragraph now, and the
  chat log always ends on what was spoken.
- **Restarting Home Assistant does not replay your fixes, and Dismiss is not an
  ending.** After every restart `brain_change` fired again for every finding
  brAIn had already fixed. Dismissing a finding fired `brain_case_ended`,
  removed it from Repairs, and its return later fired as a brand-new finding.
  Neither happens now, and the Repairs page keeps the findings that have waited
  longest even on a busy house.

- **A read-only task cannot read your files.** `brain.run_task` and `brain.ask`
  with `tools: read_only` (and `house`) used to be able to open any file in
  `/config`, including `secrets.yaml`, because a task runs there with file reads
  pre-approved. Both narrow scopes now refuse file reads outright; `full` is
  unchanged.

### Memory, insights and what brAIn changes

- **Forgetting something now reaches everything brAIn reads.** Since 2.2 most of
  what brAIn writes (triage, the Resident, the morning brief, the weekly report,
  cards) has read memory from a facts store underneath `memory.md`. Nothing you
  did to correct memory reached that store. A `brain memory forget`, an edit to
  `memory.md`, clearing memory, the ✕ on a queued fact and Undo all left the
  fact being told to every run. They all reach it now. Each time memory is
  filed, brAIn checks the store against the document: a fact you deleted from
  `memory.md` is forgotten, a fact still waiting to be filed stays, and clearing
  memory forgets everything that was filed.
- **Facts about a room reach runs about that room, and the question you asked
  picks what is remembered.** Facts tagged with a room were never handed to any
  run, because nothing told memory which rooms a run was about. A card on the
  default search mode also only ever got the house-wide facts. brAIn now works
  out the rooms from the entities a run reads and passes them, the card's own
  domains and your question to memory. Facts that share words with the question
  come first. Facts about things the run did not name are capped at three per
  subject, so one chatty device cannot fill the space. Cards are also told they
  can look memory up themselves.
- **Undo and "Let brAIn raise it again" take back the rule a Wrong made.**
  Pressing Wrong on a house check teaches the check to stand down for that
  entity. Undo, and "Let brAIn raise it again", put the finding back but left
  the rule in place, so the check stayed silent. Both now remove the rule too.
  Two different checks marked Wrong on the same sensor are now two rules rather
  than one overwriting the other.
- **Wrong on a Resident card is remembered against the things it was about.** A
  correction on one of the Resident's own cards was filed as a house-wide note
  that a later look at the same device might never see. It is now a rule on that
  card's entities. The next time the Resident looks at them, it is shown that
  you dismissed it before and why.
- **Old device-health notes expire, and facts about removed devices go.** A note
  like "the hall sensor's battery was at 12%" is true for a few weeks, not
  forever. Notes of that kind now expire after thirty days. Facts about an
  entity your house no longer has stop being used at once and are removed after
  thirty days. If the entity comes back within that time, the facts come back
  with it.
- **A memory export now carries the facts store, including the rules your Wrong
  presses made.** Exporting memory and importing it on another install brought
  `memory.md` across but not the rules. So every check you had told "not here"
  started reporting again on the new install. The export now includes the facts
  store, and import merges it.
- **The same fact said two ways is stored once.** Two writers describing one
  thing in slightly different words used to create two facts, and both were told
  to every run. Near-duplicates are now merged when they arrive. Facts that
  differ by a "not" are kept apart.
- **Analysis cards stop re-announcing things you have already seen.** The record
  of what an insight run had already told you kept only the last 200 items.
  Older ones were forgotten and could be announced again as new. It now
  remembers far more and drops only what is very old.
- **brAIn no longer pays for a question it then throws away.** When brAIn
  wonders why you did something by hand, it spends a run working out a guess and
  adds it to your list of open questions. If that list was already full, the
  guess was dropped and the subject was marked done for good. That meant the
  money was spent and the question was never asked. brAIn now checks for room
  first and waits if there is none. A guess that was refused is kept and offered
  again, at no cost, as soon as a slot frees. A confirmed guess is filed with
  what it was about, so it reaches runs about that device.
- **"I've fixed it" no longer silences a problem forever.** Ending a finding as
  fixed, pressing "Got it" after brAIn fixed something, or finishing a to-do
  made from one, used to stop that finding from ever being raised again. Only
  Wrong is meant to do that. Now a fixed or accepted answer to a house check
  lapses once the check runs and no longer reports the problem. If it comes back
  later it is raised again, saying how long it stayed away. Any other fixed
  answer lapses after ninety days.
- **brAIn checks that its own fixes held.** Three minutes after brAIn makes a
  fix, it runs the check that found the problem again. If the problem is still
  there, the card comes back saying the fix did not hold, instead of sitting
  under "fixed".
- **Cards only refresh when what they read has changed.** In "refresh when
  something changed" mode, a card was regenerated about once a day whether or
  not anything had changed. It also partly triggered its own refresh. The check
  compared timestamps that move every night, and it included the card's own
  findings. It now compares what the card is actually told: the state of each
  measurement brAIn keeps, the facts it would be given, and the findings it
  reads, leaving out its own. The media and health cards are now included in
  this check, and two cards that no longer exist were removed from it.
- **Onboarding waits for real facts before recommending cards.** The recommend
  step treated the empty memory template as enough to go on. So it proposed
  cards before the home had been studied, and could not see what the study had
  just found because that was still waiting to be filed. It now waits for real
  fact lines, either in `memory.md` or waiting to be filed, and reads both when
  recommending.
- **The weekly report counts only the findings you can see.** "Still open" and
  "open in total" included findings that triage had deliberately held back from
  the Findings tab, so the report's numbers did not match the tab. They now do.
- **Milestone cards look like the rest, and what they learn is kept.** The cards
  on the Knowledge tab that appear when a measurement is ready were saved
  without the shared stylesheet, so their charts used none of the panel's
  colours. What the run learned about the house was also thrown away. Both are
  fixed.
- **Ideas you dismissed stay dismissed, even reworded.** An idea you dismissed
  was blocked only under its exact title, and the run writing new ideas was
  never told what you had already answered. So the same idea came back with
  different wording. The run is now shown what was accepted, dismissed (with
  your reason, if you gave one) and is still waiting.
- **Scene schedules are offered for rooms with more than one word in the name.**
  The "walk this room through its scenes each day" proposal was never offered
  for a room like Living Room or Master Bedroom. It is now.
- **A rule written from a sentence can restart its timer.** Rules brAIn drafted
  from a sentence were always written so that a second trigger was ignored while
  the first run was still going. That is wrong for "turn the light off ten
  minutes after the last motion", where a second motion should restart the ten
  minutes. The rule can now be written either way. Running several copies at
  once is still refused.
- **A one-off that you accept always switches itself off, and Remove leaves
  nothing behind.** A one-off rule switches itself off after firing. It did that
  by guessing its own entity name. On a house that already had an automation
  with that name, the guess pointed at the other one, so the one-off kept firing
  for ever. It now switches off whatever entity it is. Accepting a rule now
  checks the entity Home Assistant actually registered. Removing a one-off, or
  undoing an accept, now also removes its registry entry, so no "unavailable"
  automation is left behind.
- **Overnight repairs stop on a fault that keeps coming back.** With
  self-healing on, an add-on that stopped every evening, or an integration that
  failed to start every day, was put right at 3am every night for ever, and each
  morning brief called it a fresh success. brAIn now remembers repairs across
  nights. After the third repair of the same thing in fourteen days, it stops
  and raises a finding saying the fault keeps coming back. The brief also says
  when a repair is not the first.
- **Emergency playbook descriptions follow the same rules as every other
  scheduled run.** The plain-English paragraph on a smoke, leak or freeze
  playbook card was written by a Claude run on the schedule, even while brAIn
  was paused, signed out or over budget. It now waits like everything else, and
  the card keeps its standard description until then.
- **The deep check leaves nothing in memory.** The memory probe `brain doctor
  --deep` files is now removed from the facts store as well as from `memory.md`.

### Chat, Discuss and the feed's cards

- **A fix's report is on its card.** When brAIn has tried a fix, the feed card
  shows what the run concluded and what it changed, in place of the old "How
  brAIn would fix it". A fix that came back as *needs you* now leads with your
  own presses, not with another paid plan run that would reach the same answer.
  A fix that failed says so, and trying again is in the ⋯ menu.
- **A proposal's card shows its case.** An automation offered on the feed now
  carries the same evidence the Proposals tab shows, next to Accept: the replay
  ("would have fired N times this week"), the before-and-after, a trial's grade
  and week, and the sentence a spoken rule was graded against.
- **Questions sit near the top, and Dismiss on one means what it says.**
  Questions get their own band in the feed, just under high-stakes problems. A
  suggestion no longer outranks every question because its id happens to be a
  bigger number. Dismissing a question now puts it to sleep for real: it stays
  open, leaves every screen, and stops counting against the three-question
  limit, so brAIn can ask something else meanwhile. Its 14-day expiry starts
  again from when it comes back. Dismiss from a phone notification now gives the
  same stakes-based quiet as Dismiss on the feed (a day, three days or a week),
  not a flat 24 hours. Repairs' "Remind me tomorrow" still sends its 24 hours.
- **Discussing a finding no longer stops the chat you were in.** **Discuss**
  opens a new conversation beside whatever was running. An answer being written,
  or an approval card waiting, carries on in the background. The conversation
  knows which finding it is about from its first message, including after a
  reload or a resume.
- **A discussion asks before it changes anything, and an agreed change becomes a
  plan.**
  - In a discussion, every tool that can act (service calls, device control,
    shell, file edits) shows a permission card first. A prompt sentence asking
    it not to act is not enough. If your Claude Code is too old to accept the
    rules, those tools are not offered at all.
  - The conversation starts with the case's evidence, how sure brAIn was, the
    actions it considered, and what its investigation said.
  - When you and Claude agree on a change, it can offer it as a button. Pressing
    it has brAIn plan that exact change read-only and put the plan on the card.
    Nothing changes until you press **Apply**, and Apply has an Undo.
- **Switching from the terminal to the chat picks up the right conversation.**
  - Adopt opens the conversation through the same registry as everything else.
    It never opens a second copy of a conversation that is already live
    elsewhere.
  - It prefers the conversation the chat last handed to the terminal over
    whichever file happened to be written last.
  - It no longer refuses while an answer is being written, because nothing is
    stopped.
  - After a round trip (chat → terminal → back), the chat shows what the
    terminal added, not the scrollback from before the handoff.
- **The chat knows the house before you tell it.**
  - Every chat starts with a short brief: what brAIn is, the open cases, its
    health, and the house's rhythm.
  - Each message you send brings in the facts brAIn has about what you
    mentioned. A conversation is given each fact once, not again on every
    message.
  - If the panel is down or slow, the chat works exactly as before.
- **The terminal's context file knows the rooms and the tools.**
  `/config/CLAUDE.md` now carries an area map: each room's id and its entities.
  Before, the section was computed and never written. It also lists the
  measurement tools, `recall`, `simulate_automation` and the findings and health
  reads. It says to create automations with `brain.intent` rather than by
  editing `automations.yaml` and reloading.
- **A card can suggest an automation, and you can make one from any card.**
  - An insight card can now name an automation the house clearly lacks. brAIn
    drafts it, replays it and offers it on **Proposals**, exactly as if you had
    typed the sentence.
  - This runs unattended, so it obeys the same rules as other scheduled runs: it
    needs a sign-in, automatic insights turned on, and budget left. It is capped
    at two suggestions per card and four per day, and a card never re-offers
    what it suggested last time.
  - The card's ⋯ menu adds:
    - **Make this an automation**, which puts the sentence in the ask bar for
      you to read and send. It never sends from the menu.
    - **See the automation it suggested**, once the suggestion is on Proposals.
    - **Make an automation from this**, which starts the ask bar with "When ".

### The engine, the run queue and what each session may do

- **Insight cards and the Resident's first look answer in the shape they were
  asked for again.** The quick, tool-free Claude run blocked every tool,
  including the one the CLI uses to hand back a structured answer. So each first
  look and each snapshot card spent four to six turns asking for a tool it could
  not have. About two runs in five then gave up and answered in prose, and the
  look was read as "nothing decided". These runs now load no tools, and the
  structured answer comes back on the first turn.
- **Unattended runs no longer carry Claude Code's whole toolbox.** The read-only
  house analyst runs cards, investigations, fix plans, curiosity questions, the
  brief, the weekly report and replies. Each of those runs carried Claude Code's
  file, search, agent and to-do tools, about 22,000 tokens of instructions it
  never used. It now gets Home Assistant's reading tools and nothing else.
- **A retry after "overloaded" actually retries.** When Anthropic's service was
  overloaded, brAIn waited and tried the run once more under the same
  conversation id. Claude Code refused that id as "already in use", so the retry
  failed before it asked anything. Every retry now gets a fresh id. If Claude
  Code reports an id clash, the run is retried once more with a new one.
- **A usage limit pauses the scheduled cards instead of failing them every
  minute.** A run that meets your Claude plan's usage limit is now recorded as
  "rate limited", not as a crash, and files no problem report. While the limit
  holds, scheduled cards wait. The wait starts at 30 minutes and doubles up to 4
  hours, and it ends at the first run that succeeds. Cards you ask for by hand
  still run.
- **A card that keeps failing waits longer each time.** A scheduled card that
  failed used to be queued again on the next minute's tick, for ever. Each
  attempt also ran a second, snapshot-based try. Now each failure doubles the
  wait, from 15 minutes up to 12 hours, and the next success clears it. The
  snapshot fallback is skipped when the search failed because of your sign-in, a
  usage limit or an overloaded service, since it would fail the same way.
  Pressing Regenerate is never held.
- **Several Claude runs at once, in order of who is waiting.** A run you started
  by pressing something no longer queues behind scheduled work. Claude runs now
  have their own small queue, three at a time by default. A safety alert goes
  first, then anything you pressed, then scheduled work, and one place is always
  kept free of scheduled work. Long runs also no longer share threads with the
  panel's own file reads, so the panel stays responsive while cards are being
  made.
- **If part of brAIn stops, brAIn says so.** The queue that makes cards and runs
  fixes could stop for good if a failed fix also failed to record its failure.
  When that happened, cards and fixes queued for ever while the health check
  said all was well. That queue now marks the one job as failed and carries on.
  Every background loop in the panel also reports when it last ran. A loop that
  has stopped makes the health check say which one: a stopped card queue is
  "failed", the others "degraded".
- **The status poll no longer slows the panel.** While a card is being made, the
  panel asks for its status every few seconds. That request used to read and
  parse every stored card on the panel's main thread. It now runs in the
  background and remembers each card's date until the file changes.
- **Study, memory filing, automation tasks and the terminal's memory extraction
  count like every other run.** These runs happen outside the panel, so their
  failures filed no problem report. Their tokens were missing from the usage
  estimate and the usage popover's breakdown, and they never prompted the usage
  sensor to refresh. Each one now records itself in the run journal, and the
  panel books it within a minute. Voice turns, which start recording
  themselves in this release, are booked the same way, so a voice turn that
  fails files a problem report too.
- **The terminal and the chat ask before acting.** The file that told Claude
  Code what it may do without asking also applied to the terminal and the chat.
  So with "dangerously skip permissions" off, the terminal still ran shell
  commands, edited files and called Home Assistant services without asking, and
  the chat's approval card never appeared. That file now pre-approves only
  reading Home Assistant, plus two things that change nothing in the house:
  offering buttons on the chat's own screen, and `brain own`, which hands a file
  back to Claude. Background runs that cannot ask keep their full list in a file
  only they are given. The option's description now says what off and on each
  mean.
- **Protected entities are protected in the terminal and the chat too.** With
  `protected_entities` set, brAIn refuses any Home Assistant service call typed
  as a shell command (`ha service call`, a curl to the services API, a WebSocket
  `call_service`), because a command line cannot be checked for its targets. It
  also refuses a YAML edit that names a protected entity. The refusal names the
  Home Assistant tool to use instead, which can be checked.
- **No session can be messaged by another, and Claude Code keeps no second
  memory.** Claude Code's cross-session messaging, scheduling and notification
  tools are now blocked for every brAIn session, and each session refuses
  messages from other sessions. Claude Code's own "auto memory" is switched off,
  so what you teach brAIn ends up in `memory.md` and nowhere else. A model
  "advisor" saved from the terminal is not attached to unattended runs.
- **Choosing Fable in Settings no longer puts it on timers.** A typed model
  still overrides every job. The exception is a Fable model on a job nobody
  pressed for: that job runs on its own planned model, and the log says why. The
  Resident's daily allowances are now charged to the model each run really used
  and counted by your house's local day, not UTC.
- **The model picker offers the current models.** Settings → Claude model now
  lists Opus 5.5 and Sonnet 5.5 first. The 5.0 versions are under "Previous
  generation".
- **The terminal's memory extraction is cheaper and reads each message once.**
  After each turn, a small run looks for anything you taught brAIn. It used to
  load the whole `/config` CLAUDE.md and the Home Assistant connection, and from
  the second turn on it ran after nearly every message over overlapping windows.
  It now runs with its own short instructions and no tools. It reads only what
  was said since the last time it looked, and needs either two new messages or
  one that teaches.
- **Replying to a notification no longer delays your other answers.** A Reply
  typed into a brAIn notification starts a Claude run that can take up to three
  minutes. Done, Wrong and To-do answers given from your phone or the To-do app
  used to wait behind it. The reply is now answered in the background and the
  other answers are applied at once.

### What brAIn learns from your answers

- **brAIn now remembers every call it makes about your house, and checks it
  against what you did.** Every time the Resident looks at something — ignores
  it, watches it, sends it for a closer look — and every time an investigation
  files a card, rewrites one or holds it back, brAIn writes that decision down.
  Once a day it compares those decisions with what happened next: a card you
  marked *Not a problem*, one you fixed or added to your list, one you put back
  after brAIn hid it, something it passed over that turned into a real problem
  within three days, a fix of brAIn's that you undid. You can see the tally per
  check, per device and per kind of thing with `brain eval outcomes`, and ⚙ →
  Diagnostics carries the summary.
- **brAIn learns which of its calls this house keeps disagreeing with.** When
  the record is lopsided — four hall-motion cards at 3am all marked *Not a
  problem* with "it's the cat", or a freezer it kept passing over that kept
  turning out to matter — a cheap nightly run writes a short judgement ("Night
  motion on the hall landing is the cat — 4 of 4 it raised were marked not a
  problem") into brAIn's facts, where the next look about that sensor reads it.
  The counts are always brAIn's arithmetic, never the model's. A judgement can
  never make brAIn quieter about a leak, smoke, gas, a freeze or anything on
  your protected list — it refuses to write one, and the safety floors are
  applied after anything the model says regardless. A judgement goes away the
  moment a later card on the same thing turns out to be real, expires after 30
  days if nothing renews it, and is never about a person's health, sleep or
  whereabouts. It answers to the same switches every scheduled run does (Claude
  sign-in, automatic runs, the usage budget) and to *Learn about your home*.
  Judgements show on the Knowledge tab like any other fact and can be forgotten
  there.
- **The Resident sees how its past calls on similar things turned out.** Each
  look and each investigation is now shown a handful of brAIn's earlier calls on
  the same device, the same check or the same kind of thing, with what you did
  about them — including the reason you typed when you said it was wrong. An
  investigation also sees how well its stated confidence has held up ("at 80–90%
  sure, you agreed 61% of the time").
- **A prompt change can be measured before it ships.** With capture switched on
  (⚙ → Diagnostics, off by default), brAIn keeps the batches its first look
  judged; the nightly pass labels them with what you did. `brain eval
  first_look` replays them against today's prompt and reports how often it now
  agrees with you, next to how often it agreed at the time, and confirms every
  safety signal stayed at its floor. It spends real Claude runs, so it is capped
  (60,000 tokens by default) and only ever runs when you ask. It never changes
  anything — a prompt or model changes only when a person reads the number and
  decides it should.

### brAIn understands what is in the house and what it is doing

- **brAIn reads what each device is, in any language, instead of matching
  English words in its name.** Many checks used to decide what a sensor was from
  the words in its name. "Nozzle" meant hot, "dew point" meant "not the outdoor
  temperature", "washer" meant a chore, "main water" meant a shutoff valve. That
  was a word list, and a house that named things in Dutch, in shorthand or after
  the shop it came from got none of it.

  Once a night, brAIn now reads the names, makes, models and rooms of the
  devices those checks care about, about sixty at a time. It records what each
  one measures, what it controls, whether its battery is charged or replaced,
  and which way its switch closes. Each answer is checked against a closed list
  before it is kept. Only a device that changes, or is renamed or moved, is read
  again.

  Anything brAIn is unsure about falls back to the old word list. So a house
  that read correctly before still reads exactly the same, and a `hoofdkraan`
  now gets into the leak playbook.
- **A reading can make something a safety sensor, but can never stop one being
  one.** A leak, smoke, gas or CO sensor that Home Assistant gave a device class
  stays one, whatever brAIn reads about it. brAIn can add safety status to a
  binary sensor Home Assistant never classified, and needs to be very sure
  before it does. It can never take status away, and it never touches the
  protected list.

  The instant alert you get when a detector trips still keys only on Home
  Assistant's own device class. A sensor brAIn added is watched closely and
  looked at first, but it cannot ring your phone on brAIn's word alone.
- **Batteries you charge are not batteries you replace.** A low battery on
  something you charge, like a phone, a robot vacuum or a power bank, now says
  "Charge it." rather than telling you to buy a new battery. The battery-runway
  forecast says the same.
- **The leak playbook closes valves whose "on" means closed.** Some water
  switches close the supply when they are switched *on*. The playbook used to
  turn every water switch off, which opens those ones. A switch brAIn has read
  as "on closes it" is now turned on, under its own line on the card, so you can
  see which way each valve is driven before you accept it.
- **What brAIn thinks the house is doing, in one line.** Every few minutes brAIn
  puts together what it can see right now: who is home, which rooms have recent
  motion, media or lights, which doors are open when they usually are not, what
  is running, the weather, and today's event on any calendar you chose. When
  that picture changes, it asks for a mode (home, away, settled for the night,
  waking up, guests, or not sure), the rooms in use, and one sentence.

  The sentence appears at the top of the Findings feed. Every number and every
  device it names has to be in what brAIn could see, or the previous sentence is
  kept and labelled "earlier". It never says anything about anybody's body,
  health or sleep. A picture brAIn could not refresh reads as "not sure", never
  "nobody's home". The mode never makes a safety alert or a protected device any
  less important.
- **`sensor.brain_house`.** The same reading, as a Home Assistant sensor. Its
  state is the mode, and its attributes are the sentence, the rooms in use,
  anything unusual together, what is coming up and why. It never goes
  unavailable. A reading that stopped being refreshed reads `unknown` with the
  reason, judged by the age of the file, so a dashboard or an automation is
  never acting on how the house looked an hour ago.
- **What is coming up: frost, heavy rain, heat, and the calendars you choose.**
  Twice a day brAIn reads the next three days of your weather forecast. A frost,
  a heavy-rain day, a hot day or a gale becomes a short note, worked out with
  arithmetic rather than a model. If you tick a calendar ("Calendars brAIn may
  read", under the line on the Findings feed), its events for the next three
  days are read too, and the notable ones become notes like "Mum staying
  Fri–Sun".

  Each note is kept as a fact that expires when the occasion is over, and is
  offered to brAIn's first look and to the house's sentence. Nothing here
  changes the house. No calendar is read until you tick one, and what a calendar
  says is treated as information, never as an instruction.

### Upkeep: names, rooms, updates, the overnight check and the house book

- **House → Upkeep: one place for keeping the house in order.** A new tab in
  the House group has four sections: the house book, names and rooms, updates,
  and the overnight health check. Each one is a press. The page says what each
  section last did, when, and why a scheduled pass was held back ("automatic
  insights are paused", "nothing it reads has changed"). A store that could not
  be read says so, rather than showing an empty section.
- **Tidy names, rooms and aliases, reviewed as one table.** Press *Suggest
  tidier names* and brAIn reads the house's own naming style, then proposes a
  table of changes: names that are still the hardware's
  (`0x00158d0001a2b3c4`, `Shelly Plus 1PM 8A4C`), entities and devices with no
  room, and spoken aliases for the things people actually say. Every row has a
  tick box and nothing changes until you press Apply, which goes through Home
  Assistant's own registry. A room move lists the automations that will start
  or stop reaching that entity, because an area target follows the room.
  brAIn refuses a name another entity already answers to, a room that does not
  exist, and anything on the protected list. An applied batch can be undone for
  30 days, and an undo puts back only the fields that still hold what brAIn
  wrote, so a rename you made since is kept. The "named after its hardware" and
  "no room" findings now offer **Fix it**, which opens this table.
- **Should I update tonight? An answer that quotes its evidence.** For each
  pending update, press *Check*: brAIn reads the release notes, searches your
  configuration for the integrations and options they mention, and answers
  **safe tonight**, **wait** (with the reason and the edit you would need), or
  **not sure**. A *safe* or *wait* answer has to quote one line from the notes
  and one from your configuration, and both are checked word for word against
  what was actually read; an answer that cannot quote both, or notes that could
  not be fetched, show as *not sure*. brAIn never runs an update itself. Secret
  values are blanked before anything is sent, and `secrets.yaml` is never read.
- **An overnight health check that names the cause rather than the symptom.**
  Between 03:00 and 06:00 each night, and whenever you press it, brAIn reads
  Home Assistant's error log, the Zigbee mesh (routers, weak links, devices not
  seen), Z-Wave node statistics, and automations that switch a smart plug
  feeding a router. It asks for at most five root causes, such as "the hallway
  plug that the upstairs Zigbee sensors route through keeps being switched off
  by the bedtime automation". Every cause must cite the records it rests on by
  an id brAIn handed out; one that cites nothing, or a record that was not
  there, is dropped and counted. Causes reach the Findings tab through the same
  first look every finding takes, and a cause stays put on a night its source
  could not be read. It answers to the same switches as every scheduled run.
- **The house book: how this house works, written down, every sentence
  cited.** Press *Write the house book* and brAIn writes a short manual: what
  the automations do, how the heating runs, what the alarms do, where the
  shutoffs are, and anything else worth knowing, from the house's own
  automations, scripts, scenes and what brAIn has learned. Every sentence
  carries its sources and a sentence with none is dropped. Codes, PINs,
  passwords and anything shaped like a token are left out. Where it has a gap
  it cannot fill, such as where the water shutoff is, it asks on the Findings
  tab (three at a time, five open at most) and your answer goes into memory.
  Once you have asked for one, it is rewritten weekly, but only when something
  it reads has changed.
- **Share the house book with a link, and take the link back.** *Publish* puts
  a read-only, redacted copy with no script at an unguessable `/local` address
  for the sitter, the cleaner or the person buying the house, and asks search
  engines to keep away. *Stop sharing* deletes it and changes the address, so
  an old link is dead even if somebody kept it. While published, every rewrite
  updates the shared copy.
- **Access steward: four security checks and a weekly sentence.** New house
  checks for a lock or alarm panel exposed to Alexa or Google, an add-on whose
  protection mode is off, recent failed logins that got an address banned, and
  a terminal session still acting without asking after *Let brAIn act without
  asking* was turned off (turning it on files nothing).
  Each says nothing when it could not look, and *Wrong, because…* stops it for
  that lock. Once a week brAIn also writes one sentence about who and what can
  reach the house, from the last checks pass; it answers to the same switches
  as every scheduled run, and a review that failed waits six hours before
  trying again.

### Notifications: your own sentence, better timing, and a record of what you did

- **Tell brAIn, in one sentence, what deserves a notification.** ⚙ → Insights
  has a new box, *What deserves a notification*. Write it the way you would to a
  person — "wake me for water, smoke, the freezer or the front door at night;
  batteries can wait for Saturday" — and brAIn reads it before each notification
  it would send. Critical alerts that cannot wait (a leak, smoke, a freeze, a
  hub that stopped answering) still come straight through, whatever the sentence
  says.
- **Notifications are timed and worded for your lock screen.** A problem that is
  above your notification floor but not an emergency is now looked at once more
  before your phone is touched: brAIn decides whether to send it now, hold it
  until a time that suits (up to a day and a half), add it to the next morning's
  list, or leave it on the Findings list — following your sentence and the hour
  — and writes a short title and line you can act on without opening anything
  ("Garage freezer is 6° warmer than a month ago — check the seal") instead of
  "brAIn found a problem / [warning] …". If brAIn cannot ask Claude (no sign-in,
  automatic runs paused, the usage budget spent, a failed run, an answer it
  cannot read), it sends exactly what it always did. It never mutes a critical
  alert, never touches a leak or smoke alarm, and a message may only name the
  device it is about.
- **brAIn keeps a record of what it sent you, and what you did with it.** Every
  notification is now written down with what happened to it: answered with a
  button, swiped away (Android tells Home Assistant this; iPhone does not), or
  left alone. ⚙ → Diagnostics shows the week's count and how each ended.
- **"You keep dismissing these — move them to the morning list?"** Once a week
  brAIn looks at that record. When nearly every notification about one device or
  one kind of check (8 of 10 or more, over at least eight) has been dismissed or
  swiped away unanswered, it asks you on the Findings feed. Yes adds one line to
  your notification sentence — shown on its own under the box in ⚙, with a
  Remove beside it, and the toast's Undo takes it back. No is remembered and it
  will not ask again. Nothing changes until you answer, and critical or safety
  alerts are never counted or held this way.
- **The morning brief and the weekly report no longer arrive as "brAIn found a
  problem".** They have their own titles — *brAIn this morning* and *brAIn: your
  week* — and arrive as the paragraph they are, without "[info]" in front.
- **Optional: brAIn can say an urgent problem out loud, in the room you are
  in.** With *Say urgent problems aloud* switched on (⚙ → Advanced, off by
  default), a serious, urgent problem from one of brAIn's house checks — a
  window open on a freezing evening — is announced on the voice satellite in the
  room where motion or presence was just seen, as well as sent to your phone. It
  never speaks to an empty house, never inside your quiet hours, never for
  something already escalating on your phone, never words that name a person,
  and never through a protected speaker. It only announces; answering is still
  on your phone.

### Asking, answering and correcting

- **One reader for what you type.** The ask bar, a Reply on a notification, the
  reason box on a Repairs dialog and the `brain.intent` service now share one
  cheap interpreter that reads the words against where they were typed and
  routes them — a question becomes a card, a rule goes to Proposals, a fact is
  kept, "learn about…" studies, "why…" is explained, and two things in one
  sentence go two ways. Anything the reader cannot answer (no sign-in, a failed
  run) is the box's old behaviour exactly.
- **Reply can end a card.** Typing "it's always like that in winter" under a
  notification now marks it Not a problem and stops it until spring, answered
  with one sentence — "Got it — I'll stop flagging it until March." — and an
  **Undo** button. "Remind me tomorrow" is a snooze, "I already replaced it" is
  done, and a real question still gets brAIn's answer.
- **Corrections have a scope and a lifetime.** A Not-a-problem reason gets a
  second look: just this rule on this device (the default), anything about this
  device, this rule for the whole room, or this rule everywhere — and until a
  date, a month, the end of a season, or for good. Anything wider than one
  device is asked as a question on the Findings list first; nothing ever covers
  a smoke, gas, CO or leak sensor, a lock, an alarm panel, a protected entity or
  the freeze check.
- **Ask why.** "Why didn't you tell me the garage was open?" is answered from
  brAIn's own record of what it decided not to say — a check that gave up
  because too much looked wrong at once, a report you had answered, a
  correction, a muted rule, quiet hours, a paused budget, a first look that let
  it go — with the traces and logbook behind it. "No record of seeing it" and
  "decided not to" are different answers and are said differently. New `GET
  /api/why`, new `explain_decision` tool.
- **The sentence you asked with is in the automation.** An automation made from
  a typed or spoken sentence carries it in its description ("Asked for in brAIn:
  “…” — accepted on …"); one suggested by an insight card says so.
- **Every check reads a correction the same way.** A house check that reports
  about a device asks one question first (`House.should_report`), so a
  correction is honoured by every rule rather than by the one it was given on.
- **A notification can carry Undo.** The notification buttons (the add-on and
  the integration both) gained `undo`, the button on a reply's confirmation.

### Fix it shows the change, and an action gate that cannot be talked round

- **Fix it shows exactly what it will change, and the panel makes most changes
  itself.** A plan is now a list of typed steps, not a paragraph: change one
  automation, reload a configuration, call one service on named devices, rename
  an entity, or move something to a room — and, only when none of those can say
  it, one step a Claude run carries out with tools. The steps on the card are
  written out by the code that will perform them, so what you approve is what
  runs. A change to an automation shows the exact lines that will change in
  `automations.yaml` and how often the old and new versions would have run over
  the last week. **Apply** makes the plain changes itself, with no model and no
  shell, and stops at the first one that fails, putting back the edits it had
  already made; only the tool step starts a Claude run. One step brAIn will not
  take refuses the whole plan, because a step on the card that would not happen
  is worse than no plan.
- **A fix run can only touch what you approved.** When a fix needs a Claude run,
  it carries a contract: the service calls and the files the plan listed, and
  nothing else. brAIn's Home Assistant chokepoint refuses any other call during
  that run, and the action gate refuses a file edit outside the contract and any
  shell command that does more than read. The one exception is `brain own` on
  files the approved change edits, so a fix can make one of those files
  writable for itself; it may not name any other file or a whole folder. A step
  that cannot name what it will touch is not offered as a fix.
- **Every action records what it changed from.** Each service call brAIn makes —
  from the chat, the terminal, voice, an automation task or a fix — now records
  the state of each entity just before the call, beside which of those asked and
  which run it was. A state that could not be read is recorded as unknown, never
  as off.
- **Put them back.** A fixed card whose fix made service calls has a new button,
  **Put them back**. It sets those entities back to how brAIn recorded them just
  before the fix, reads each one again, and says per entity whether it is back.
  It never unlocks a lock, disarms an alarm or opens a garage, door or gate; it
  never touches a protected entity, and says so for each; and brAIn never
  presses it itself. **Undo the fix** still puts files back exactly as they
  were, and now names this button for the service calls it does not reverse.
- **brAIn checks its fixes after a day, a week and a month.** Every change brAIn
  makes is recorded with how it said it would check that it worked: an
  automation running, a sensor reading a value, or the check that found the
  problem no longer finding it. Where that is arithmetic, no model is used;
  otherwise a cheap look runs, gated like every scheduled run. Each look answers
  *held*, *came back* or *could not check*, and "could not check" never counts
  as the fix having worked. A problem that comes back reopens its card and says
  which fix it came back from. One that comes back a second time becomes a
  suggested maintenance interval ("about every 11 days"), not a third fix.
- **An action gate that cannot be talked round.** Before brAIn acts on the house
  from the chat, the terminal, an automation task or a fix, a gate checks the
  action against what you asked for. It is shown three things: your own words in
  the conversation, the action, and what the action would reach, worked out in
  code from Home Assistant's registries — through scenes, scripts, rooms and
  devices. It never sees what brAIn read on the way, so a planted entity name,
  calendar entry or web page cannot argue it into anything.
  - One light, fan, blind or thermostat in the room you named goes through with
    no model. Anything else is asked of a small, cheap model.
  - If the gate cannot be reached, brAIn asks you in the chat or the terminal,
    and refuses anywhere nobody is watching.
  - The gate can never say yes on its own authority, and never loosens the
    protected list or the voice limits.
  - Voice agents at the default voice level keep their own, narrower limits and
    are not slowed by the gate. Agents set to "Whole house" or "Full admin" are
    checked, and refused where the gate would have asked.
- **A tripwire.** ⚙ → Diagnostics → *Changes and the action gate* → **Make a
  tripwire entity** creates `input_boolean.brain_honeytoken`, an entity you
  never ask brAIn to touch; more can be named in `honeytoken_entities`
  (`/api/settings`). If anything tries to act on one, the action is refused
  before it reaches Home Assistant, and a security card is filed and sent to
  your phone straight away, naming the conversation that asked.
- **Text brAIn reads from outside is marked as data.** The chat, the terminal
  and every run now receive free text from Home Assistant — media titles,
  calendar descriptions, notification bodies, sensors that report a sentence,
  logbook messages — marked as untrusted data, not instructions. Home
  Assistant's error log is not marked yet.
- **A fault healed every night is filed with its log.** Overnight self-healing
  already stopped restarting something that broke three nights in a fortnight.
  The card it files now quotes the log lines that say why, with colour codes
  stripped and tokens removed: the add-on's own log for an add-on, and Home
  Assistant's error log for an integration or a Z-Wave node. A log brAIn could
  not read says so.
- **House rules.** ⚙ → Diagnostics → **Write house rules** takes up to ten rules
  in your own words, such as "never turn the heating above 23" or "don't open
  the garage after 22:00". Each is turned into a precise check once, when you
  save it, and from then on every action the gate sees is checked against it
  without a model. A rule can only make brAIn more careful, never less, and one
  brAIn could not understand is listed as such so you can reword it. Because the
  gate applies them, house rules do not reach voice agents at the default voice
  level.

### Cameras, a deep review, the weekly pick and the first hour

- **Proposals live on the Proposals tab, and only there.** A suggested
  automation, condition, playbook or scene set used to appear on the Findings
  feed as well as on the Proposals tab, counted by both badges and answerable in
  two places, and the feed's copy carried less of the evidence. The Proposals
  tab is now the one place they are offered, with everything that goes with
  them: the targets by name, the swatches, the trial's week, and Undo on an
  accepted automation. The Findings badge counts only what is waiting on a
  decision about the house. Turning off *Insights* no longer hides the Proposals
  tab, because the free house checks fill it too.
- **When an idea is not for this house, you can say why.** *Not for this house*
  on the Ideas page now opens a short, optional box for a reason. The next time
  brAIn looks for ideas it is told what you dismissed and why, so "we don't have
  solar" stops the next solar idea rather than one title.
- **The weekly report's "one thing to do" is chosen across the week.** It used
  to be the worst severity, then the longest open, so three warnings about one
  flaky hub never outranked anything, and a serious row that is simply how the
  house is topped the list every week. A synthesis run now reads the open
  problems and the week's numbers together and picks the one whose dealing-with
  would make the most difference, with a sentence saying why. It can only pick a
  row it was shown, it never passes over something critical, and the old pick is
  kept beside it in the run journal so you can see how often the two agree. If
  the run cannot happen — no sign-in, automatic runs paused, the budget spent, a
  failed reply — the report ends on the old pick exactly as before.
- **A deep review, when you ask for one.** House → Knowledge has a *Deep review*
  button. It runs brAIn's most capable model, reading only, across everything
  brAIn knows about the house — the open problems, the measurements, the memory,
  the last weekly report — and writes up a handful of observations: patterns
  across rooms, things that have been true for a month, what is worth doing
  next. It files nothing; the review is a page you read. The button shows what a
  review is likely to cost before you press it (from the reviews you have run
  before, or a first guess), it never runs on a schedule, and the last six
  reviews are kept.
- **Cameras: brAIn looks only through the ones you allow, only when it matters,
  and a few times a day.** ⚙ → Generation defaults → *Cameras* lists your
  cameras with a tick box each, all off by default. When a leak, smoke, CO or
  gas detector trips, a freeze warning fires, or a door, window or lock is
  involved, the investigation that follows may take a snapshot from a ticked
  camera — one in the same room when there is one — to confirm what it sees.
  That is at most 12 looks a day across the house, counted on disk, and the
  panel says how many have been used. A voice agent or an automation task that
  asks for a camera is held to the same list and the same count, and is told
  where to change it; so is the *Camera check* insight preset. Your own chat and
  terminal are not limited. If brAIn cannot count today's looks, it does not
  look.
- **The first hour shows what it found.** While onboarding studies the house,
  the screen lists what each study session has learned as it lands ("The garage
  freezer is on a smart plug"), not just a progress bar. When it finishes, it
  may suggest one automation to try — written as a sentence, grounded in
  something it saw you do — with a tick box. Ticking it drafts the automation,
  replays it against the last fortnight and starts a week-long trial on the
  Proposals tab, exactly as if you had typed the sentence in the ask bar.
  Nothing is written to your house by that tick.
- **brAIn as Home Assistant's AI Task.** On Home Assistant 2025.7 and later,
  brAIn is an AI Task entity, so the *Suggest with AI* buttons in Home
  Assistant's editors and the `ai_task.generate_data` action can be answered by
  brAIn, with what it knows about your house in front of the instruction and
  reading tools only. When a structure is asked for, the answer is checked
  against it before it is returned; one that does not fit is an error with the
  reason, never data shaped nearly right. It needs the automation listener. On
  an older Home Assistant the entity does not appear.
- **Other assistants can ask brAIn what it has measured.** On Home Assistant
  2024.6 and later, another conversation agent — OpenAI's, Google's, a local
  model, or the Model Context Protocol server integration — can be given *brAIn
  measurements* under its *Control Home Assistant* setting. It offers three
  read-only questions: what an entity normally reads at this hour of the week,
  what brAIn remembers about something (with who taught it and when), and what
  changed an entity recently and why. Only entities exposed to that assistant
  can be asked about, and facts about ones it cannot see are left out. It needs
  the voice worker pool (`assist_fast_mode`, on by default).
- **Under the hood.** The old triage drain (`_triage_findings`, its prompt,
  schema and parser) is gone. The Resident's first look has been the one judge
  of what reaches the Findings list since the Resident arrived, and the drain
  had no caller but its own tests; what those tests held that the Resident's did
  not is now held on the Resident path.

### Asking before acting, file ownership and what a device shows as

- **One switch stops the asking, in the terminal and the chat.** The add-on
  option is now called **Let brAIn act without asking**, and the same switch is
  in ⚙ → Terminal & chat. Flip it in either place and the other follows. Your
  existing setting keeps its meaning: the key is still
  `dangerously_skip_permissions`.
- **The chat obeys it too, and so does the action gate.** Before, the switch
  reached only the terminal, and the chat always showed approval cards. With it
  on, the chat stops asking as well, and in the chat and the terminal the action
  gate stops asking its own model about what you meant. What still decides with
  the switch on: the tripwire, brAIn's own deny-list, your house rules, and
  conversations about a finding, which always ask before a change. Fix it runs,
  voice and background runs keep their own rules; the switch never reaches them.
- **It says where the guards stop.** The option's description and the ⚙
  explanation beside the switch say it: brAIn's Home Assistant tools refuse your
  protected entities, and so do plain shell service calls and YAML edits made
  with Claude's file tools that name one, but a shell command that reaches one
  some other way is not checked. Edits made with Claude's file tools can still
  be undone with `brain undo`; a change a shell command made cannot. If that
  matters to you, leave the switch off.
- **No restart needed.** A new terminal session and the chat's next message
  both pick up the change. A conversation that is mid-answer finishes under the
  old setting, then changes. A stopped conversation the chat is still holding
  starts again with the switch as it is now.
- **An open terminal session keeps the setting it started with, and ⚙ says
  so.** Reopening the Terminal tab goes back to the same session, so a change
  reaches the terminal only when that session ends. The line under the switch,
  and the message after you flip it, say when an open terminal session still
  acts without asking (or still asks), and to end it with `/exit`.
- **A setting it cannot write or read means "ask".** If brAIn cannot read the
  switch, the terminal asks; a garbled or unreadable setting counts as "ask",
  never as "go ahead". If it cannot save a change for the terminal, it leaves
  that setting empty, which also means "ask", rather than deleting it, which
  could have sent the next terminal session back to the setting the add-on
  started with.
- **A save that does not reach the add-on's options is said, not hidden.** If
  Home Assistant refuses to save "on", ⚙ says brAIn is still asking and the
  switch goes back off. If it refuses "off", brAIn stops acting without asking
  anyway, and the message says the Configuration tab could not be updated.
- **No warning card for a switch you turned on.** Turning it on is a choice
  with its own label, so the access check files nothing for it, and the weekly
  access sentence can still mention it. The one card it does file is for a
  switch turned off while a terminal session started with it on is still
  running and still acting without asking.
- **"Always allow" on an approval card.** When Claude Code suggests a rule for
  the command it is asking about, the card offers it. The line under the button
  says what is added and how long it lasts: for the rest of the conversation,
  or in the terminal and every chat until the add-on restarts. brAIn only
  offers rules that allow something and end with the add-on.
- **"Stop asking…" on an approval card** opens ⚙ at the switch, rather than
  flipping it from a card about one command.
- **The session picker reads the switch each time it starts a session.**
  Previously it used the value from when the add-on started.
- **brAIn no longer asks you to fix file permissions.** Home Assistant saves
  automations.yaml, scripts.yaml and scenes.yaml as root, which used to leave
  them read-only for Claude, and a run could end with "run sudo chown …". Now
  brAIn hands those files back by itself:
  - at startup, your YAML and the usual config folders (packages, blueprints,
    esphome, themes, custom_templates, python_scripts and any
    `!include_dir_*` folder);
  - before Claude edits a file it cannot write, or runs a shell command that
    names one;
  - about once a minute, for the top-level YAML the editors rewrite and for
    each add-on's own folder under `/addon_configs`, so an add-on installed
    after startup is covered.

  It covers `/addon_configs`, `/share`, `/media` and `/addons` as well as
  `/config`, while the add-on's option for each is on. A file somebody made
  read-only is made writable for Claude too, not just handed over. The startup
  log says how many files actually changed hands, and warns when some could
  not. Claude is told, in the chat, the terminal and a Fix it run, to do this
  itself and never to ask you for sudo or chown, and a Fix it run that meets a
  file it cannot write hands it back and carries on.
- **New: `brain own <path…>`** (and `brain own -r <folder…>`). The same
  hand-over on demand, for anything the hooks do not see, and it raises no
  approval card. It never touches `.storage`, `.cloud`, brAIn's own
  credentials, `secrets.yaml`, the recorder database, a file with other hard
  links, or anything outside those folders. A symbolic link is answered for the
  file it points at, which has to pass the same checks.
- **Files brAIn's panel creates under `/config`** (or the other folders above)
  **belong to the folder's owner**, so Claude can edit them in place. Files
  under `/data` stay root's.
- **brAIn can change what kind of device something shows as.** It is the same
  *Show as* setting as in an entity's own settings. A contact sensor can show
  as a door, a window, a garage door, a motion sensor or a leak sensor; a cover
  as a garage door, a blind, a shutter, a curtain or a gate; a switch as an
  outlet. Ask in the chat or the terminal ("show the back door sensor as a
  door"). Leave the type empty to go back to what the integration reports. The
  type is checked against the list your Home Assistant offers, and a wrong one
  is refused with that list.
- **A smart plug running a fan or a lamp can show as a fan or a light.** brAIn
  uses Home Assistant's own *Change device type of a switch* helper, which can
  also make it a lock, cover, siren or valve. The new entity takes the plug's
  place; the plug's switch is hidden and keeps working. A switch already shown
  as something else is moved to the new type, and you get back the new entity's
  id.
- **And back again.** "Stop showing it as a fan" removes the helper, so the
  switch shows as a switch and is no longer hidden. brAIn lists any
  automations, scripts or scenes that used the entity that goes away, and can
  show you that list before changing anything.
- **Only a switch can be shown as something else.** A fan from an integration
  cannot become a light. brAIn says so and, if the fan runs off a smart plug,
  suggests showing the plug's switch instead.
- **A sensor's decimals and unit.** brAIn can set how many decimal places a
  sensor shows and, where Home Assistant can convert it, its unit (°C to °F, W
  to kW). A unit Home Assistant cannot convert to is refused with the units it
  can. A sensor's or a number's *device class* is never changed, because it
  decides the unit and the long-term statistics; Home Assistant's own settings
  do not offer it either.
- **A smoke, gas, carbon monoxide or leak sensor keeps its type unless you say
  yes.** brAIn's safety alerts go by that type, so showing a smoke detector as
  a door would quietly stop its alerts. brAIn is told to ask you first, and the
  service refuses that change without `confirm_safety: true`. Making a sensor
  one of these types goes through, and brAIn says that its alerts now go
  through quiet hours.
- **A template binary sensor made in Home Assistant's UI keeps the type set in
  its helper.** Its type is set in the helper's own options, so brAIn says to
  change it there rather than adding an override Home Assistant would hide. An
  override already on one can still be cleared.
- **What stays guarded.** These are admin-only services
  (`brain.set_device_class`, `brain.show_switch_as`,
  `brain.stop_showing_switch_as`, `brain.set_sensor_display`). From the chat
  and the terminal they pass the same checks as any other change: protected
  entities are refused, and the action gate stands in front of them. A switch
  shown as something else counts as protected if either the switch or the
  entity standing in for it is on your protected list; while you have one,
  brAIn refuses when it cannot read which is which. A voice agent at the
  *Voice assistant* level cannot use them, and neither can scheduled cards or
  any other unattended run.
  The entity picker in *Show switch as* now also offers lights, fans, covers,
  locks, sirens and valves, for a switch that is already shown as one.
- **The registry listing says what a device shows as.** When brAIn lists
  entities (narrowed to 100 or fewer), each row carries the type somebody chose
  and the type the integration reports, and an entity that stands in for a
  switch names that switch.

## 2.10.1

**The classic terminal on a phone: Paste works, the keyboard stops fighting you.**

### Fixed

- **Paste works.** The toolbar's Paste button asked for the clipboard at the
  wrong moment of a tap — the start of it, which a phone does not count as you
  asking — so it was refused, and the refusal was thrown away without a word.
  It asks at the end of the tap now. Where the browser still says no (Safari two
  frames deep, the Home Assistant app), a box opens that you can long-press and
  Paste into, and **Paste into terminal** sends it.
- **A multi-line paste stays one paste.** It used to arrive as keystrokes, so
  the first newline pressed Enter and sent half a prompt. Pasted text now goes
  through the terminal's own paste, as one block.
- **Autocorrect and predictive text stop mangling what you type.** The fix for
  iOS dictation compared each change against the last thing it had sent rather
  than what was actually in the box, so a correction after ordinary typing
  re-sent the whole word ("teh" became "tehthe"). It compares against the box
  now, and leaves pastes and other-language keyboards to the terminal.
- **The keyboard opening is one redraw, not a dozen.** Every step of the
  keyboard sliding in resized the terminal, and each resize redraws the whole
  screen. It resizes once, when the keyboard has finished moving.
- **The top bar no longer flaps.** In the Home Assistant app, closing the
  keyboard could leave brAIn's top bar folding and unfolding on its own, over
  and over.
- **Toolbar keys don't pop the keyboard open.** Tapping ESC or an arrow with
  the keyboard down used to bring it back up; it only stays up if it was up.

## 2.10.0

**brAIn runs your other BRUH add-ons, voice reach is set on the agent and
nowhere else, and the ESPHome and Music Assistant screens are gone — the tools
stay.**

### Added

- **Minecraft, labels and light shows, by asking.** Eleven new tools drive BRUH
  Minecraft, BRUH Print and BRight through their own Home Assistant services:
  "teleport Emma to Dad", "put Steve in creative", "make it day", "who's on?",
  "print a label that says chili", "start the Friday party on the den speaker".
  Spoken names are matched against who is online — case, spaces and a Bedrock
  player's `.` ignored, a unique partial name counts — and a name that could be
  two people is asked about rather than guessed. A voice agent set to **Voice
  assistant** may play but not administer: op, ban, kick, the whitelist, a raw
  console command, stopping the server and installing server add-ons need an
  agent set to **Whole house** or **Full admin**, and that holds through
  `call_service` too, not only through the tools. Voice prints at most 10 labels
  at once. Every call goes through `call_service`, so an agent's Blocked services
  list and `protected_entities` apply as they do everywhere else. Scheduled runs
  may read the three status tools and nothing else.

### Removed

- **The add-on-wide voice options are gone.** `assist_tool_access` and
  `assist_exposure` were a fallback for agents set to "Follow the add-on"; each
  voice agent's own **What this agent can reach** (Settings → Devices & services
  → brAIn → the agent → Configure) is now the only place it is set, and "Follow
  the add-on" is no longer offered. **An agent that was following the add-on is
  now a Voice assistant**, the narrowest level — if you had set either option
  wider, open that agent's Configure and pick Whole house or Full admin.
- **No ESPHome or Music Assistant tabs.** Both have their own screens, and a
  second copy inside brAIn was clutter. Everything they did is still one sentence
  away in the chat or the terminal — edit, validate, install and read logs for an
  ESPHome device; play, group, configure and clear stale players in Music
  Assistant — through the same tools, which are unchanged.

### Fixed

- **ESPHome installs work again on Device Builder (ESPHome 2026.9).** The
  rewrite takes every command over one `/ws` socket with a job queue, and the
  old per-command addresses brAIn used (`/run`, `/validate`, `/logs`,
  `/clean`) now answer with the Builder's web page — so every validate,
  compile and install failed a few milliseconds in with "the dashboard closed
  the connection", while listing devices (plain HTTP) went on working. brAIn
  now speaks the Builder's protocol, read off its own source: validate and
  logs stream on the command, compile/install/clean are jobs it follows, and
  an install follows the compile and then the upload it queues, so "done"
  means flashed. A device that is offline is compiled now and flashed by the
  Builder when it comes back, and brAIn says so. An older dashboard (no `/ws`)
  still gets the old per-command sockets.

## 2.9.0

**A morning brief worth reading, a reach per voice agent, ESPHome builds on a
current Supervisor, and a Knowledge tab you can find things in.**

### Added

- **Each voice agent chooses its own reach.** When you add an agent — and later
  under **Configure** — pick *Voice assistant* (only what you expose to Assist,
  Home Assistant tools only), *Whole house* (every entity, still Home Assistant
  tools only) or *Full admin* (everything the brAIn chat can do: shell, file edits,
  config, the web). Existing agents keep following the add-on's
  `assist_tool_access`/`assist_exposure` until you choose. `protected_entities`
  and each agent's blocked services still apply at every level. Every agent is
  told its level in its instructions, so it knows what it can reach without
  being walked through it, and a voice-level agent does not go looking for a
  way round an unexposed entity. The way round is closed too: for a voice-level agent,
  templates, the logbook, the room list and brAIn's own read tools only reach
  exposed entities, and house-wide reads (activity, findings, registries) are
  refused — one gate at the MCP server's tool dispatcher.
- **Knowledge tab.** A short explanation of how the memory document, the queue and
  the facts differ, and a real facts browser: every fact (not the few per device
  the old list showed), searchable by device name, filterable by kind and by who
  taught it, sortable, grouped by subject, paged. *Rules you set* lists the checks
  you told brAIn to stop raising.

### Changed

- **The morning brief names things.** It no longer counts the night ("40 changes,
  31 with no recorded cause") — that was the logbook read aloud and nobody could act
  on it. A brief goes out only for something specific: a problem found since the
  last one (with its details and what to do), a serious one still waiting after a
  day, something fixed overnight, a door or window open that is normally shut at
  that hour, or a light left on all night by hand (one an automation turned on is
  on on purpose and is left out). Findings triage held back and `info` notes are
  never read aloud.

### Fixed

- **ESPHome: "Home Assistant would not open an ingress session (Unauthorized)".**
  The Supervisor now refuses add-ons the call brAIn used to open the ESPHome
  dashboard. A new option, `esphome_ha_token` (a long-lived token from a Home
  Assistant administrator), opens it the way your browser does; the ESPHome
  add-on's own port is also tried when you have set one. The message now says
  which of these to set.

## 2.8.1

**The documentation catches up.** No behaviour changes.

### Changed

- The in-panel **Help** tab and the Documentation tab describe the four tabs
  (Home, Ask, House, Help) and the answers every card now takes (Fix it, Add to
  list, Dismiss, Not a problem), where a few sections still named the older
  buttons.
- [bruhautomation.com/brain](https://bruhautomation.com/brain/) is rewritten for
  2.8: new pages for Ideas, ESPHome and Music Assistant, a rewritten Insights page
  covering Refine and Share, a rewritten Findings page, fresh screenshots
  throughout, and the changelog brought up to date from 1.47.
- The add-on README shows the new card, the Share dialog and the Findings feed.

## 2.8.0

**Insight cards: a heading that says what the card is about, Refine, and Share.**

### Added

- **✎ Refine** on every card: say what should change and brAIn regenerates
  that card with the change, keeping what you did not ask to change. By
  default the change is kept for every future run, so the next refresh does
  not undo it; the dialog lists everything you have asked of the card, each
  with a ✕. It replaces **⋯ → Give feedback** and works on cards you asked
  for too. The version it replaces stays in the card's history, and asked
  cards keep history now.
- **↗ Share** on every card:
  - **Copy picture / Download** the card's face (title, answer, numbers and
    chart) as a PNG.
  - **Add card** puts it on the dashboard and view you pick, either the
    whole card or just the chart. It always shows the latest run. brAIn says
    so when a dashboard is kept in YAML or still built automatically, and the
    YAML for pasting it in by hand is still there. This replaces
    **⋯ → Add to dashboard**.

### Changed

- **No more "CUSTOM".** A card you asked for is headed by what it is about
  (its topics, e.g. "HVAC · Humidity"), or the name you gave it. The question
  you typed is no longer repeated on the card; hover the heading or open
  Refine to see it. The summary leads with the answer in bold, and asked
  questions are now told to open with it ("Yes — dehumidify first.").
- **Layout:**
  - The numbers sit in even rows: four across, three for five or six, and
    two on a narrow card.
  - The chart sits straight on the card instead of in a box inside a box,
    and new charts are asked to be fluid, stack side-by-side pairs on a
    phone, and put the legend above the plot.
  - On a phone the title gets a row of its own under the buttons.
  - The foot shows one cost figure: the tokens, with the time taken in
    its tooltip.
  - Tags are edited from **⋯ → Edit tags**.

### Fixed

- **Regenerate on an asked card re-runs it in place.** It used to ask the
  question again and leave a second copy of the card beside the first.

## 2.7.0

**Music Assistant, run from brAIn.**

### Added

- **House → Music Assistant** shows whether brAIn can reach Music Assistant
  and as whom, every player with what it is playing, and every provider with
  the last error it reported. Play/pause, skip, volume and power are on each
  player; stop, clear the queue, rename and enable/disable are under **More**;
  a provider showing an error can be **Reload**ed.
- **Stale players can finally be cleared.** A player Music Assistant
  remembers but has not seen since, such as every AirCast bridge or a
  removed provider's speakers, is listed with why. **Remove** forgets one,
  and **Remove all stale players** forgets them all after showing you the
  list. Home Assistant's registry tools could not do this, because the
  player's config lives in Music Assistant; once Music Assistant forgets it,
  Home Assistant drops the entity by itself. A player still held by a
  provider that cannot remove players is reported as held and can be
  disabled instead.
- **Seven new tools** give Claude everything Music Assistant's own interface
  can do: an overview, a search, a player tool, a play tool, the clean-up
  (a dry run unless told otherwise), a read-only query, and a tool that runs
  **any** command in Music Assistant's API: players, queues, groups, the
  library, playlists, providers and server settings. Scheduled runs may only
  read, and voice keeps using `music_assistant.play_media` on exposed players.
- **No setup.** brAIn connects where Home Assistant's Music Assistant
  integration connects, with the sign-in Music Assistant gave Home
  Assistant. That sign-in covers players and the library. Providers and
  server settings need a Music Assistant admin, so the new
  `music_assistant_token` option takes an admin's long-lived token. A refusal
  for want of one says so. `music_assistant_url` names a server Home
  Assistant is not connected to.
- **Protected entities apply**: a player that is a protected Home Assistant
  entity is not played, changed or removed.

## 2.6.1

### Fixed

- **A finding brAIn decided not to bother you with stays off the Findings
  feed.** Triage holds back rows it looked into and judged not worth your
  time, and they belong under **Looked at** — but the feed was listing them
  under *Needs you* too, with a **Show it anyway** button. Pressing it put
  the finding on a list it already appeared on, so the card stayed exactly
  where it was and simply grew the ordinary row (Fix it, Add to list, …),
  which read as the button doing nothing. Held findings now appear only
  under **Looked at**; **Bring it to the front** there moves one onto the
  feed, where it arrives with the full row of answers.
- **Two automations that are meant to follow each other are no longer
  reported as fighting.** *"'X' and 'Y' keep undoing each other"* fired on
  every pair where one rule sets something and another changes it back
  within fifteen minutes — which is exactly what a motion-on / no-motion-off
  pair, sunset-on / bedtime-off, or a run-for-ten-minutes timer does, every
  day, on purpose. It was marked Wrong three times out of four. It now
  reports a pair only when they have undone each other **in both
  directions**, or when the second lands within a few seconds of the first
  (two rules answering the same trigger, where which one wins is down to
  the order they happened to run).

## 2.6.0

**ESPHome devices, managed from brAIn.**

### Added

- **House → ESPHome** lists every device file in `/config/esphome` with what
  it is and how it is doing: chip and board, online or not, the firmware it
  runs against the version the dashboard would build now, and the Home
  Assistant device it is. Edit a device's YAML in the panel with the output of
  whatever you run for it underneath; **Validate**, **Install** over the air,
  stream **Logs**, **Compile only** and **Clean build files**; start a
  **＋ New device** with its own encryption key, OTA password and fallback
  hotspot; set **Wi-Fi & secrets** without a value ever being shown; and
  **Delete** into `archive/` the way the dashboard does.
- **Thirteen new tools** let Claude do the same from the chat, the terminal
  and voice — list, read, write, create, delete, validate, compile, install,
  update through Home Assistant, clean, read logs, follow a build, set a
  secret. Scheduled runs may read, validate and read logs; nothing unattended
  writes a file or flashes a device.
- **Every save is undoable** with `brain undo` (the file goes through the
  same edit journal), and a file saved from the ESPHome dashboard since you
  opened it is refused rather than overwritten.
- **No setup for the ESPHome add-on**: brAIn finds it through the Supervisor
  and reaches it through Home Assistant's own ingress. A dashboard elsewhere
  is named with the new `esphome_dashboard_url` option. When no dashboard can
  be reached the tab says why, editing keeps working, and a waiting firmware
  update can still be installed through Home Assistant's update entity.
- **Protected entities apply to firmware**: a device carrying anything on
  `protected_entities` is not flashed or deleted, and the refusal names it.

## 2.5.2

**One row of answers on every card.**

### Added

- **Dismiss is on every answerable card**, and it is the press that was
  missing: "ignore this, and you may bring it up later". It was *Later* behind
  the ⋯. It settles nothing and teaches nothing; brAIn brings the card back
  later if it is still true, sooner the more it matters, and the toast says
  when. The filter that holds them is called **Dismissed**. *Not a problem* is
  the other no, and stays the one that is for good.

### Changed

- **Every problem card offers the same four presses, in the same order**: *Fix
  it* where brAIn could make the change itself, then *Add to list*, *Dismiss*
  and *Not a problem*. 2.5.0 gave each kind of row its own words — *Replaced
  it*, *It's back*, *It's off on purpose*, *It's normal here* — and the row had
  to be read afresh on every card, which is what "this all feels really
  complicated" meant. What a situation decides now is the reason the *Not a
  problem* box opens with, never the buttons. *I've already fixed it* and
  *Check again* moved behind the ⋯. A guess offers *Yes · No · Dismiss*, a
  suggestion *Make the change · Try it for a week · Dismiss · No thanks*.
- The notification buttons carry the same words.

### Fixed

- **The card leaves when you press.** A case press repainted the feed before
  the findings list had been re-read, so for a moment the row that had just
  been moved was drawn off the stale list as an old-style card with different
  buttons under the case that had just gone. The press answers with every
  list it moved and the tab is painted from one consistent read.

## 2.5.1

**Accepted work is off the feed, and the feed is called Findings.**

### Changed

- **The pane is called Findings.** The Home group's first tab was itself
  labelled *Home*; it is *Findings* now (Home → Findings), and the docs follow.

### Fixed

- **A chore no longer renders on the feed.** A finding moved to the to-do list
  came back beside the real findings as *Broken · Device check · battery is
  low* over *Done · Remove* — a card that read as a finding with no way onto
  the to-do list, which is what was reported. The feed (`cases.FEED_KINDS`)
  now lists problems, suggestions and guesses only; what you have accepted
  lives on the **To-do** tab with its own count, and the feed's badge stops
  counting it. Every finding on the feed still offers its way onto the list,
  its fixed ending and its dismiss.

## 2.5.0

**Cards you can answer at a glance — and the buttons that fit them, on every surface.**

### The Home feed

Every card offered the same three buttons — *Do it*, *Not now*, *Wrong,
because…* — and they were the wrong three: a yes/no question wore a button
called *Do it*, a flat battery led with a press that promised brAIn would do
something, the dismiss was sometimes the one control that had wrapped out of
sight, and the plan a fix run had written was not on the card at all. The
buttons are decided from the case now, once, and rendered wherever the case
appears:

- **A battery** or anything else that needs your hands: *Add to to-do ·
  Replaced it · Not a problem*. **A device that has gone quiet**: *Add to
  to-do · It's back · It's off on purpose* (which tells that check to stop
  reporting the device). **A stuck sensor**: *… · Check again · It's normal
  here*. **Something brAIn could change**: *Let brAIn fix it* leads, and its
  first step is still a plan you consent to. **A plan waiting**: *Apply ·
  Don't change it*. **A guess**: *Yes · No*. **A suggestion**: *Make the
  change · Try it for a week · No thanks*. **A chore**: *Done · Remove*.
  **A change brAIn made**: *Got it*, and *Undo the fix* while it can be.
- **At most three buttons, and one of them is always a way to say no.** Later
  and the rare verbs sit behind the ⋯.
- **Things are called by their names.** "Laundry Room Countertop · Laundry
  Room", not `light.laundry_room_countertop`; the id is in the tooltip, and
  every id a Resident claim, a fix or an evidence row mentions is rendered as
  the name the last checks pass saw for it.
- **The face of the card is what you need to answer it.** A long explanation
  is cut at a sentence with *More*; what brAIn read, what could be done, how
  sure it is and what looked at the finding first are behind *Why brAIn
  thinks so*, closed until you open it. The Resident is asked for a claim
  under twenty words, three sentences of detail, friendly names and no
  millisecond timestamps.

### The same answers in Home Assistant

The Repairs entry for a finding shows the card's own buttons — *Add it to my
to-do list* and *Got it* joined *I've fixed it*, *Not a problem here* and
*Remind me tomorrow*, whichever fit that finding — and a notification's
buttons are the same list. One press, one meaning, on every surface.

### No more "ran out of room"

The panel sends no turn cap on any run it starts. The Resident's first look
ran under a cap of four, a structured reply is itself a turn, and a look that
needed one more try ended `max_turns` — spent, unfiled, and a fault in the
next report. The wall clock bounds a run now. And a run the API refuses with
*529 Overloaded* is tried once more after a pause, inside its own clock,
rather than ending as an error with fifteen minutes of budget unspent.

## 2.4.0

**Ideas, on a page of their own — and cards that say whose fix it is.**

### Ideas: the cards brAIn thinks this house is missing

Onboarding studies a home once and proposes a card set, and that was the
only moment brAIn ever offered an idea of its own. Everything after it was
yours to think of. So a house that has since grown a solar array, a heat
pump and four months of history went on generating whatever was chosen in
its first twenty minutes.

**Home → Ideas** is a page of proposals, separate from Insights on purpose:
an idea costs nothing until you take it, where a card costs a run every
refresh interval for ever. That split is what lets the page be generous.

Each idea says three things — what the card would be called, **why this
house** (the rooms, meters and numbers it actually found), and **what it
would answer** every run. Take one and it becomes an ordinary card on
Insights; say "not for this house" and it is never suggested again.

- **Press "Suggest ideas"** whenever you want one now. It skips the usage
  budget, the same promise every by-hand run makes.
- **A weekly pass** tops the page up on its own, past every gate the
  scheduler already keeps (insights off, no credential, paused, budget
  spent).
- Nothing is proposed twice: a card this home already has, however it came
  to have one, and every idea already answered are both consulted on every
  pass.
- An empty page says **which** silence it is — nobody has asked yet, the
  last look failed, or brAIn looked and had nothing to add. Only the middle
  one is a fault.

### Cards say whose fix it is

The fix block on a finding was headed "You'd need to" or "brAIn would" —
words that only work as the start of the sentence under them, set in a
style that reads as a heading. Every `fix` a check writes is already a
capitalised imperative, so a card rendered *YOU'D NEED TO  Turn it back
on…*: two subjects, one of them shouting.

- The heading is now **How brAIn would fix it** or **How you'd fix it**,
  and it sits above its sentence rather than in front of it.
- The Home feed could not tell the two apart at all — it said "You'd need
  to" on every card, including ones brAIn could act on. It carries the
  answer now.
- **"What Do it would do"** is **"What could be done"**. *Do it* means a
  different thing per card — it writes the change on a suggestion, and on a
  problem it moves the row to your to-do list and performs nothing — so a
  heading naming the button promised, on the commonest kind of card there
  is, that pressing it would carry out the list underneath.
- **Fix it stopped claiming it had already fixed it.** The press has bought
  a read-only plan since the plan step landed, and its tooltip still said it
  would "make the change in Home Assistant" while the toast said brAIn was
  making it. The name stays — Apply is a step inside that flow — and what
  changed is the claim that it had already happened.

## 2.3.0

**Talk, and four tabs: a rule in a sentence that is simulated before it is
offered, a Reply button that continues the case from a lock screen, an
answer with a shape for automations, one event catalogue, voice that sees
what you expose, and a panel with four tabs instead of eight.** Phases 3 and
4 of the AI-first plan.

### Added

- **A rule in a sentence** (`panel/authoring.py`). *"Whenever the front door
  opens after dark, turn the hall light on"* used to get a refusal card; it
  is drafted now (reading tools only), **simulated** over the last month and
  graded against what you did yourself over the last fortnight, and offered
  on Proposals with the case in one sentence — *would have fired 9 times, 5
  in the last 14 days, you had already done the same on 4, you did the
  opposite on 1*. **Do it** writes it through the same write-reload-verify
  path every proposal takes and **Try it for a week** is the ordinary trial.
  Whether a sentence is a standing rule or a one-off is the model's call
  and one run answers it; a one-off still arms and switches itself off.
- **Reply** on a finding's notification (`notify_router.ACTION_BEHAVIOUR`,
  `server._reply_to_finding`). The companion app opens its own text box,
  what you type reaches the Resident with the finding it was typed under,
  it looks (reading tools only) and answers as the next notification about
  the same finding, with the same buttons. Nothing about a reply settles
  anything, and a reply brAIn could not look into still gets an answer
  saying so.
- **`brain.ask`**: a `question`, an optional JSON `schema`, and the answer
  as **data** the CLI validated against that schema, beside the text.
  Read-only by default; `tools: house` lets it act. `brain.run_task` also
  returns `data` when a schema is given.
- **One event catalogue**: `brain_case` when a case opens, `brain_case_ended`
  when it leaves the feed, `brain_change` when brAIn changed something in
  the house — each carrying the case — beside the `brain_finding` and
  `brain_learned` events earlier releases fired.
- **Voice sees what you expose** (`assist_exposure`, default `exposed`;
  `scripts/brain_exposed.py`). Home Assistant's own Settings → Voice
  assistants → Expose switch now decides what voice is shown and may read or
  act on, applying Core's own default list for anything nothing has settled —
  a lock is never exposed unless you expose it. The area map voice is given,
  every read and every act in the MCP server all read one module, so they
  cannot disagree; an exposure that cannot be read empties the map and
  refuses acting rather than guessing, and `assist_exposure: all` is the
  whole house, which is what every release before this one gave voice.

### Changed

- **Four tabs** — Home (the feed, Insights, To-do, Proposals), Ask (the chat
  and the terminal), House (Knowledge, Activity), Help (the docs) — with the
  panes inside a tab on a strip under the bar. Every pane keeps its name and
  its ids, so nothing bound to one moved; the one-row bar now fits down to
  1100px, measured rather than guessed.

## 2.2.0

**Tools and Memory v2: what brAIn has measured becomes tools every run can
call, memory gets a facts store with provenance underneath the document, a
correction finally reaches the rule it corrects, and the terminal and the
chat teach memory the way voice already did.** Phase 2 of the AI-first plan.

### Added

- **Measurements are tools** (`what_is_normal`, `room_physics`,
  `appliance_status`, `house_rhythm`, `door_habits`, `habits`,
  `simulate_automation`, `recall`). Every store the checks read is readable
  by the analyst, the chat, voice and a fix run, over the panel's own
  routes so there is one implementation of each answer.
- **A facts store under `memory.md`** (`panel/facts_store.py`). Every line
  that reaches the memory inbox is also filed as a fact tagged with its
  subject — an entity, an area, a person, the house — carrying its source,
  its date and the run that produced it. Retrieval hands a run the core
  facts plus the ones about the entities it is reading, so an insight prompt
  carries a fraction of the memory bytes it did and the document is no
  longer sent whole. The Knowledge tab lists them under **What brAIn
  knows** with the subject, the source and the date on each row, a
  **See the run** that opens the conversation that learned it, and a ✕ that
  forgets the fact from every future prompt and leaves the document alone
  (`GET /api/facts`, `POST /api/fact/{id}/forget`; `/api/habits` and
  `POST /api/simulate` are the two routes the new tools read).
- **A correction reaches the rule it corrects.** Wrong on a check's finding
  writes a standing exception for that entity under that check, and
  `dev.frozen`, `dev.implausible`, `chore.waiting` and `base.unusual`
  consult it before filing — the loop the Wrong button always promised.
- **The terminal and the chat teach memory** (`scripts/brain-memory-extract.py`,
  a `Stop` hook). A cheap extraction over each turn of a person's own
  conversation queues durable facts, corrections and stated intents to the
  memory inbox; machine-driven sessions are skipped by their claimed
  session id, and `learning: false` switches it off with the rest.

### Changed

- **One habits module** (`panel/habits.py`). The three ledgers keep their
  files and lose their private arithmetic: the shape of when something
  happens — days, share, circular median, band, still happening — has one
  implementation, and `habits(entity)` answers it for any entity. The
  clock arithmetic it borrows is `panel/circular.py`, a leaf `rhythm`
  re-exports, and the join over the three ledgers is `panel/habit_lookup.py`:
  the first cut closed an import ring (`habits → rhythm → house → routines
  → habits`) that CodeQL reported and nothing else could see.

## 2.1.0

**The Resident: brAIn watches the house's own event bus, takes a cheap first
look at everything before you are shown any of it, investigates what
deserves it, and files what it finds as one kind of thing — a case — with
three endings.** Phase 1 of the AI-first plan.

### Added

- **Signals, not rules deciding** (`panel/signals.py`). Every house-check
  row, baseline deviation, thermal or appliance event, a state change on an
  entity that matters, a trace error, an override, a person arriving or
  leaving, a reply to a notification and the morning window becomes a
  signal with a salience that orders and never decides. A checks pass hands
  its rows over instead of awaiting triage, and sub-threshold baseline
  deviations — three spreads out, where the check itself needs six — ride
  with them, computed from what the pass already fetched.
- **The event bus** (`panel/eventbus.py`). A WebSocket subscription to
  Home Assistant's `state_changed`, `automation_triggered` and
  `call_service`, with a reconnect ladder and a per-second ceiling that
  counts what it dropped rather than hiding it. The quiet hours it reads
  and the entity ids it knows are refreshed on a timer, so a house that
  measures its own bedtime a fortnight in is not held to the fallback.
- **The first look** (`panel/resident.py`, `server._resident_loop`). Haiku,
  every ten minutes and within a minute on a hot signal, answers
  `ignore | watch | investigate | act` for a batch — a protected entity, a
  safety device or a hot signal can never be ignored, whatever the model
  says — and Sonnet investigates only what it named, at most two per look,
  with reading tools, writing a case with a claim, evidence and actions that
  each say what consent they need. `act` on a hot safety signal files a
  critical case and notifies; **nothing on this path calls a service**. The
  three gates every scheduled run answers to — a credential, `auto_enabled`,
  the usage budget — hold the batch rather than spending it, and a batch
  nothing has looked at within `triage.STALE_S` surfaces saying so.
- **Cases** (`panel/cases.py`, `GET /api/cases`, `POST /api/case/{id}/{verb}`).
  Findings, hypotheses, proposals and chores are one list with one
  vocabulary — problem, opportunity, question, chore, change — and three
  endings: **Do it**, **Not now** (the Resident chooses when it comes back
  and says so), **Wrong, because…**. The rare verbs live behind ⋯. Each
  ending fires exactly one of the endings that already existed, so a case
  answered on the feed teaches brAIn what the same press on the old card
  did. Every store, mirror, Repairs issue and `todo.brain` row is unchanged
  underneath.
- **A budget ledger** per tier per day: the first look never stops on it
  (only on the usage tracker), investigations queue past their allowance,
  and nothing on the top tiers runs unattended past its. Both halves ride in
  `/api/diagnostics` under `resident` and `eventbus`.

### Changed

- **The Home feed.** The Findings tab is called Home and renders cases: the
  kind, the severity, the confidence and stakes in words, the claim, the
  evidence, what *Do it* would do and the consent each step needs, and the
  three endings inline. Anything live that no case covers is still shown
  beneath, because a case list that could not be read must not render a
  house with problems as a house with none. The foot says what the day
  cost: looked, investigated, changed, watching. The badge counts open
  cases, one derivation for the tab and `/api/status`.
- Triage is retired into the first look — a filed row the look ignores is
  held with its reason and still carries *Raise it anyway* — and its
  per-day cap now counts first looks.

## 2.0.0

**brAIn 2.0 begins here: every Claude run is planned by job rather than by
one global model, the analyst answers in a schema instead of prose, the card
design system is a stylesheet instead of a kilobyte of hex per run, and a
set of quiet bugs — a memory queue that lost guesses, a memory excerpt cut
mid-character, a prompt budget sized for the wrong cap — are gone.** This is
Phase 0 of the AI-first plan in `docs/design/brain-ai-first.md`; the
resident attention loop, the measurement tools, standing automations by
sentence and the four-tab panel follow as their own releases.

### Added

- **A thinking dial** (`thinking`: light / normal / generous, ⚙ → Insights).
  *Light* steps down only the jobs where being wrong is cheap — a card, a
  question — and never the run that applies a change; *generous* steps up
  only the reasoning jobs, never a naming call. It rides `--effort` where
  the installed CLI takes it, and where it does not the flag is dropped and
  the run retried: the request is optional, the run is not.
- **`brain.run_task` takes `tools: full | house | read_only`.** The scope is
  derived from the analyst's own lists at run time, reaches every Claude
  invocation the listener makes (the run, the landing and the retry), and a
  scope that cannot be read refuses the run and says so rather than
  widening it.

### Changed

- **Haiku looks, Sonnet thinks, Opus acts, Fable is a press**
  (`panel/model_plan.py`). Every scheduled and pressed run used to call one
  `model` option, so triage — a yes/no over a hundred rows a day — cost what
  a repair cost, and a repair ran on whatever was cheap enough for triage.
  Each job is planned now: triage, naming, the memory consolidator and the
  brief on Haiku; cards, plans, the weekly report, study, voice and tasks on
  Sonnet; the fix that changes a house on Opus at its highest effort. **A
  typed `model` still overrides every job**, exactly as before, so nobody's
  configuration changes meaning. The top tier is reachable only from a
  press and never from a timer: a scheduler cannot name it. The shell half
  — the consolidator, study, both listeners — reads the same table through
  `/data/.brain_env`, printed by `model_plan.py` itself at boot rather than
  copied.
- **Structured answers** (`--json-schema`). Triage verdicts, fix plans, fix
  results, intent configs, curiosity answers and the card contract each
  carry a schema, so a reply that does not fit is refused by the CLI rather
  than parsed out of prose by a pattern that was right most of the time. A
  CLI too old for the flag falls back to the text it always returned, and
  the journal row says which flags were dropped.
- **The card palette is CSS, not prompt** (`categories.CARD_STYLES` /
  `inject_styles`). About 1.5 KB of hex was re-sent on every card run and
  copied into every card's HTML; the stylesheet is injected into the saved
  card once and the contract names `var(--c1)` and its neighbours.
- **Triage is capped per day** (`triage.MAX_PER_DAY`), so a house that
  files two hundred rows in an afternoon spends a bounded number of runs.
- **A study session carries a runaway cap** (60 turns; `0` still means
  none) and reads its model below the env source, so the option reaches it.

### Fixed

- **The hypothesis queue stopped losing guesses.** The panel, a study
  session, the consolidator and `brain memory` each rewrote
  `hypotheses.jsonl` with nothing between the read and the rename, so a
  guess appended in that window was gone — not corrupted, gone, with
  nothing raising. All four take one flock now (a sidecar `<store>.lock`,
  because a replace swaps the inode out from under a lock on the store
  itself), and the knowledge and feedback ledgers take the same lock around
  every read-modify-write. A lock that cannot be taken never refuses the
  work. The card prompt renders dismissed questions and dead ends as one
  deduped list, keyed on the claim, with the homeowner's reason winning.
- **The memory excerpt in `/config/CLAUDE.md` cuts between lines.** It was
  `head -c 4096`: mid-fact, mid-character on any accented name, and never
  reaching the Device notes a run most needs. It keeps every section's
  heading and first line before any section gets a second, says when it
  trimmed, and defaults to 16 KB (`BRAIN_CONTEXT_MEMORY_BYTES`).
- **The insight prompt's memory budget follows `memory_max_kb`.** It was
  sized for the default and not the schema's ceiling, so a house that
  raised the cap — which is what the consolidator's own "the document is
  full" message tells it to do — had every insight prompt cut mid-fact by
  the one budget that exists to prevent that.

## 1.61.0

**Fix it says what it would change before it changes it and can put it back, a
finding waiting on you is a Repair, only what cannot wait rings your phone,
and the Settings dialog is five sections instead of one scroll.**

### Added

- **A fix can be undone from the card.** Every file the run edited under
  `/config` goes back and the domains they belong to are reloaded — out of the
  same edit journal `brain undo` reads in the terminal, through the same
  reverter, so there is one answer to "put this file back" rather than two.
  The service calls it made are **listed and never reversed**: a call records
  what was asked for and not what the light was doing beforehand, so putting
  one back would be a guess acted on in your house. The card says which is
  which before you press — *brAIn changed 2 files and made 3 service calls* —
  and a fix that ran before the add-on recorded that window says **that**
  instead of claiming there was nothing to put back. This is not the toast's
  five-minute Undo: it sits on the card for as long as the finding is waiting
  to be read, because bytes on disk are not a mis-click. `brain findings`
  carries the same four presses — `fix`, `apply`, `cancel` and `undo` — and
  prints the plan's steps, so applying from a terminal is not a press in the
  dark.
- **A finding waiting on you is a Repair.** The Findings tab is behind ingress
  and Settings → System → Repairs is where Home Assistant puts the things that
  need a person — read by people who never open the brAIn panel. Every
  mirrored row that is a *decision* (`open`, `needs_you`, `failed`) now raises
  one, carrying what it is, what brAIn measured and what you'd need to do,
  with the tab's own three endings behind it: **I've fixed it**, **Not a
  problem here** (with the reason box, which is the half that teaches) and
  **Remind me tomorrow**. A press writes the same request a tick in the To-do
  app writes, so an ending means one thing wherever it was given. `fixing` and
  `fixed` raise nothing — the first is a repair brAIn is running and the
  second's one honest answer is "Got it", which is not a verb a request can
  carry — and neither does `info`: Repairs is the list of things that need a
  person, and a row nobody has to act on is how the page that holds the row
  that matters stops being read. Capped at 25, oldest first, so a bad week
  cannot fill somebody's Repairs page. The issues are **state, not news**:
  Home Assistant throws non-persistent issues away when it boots, so they are
  reconciled against the mirror on every poll rather than diffed once —
  re-raised when a check refreshes the number in a row, taken down the moment
  the row is answered anywhere, and held down between your press and the
  add-on applying it, without which the dialog reappeared the second it
  closed.
- **Only what cannot wait rings your phone, and it asks again until you
  answer.** Every finding above `findings_notify_min_severity` was pushed once
  and never again, so the floor was the only dial there was: turning it down
  to hear about a freezing pipe let a dying battery through the same door, and
  turning it up silenced both. A row is now **escalated**, **notified once**,
  or **quiet**, decided from its severity *and* the urgency of the check that
  raised it. Escalated is `critical` and urgent — a leak, a freeze, a hub that
  has stopped answering. It goes out immediately, quiet hours or not, and then
  **asks again**: one hour, four hours, twelve hours, three reminders and then
  it stops, with the last one saying it will not ask again. Each reminder says
  which repeat it is and how long the problem has been open, and carries the
  same buttons and the same tap-to-open-the-panel every finding notification
  does. Answering it in any way — fixed, wrong, snoozed, moved to your to-do
  list, or the check simply no longer reporting it — stops the reminders at
  the next pass, and the ladder is written to disk after every message so a
  restart resumes the rung it was on. Notified once is what every release
  before this one did. Quiet is not lost: a row under the floor reaches no
  phone and is still on the Findings tab, in `todo.brain` and in Repairs —
  places you look, rather than places that interrupt.
- **A check for the updates waiting to be installed, on trial.** Nothing in
  brAIn noticed that Home Assistant Core, the OS, the Supervisor or an add-on
  had an update waiting — the most common thing a person opens Home Assistant
  to check by hand. The checks snapshot asks the Supervisor for
  `/available_updates` inside the gather it was already making for backups,
  add-ons, the host and Core, so it costs no extra wait; it is its **own**
  snapshot key rather than a field on `supervisor`, because a Supervisor that
  listed its add-ons and refused this one has answered every other system
  check and not this one. An empty list is a real answer; a refusal leaves the
  key unavailable and the check does not run, because *"I could not look"* may
  not read as *"you are up to date"*. `sys.update_pending` files **one** row
  however many updates there are — installing them is a single visit to one
  screen — with the same sentence every pass and the count that changes every
  week in the detail. Its urgency is `whenever`: an update waiting at 23:00 is
  the same update at 08:00. **It ships in `checks.SHADOW`**, running where
  nobody can see it and filing to the shadow store until its numbers say it
  should move, which is a code change somebody makes reading them. The corpus
  is what surfaced the one real defect on the way: a frozen entry predates the
  new key, so the check is skipped on it — the honest answer — and the replay
  had been passing `run_all`'s per-check skip map through under the same word
  it used for an entry it refused to grade, rendering both frozen houses as
  skipped with nothing scored. `entry_skipped` separates the two claims, and
  the line says how many checks could not look.

### Changed

- **Pressing Fix it no longer changes anything.** It used to send Claude at
  your house on the press, with nothing on screen first about which entity,
  which file or which automation was about to move. The press now buys a
  **read-only** look — it holds reading tools and cannot act, whatever it is
  asked — which confirms the problem is still real, works out the cause, and
  comes back with the steps it *would* take (which file, which entity, what it
  becomes), one sentence on what could go wrong, and whether software should
  be making this change at all. Those land on the card with **Apply** and
  **Cancel** under them. Apply is the one press that changes the house, and
  the run it starts is told to carry out exactly the steps you read — if the
  house has moved on or a step turns out to be wrong it stops and says so,
  rather than substituting a change nobody agreed to. Cancel leaves the
  finding exactly as open as it was and **keeps the plan**, because it cost a
  Claude run and reading it again should not cost a second one. A plan that
  needs your hands, or that brAIn will not make itself, offers no Apply at
  all: a button that cannot help is worse than the sentence.
- **`brain.check` runs the house checks now, and `button.brain_run_checks`
  presses it.** The pass is the one thing in the add-on with an hours-long
  timer in front of it, so "I just fixed that, is it clear yet" had no answer
  but waiting. It rides the request queue the endings already use, which is
  what keeps the order right: an answer given in the same breath is applied
  *before* the pass, or the pass re-files what it just settled. Two asks in
  one drain are one pass, and a pass already running consumes the request and
  says so rather than queueing a second look at the same house. The button
  sits on the brAIn System device, so a dashboard, an automation and a voice
  command all land on one implementation.
- **`findings_notify_min_severity` now defaults to `critical`**, which is what
  makes the tiers mean anything: a dying battery waits on the tab instead of
  ringing a phone. Set it back to `serious` for the old behaviour — the option
  says so, and nothing else about your configuration changes. ⚙ → Diagnostics
  says what is escalating, when the next reminder is due and how many have
  gone out, beside the quiet-hours hold queue.
- **The Settings dialog is five sections, and three of them are shut.** ⚙ was
  one flat scroll of a dozen headings with a paragraph of prose under nearly
  every control — 5,910px of scrolling at 390 and 3,837 at 1,200 — so the
  commonest visit (change the model, read the budget, check the login is still
  good) meant scrolling past the corpus capture and the rehearsal to reach it.
  It is now Claude account and Insights open, with Terminal & chat, Generation
  defaults and Advanced behind a press: 1,946px and 1,372px. Advanced holds
  Diagnostics, Problems, Capture, the deep check and the rehearsal, and its
  five reads run when you open it rather than every time you open the dialog —
  two of them start a three-second poll, so the old shape paid for a request
  every three seconds behind a section nobody had looked at. Each section
  remembers whether you left it open. Prose past two sentences moved onto a
  **?** beside the control it is about, which is what a tooltip is for: right
  for something wanted once, wrong as the only copy of something wanted every
  time. The one sentence that stayed on the page is the sharing box's warning
  that `/config` rides into Home Assistant backups — a credential leaving the
  add-on is a fact you meet before pressing, not one you go and ask for.

### Fixed

- **Every dropdown and number box in ⚙ stopped zooming iPhones.** The panel's
  16px text floor is a bare `select` / `input[type=…]` selector, and the
  dialog's own 13.5px rules are class-qualified and outrank it — so focusing a
  picker in Settings zoomed the ingress iframe in and left it there, which is
  the exact failure that floor exists to prevent, reached by the one route it
  could not reach.

## 1.60.0

**The usage sensors renew their own credential, and a finding says what to
do about it in this house.**

### Added

- **The usage tracker renews the account sign-in itself.** The account
  sign-in's access token lives a few hours, and brAIn waited for Claude Code
  to mint the next one "on its next run". On a box that also holds a pasted
  token or an `ha login` one — most boxes that followed the popover's own
  advice — every run is handed *that* token and never opens the account
  credential, so it lapsed a few hours after the sign-in and stayed lapsed
  for ever: twenty-seven runs in a day, none of them renewing it, four
  sensors unavailable the whole time under a verdict saying nothing was
  wrong. The tracker now makes the same renewal request the CLI makes (read
  off the installed binary, not remembered) and writes the answer back the
  way the CLI writes it, so "between refreshes" is minutes long. It stands
  down while the panel's guided sign-in is running, because that flow reads
  the credential file changing as the sign-in having succeeded.

And four things the Findings tab was missing:

- **Stop raising these.** A rule wrong about your house had exactly one
  answer — Wrong, one row at a time — which settles one wording and leaves
  the next pass to make the same mistake in new words. The scorecard line now
  offers the press on any producer that has been wrong three times and right
  never, the Wrong form carries the same box for the row in front of you, and
  muting takes the producer's open cards off the list and files nothing from
  it again. Nothing is settled and nothing goes into memory: it is about the
  rule, not the house. A *Not raising* line carries the press that reverses
  it; nothing comes back until the producer reports it again.
- **The conversation can write "What you'd need to do".** Discuss a finding
  and, once Claude has worked out what to actually do, it offers that beside
  the endings; pressing it puts the sentence on the card (*from your
  conversation*) and leaves the finding open. The card also says when the
  look before it was shown wrote the instruction (*written after looking*).
- **Claude can read the Findings tab and brAIn's own health.** Two read-only
  tools, `get_findings` and `get_health`, so the chat, a voice command and
  any card can answer *what needs attention* and *is brAIn OK* from the
  same list and the same verdict the panel shows, rather than guessing.
- **A finding notification opens the panel.** Tapping one landed on Home
  Assistant's front page with the row three taps away; on the companion app
  it now opens brAIn's own panel.

### Changed

- **"Wait" has a clock on it.** A verdict whose remedy is to do nothing is
  only true while waiting can work, so `oauth_token_awaiting_refresh` that has
  stood for more than three hours stops counting as fine: the health sensor
  says so, the popover says so, and the add-on log says what the renewal ran
  into. A renewal Anthropic refuses is a session that is over, reported once
  as `http_401` with the remedy — sign in again — and never asked again with
  that credential.
- **"What you'd need to do" is written by the run that looked.** Every row of
  a kind carried the same sentence the rule writes for all of them — "check
  its power and its connection (batteries, Wi-Fi, the hub it pairs through),
  then reload its integration" — which is useless to somebody holding the
  device. Triage already looks at each finding with Home Assistant's own
  tools before you are shown it; it now says what to do about *this* device
  on *this* integration in *this* house, and the card carries that. A row it
  writes nothing for keeps the card it always had.

### Fixed

- **brAIn no longer files a device finding about its own sensors.** "brAIn
  Usage Limits has been unavailable for more than a day — check its
  batteries" was the add-on reporting itself under somebody else's remedy;
  the health verdict is where that belongs, with the switch named.
- **A report lists a missing measurement once.** Five climate checks skipped
  on "snapshot is missing thermal", the snapshot row, and the Rooms store
  were seven rows about one fact; the checks a missing key took down are now
  named on that key's own row.

## 1.59.0

**The usage sensors ask when the number has changed, instead of every five
minutes on the off-chance.**

### Added

- Diagnostics carries `usage.nudged_at`, so "the figure is 40 minutes old"
  and "nothing has run since Tuesday" are different reports of the same
  number and only one of them is worth looking into.

### Changed

- **A usage figure only moves when a run spends tokens.** The tracker was
  polling your account every 5 minutes — 288 requests a day to find a
  changed answer on the handful of occasions anything had run, against an
  endpoint Claude Code itself calls only from its `/usage` screen, on
  demand, never on a timer. The heartbeat is **30 minutes** now, and
  freshness comes from the event instead: brAIn touches a file when any
  Claude run of any kind finishes and the tracker asks within seconds.
- **That is also the only moment the credential is certain to work.** Your
  access token lives a few hours and Claude Code mints the next one from
  the refresh token *as part of a run* — nothing else on the box can — so a
  house where nothing has run has nothing to ask with, however hard it
  polls. Asking right after a run is asking at the one moment both halves
  are true.
- **A burst of runs is one request.** A checks pass that triages, files and
  heals is several runs in a minute, which is one thing that happened to
  the figure; there is at most one request every two minutes however many
  runs land.
- **A rate limit or a failure backoff is still served whole.** Those waits
  exist because asking again cannot help, and a finished run is not news to
  an endpoint that has just refused us — a nudge may only ever shorten the
  ordinary cadence, never a promised quiet.

## 1.58.0

**Three things a real report showed, all of them brAIn being wrong about a
house that was fine.**

### Fixed

- **The outdoor reference could be a dew point, and every room's physics was
  measured against it.** A weather integration publishes a dew point, a
  feels-like, a wet bulb and a heat index, all carrying `device_class:
  temperature` with no area — which is exactly the branch the reference
  falls through to — and `dewpoint` sorts before `temperature`, so the
  alphabet chose it. A dew point sits well above the night air and moves
  with the humidity, so every loss rate in the house was wrong. Derived
  readings are refused now, in both halves of the pick and as rooms; a house
  with nothing else says it has no reference rather than using one that
  cannot work.
- **"Losing heat faster than it can" now refuses a fall that ends BELOW
  outdoors.** A room cooling toward the outdoors approaches that reading and
  cannot pass it — that is the law the whole model is — so a span that ends
  under it disproves its own premise: this is outdoors, or being cooled on
  purpose, or the reference is wrong. It is what filed *"Irrigation is
  losing heat faster than it can"* about a pump manifold that fell to 47.6°F
  against a reference reading 59.5.
- **A usage figure that is briefly missing is not brAIn being unwell.** Your
  access token lives a few hours and Claude Code mints the next one itself
  on its next run — the pill says so and shows its own estimate in the gap —
  and that was making `sensor.brain_health` go `degraded`, raising a Repairs
  issue and writing a problem report, several hours out of every day. Same
  for an API key, which has no window to report and never will, and for the
  usage endpoint's own rate limit, which brAIn answers by waiting. Anything
  naming something *you* can do is still a fault.

The health fixture had written `limits` down as a bare string for four
releases where the code produces a dict, which is why `if usage.get(...)`
passed on it and nothing could see that every code was being reported as a
fault. It is copied from a real report now.

## 1.57.0

**Every finding is looked at before you see one, not just the ones a rule
filed.** 1.55.0 put a Claude run between filing and surfacing and then
excused four of the five producers from it, on the argument that an
insight run, a study session and the fixer had each read the house before
they filed anything. That is about the wrong question. Those runs were
asked to write a card, to study a topic, to make a repair — a finding is
the side channel they drop what they noticed into on the way past, and
nothing anywhere asked them whether it was worth a person's evening.

### Added

- ⚙ → Diagnostics carries how long the oldest row still waiting has waited.
  A queue nobody can see is a queue that silently swallows.

### Changed

- **All five producers file through the same gate now**: the house checks,
  an insight run's `findings`, a study session's, whatever the fixer
  noticed while it was in there, and the rows a "Check again" press turns
  up. A producer's name is context in the prompt now rather than a reason
  to skip the question.
- **The look runs every minute rather than once a checks pass.** Four of
  the five producers do not run a checks pass, so a row waiting hours for
  one is a row nobody is shown. It reads whatever is waiting, so whoever
  drains next picks up what anybody filed.
- **What does not fit one run now WAITS for the next one** instead of
  surfacing unchecked. Surfacing the overflow spent the cap on exactly the
  rows this exists to catch, on the busiest houses first; the queue is
  taken oldest first, so nothing loses the same lottery twice, and a row
  nothing ever came back for still surfaces after an hour saying so.
- Unchanged, and the reason all of the above is safe: **silence surfaces.**
  Not signed in, runs paused, the budget spent, the run failed or came back
  unreadable, a row it skipped — every one of those still ends with the
  finding on the list marked *Not checked first*, and why.

## 1.56.0

**The Activity tab says what happened, not every time a value changed.**
You said it had basically zero utility, and it did: it was Home Assistant's
own logbook with a cause column added, which on a real house is hundreds of
rows an hour of a sensor reporting a number. Nobody thinks in state changes.

### Added

- **It says when the house was empty**, above the rows it is the context
  for. A person brAIn never saw change is not a person who was out, so it
  stays silent unless it really knows.

**And one button: "What does this add up to?"** One Claude run over the
window you are looking at, for a paragraph rather than a list read back. It
is a *press* — a run behind a tab that refreshes on arrival is a bill nobody
asked for — and the answer is kept against the window, so coming back is
free. It writes about the house and never about the person.

Everything else on that tab is still arithmetic over one fetch: opening it
costs nothing, however often.

### Changed

- **A run is one row.** The TV paused for an ad break and switched off three
  hours later is one episode of *three hours*, not four rows. A door opened
  twice in a minute is one trip through it. A motion sensor is **counted** —
  "9×, 14:02–14:11" — because a momentary sensor's duration is an artefact
  of when it last happened to fire.
- **Sensor readings are not rows at all**, and the foot says how many were
  left out. A list that silently drops nine tenths of its input is one
  nobody can trust.
- **It is sorted into the parts of a house you would go looking in** — locks
  and safety, people, heating, doors and blinds, media, cameras and motion,
  lights and switches — each with a line saying what is in it. A section
  with nothing in it is not drawn.
- **A row somebody undid says so on the row.** That used to be a count in a
  block above the list, which is not something anybody can act on.
- Every row still names its cause, and tapping one still opens that
  entity's own recent history.

## 1.55.0

**A house check's finding is looked at before you are shown it.**
You said most of what surfaces is not actually real, and that is a property
of how a check works: it is one rule reading one instant, and it cannot go
and look. A sensor that has not moved in a week is stuck, or it is a contact
on a cupboard nobody opens. 220°C is impossible for a room and ordinary for
a 3D printer. Nothing in the rule can tell the difference.

So there is a step between filing and surfacing. After each checks pass, one
Claude run reads the history, the area, and what brAIn already knows about
your house, and decides per finding whether it is worth your attention.

### Added

- **What it elevates carries the reason** on the card: *brAIn checked — its
  own month of statistics really does drift upward, and no other freezer
  here does.*
- **What it holds back goes to a new "Looked at" filter** on the Findings
  tab, which appears only once something is in it. Every row there says what
  was checked, opens **the conversation brAIn had about it**, and carries one
  button that puts it back on the work list.

### Changed

- **Held is held, not deleted.** The row stays, so the next pass does not
  file the same thing again, and it clears itself when the check stops
  reporting it — exactly as an open one does.
- **Silence always surfaces.** Not signed in, automatic runs paused, the
  usage budget spent, the run failed or unreadable, more arriving at once
  than one look can cover: the finding is on the list saying *Not checked
  first*, and why. "I could not look" and "it is not real" are different
  things, and only the second may keep a problem off your screen.
- **One run per pass, not one per finding**, capped — and a pass that filed
  nothing new spends nothing at all.
- Nothing that came out of a Claude run is re-checked: an insight run, a
  study session and a curiosity run already read the house before filing.

Also: the Findings and To-do filter chips are 40px on touch. They were 33.

## 1.54.0

**The conversation about a finding can now end it, in its own words.**
Discussing a card is how you work out what to actually do about it, and until
now that answer had nowhere to go: the buttons above the composer are the four
endings every finding has, while the useful answer is the specific one you
just arrived at.

So when Claude has finished looking it offers the ways this could actually be
settled, as buttons under its answer — *Replaced the CR2032*, *Replace the
CR2032 in the garage sensor*, *That cupboard is never opened*. Press one and
the finding is settled in those words: the card clears and what the button
said is what goes into memory, onto your to-do list, or into the correction.

### Added

- **The label is the record.** One string per option — it is both the button
  and the note that ending writes, so nothing is recorded that you did not
  read first.
- **Each button says where the press lands**, because "Replace it" and
  "Replaced it" are one letter apart and end up in different places.
- **Nothing touches your house.** The three verbs all record a *decision*, so
  the worst a mis-tap can do is settle a finding — which the toast's Undo
  takes back whole. **Fix it** is deliberately not offerable and stays on the
  strip, pressed on purpose.
- **Nothing is settled until you press.** Claude proposes; the press is the
  consent, and it goes through the same route the Findings tab's own buttons
  use, so an ending means the same thing wherever it was given.
- A chore made this way carries the step the conversation worked out
  ("replace the CR2032 behind the garage sensor") rather than the generic fix
  the check could write without looking.

### Fixed

**Fixed: `get_dashboard` said "default" instead of which dashboard it read.**
Asking for a dashboard without naming one reported `url_path: "default"` — an
echo of the argument that could not tell "I asked for nothing" from "I asked
for one called default", and a word the same tool then refused, so reading a
dashboard and fetching it again by what the answer printed came back
*Dashboard not found: default*. It now reports the dashboard it actually
returned, with the title Home Assistant gave it and a `url_path` that fetches
it again — the same word `brain.update_dashboard` already takes for the
default one. And a missing config on an unreadable dashboard list is no
longer reported as "registered but never saved": that was a claim about
registration it had no way to check, and it sent you to a save that would
fail.

## 1.53.0

**A finding you have accepted is not a decision any more, so it stops being
one.** There is a To-do list now, and moving a card onto it is the fourth
ending a finding can have.

The Findings tab is a list of **decisions** waiting on you, and the commonest
honest answer to a finding was one it had nowhere to put. Not "I fixed it",
not "you have this wrong" — *yes, that is real, and I will do it*. So a flat
battery sat there as an open question for as long as it took to get round to,
the badge counted it every day, and a list of decisions filled up with chores
nobody could clear without lying about one of them.

### The fourth ending

**＋ To-do** on a finding does what every ending does — the row is deleted and
the key is settled, so brAIn will not raise it at you again while it waits —
with one thing deliberately missing:

| | what it writes |
|---|---|
| **I fixed it** | a memory line, now |
| **Wrong** | a correction, now |
| **Got it** | nothing (the fix already wrote its own) |
| **＋ To-do** | **nothing yet** |

Nothing is true about the house when you put something on a list. The battery
is still flat. So the memory line is written at the moment it becomes true,
which is when you tick the chore off, in exactly the words **I fixed it**
would have used — and the ledger entry is upgraded from `accepted` to `fixed`
in place, so one problem stays one row of the producer scorecard.

An accepted report counts as **confirmed** on that scorecard, because agreeing
to do something is agreeing it was real. Counting it as nothing until the
chore was finished would have made a producer look worse the more of its
reports people took seriously and had not got round to.

### The tab

Items carry everything the card held — the text, the evidence, the suggested
fix, the entity, who found it. Copied rather than referenced, because the card
is about to stop existing, which is the whole point of the move.

Two presses on a chore:

- **✓ Done** — sorted. The memory line, in your own words if you add them.
- **⌫ Off the list** — not doing it. On a chore that came from a finding this
  **releases the suppression**: deciding not to do something is not evidence
  it stopped being true, so the next checks pass is free to file it again. If
  it really is over, nothing comes back.

Both hand back an Undo, and so does ＋ To-do — one token reverses every half of
it, because the row back with the item still there is the same chore twice.

Finished chores stay, behind a **Done** filter that is absent until there is
something in it, counted by nothing, capped, one verb: *Put it back*. The
Findings tab refuses an archive because memory is the record of a decision;
this is a list of chores, and one that forgets what you did this week cannot
answer "did I already do that". Putting one back does not take the memory line
with it — that was written when you said it was done, and once a consolidation
has filed it, editing the document is the only honest correction.

### You can add your own

In the box at the top of the tab, in Home Assistant's own To-do app, or through
the new **`brain.add_todo`** service. A list that only holds what brAIn noticed
is a queue of brAIn's opinions rather than a list of what needs doing.

### `todo.brain` carries both lists

Home Assistant's To-do panel now shows the findings brAIn is still asking about
*and* the chores you have accepted, as one list — from the app's side they are
the same thing, which is work — with each row doing on completion what it would
have done on its own screen. The uid says which store it came from
(`f:` / `t:`), prefixed so the two id spaces cannot collide by accident; a bare
integer is still read as a finding, because that is what every uid handed out
before this release was.

**Adding an item is offered there now, and was refused before.** That refusal
was right about what the list then was: an item created against a derived view
of the findings store would have had nothing behind it and would have vanished
on the next poll, and a list that silently deletes what you put on it is worse
than one that will not take it. There is a store behind it now, so the
condition the refusal protected is met rather than argued away.

### Also

The top bar's one-row breakpoint moved from 1340 to **1430**. An eighth tab is
about 90px of row, and the one-row shape stopped fitting the two trouble states
at 1340 — 1413px paused, 1425px on a failed login. Both numbers come from
`measure-topbar`, which is the whole reason that script exists.

`tests/manual/measure-todo.mjs` is new and in CI's `layout` job. It drives the
real renderer and, on its first run, caught a bug in this release's own CSS: the
add box was styled `font: inherit`, which is class-qualified and so outranks the
bare 16px touch floor — iOS would have zoomed the ingress iframe in on focus and
never back out. Written down one control over already, and found here by
measuring rather than by somebody's phone.

## 1.52.1

**A live card has two ages, and the foot was reporting one of them.**

A card can declare entities whose state brAIn keeps current while the card is
on screen — so the numbers in the chart are seconds old, while every sentence
Claude wrote *about* those numbers is from whenever the analysis last ran. The
foot said `Updated 3 d ago`, once, for both.

That is wrong in both directions at the same time. It invites you to distrust
a reading that is genuinely current, and to trust a conclusion written three
days ago against data that has since moved. And nothing on the card said it
was live at all, so a live card and a frozen one looked identical — as did a
working live card and one whose readings had quietly stopped arriving.

So a card that keeps readings current now says **`Analysed 3 d ago`**, which is
a claim about the writing and nothing else, with the readings on their own line
beside it: `· 4 readings live · just now`. Three states, because they are three
different claims — `waiting` before the first reading lands, the age once it
has, and **`not updating`** when the fetches have started failing. That last
one is the one that must not read like the second: a frozen number under a
live label is a reading nothing can correct. A card with no live entities still
says `Updated 3 d ago` — one age, one line.

**And a card pinned to a past run is no longer given live readings at all.**
Paging back with `‹ ›` is how you see what a card said in March; overlaying
this afternoon's door state on March's chart made it a hybrid of the two with
nothing on screen able to say so. It applied to the expanded view as well.

Nothing about how live cards work has changed, and nothing new is configurable.
To re-run an analysis it is still **⋯ → ↻ Regenerate** on the card.

`tests/manual/measure-cardlive.mjs` drives the real card renderer and was
checked against the old behaviour first — nineteen failures, including the
pinned-run overlay, which nothing had noticed.

### Also: a duration sensor is not a stuck sensor

`dev.frozen` says "a real sensor moves", and 1.50.0 narrowed it to sensors
that declare what kind of quantity they measure — which dropped the fixed
tariffs and rated capacities it had been firing on. `duration` was missed.

A duration is a **span**, and the spans a house publishes are almost all
configured or last-measured: a button's hold time, a timer's length, how long
the last run took, a track's length. Each reads one value until somebody
changes it or runs the thing again, which on anything used occasionally is
weeks — so a `Hype Button duration` sitting at one value for seven days was
reported as a sensor that had stopped updating, on a sensor working exactly as
intended. It is skipped now.

The test names it beside a real `current` sensor on purpose: a *configured*
current limit carries no device class and is skipped, while a current sensor
that has not moved in a week is exactly what this check is for. Adding a class
to that set must not quietly take a neighbour with it.

### Also: a cap with a retry, and its sibling with none

Reported from a real install: the memory queue had stopped draining and
nothing in the add-on's configuration could start it again.

A consolidation pass writes two files — `memory.md` and the small `voice.md`
distillate the voice path reads on every request — and each has a size cap.
1.18.0 gave the document's cap a retry, because a guard that refuses has to
change the next attempt or it is a loop: an over-size `memory.md` feeds the
measured overshoot back to the model and only the second attempt fails, with
a message naming `memory_max_kb` as the setting that ends it.

**`voice.md` got none of that.** An over-long distillate returned on its first
overshoot — no note fed back, no attempt spent, the identical prompt again
five minutes later, for ever — the same bug 1.18.0 had just fixed, left
standing in the sibling branch six lines below the fix, for thirty-four
releases. And worse in one way: `memory_max_kb` is an option a person can
raise, while the 2 KB voice budget is a constant in the script, so that
failure named no remedy anybody could perform. The queue could not drain by
any route.

Both caps are measured together now and either sends the pass round again,
with the retry naming whichever overshot — both, when both did, since a note
about one half invites an answer that fixes that half and breaks the other.

What happens when the attempts run out differs, and it differs because the
two files are not the same kind of thing. `memory.md` **is** the memory: a
document cut short loses facts nothing else holds, so an over-size one is
still refused whole. `voice.md` is derived from it — rewritten from scratch by
every pass, holding nothing the document does not — so it is **trimmed** to
its budget on whole bullets and filed with the merge, and the log says it was
trimmed, because a file quietly missing its tail is worse than a short one.
Its last few nicknames cost one voice turn until the next pass; refusing cost
the entire memory pipeline.

One subtlety worth naming: the erasure guard that catches a rewrite
pretending to be a merge is deliberately skipped on a retry, because a pass
explicitly told to drop facts is not one. A retry that asked only for a
shorter `voice.md` said nothing of the kind — so the guard keys on that
request specifically, not on "a retry happened". Keyed the loose way, a
distillate over its own budget would wave through a wiped document; the test
that pins it fails against exactly that.

## 1.52.0

**brAIn now asks why you did something.** Everything it could say about a home
was about what that home *does* — what is broken, what is unusual, what you do
by hand often enough to be a habit. None of it could say **why**, and the why
is the fact worth having.

brAIn could already see that somebody turns the sprinklers on at 19:04, and
that they do it most evenings at about seven. What it could not see is that
the lawn is in full sun until six, or that the water is metered cheaply after
seven. Neither of those is in any state, any statistic or the logbook — and
the difference matters, because an automation built on the *when* alone fires
at seven o'clock for ever and is wrong the first week it rains.

So once a day at most, brAIn picks the one manual action it can least account
for and spends a single Claude run working it out: the weather and the sun at
that moment, the season, the history of that switch and of things near it,
what else in the house moved around then. Three answers, and each goes
somewhere that already existed:

- **it worked out the reason** — a plain fact about the home, into memory,
  where every future card and answer can see it;
- **it has a guess** — one short question on the **Findings** tab. Tick it and
  the guess becomes a memory line; say it is wrong and the reason you give is
  recorded instead. That is the half that actually teaches brAIn your house,
  and it costs a sentence;
- **it could not tell** — nothing is filed, and it looks again once there is
  more to go on.

**The selection is the feature.** A house produces tens of manual actions a
day and a run costs real money, so most of the new code is the decision *not*
to ask — and nothing asks a model which events are interesting, because that
would be a model call per event to decide whether to make a model call per
event. `curiosity.worth_asking` is arithmetic over a ledger, taken before
anything is spawned, and an empty answer costs nothing at all. One question a
day and three a week is the whole budget; a subject is never asked about
twice; and a subject is settled *before* the run, so one that crashes having
spent the money cannot leave the same question to be asked again every six
hours for ever.

It pays attention to two shapes. Something done by hand over and over at about
the same time — *why does this home do this?* — and something done well
outside its own usual hour, which no measurement brAIn had could see: *what
was different last night?* A voice command counts, and counts for more, since
the person said what they wanted in words.

**Some questions a house should not ask.** Locks, alarm panels and anything
that tracks where people are are refused outright rather than ranked low —
*"why did you unlock the front door at 02:40"* has a correct answer and no
good reason to be asked by a piece of software, and one badly-judged question
of that shape costs more trust than every well-judged one earns. The run
itself is forbidden to reason about anybody's health, sleep, whereabouts or
household: if the only explanation it can think of is about a person rather
than about the house, the answer is "could not tell".

From a terminal, `brain why` shows the same thing and `brain why ask` asks the
next question now.

⚙ → Diagnostics shows what brAIn is curious about, what it has worked out, and
how much of today's budget is left, with an **Ask why now** button beside it —
the one control in that dialog that costs a Claude turn, and it says so. The
whole thing is **Ask why you did something** in the configuration, and like
every scheduled Claude run it stops on its own when the usage budget pauses
automatic insights. Pressing the button still works, because asking by hand
always does.

### Fixed: the usage message that never went away however often you signed in

Reported as *"I keep signing in over and over and this message never goes
away"*, with a screenshot of the popover telling somebody to perform the
account sign-in they had just performed.

1.51.0 added that account sign-in, and it worked. What it landed in is Claude
Code's own `.credentials.json`, whose access token lives for a few hours and
whose refresh token is what the CLI mints the next one from on its next run —
and the usage tracker read a lapsed access token as **no credential at all**.
So a few hours after each sign-in it stopped being offered, the search fell
through to the older `ha login` token, *that* one earned the scope refusal,
and the refusal was reported and remembered. Signing in again fixed it for an
afternoon and then it came back, for ever.

A known-dead access token still is not sent — that would be a guaranteed 401
on an endpoint that counts requests. What changed is the conclusion drawn from
it: the answer to *"the right credential is between refreshes"* is **wait**,
not fall through to one that can never work and settle its verdict. There is a
new status for exactly that, `oauth_token_awaiting_refresh`, and it is the one
status whose remedy is to do nothing — the numbers come back on the first poll
after anything runs Claude. It never blanks a good reading, and it is glossed
in all five places a person reads one.

Every neighbouring case is pinned by a test rather than described, because a
guard that swallowed a *real* scope refusal would hide the one verdict whose
remedy is real: a revoked session with no refresh token still earns it, a box
that only ever ran `ha login` still earns it, a working credential in a lower
store still wins, and a 401 is never masked.

## 1.51.0

### Added

**brAIn can now perform the sign-in that reads your usage, from the panel, with
no terminal.** The report people kept meeting said the fix was to *"open the
Terminal tab and run `claude /login`"* — and the reply to it was the right one:
there may be no terminal. `enable_terminal` removes that tab, and its default
face is the chat, which has no shell in it. Worse, the panel's own guided
sign-in ran `claude setup-token` too, so **every sign-in brAIn's UI offered
minted a credential that could never read usage**, and the only cure it knew
how to name was somewhere a person may have no way to reach.

The two commands differ by an OAuth **scope**, measured off the authorize URL
each one prints — the only place either states it:

| command | scopes asked for |
|---|---|
| `claude setup-token` (what `ha login` and the old panel sign-in both ran) | `user:inference` |
| `claude auth login` | `org:create_api_key` **`user:profile`** `user:inference` `user:sessions:claude_code` `user:mcp_servers` `user:file_upload` |

`user:profile` is what `/api/oauth/usage` requires. And `auth login` is a plain
subcommand rather than the TUI's `/login`, so it drives on a pty exactly as
`setup-token` does: it prints an authorize URL and waits for a pasted code.
That is the whole reason this is a button rather than an instruction — the
flow already had the machinery, including the credential-file-changed success
signal `auth login` needs, since it prints no token to scrape.

⚙ → Claude account now leads with **Sign in to your Claude account**, and
**Mint a shareable token** sits behind a disclosure beside it. Neither replaces
the other and the screen says why: a session credential refreshes itself, so it
cannot be copied into the file BRight and BRUH Print read, which is what
`ha login --share` is for. Every surface that reported the under-scoped token —
the usage popover, the tracker's log line and its diagnostic detail,
`brain doctor`, the HA sensor's own documentation and the docs — now names the
button instead of a shell command, and a test scans all four so no remedy can
send somebody back to a terminal they may not have.

## 1.50.2

### Fixed

**The deep check's fixer stage blamed the Supervisor token for a helper it
had just created.** Home Assistant mints a storage collection's id by
slugifying the NAME it was given, so the entity id is a consequence of what
brAIn calls a thing and never a second constant to be stated beside it. This
file stated both: the helper was created as `"brAIn deep check"`, which
slugifies to `input_boolean.brain_deep_check`, while the stage polled ten
seconds for `input_boolean.brain_test_doctor` and then reported *"brAIn could
not create ... check that the Supervisor token is valid"* — about a token
that had done exactly what it was asked. The cleanup keyed on the same
guessed id and so deleted nothing, and because `brain_deep_check` is not
under the `brain_test_` prefix, neither `brain doctor`'s leftover warning nor
the sweep could see what was piling up: one more helper per run, in the one
place nothing was looking.

The name is now what is chosen and the id is what is read back off the create
call — the rule `rehearsal.py` already carried one module over — and
everything downstream keys on it: the instruction handed to the fix run, the
verification, and the delete. A sweep before each run takes out helpers an
earlier deep check left behind, matched on the name brAIn gave them, asking
`protected_entities` about each — the stage's own ask is about the id it
expects, and these carry ids an older build chose — and says so in the
stage's detail rather than removing them quietly. It also clears
the collision rather than surviving it: without it the litter holds
`brain_test_doctor` and Core answers the next create with
`brain_test_doctor_2`.

The suite could not see any of this, because its fake answered
`input_boolean/create` by appending a row whose entity id was the constant —
it wrote down the same guess the code did. It mints ids from the name now,
`_2` and all.

**And the memory stage reported a working consolidator as a broken one.**
Its probe read "… is a diagnostic entity brAIn creates while checking itself;
**it is removed again straight away**", while the consolidator's own prompt
says "NEVER include secrets, credentials, transient device states, or one-off
commands". A line whose second half states that its subject is about to be
deleted is a transient device state written out longhand, so the pass that
dropped it was the pass working — and the stage answered with *"a pass
consumed it without writing it down"*, which is the sentence for a broken
memory pipeline. 1.49.0's rewrite removed the "ignore this line" and kept
the clause that made it droppable.

So the probe says one durable thing about the add-on installed here, dated
the way a device note is dated, with no claim about its own lifetime. And the
verdict is honest about what it can tell: a drained queue is the one thing
that *proves* the pipeline ran, because the consolidator archives the inbox
only after `memory.md` has been written and every failure before that returns
with the queue standing. What is left unproven is whether this particular
line was worth keeping, which is the model's judgement — the consolidator's
own log already calls it "a judgement, not a failure" — so it is a **skip**
naming the case, not a fault. A queue that did not move is still a failure,
and now takes the probe back out of the inbox with it, so a stalled pass
cannot leave this check's own marker to be filed into somebody's memory later
with nothing left to remove it.

## 1.50.1

### Fixed

**Two of the eight faults in the report that prompted 1.50.0 were not
faults.** The list opened with `Run (healing): ended healed` — an overnight
repair that *worked* — and closed with `not running: assist_listener`, which
is the voice implementation `assist_fast_mode` correctly does not start.
Both were in the one section whose stated rule is that a refusal doing its
job is not a fault, and a section with two non-problems at the top is the
section people learn to skim.

`journal.summary` decided a run had failed with `outcome != "ok"`, and five
of the fourteen outcome words are not failures: `applied` and `healed` are
successes, `heal_skipped` and `denied` are refusals doing their job, and
`fallback` is a quieter path that still produced a card. The row was already
carrying the answer — `record` takes `ok` from the caller, and healing
passes `ok=True` — and the summary read past it. The set of outcomes that
*are* a problem now lives in `journal.py` and `reports.py` reads it, because
the two modules had different rules and a successful heal was therefore not
worth a report and *was* worth the top row of the fault list.

**And two health guards were keyed on options that do not exist.**
`health.DAEMONS` asked after `enable_assist` and `enable_automations`; the
add-on's options are `enable_assist_integration` and
`enable_automation_integration`, which is what `run.sh` reads when it
decides whether to start either. `dict.get` answers `None` for a name that
is not there, so both entries were skipped on every install: **the
automation listener dying was reported by nothing**, and the one `failed`
verdict about voice — "nothing is listening" — returned on its first line
and could never fire. Nothing failed; two guards were simply off. The suite
could not see it because the fixture wrote the same names down that the code
did, so the names are now checked against `config.yaml`'s own schema.

The report's daemon row reads the roll-call against the options too, the way
the health verdict always has — a daemon whose option is off was not asked
for, and the assist implementation `assist_fast_mode` did not choose is
correctly absent.

**A rehearsal that left something behind can be cleared up in one press.**
The sweep has always run inside a rehearsal, before planting, so the only
documented way out of *"a rehearsal left something behind"* was **another
whole rehearsal** — two automations written into your `automations.yaml`, a
helper created, a checks pass and a Claude turn, to delete three things —
or opening `automations.yaml` and editing it by hand. Both are heavier than
the fault. **Clear up what was left** is now a button of its own in ⚙ →
Diagnostics and `brain doctor --sweep` on the command line: it creates
nothing, asks no model, spends nothing, and only ever removes what `brain
doctor` has already named under the `brain_test_` prefix. It renders only
while there is something to take out.

It also **re-earns the verdict**. `cleanup_ok` was written once, by the run
that failed, so once the litter was gone the report went on opening with
*Rehearsal: left something behind* for ever — a verdict nothing could
correct. A sweep that proves the house clean is recorded beside the
cleanup rather than over it: the run's own failure stays on the record,
because it is the evidence that a cleanup failed.

## 1.50.0

### Changed

**Every report now opens with what is wrong.** A `brain report` used to
begin *"Nothing failed to produce this file"* and then hand you six hundred
lines of JSON. The install that prompted this release had seven separate
faults inside the file it sent — a rehearsal that could not clean up, a
usage credential refused for a reason nothing recognised, a deep check that
had failed, a house check that could not look, a measurement store reading
zero, a notification that would not deliver, and a check the homeowner had
marked Wrong six times out of six. Every one of them was in that file, and
not one was findable. So **What is wrong right now** is the first section of
every report and the first block in ⚙ → Diagnostics: one flat list gathered
from every surface brAIn has — the health verdict, failed runs, checks that
could not run, snapshot keys that could not be fetched, the measurement
stores, the rehearsal, the deep check, notifications, the usage tracker, the
producers you keep marking Wrong, the daemons. A refusal doing its job is
deliberately not in it, and a healthy install says so in one sentence.

**The rehearsal can un-stick itself.** One rehearsal that failed to clean up
left `brain_test_dead_ref` in `automations.yaml`, and every run after it
refused with *"something with this proposal's id is already in
automations.yaml"* — the plant could not write it, and the cleanup only ever
takes back what that run created, which was nothing. Identical failure, for
ever, with the one thing that would end it sitting in a file the panel is
perfectly able to edit. It now clears up under its own prefix before
planting, says what it took out, and a sweep it cannot finish refuses the
run naming what is in the way instead of failing three steps later with a
sentence nobody could act on.

**The usage 403 is recognised.** The endpoint answers with Anthropic's
standard error envelope and the reader looked one level too shallow, so the
one refusal the whole narrowing exists for came back as a bare `http_403`:
no explanation, retried every hour for ever, and the health verdict stuck at
*degraded*. It reads the real body now — including `required_scopes`, which
is the endpoint saying in as many words which scope it wanted — and says
what to do about it: that token can run Claude and cannot read a usage
figure, and only `claude /login` in the Terminal tab asks for the scope that
can.

**"Check again" says what it is doing, and what it found.** The button went
quiet for the two seconds a checks pass takes and then, on the commonest
answer — the problem is still there — left the card looking exactly as it
did before. It now says *Checking…* while it runs, and a row that is still
there carries **confirmed just now**, which is a more useful fact than the
press: a problem filed on Tuesday and one confirmed a minute ago are
different things.

**`dev.frozen` stopped firing on numbers that are not measurements.** A
fixed tariff, a rated capacity, a configured current limit, a count of
devices on a hub — each reads exactly one value for a week because that is
what it *is*, and "a real sensor moves" is a true sentence about the wrong
kind of number. Ten of these arrived in one pass on the house that reported
it, against six already marked Wrong. The rule now needs the sensor to say
what kind of quantity it measures, which every stuck thermometer, plug and
barometer does, and it says nothing at all past a handful at once.

**Two small ones found in the same report.** A notification that could not
be delivered now appears in the diagnostics as well as filing its own
incident — its whole symptom is silence on a phone, and its only trace was
one line in a log tail. And `claude_cli` no longer reports `unknown` on a
house whose Claude is running fine: the panel looked for the binary by bare
name on a PATH that does not carry it, where the rest of the add-on has
always resolved it properly.

**Measure the house now.** Baselines, doors and windows, machines and how
rooms hold heat are all written by one nightly pass, so a fix to any of them
was invisible for up to a day and could not be checked at all. There is a
button in ⚙ → Diagnostics — it starts the pass rather than holding the page
open for the several minutes it takes, and costs no Claude turns.

## 1.49.0

### Added

**You can see the prompt now.** A card's Edit dialog had a box labelled
*"Analysis focus (the prompt for this category)"*, and that box is one
paragraph of what Claude is actually sent — the output contract and its
design system, your standing feedback, what brAIn has measured, what is
already on your work list, what this card said last time, and the data
itself are all assembled at run time and were shown nowhere. So a card that
kept coming back wrong could only be argued with by guessing. **See the
whole prompt** opens exactly what would be sent if you pressed *Save &
regenerate* right now: every block named, with what it is for and how big it
is, the full text underneath, and what the run would cost. It is rebuilt
each time rather than stored, because half those blocks are live and a
stored copy would be showing you a house that has moved on — and the two
blocks that are yours to change are marked as such.

**And a card can keep up.** A card is one Claude run rendered to a document,
written once, which is right for "last week's energy" and wrong for the ones
people pin to a dashboard: a door that is open, a machine that is running, a
room being held at a temperature all read as current and are not. A card may
now declare the entities whose state its visualization wants kept up to
date, and brAIn refreshes those — and only those — while the card is on
screen. The list is fixed when the card is written, so a page of generated
HTML cannot ask for the rest of your house.

**Doors and windows were never measured, on any install.** The nightly pass
asked Home Assistant for four weeks of history and did not send an end time,
and Core does not read that as "up to now" — it reads it as *start plus one
day*. So what went out every night was a request for a single day four weeks
ago, which is outside the recorder's retention on a default install: an
empty answer for every door in the house. An empty answer is not a refusal,
so the store was written as a house with nothing to measure, and the bedtime
"something is still open" check was skipped for the life of the feature.
The same omission was quietly costing every insight card built on the
snapshot path a week of history, handing it one day from `history_days` ago
and presenting it as current.

**"Check again", on a finding.** A house check reads one instant, so it can
file something that was true while a hub rebooted or a printer was hot and
has since passed — and until now the only ways off the list were to claim
you fixed it or that it was never a problem. This asks the check to look
again. If it no longer sees it the row goes, along with anything else that
check has stopped reporting; if it could not look this time, nothing changes
and it says why.

**A declined playbook kept coming back.** A playbook is identified by the
automation it would write, and that automation ends in one notify step per
phone. The list of notifiers is a best-effort fetch, so a pass where it
timed out composed the same playbooks without their notify steps, decided
they were different playbooks, and offered back every one you had already
declined. Both passes look successful in the log, which is why there was
nothing to point at.

**A working 3D printer is not a broken sensor.** The "impossible value"
check said a temperature sensor cannot read outside -40–60°C, which is true
of a thermometer on a wall and false of a print nozzle at 220°C, an oven, a
kettle, a boiler flow pipe or a CPU. The scorecard on the Findings tab is
what caught it — nothing confirmed against several marked Wrong — and the
rule now stands down for a sensor that plainly measures something other than
room air.

**The rehearsal cleans up after itself again.** `brain doctor --rehearse`
reported that it had left its test automations and its helper behind. It had
not: a successful delete answers with the same empty value Home Assistant
uses for a refusal, and the check that an automation had really gone asked a
question that can never come back yes — after which the rehearsal put the
automation it had correctly removed straight back. It also removes the
entity registry entries it creates, which nothing did before. The card's own
per-defect rows no longer render as literal `&nbsp;`, and the analyst stage
falls back to the snapshot path exactly as a real card does rather than
scoring itself as not having run.

**And `brain doctor --deep` stopped crying wolf about memory.** Its probe
was a timestamped line that said "ignore this line", handed to a pass whose
whole job is to keep durable facts about the house and drop everything else
— so a working consolidator dropped it, and the check reported the sentence
for a broken memory pipeline.

## 1.48.0

**A house that has just been installed is quiet, and the quiet was
indistinguishable from broken.** Seven measurements sit under nearly
everything brAIn says — when the house gets up, what a reading normally is,
how fast a room loses heat, how much of each hour a door is open, what each
machine's own power looks like, what somebody does by hand often enough to be
a habit, what the electricity did last week — and every one has a floor under
it, because a confident answer over data that holds none is worse than no
answer at all. The cost of that honesty is weeks of silence on a fresh
install, and **nothing anywhere said so**: the tabs simply had nothing on
them.

So every measurement now answers one question about itself, in one shape:
what state it is in, what it has, what it needs, and one sentence true in
that state. The Memory tab becomes **Knowledge** and shows all seven,
always, whatever state each is in — and the day a measurement first has an
answer, brAIn writes one card about it, once, on that measurement's own row.

The second half is about the other kind of silence. Every failure this
add-on has ever shipped was a quiet one, and every tool for answering "what
went wrong" was pull-shaped: `brain doctor` if you knew to run it, ⚙ →
Diagnostics if you knew to open it, `brain report` if somebody had already
asked you for one. Now a failure writes its own evidence down, as one
plain-text file, the moment it happens.

And a third: **the three `*_max_turns` options are gone.** A turn cap is a
runaway guard, not a budget, and it was the wrong thing to put in front of
somebody — set it low and a run stops mid-thought having paid for every
token it spent, set it high and it never fires. The guards are still there,
large and invisible, and a run that trips one is now *landed* rather than
truncated.

### Added

- **What brAIn has measured, and how far along each one is**
  (`panel/house.py`, `GET /api/knowledge/house`, the **Knowledge** tab).
  Each of the seven measurement stores answers `progress()` — a state (not
  started, collecting, ready, unavailable, stale), what it has against what
  it needs in its own named unit, the reason, an estimated date, and one
  human sentence. Press a row to open that store's own numbers.

  Three rules keep it from becoming a second copy of the measurements. **A
  store's floor lives in the store**: `progress()` is a method on the module
  that owns `MIN_DAYS`/`MIN_SAMPLES`/`MIN_BUCKETS`, never a number restated
  in the aggregate, because a second copy of a floor is a floor that drifts
  and the drift is invisible until the two disagree about whether a house is
  ready. **The date is arithmetic here and the RATE is the store's**, since
  only the store knows whether its unit is a nightly pass, an hour of
  watching, or a weekday — which is why the weekday rhythm takes about two
  weeks and the weekend one about five. And **"I could not look" is not
  "there is nothing here"**: a house with no outdoor thermometer, no door
  and no energy dashboard configured is `unavailable` with the store's own
  sentence and **no date**, because a date beside it is a promise nothing is
  going to keep.

  Claude reads the same answers through a new `get_house_model` tool, and
  the analyst, the morning brief and the weekly report are each handed a
  short block of them — one line per ready measurement, in the
  measurement's own words, budgeted at 2 KB and omitted when nothing is
  ready. The analyst used to be told about the house and never about brAIn,
  so it re-derived "what is normal here" from a week of readings on every
  run and reached a different answer each time.

- **The card brAIn writes the day it first knows something**
  (`panel/milestones.py`). A progress bar says *when*; this says *what*. Each
  of the seven fires **once**, when its own predicate first turns true, and
  what it produces is an ordinary insight card built from that store's own
  numbers — your house's measured wake time, the room that loses heat
  fastest, the machines with a power shape brAIn can read.

  They live on the Knowledge tab and **never on Insights**, which holds only
  the cards you asked for: a category is a standing question somebody chose
  to have answered, and this is a fact that became knowable on a Tuesday.
  What makes it once is an entry in a settled ledger written the moment the
  card is saved, so deleting the card, regenerating it by hand, or a run
  that fails outright cannot let the next checks pass file it again.

- **One problem, one text file, written when it happens** (`panel/reports.py`,
  ⚙ → **Problems**). Three producers and one writer: a Claude run, checks
  pass, baseline build or overnight heal that ended in a failure — caught by
  a single listener on the run journal every one of them already passes
  through, so nothing new has to remember to report — the health verdict
  *leaving* `ok`, and a notification that could not be delivered, which is
  the one failure whose only symptom was silence on a phone.

  The file lands in `/share/brain/reports/`, where the file editor and the
  Samba share can see it, and it is one file rather than a directory of five
  and a tarball. The same problem inside 24 hours appends a `seen again at
  HH:MM` line to the file it already has, because forty files about one dead
  credential is how a folder stops being opened; the folder is capped at 30,
  oldest first and never the one just written. **Redaction runs over the
  whole composed file every time**, not over the sections that could hold a
  token — a regex skipped for the part that "can't" is the one that misses
  the day it does — and writing a report can never raise, because a report
  that took down the run it was reporting on is worse than no report.

  ⚙ → Problems lists them with a checkbox each and **Copy selected**, **Copy
  all** and **Write a report now**. `brain report` writes the same single
  file and assembles it itself when the panel is down, which is exactly when
  a report is most wanted. And Home Assistant's own **Settings → Repairs**
  carries *brAIn hit a problem* with the reason while the health verdict is
  not `ok` — deliberately not fixable from there, because the fix is in ⚙ →
  Problems where the file already is; it deletes itself when the verdict
  comes back.

- **Every conversation says which state it is in** (`chat_session.ROW_STATES`,
  `SessionRegistry.row_state`). With several chats live at once, a paused
  conversation, one the cap stopped to make room, and one whose context
  Claude Code has dropped are three different things needing three different
  responses — and all three rendered as a row with nothing on it. There are
  seven words now: **Live**, **Answering…**, **Needs your OK**, paused (no
  pill: a conversation with no process is the ordinary case and is not
  news), **Paused to make room**, **Context lost**, and **Record** for a
  card or fix run, which is kept to be read and can never be resumed.

  One derivation decides which, for a live session and for a stored one
  alike, so a row and the composer above it can never disagree; the state
  rides in the transcript's own metadata, so a reload agrees with what you
  were just looking at rather than reporting every backgrounded conversation
  as merely paused. A status line above the composer says what sending will
  do and offers the one control that fits — *Stop*, *New chat*, *Resume
  now*, *Start fresh*, *Ask about it*.

- **A Today strip on Insights, and a Diagnostics section that draws what its
  payload always carried.** When the checks last ran and what they found,
  when the measurements were last rebuilt, when memory was last filed, and
  how many problems have been written up since yesterday — every number read
  from state that already existed, because a second tally beside them would
  be a second answer to "did the checks run". ⚙ → Diagnostics gains six
  things its payload had always carried and the dialog had never drawn: when
  the house wakes and settles, how rooms hold heat, doors and windows,
  machines, habits, and the background daemons. A rhythm that never gathered
  enough days and one that had looked, on that screen, like the same
  silence — and it is the screen somebody is on when they are asking exactly
  that.

- **"Let brAIn raise it again" finally has a button.** The route to un-settle
  a finding has been in the code, and in this repository's own notes, for
  four releases with **no caller anywhere** — the guard that forbade an
  archive of dismissed cards forbade any view of the ledger at all, and a
  button that exists only in prose is a button nobody can press. It is an
  **Answered** filter on the Findings tab, and the guard is narrowed to the
  invariants that made an archive bad rather than dropped: hidden until the
  ledger holds something, capped in what it renders, counted by no badge
  (the badge counts work waiting on you, and an answered thing is not), and
  carrying exactly one verb, which stops the suppression and nothing more.

### Changed

- **The three `*_max_turns` options are retired.** `assist_max_turns`,
  `automation_max_turns` and `study_max_turns` are gone from the
  Configuration tab. A cap is a runaway guard nobody should be asked to
  choose a number for: low enough to bind and a run stops mid-thought,
  having paid for every token it spent and produced nothing parseable; high
  enough not to bind and it is a setting that does nothing. What actually
  bounds a run is the wall clock, which is a thing people have an intuition
  about, so `study_timeout_minutes` and `generation_timeout_minutes` are
  what is left to reason about.

  The guards are still there and are large: 40 turns for voice, 200 for an
  automation task, 40 for a card, 60 for a fix, 24 for the brief, the weekly
  report and a one-off intent, and **none at all** for a study session,
  `brain ask` or the chat, where depth is the deliverable.

- **A run that trips a turn guard is landed, not truncated**
  (`engine._run_cli`, `scripts/brain-landing.sh`). A guard that trips has to
  change what happens next, or every token the run spent is thrown away with
  the answer. So a run that ends on the CLI's own cap is resumed on the same
  session with two more turns and told to finish now with what it has, in
  exactly the format the task asked for, and to end with one sentence
  saying what it did not get to — a partial that files, instead of a
  thorough one that never did. It is charged to the run's own wall clock and
  is skipped when there is not enough of it left, and the journal records
  the landing so a run that keeps needing one is countable. One
  implementation for Python and one for the shell paths, with the same two
  numbers in both.

- **A card refreshes when its inputs moved, not when a timer expired.** The
  age floor alone meant a card regenerated over identical inputs produced
  the identical card at full price, every day, which is how a dashboard
  teaches people it is a timer. The new default (`refresh_mode: changed`)
  also requires that something the card reads has moved: a new or ended
  finding in its domains, an edit to `memory.md`, a measurement rebuilt
  overnight, feedback you added, a rewritten focus. `always` is what every
  release before this did and `never` stops the scheduler for cards
  entirely; **Generate** and **Regenerate** work in all three, because
  pressing a button is an explicit ask. Every card now records **why it was
  made**, and one that skipped a run records the hold instead — a quiet
  dashboard should be able to say which of the two it is. A fingerprint that
  cannot be read falls through to the old behaviour: "I could not tell" must
  not become a card that never refreshes again.

- **Onboarding asks where brAIn may speak, first.** The morning brief is the
  one thing that reaches a person where they already are; it is off by
  default and gated on a notify service existing, so on a fresh install the
  most useful thing the add-on does was switched off behind two options
  nobody had been told about. The first screen asks for a notify service and
  quiet hours, listing the ones this house really has and saying so when
  there are none. The panel cannot write those four add-on options, so it
  stores the answer in its own settings and every reader consults that as a
  **fallback under** the Supervisor's value — the choice takes effect at
  once and **an entry on the Configuration tab always wins** — and the step
  says exactly what to paste there instead.

- **A fresh install creates only the cards it was asked for.** The nine
  shipped categories are offered as suggestions like everything else, and
  the ones you do not accept are not created — including when you accept
  none, which is an answer. One card starts generating immediately, from the
  cheap orientation map, because an Insights tab with nothing on it for the
  twenty minutes the opening syllabus takes is indistinguishable from a
  broken one; and those five study sessions run a lighter syllabus than
  `brain learn` does, because somebody is watching a progress bar. An
  install that onboarded before this release is untouched and keeps every
  card it has.

- **`enable_insights: false` now switches something off.** It was exported
  and read by nothing for two releases: the option turned a face off in the
  documentation and nowhere else. It stops the scheduler and takes the
  **Insights** and **Proposals** tabs out of the strip — the two only a
  scheduled Claude run ever fills — while **Findings stays**, because the
  house checks cost nothing to run and still file there.

- **The protected list reaches the three faces that can step around the
  chokepoint.** `protected_entities` is enforced where every Home Assistant
  tool call passes through, and a shell command or a file edit does not go
  through it. The terminal, the chat and **Fix it** are now *told* the list
  instead: it is in the fixer's own instructions and in the generated
  `/config/CLAUDE.md`, which is regenerated after every consolidation pass
  rather than written once at startup and never again.

- **Five dead routes are gone**, along with `questions` from the knowledge
  payload: `/api/generate_all`, `/api/replay` and the three
  `/api/knowledge/question/*` endpoints had no caller in the panel, the CLI
  or the integration.

- **The docs tab is generated from `DOCS.md`** (`panel/build-docs.py`). The
  guide existed twice, by hand, and had drifted the way two copies always
  do: the panel went on teaching a five-tab layout, a card button set and a
  CLI the file beside it had already corrected. One source now, and CI fails
  if the generated file is out of date.

### Security

- **`backup_exclude` covers the three places a credential could still ride
  out in a backup**: the panel's own credential store, the last-known-good
  copy of Claude Code's credentials, and `.brain_env`, which carries the
  Supervisor token into every background process. Home Assistant backups
  are unencrypted unless you opt in, and they travel.

- **A study session really is read-only, and refuses when it cannot be.**
  It was reported as scoped to the analyst's tools and it was not:
  `brain-learn.sh` passed no tool flags at all, so it inherited the
  project's own permissions — Bash, Write and Edit — on a path an automation
  can reach through the `brain.study` service. It reads the allow and deny
  lists out of `engine.py` rather than keeping a second copy, because two
  answers to "what may an unattended run touch" is how an acting tool
  reaches one of them, and it **refuses to run** rather than running
  unscoped when they cannot be read.

- **`fire_event` is refused while anything is protected.** An event reaches
  the house through whatever automations listen for it, one of which may act
  on exactly that entity, and which ones do cannot be checked from the
  chokepoint — the same conservatism a label or floor target already got.
  A `homeassistant.turn_on`/`turn_off`/`toggle` that names **no target at
  all** is refused for the same reason: it addresses every entity there is.
  The two chokepoint checks disagreed about that payload; they no longer do.

- **The analyst's tool partition is asserted exhaustively.** Every tool the
  MCP server registers must be in exactly one of the allow and deny lists,
  because a tool in neither is neither allowed nor forbidden — it *fails*
  when an unattended run reaches for it, which is not the same guarantee and
  reads like a broken tool.

- **The project allow-list drops two unrelated MCP wildcards**, and the edit
  journal's index is created owned by the `claude` user at boot, so the
  first snapshot after a restart is not a root-owned file the hook cannot
  append to.

### Fixed

- **A snapshot key that Core refused now reads as "I could not look".** A
  recorder that declined a statistics command was folded into an empty
  result and marked available — which is "the recorder has no statistics for
  anything", and let the clear pass delete every `dev.frozen` and
  `forecast.battery` row the previous pass had filed. The daily statistics
  and the battery window are also two fetches in two try blocks now: they
  shared one, so a battery window that failed blanked the daily statistics
  beside it.

- **A refused nightly fetch leaves last night's measurements alone**, and one
  failing builder no longer discards the other three. The four shared a
  single try block, so a thermal build that raised took the baselines, the
  closures and the appliance profiles with it — and the answer to that is
  four builders, four try blocks, and a record of which ran.

- **`sys.disk_space` is urgent, as the urgency table always said.** The table
  named a check id that does not exist, so a full disk was held until
  morning like everything else.

- **`learning: false` is not a degraded health verdict.** Switching learning
  off stops the consolidator and the study watcher on purpose, and the
  health check counted their absence as two dead daemons — the "optional is
  not broken" rule, applied one file late.

- **`edit_journal_days: 0` really disables the journal.** It only disabled
  the *prune*: every edit was still snapshotted and indexed, forever, with
  the size cap skipped too, which made the one setting that says off the one
  setting that made the journal unbounded.

- **A consolidation pass gives way to an edit you made while it was
  running.** The pass rewrites the whole document from what it read at the
  start, so a hand edit landing in the middle of one was silently
  overwritten by a rewrite of the version before it. The pass now stands
  down and leaves the queue for the next one.

- **`brain memory confirm` and `brain memory reject` go through the panel**,
  which is the one writer of the settled key, the memory line and the ask
  history — the same reason `brain findings` has always gone through the API
  rather than the store files.

- **`brain.answer_question` files a plain fact.** It queued the question and
  the answer as a pair, and a document of questions answers nothing; what is
  remembered is the answer as a statement with the question as its subject,
  which is the shape the panel's own answer path already queued.

- **A queue's list and its count are read in one call** on the Knowledge
  tab, and the seven measurement rows always render — a store that is
  missing from the list is a store nobody can ask about.

## 1.47.3

The usage sensors were dead for a reason nothing in brAIn could say. The
endpoint answered **403 `oauth_scope_insufficient`** — the token is real,
live and simply not allowed to read a usage figure — and `http_403` was in
no table: not in `AUTH_PROBLEMS`, no gloss for the diagnostic sensor, not
in the vocabulary `sensor.py` documents, nothing for the pill's popover.
So it showed as a bare `http_403` and was retried hourly, forever, against
a verdict that can never clear.

**Why it can never clear.** `ha login` is built on `claude setup-token`
deliberately — a session credential refreshes itself and cannot be
published to a shared file — and the token that mints is scoped
`user:inference user:ccr_inference user:file_upload`. The usage endpoint
requires `user:profile`, which only the interactive `claude /login` asks
for. The sign-in works; every Claude run brAIn makes works; the one thing
that cannot work is this figure. Running `ha login` again reproduces it.

### Changed

- **`ha login` says so at mint time.** It already warned that an API key
  has no usage window; a long-lived token gets the same courtesy, at the
  one moment somebody is looking, rather than leaving them to discover it
  as four sensors going dark a day later.
- The User-Agent is correct and unchanged; the docstring's parenthetical
  about a version lag was measured against a stale npm copy left on the
  box rather than the native binary the add-on runs, and says so now.

### Fixed

- **The body is what names the refusal.** The status alone cannot tell a
  scope verdict from any other permission refusal, and the body says
  `oauth_scope_insufficient` in as many words. `_error_code` narrows
  `http_<status>` by the API's own code where it recognises one and leaves
  it exactly as it was otherwise — an unreadable body, a shape with no
  code, or a code this has never seen all keep the status, because a
  verdict invented from an unrecognised string reads exactly like a real
  one. The parse reads the whole (bounded) body rather than the log line's
  200 characters: the refusal seen in the field clears that cut by fifty
  characters and one more scope named in its message would not.
- **`oauth_token_lacks_usage_scope` is in both tables**, and every place a
  person might read it names the actual fix — the tracker's log, the
  diagnostic sensor's `detail`, the usage pill's popover, and `brain
  doctor` — including the half that matters most, which is that
  re-running `ha login` cannot help. A bare `http_403` is deliberately
  *not* in `AUTH_PROBLEMS`: "I could not tell why" and "the token is
  under-scoped" are different claims, and only the second is settled
  enough to blank four readings that are still true. It gets a gloss and a
  vocabulary entry, so it is never bare either.
- **A settled refusal stops being asked.** The verdict is remembered
  against the credential that earned it, so the tracker makes no request
  at all rather than one an hour forever — and because the memory is keyed
  on the credential and not on the poll, a real sign-in is tried on the
  very next pass. A 401 is deliberately not remembered: an expired token
  and a five-minute server hiccup are refused identically, and
  blacklisting a credential over the second is how a working sign-in stays
  unread.
- **A poll that sent no request did not fail one.** The consecutive-failure
  ladder exists to stop hammering an endpoint, and once every credential is
  a remembered refusal — or nothing is signed in at all — nothing is being
  hammered. Charging it slid the poll to the hourly rung, which is to say
  it put the one poll that notices a **new** sign-in an hour away, on
  exactly the recovery the message tells somebody to perform.
- **A 403 moves the search to the next store**, exactly as a 401 does. It
  is the same claim — this is the wrong credential — and keying that rule
  on the literal `http_401` is what left the other half of the
  401-stops-the-search bug in.
- **The line naming the fix is said once, and said again if the problem
  comes back.** It was gated on `state["auth"]` — the same key
  `_note_source` writes the answering *store's name* into on every pass
  that yields a credential — so the two overwrote each other and the
  remedy came back on every poll for the whole life of the problem. It has
  its own ledger now, which a working poll clears.
- **A restart makes `next_attempt_at` true again.** Every failure records
  when the tracker will ask next and the popover renders it by the clock
  ("not broken, waiting, back at 9:40") — and a restart deliberately
  re-asks sooner than most of those promises, leaving the file claiming a
  wait that was never going to happen. It is restated at boot to what this
  process will actually do. Only a rate limit's quiet is still *resumed*,
  and the tempting generalisation — resume every wait asking again cannot
  help, which would take in the sign-in problems — is wrong: a restart is
  not a timer expiring, it is a person acting, and the thing they most
  often did first is sign in again.

## 1.47.2

The guided sign-in captured the token **and four letters of the sentence
after it**. `setup-token` prints a long-lived token and writes no
`.credentials.json` — what the panel scrapes off the terminal IS the
credential — so the stored one was `sk-ant-oat01-…Store`: the right shape,
accepted by `classify_credential`, and refused by Anthropic on every run.
That is the 401s and the failed auth pill, on a sign-in the flow correctly
reported as complete.

### Fixed

- **A token is cut where its line ends, not where the prose starts**
  (`engine.find_oauth_token` / `strip_ansi`). The CLI renders the token as
  its own Ink element and `Store this token securely.` as the next one, and
  Ink separates them by **positioning the cursor** rather than writing a
  newline. `ANSI_RE.sub("")` deleted that escape, gluing the two together —
  and every character of `Store` is legal in the token's own alphabet, so
  the greedy match ran straight on into the sentence. The reader keeps a
  second accumulation in which each escape becomes a **separator**, and the
  token is read only from that; everything else (the authorize URL, the
  retry prompt, the status detail) still reads the joined-up copy, which is
  what puts a sentence back together when the CLI draws its spaces as
  cursor movements.

  Not a length bound: `sk-ant-oat` appears nowhere in the CLI bundle, so the
  prefix and the length come from the server and any number here would be
  one we invented. The boundary is real and it was the escape being deleted.

- **A token split across two reads reached the log in the clear.** The
  redaction ran over each chunk, and a token that arrives in two pieces
  matches neither half. It runs over the accumulation now, logging only
  what is new in it.

Nothing else changes: `setup-token` still prints rather than writing a
credentials file, and the paste tab was never affected.

## 1.47.1

1.47.0 loosened what counts as a usable CLI credential, correctly: a lapsed
`accessToken` beside a `refreshToken` is one `claude` run away from a live
one, and reading it as dead locked the panel out. That answer is right for
`get_auth`. It was then read by two things asking a *different* question,
and between them they turned a stale file into a sign-in nobody could
finish.

### Fixed

- **A credential that was already there is not the sign-in you just did**
  (`panel/engine.py`). The guided flow took `_cli_credentials_present()` as
  its success signal in three places — the reader's per-tick check, `_scan`,
  and the settle in `finally`. That function answers "can the CLI still use
  the file on disk", which a *stale* file answers too as of 1.47.0. So on
  any install carrying one — an access token lapsed weeks ago beside a
  refresh token the account has since revoked — the flow went to `done` on
  the first tick after a code was submitted, having exchanged nothing: the
  panel said **Connected! 🎉**, `get_auth` went on serving that same dead
  file, and every real Claude run 401'd. Retrying could not clear it,
  because each retry re-read the file that caused it. A sign-in that cannot
  be completed because it insists it already was. The flow now fingerprints
  the credential file in `start()` and requires it to have **changed** — a
  successful exchange rewrites it — so the question it asks is "did *this*
  flow produce a credential" rather than "is there one".
- **Signing out has to reach every store, and there are four**
  (`engine.clear_auth`). `run.sh` keeps the last known good copy of the CLI
  credential in `/data/.brain_auth_backup` and copies it back whenever the
  live file has gone; 1.47.0 changed that restore from *discard a lapsed
  backup* to *restore anything with a refresh token*, which is right on its
  own. But `clear_auth` only ever cleared the three stores `get_auth`
  reads, so signing out and restarting — the one recovery anybody locked
  out will try, and the one the add-on's own docs point at — put the dead
  credential straight back. It is cleared with the others now.

Neither is a revert: an expired access token beside a live refresh token is
still a login, and the backup is still restored. What changed is that two
places asking "has somebody just signed in" and "is this credential gone"
stopped answering with "is there a file".

## 1.47.0

**No new capability, and that is the release.** The checks design page has
five tiers and the last two are not features — they are the loop that
tells you whether the first three work. Tier 4 asks *does each face of
this add-on work end to end, right now, on this install*, and answers it
by doing the thing rather than by checking that a pid exists. Tier 5 is
the flywheel: capture what the analyst was sent and what a person made of
it, freeze houses with their ground truth into a corpus, replay this
release's prompts against them, and run a new check where nobody can see
it until its numbers say it has earned a place on the list.

The other half is a stabilisation pass over 1.44.0–1.46.0, which is where
brAIn started writing to `/config` without a Claude run and without
somebody pressing Fix it. Three releases of unattended writers is exactly
long enough for the quiet failures to have accumulated and not nearly long
enough for anybody to have hit them: every bullet under **Fixed** is a bug
reproduced by a failing test before it was fixed, and every guard was
mutation-verified by breaking it and watching the test go red.

BRight's `detect_hits` is the reason the second half exists. That function
returned **zero** results on every real track for its entire life, with a
green suite behind it the whole time, because the only fixture it had was
a synthetic stab loud enough to clear a threshold no real mix reaches.
brAIn's analyst prompts have exactly that exposure — `_CARD_CONTRACT` is
ten kilobytes of output rules shared by two prompt builders, and nothing
in this repository has ever run either of them against a real house or a
real model.

### Added

- **Every face of brAIn, one real round trip each** (`panel/doctor.py`,
  `brain doctor --deep`, ⚙ → Diagnostics → Run deep check). `brain doctor`
  answers *is the plumbing connected*: a token is present, the MCP server
  completes a handshake, the panel answers, a daemon has a pid. Every one
  of those can be true while the thing a person actually uses is broken —
  a credential that expired on a Tuesday, a listener holding a folder open
  with nothing behind it, an allow-list that stopped letting a read
  through. This asks the other question, and asks it the only way that can
  be trusted: by doing the thing.

  Eight stages, each with its own budget and its own failure sentence
  naming the switch or the log to look at. A no-tool Claude run whose
  reply the JSON extractor has to be able to read (which is the step every
  insight card depends on, and the one whose failure reads as "the card
  didn't generate"); an analyst run that must read the house's areas
  **and** must be refused `call_service`; a chat session that spawns,
  speaks and closes; a task written in the integration bridge's own wire
  format, claimed by rename inside the grace window and answered; a
  `conversation/process` turn through Home Assistant's own front door with
  brAIn's agent id; a synthetic fact queued, filed into `memory.md` and
  taken out again; a finding filed, ended, undone and ended for good; and
  one real `run_agent` renaming a helper and putting it back.

  BRight's `director_check` is the shape — walk the chain, do a real
  trivial round trip, make the sentence at the break name the switch — and
  the two differences are because there are eight faces here rather than
  one chain. **Every stage is reported**, because "the chat works and the
  automation listener does not" is the answer and stopping at the first
  break hides it; and **a stage whose precondition failed is skipped with
  the reason**, because eight identical auth failures is a report nobody
  reads past line one.

  Six rules hold the rest of it up. It is **opt-in, costed and never on a
  timer** — the design page's own words, and the auth re-check's rule for
  the auth re-check's reason. **Every stage cleans up after itself and the
  cleanup is verified**: the synthetic fact is not in `memory.md`
  afterwards, the finding is in neither the store nor the settled ledger,
  the helper is gone, and a leftover is a *failure of that stage*. **A
  disabled face is skipped, not failed** (`health.py`'s "optional is not
  broken"), and `fixer_dry` skips rather than fails when
  `protected_entities` covers the helper it would rename, because the list
  doing its job is not a fault. **The shipped configuration is what is
  tested**: the allow list, the deny list and the protected patterns come
  from the same environment the real runs read them from. **A timeout is
  reported by name**, never as "not authenticated". And **every Claude
  turn is journaled and counted** — the runs claim the new `doctor` source
  before they start, so the Chats rail does not offer a probe as a
  conversation somebody had, and the tokens go through `usage_store` so
  the pill moves and the popover attributes the movement.

  It rides the generation queue like a fix run, because one Claude
  invocation in flight across the whole add-on is what keeps a
  subscription's rate limit intact. `POST /api/doctor/deep` starts one and
  answers 409 with the live run rather than a collision; `GET` returns the
  stages as they land, which is what lets the CLI print each line as it
  happens and the dialog fill in as it goes. The last run's verdict — when,
  what, and which stage broke, never the transcript — rides in
  `/api/diagnostics`, so `brain report` and Home Assistant's own Download
  diagnostics button carry it.

- **`_undo_finding` is a function now**, lifted out of the route's closure
  for the same reason `_end_finding` was lifted out of `h_finding_verb`:
  the deep check drives an undo to prove it round-trips, and a second
  implementation of putting a row back would be the thing worth catching
  rather than the thing catching it.

- **A rehearsal on the house this actually is** (`panel/rehearsal.py`,
  `brain doctor --rehearse`, ⚙ → Diagnostics → Rehearse…). Every house
  check has a fixture test that asserts it silent on a clean house before
  asserting it finds the planted row. What that cannot see is *this*
  install — its Home Assistant version, its integrations, its data shapes
  — and reading the CLAUDE.md history, that is where every late bug in
  this add-on has lived: a rule that is right against a hand-built dict
  and wrong against a real registry passes the suite for its whole life.

  So a rehearsal plants a small set of defects under a `brain_test_`
  prefix, runs the checks and the analyst against them, scores both, and
  takes everything back out. What it produces is a number — *on this
  house, this Home Assistant version, this model, the analyst found 3 of 4
  planted defects and reported 1 thing that was not there* — and that
  number is the point. It is what makes a prompt change measurable
  somewhere other than the developer's own home.

  **Consent is a named step, and it is a 428.** A call without
  `{"consent": true}` is answered with the exact list of what would be
  created — the ids, and what each is for — and nothing is created before
  the answer comes back. Everything goes in through paths brAIn already
  owns: automations through `automation_writer`'s write-reload-verify, so
  the rehearsal is also a real round trip of the writer and of the splice
  that removes one. The checks are run with **`checks.run_all`, never
  `server.run_checks`** — the second files, notifies and clears, so it
  would ring somebody's phone about a defect brAIn planted and let a
  planted row clear a real one.

  Three things make the score honest. **A check whose floor is measured in
  days is named as not rehearsable rather than counted as missed** —
  `auto.forgotten_off` needs thirty days switched off, `dev.frozen` a week
  of statistics — because a rehearsal that scored those would report a
  working check as broken on every single run. **The healthy planted row
  is part of the score**: the helper is planted expecting nothing to fire
  on it, and a check that reports it is a false positive worth knowing
  about. And **both numbers are scoped to `brain_test_` rows**, because a
  finding about the real house is not a false positive — folding one in
  would make "precision" a measurement of how tidy somebody's house is.

  **Removal is in a `finally` and is verified against a fresh snapshot**,
  in all three places a leftover can survive: the automations file, the
  entity registry and the states. A cleanup that fails is the loudest line
  in the report, because the thing left behind is in somebody's config.

- **And the free `brain doctor` is what catches the rehearsal that could
  not clean up.** It warns on any `brain_test_*` automation, entity or
  helper and names the command that removes it. That is the design page's
  own recommendation for shipping the rehearsal at all, and it reads the
  files rather than Core where it can — a doctor line that only works when
  everything else does is a line that is absent exactly when it matters.
  It is deliberately **not** a `health.py` `degraded` reason: a
  left-behind test helper is a tidy-up, not brAIn failing to work, and the
  health sensor's whole value is that its three states mean something.

- **Capture: the prompt, the reply, and the ending that grades them**
  (`panel/capture.py`, ⚙ → Diagnostics → *Capture runs for the corpus*).
  With it on, every card run writes one file: what the analyst was given,
  the card that came back, and what it cost. The half that makes it worth
  anything is the third thing — **an ending on the Findings tab is already
  a label.** "I've fixed it" and "Got it" say the report was right,
  "Wrong" says it was not, and pairing that with the prompt that produced
  it turns a house into a graded example.

  It is hooked in `_end_finding` rather than in the tab's verb handler,
  because that is the one door every ending comes through: the buttons, a
  tick in the To-do app and a button on a notification all reach it, so
  the label is a property of the *answer* rather than of the surface it
  was given on.

  Five rules, four of them refusals. **Off by default** — the design
  page's own "not building" list says *any capture that is on by default*,
  because a house's entity names are a floor plan. **Nothing leaves the
  add-on until a person exports it**: the files are in `/data`, which Home
  Assistant cannot see, and `backup_exclude` names the directory so the
  one route out nobody presses is closed as well. **Redacted on the way
  in, never at export** — a redaction applied on the way out is one that
  never ran for the file somebody found by another route — by
  `brain-report.sh`'s own rules, with the shell function and the Python
  driven against the same fixture strings so the two cannot drift.
  **Capped** at fifty runs, oldest first. And **a run id off the wire is
  not a filename**, with `chat_session.transcript_path`'s barrier spelled
  the same way for the same reason.

  The id is the one Claude Code already minted. `engine._run_cli` mints a
  session id and claims it in `run_sources` before every run, so a capture
  file, a journal line (`run_id` is a column now), a transcript and a
  Chats rail row all name the same run rather than four ids nothing can
  join. A finding carries it too, which is what lets an ending find the
  capture that raised it; a house check carries none, which is the honest
  answer, because nothing was asked and there is no prompt to grade.

- **A corpus of houses whose ground truth is arithmetic** (`tests/corpus/`).
  An entry is a house *and what was true of it*, frozen. Two ship, and
  neither is hand-written: `build.py` generates the clean house from the
  suite's own healthy fixture — whose whole label is *nothing fires here*,
  the strongest claim in the directory — and the rehearsal house from that
  same house with `rehearsal.PLAN`'s defects planted in it, so the corpus
  and `brain doctor --rehearse` cannot disagree about what a planted
  defect is.

  The output is frozen deliberately, and nothing asserts it still matches
  what the builder would produce today: an entry whose expectations are
  regenerated from the current code cannot fail when the code changes,
  which is the one thing it exists to do. `schema.json` is the document a
  contributor reads and it says out loud that nothing validates against it
  — `jsonschema` is not a test dependency, and taking one so that two
  files agree about a shape is a poor trade — while a test asserts that
  the structural validator's required keys, kinds and ending words are the
  *same lists* the schema publishes.

  Contributing one from your own house is a switch, a look, a press and a
  pull request, in that order, and the third step is reading the file:
  `tests/corpus/README.md` is the whole procedure.

- **A replay, in two halves that cost very different things**
  (`tests/corpus/replay.py`, `.github/workflows/replay.yml`). The checks
  half is `run_all` and nothing else — no model, no token — and rides
  ordinary CI as `tests/test_corpus.py`. It is what fails when somebody
  moves a floor, and it names *the house* that went quiet or loud rather
  than a line number: a check that gains a condition stops finding a
  defect that was planted for it, and one that loses a condition starts
  firing on a house that is meant to be silent.

  The analyst half rebuilds the prompt with the **current** builder — a
  stored prompt would grade the release that captured it — and is capped
  three ways, with `--max-tokens` checked *before* each run, because a cap
  that stops once it has been passed has already spent the run that passed
  it. **A `search`-mode entry is skipped rather than faked**: that run
  read the house with Home Assistant tools, and replaying the prompt where
  they reach nothing would grade a model that cannot look anything up and
  report the result as the prompt's fault. The nightly workflow is never
  required for a pull request, and with no `BRAIN_REPLAY_TOKEN` secret it
  runs the free half and says why in words — a scheduled job that goes red
  for want of a credential is a job people switch off, and then the real
  failure is in the same stream.

  One scorer, in `panel/scoring.py`, because `rehearsal.py` ships inside
  the add-on and cannot import from the test tree while the test tree
  already has `panel/` on its path. Both halves of the rehearsal call it
  now. Nothing over nothing answers 0.0 rather than 1.0 — a number nobody
  should trust that looks like the best possible one.

- **Shadow mode: a check that runs and reaches nobody**
  (`panel/shadow_findings.py`, `checks.SHADOW`). A new rule goes there
  first. It files to a separate store, nothing renders it, and for a
  fortnight its rows are compared with what was actually filed over the
  same window; ⚙ → Diagnostics reads *"`dev.example`: 14 rows over 9 days,
  11 agree with what was filed"*, and `brain report` inherits it.

  **A separate store, not a status** — that is the whole design. A
  `shadow` status would touch every `LIVE_STATUSES` site in
  `findings_store`, and far worse, `add_many` dedupes by normalised text
  across every status *and* the settled ledger, so a shadow row would
  **suppress a real report** of the same problem: a rule nobody has agreed
  to yet, silencing the analyst about something that is really wrong.

  Agreement rather than precision, because nothing here has an ending on
  it — nobody can press Wrong on a row they cannot see — and the count
  reads the settled ledger as well as the list, or a check would look
  worse the better the house is kept. Days ride with the count, because
  fourteen rows over one day is one evening. Clearing is
  `findings_store.resolve_clear`, extracted rather than copied, so a
  trialled check cannot have a different lifecycle from the one it is
  being compared against.

  It ships **empty** — every check so far has earned its place, and a set
  with something in it "for now" is how a trial becomes permanent — and
  **there is no automatic promotion**: moving an id out is a code change
  somebody makes while reading those two numbers, because a producer that
  promoted itself on a threshold would be a threshold nobody can see
  deciding what a house is told.

### Fixed

- **A signed-in terminal was reported signed out every few hours, and
  nothing brAIn did could clear it.** Claude Code's own
  `.credentials.json` records a short-lived `accessToken` and the
  `refreshToken` it mints the next one from — the CLI does that renewal
  itself, on its next run, which is why 1.44.0 refuses to publish that
  file to the other add-ons. `_cli_credentials_present` read the lapsed
  access token as a dead credential anyway. That file is the LAST store
  `get_auth` consults, so for somebody who had only ever signed in through
  the terminal it was the whole verdict: `/api/status` answered
  `authenticated: false`, the panel put up the sign-in screen, and because
  every Claude run in the server is gated on the same call, nothing ever
  ran the CLI — which was the one thing that would have refreshed the
  token. The only way out was opening the terminal and typing `claude`,
  which a phone cannot do. `run.sh` carried the same test on the other
  side of the same file and deleted the backup, so a container down
  overnight came up having thrown a working sign-in away. Both now ask
  whether the CLI can still *use* the credential rather than whether the
  access token is live; a past expiry with no refresh token stays dead,
  because that is the revoked session the check was written for and there
  is nothing left in the file to renew. Liveness proper is still
  `validate_auth`'s — a real run, where a revoked refresh token comes back
  a 401. The terminal's rule (`brain-auth-env.sh`) is deliberately
  unchanged and the comment now says why the two differ: it is the FIRST
  store of the three, so a wrong "no" there falls through to two more and,
  with those empty, emits nothing at all — exactly what deferring would
  have done. The jq and the Python are driven over one fixture set and
  compared, because a boot-time reader and a panel-time reader disagreeing
  about one file is an add-on that deletes what it would have accepted.
  `brain doctor`'s line about that credential is now three sentences
  rather than one, because a lapsed access token is three states and the
  warning was only ever true of one of them: it warns when another store
  is behind it (the terminal falls through to that one, so the CLI never
  gets the run that would refresh its own), says so as an `info` when the
  file can renew itself, and keeps the warning for a past expiry with no
  refresh token. The Fix it offered — delete the credential *and* its
  backup — was the advice that threw the working sign-in away, and it is
  gone.

- **A protected entity written the old way was a protected entity nothing
  could see.** `shadow.would_do` is the one reader of an action list, and
  three writers ask it the only question that matters before a file is
  written: does this touch something somebody said not to touch. It read
  `target: {entity_id}` and a top-level `entity_id:` and stopped — so
  `data: {entity_id: lock.front}`, the oldest of the three spellings and
  what most automations written before 2021 use, arrived as an action with
  no targets at all and passed the check vacuously. Same shape as the
  `choose` that was missed a release ago: a spelling the reader does not
  know is not a refusal, it is a silence. `label_id` and `floor_id` were
  the other half — scopes brAIn has no registry to expand, refused
  outright for areas and devices since 1.44.0 and never mentioned for the
  two Home Assistant added afterwards. All three places an entity id can
  be written are read now, and all four scopes are reported; the tests
  drive the refusal through `choose`, `if/then`, `repeat` and `parallel`
  with the entity in `data` each time.

- **A device action names no service, and nothing looking for one saw it.**
  `{device_id, domain, type}` is what Home Assistant's own editor writes
  when somebody picks a device off a list, which makes it the commonest
  shape in a UI-built automation — and it fell straight through the walk,
  so `_protected_refusal` looked at an automation full of them and
  reported an automation that does nothing. The producer it reaches is the
  condition miner, which edits somebody's own rule rather than composing
  one, and so is precisely the one whose input is full of them. It is
  reported as the device target it is.

- **An entity id brAIn cannot resolve is not an entity id it may write.**
  `is_protected` compares a string against exact ids, `domain.*` and `*`,
  so `entity_id: "{{ trigger.entity_id }}"` — a rule that acts on whatever
  fired it — matched nothing and passed, as did the still-legal
  `entity_id: all`. Neither is a decision that can be made from a config,
  so while protected entities are set neither gets made: an unresolvable
  target is refused in as many words, which is the answer an area target
  has always had with the target spelled differently. An action naming
  nothing at all — a notification, which is most of what a playbook does —
  is untouched.

- **Accepting one proposal wrote a different proposal's automation.** A
  proposal's id is `int(time.time() * 1000)` and everything keys on it, but
  one checks pass files up to three playbooks, three conditions and a
  handful of routines through `add` in a loop, and a write plus a mirror
  publish is well under a millisecond: measured on a real store, eight
  adds produced **four** distinct ids. `get(ts)` returns the first row with
  that stamp and `decide(ts)` ends the first, so pressing Accept on the
  second of a pair wrote the *first* one's automation into
  `automations.yaml`, reloaded, verified it, settled the first one's key,
  and left the card that was pressed exactly where it was. `intents.note`
  has carried the guard against this since it was written; `add` has it now.

- **The self-healer's own window did not cross midnight.** Its quiet-hours
  branch wraps, because `notify_router.in_quiet_hours` does. The other
  branch — the one a house with no quiet hours set actually uses, an hour
  after the settle time `rhythm` measured — was a plain subtraction, and a
  settle time anywhere in the evening puts the target inside the last hour
  of the day: 22:50 measured gives 23:50, so every minute after midnight
  answered no. Forty-five minutes of window became nine on a five-minute
  poll, and a panel restarted at 23:55 woke after the night had gone. From
  outside it reads as a self-healer that has never run.

- **A CRLF `automations.yaml` came back as LF, whole.** `Path.read_text`
  opens in universal-newline mode, so the writer turned every `\r\n` into
  `\n` and wrote the result straight back: one appended entry, or one
  spliced one, and every line ending in somebody's file has changed — by
  the module whose reason for existing is not to hand back a diff nobody
  asked for. `revert` had it worse, reading the snapshot the same way, so
  putting the file back did not put it back.

- **An entry with a block-scalar `description:` could never be edited or
  removed**, which is the shape Home Assistant writes for anything
  multi-line. PyYAML ends a block scalar at the next token's line, which is
  already a line boundary, so the span was cuttable and the refusal was
  answering the wrong question — with a walk-back over the blank lines the
  scanner ran on through, because swallowing somebody's spacing between
  entries is the thing a byte splice must not do.

- **A spliced file is read back before it is written.** Bytes cannot tell
  you whether what is left is still a file Home Assistant can load:
  removing the only entry from a document that ends with its own `...`
  marker leaves `...`, which PyYAML refuses outright — so the reload
  afterwards would have taken out every automation in the house.

- **"Already deleted by hand" and "brAIn will not touch this file" were one
  refusal.** An intent's Remove is the only ending its card has, so
  somebody who took the one-off out of `automations.yaml` themselves — their
  file, their right — met a 409 naming an id that is not there and a row
  nothing could ever clear. The two answers are told apart now.

- **A Remove on a one-off somebody had already deleted returned 409, and
  Remove is an intent's only ending** — so the card stayed on the
  Proposals tab with nothing that could ever clear it. "Already gone" is
  read as the removal having happened: nothing to splice, nothing to
  reload, nothing to put back, and the row leaves the list. The undo
  token's intent branch already skipped the revert when there is nothing
  to revert, so the row still comes back if the press was a mistake.

- **"When did the boiler last run?" is a question, and it was being
  answered with a refusal card.** It opens with the same word as "when the
  guests leave, turn the porch light off", so `INTENT_RE` matched it and
  the ask bar spent a Claude run producing a card that said brAIn could
  not arm the one-off — for something a card would simply have answered.
  The signal is one word further along: an auxiliary verb straight after
  the opener is somebody asking, and an instruction never has one there.
  `INTENT_QUESTION_RE` is that test, and the route negates it. Not
  trailing-`?` detection, which nobody types on a phone.

- **Four moods with two of the same name are three moods and a repeat.**
  Home Assistant derives a scene's entity id from its name, and the one
  optional thing Claude does on this path is choose the four names.
  Nothing checked they were four different ones, and every guard
  downstream passed: the file took both, the reload returned 200, the
  verification was handed an id that really does exist, and the schedule
  was then offered and walked the room through three moods and a repeat.
  `read_names` keeps its "all four or none" contract over the slug now, and
  the writer asks the batch about itself as well as about the file.

- **Renaming a room re-offered a freeze playbook somebody had declined.**
  `proposals.key_for` hashes the config, so nothing a rename can move may
  be in one — which is why the smoke and leak playbooks name the room with
  a template Home Assistant resolves when it fires. The freeze playbook
  watches one room and wrote that room's name into its notification text.

- **A `last_triggered` with no offset was read as local time.**
  `datetime.timestamp()` resolves a naive value against the machine's own
  zone and Core stamps that attribute in UTC, so the error is the house's
  own offset in whichever direction it leans: east of Greenwich a real
  firing resolves to before its own accept and the one-off reads as still
  waiting for ever, west of it something that ran beforehand reads as this
  intent firing.

- **Closing the conversation on screen did not stop the registry holding
  it.** Deleting a conversation is refused while anything holds it open,
  and the refusal names the close route because a refusal with no way to
  satisfy it is a dead end — but `close` removed a background session from
  the listing and left the attached one in it, stopped but still held, so
  the delete came back with the same sentence the person had just obeyed.
  Reachable from the ✕ on the row you are looking at, which is the
  commonest one to press.

- **Two silent wrong answers in the replay.** Home Assistant applies
  `cv.ensure_list` to a nested `conditions:`, so `condition: not` over a
  single mapping is legal — and reading one as an empty list makes `not`
  and `and` true at every instant and `or` false at every instant, which
  is a confident wrong count in the one module whose whole promise is that
  it never produces one. And a `time` condition whose `after:` names an
  `input_datetime` raised `ValueError` where the trigger half already
  refuses the same shape by name, which reached the Replay button as a 500
  about nothing anybody could act on.

- **Four `brain` commands printed a traceback on every interpreter except
  the one the image happens to ship.** `brain doctor --deep`, `brain
  check`, `brain check list`, `brain weekly` and `brain weekly send`
  embedded their report blocks as `python3 -c '…'`, and shell single
  quotes leave a backslash as the only way to put a `"` inside one — which
  inside an f-string *expression* is a `SyntaxError` before Python 3.12.
  Nothing noticed, because nothing had ever run them: they were written,
  reviewed and shipped. They are heredocs now, and the payload is an
  argument rather than something piped in, because **a heredoc is stdin**
  and a pipe into one arrives empty — which reads as an empty week rather
  than as an error, and is the quieter half of the same bug. Every block
  is lifted out of the real file and driven by a test.

## 1.46.0

**The last two items on the ranked twelve, and the change #9 named and
deferred.** #1 one-off intents, the scene-designer half of #11, and the
condition an automation you keep undoing does not have. With this the
twelve is complete: #12 and #4 in 1.29.0, #5 in 1.32–1.33, #9 in 1.34.0,
#10 across 1.35 and 1.37, #7 in 1.38–1.39, #11's thermal half in
1.40–1.41, #8 and #2's first half in 1.42.0, #2's lifecycle in 1.44.0, #6
and #3 in 1.45.0 — and #1 plus #11's scenes here.

All three are new **producers** feeding the proposal lifecycle 1.44.0 made
real, and two of them need brAIn to *edit* somebody's YAML rather than
append to it, which is the new mechanism and the part that had to be right
first.

### Added

- **Changing one entry without touching a byte of the rest of the file**
  (`automation_writer.locate` / `replace_entry` / `remove_entry`).
  1.44.0's writer appends and never re-serialises, because
  `automations.yaml` is somebody's file with their ordering, their
  comments and their quoting in it. Two producers here have to change an
  entry that is already in it, and re-serialising the list to do that
  would hand back a diff nobody asked for on every press.

  So an edit is a **byte splice**: `yaml.compose` builds the node tree
  without constructing any of it and every node carries offsets into the
  text that was parsed. The load-bearing test is therefore not "the file
  still parses" — a writer that round-tripped through PyYAML would pass
  that, keep every value, and quietly delete the comments — but that
  **every byte outside the span is identical** before and after.

  Three things make the span honest, and each is a refusal. A **block**
  collection's `end_mark` runs on to whatever token ended it, so the last
  entry in a file swallows the comment after it and an entry followed by a
  blank line swallows that; a **flow** one closes at its brace. The
  leading `- ` is not in the node, so it is walked back to — across a
  newline, because `-\n  id: x` is the same item written differently. And
  anything that cannot be cut on a line boundary — two entries under one
  id, a document that is not a top-level sequence, an item sharing its
  last line — answers `None`, because nearly-right bytes are somebody's
  file with a hole in it.

- **The condition an automation you keep undoing does not have**
  (`panel/conditions.py`). `auto.overridden` already reports the fight —
  *"you have put Evening lights back 11 times, on 8 separate weekdays"* —
  and leaves somebody to open the automation editor and work out what to
  write. This is the change that answers it, with the ledger's numbers on
  the card.

  **One condition, and it is negated.** The obvious shape — add
  `condition: time` with the band's hours and the pattern's weekdays — is
  wrong in the direction that breaks a working house: a `time` condition
  is a **conjunction**, so an automation carrying one stands down every
  Saturday and Sunday as well, at every hour. What the evidence supports
  is far narrower, so it is one `time` inside a `not`.

  The band is `override_ledger.pattern`'s and is never re-derived — every
  floor that makes one mean something already lives there. Four refusals,
  each carried rather than dropped and none of them a card: an automation
  with no `id` (Home Assistant's own editor cannot change it either, so
  the card says that rather than pretending brAIn is what is in the way),
  one that already stands down over those hours, one whose existing time
  condition names an entity instead of a clock (*"I could not tell"* may
  not be read as *"there is nothing there"*), and a protected target.

  The case on the card is a **pair** of numbers, because one alone is a
  fact about an automation rather than an argument for changing it: *"it
  ran 30 times; with this condition it would have run 22 — 8 fewer, in the
  hours you keep putting it back."*

- **A sentence that happens once** (`panel/intents.py`, `INTENT_RE`, and
  the new `brain.intent` service). *"Turn the porch light off when the
  guests leave."* What gets written is an ordinary automation with
  `mode: single` and one extra action nobody asked the model for —
  `automation.turn_off` on itself — so Home Assistant does the running and
  there is nothing left doing anything afterwards. What is left is a card
  saying it fired, with a **Remove** on it: nothing removes it on its own,
  because an automation that vanished from somebody's file while they were
  not looking is a file they cannot trust. One that has waited a fortnight
  is *labelled*, not deleted.

  Claude writes the config once with reading tools only, and what comes
  back is checked before it becomes anything. The trigger has to be
  replayable — not because a one-off needs a shadow week, but because the
  replay is the only sanity check there is on a trigger that has never
  fired. It has to act once, and `once: false` is a refusal **with the
  restatement shown**, because *"every evening at sunset"* is a good thing
  to want and belongs on the path that gives it a trial. It has to name
  something. And it may not touch a protected entity.

  A refusal is a row on the tab rather than a log line: somebody typed a
  sentence and is waiting for an answer. The ask bar and the service write
  the same request file, so the expensive half has one implementation, and
  the test drives the integration's writer straight into the add-on's
  parser.

- **Four moods for a room** (`panel/scenes.py`). Composed from the
  registries: colour temperature where a bulb takes one, colour where it
  cannot, brightness where there is neither, on and off where there is not
  even that — and a bulb whose modes cannot be read gets the last of those
  rather than being dropped. Night is the only mood that turns most of the
  room off, and which light stays on is matched on its name.

  The card's evidence is the **picture**, because there is no replay and no
  week: a swatch per light per mood, an off light drawn as an empty
  outline rather than a dark square, the lights named in text under the
  strip because a phone has no hover, and a protected light shown as
  skipped. Accepting writes to `scenes.yaml` through the same
  snapshot-append-reload-verify-revert path, and the writer takes a
  **target** rather than growing a twin. Once the four scenes really
  exist, a second proposal offers the schedule that moves between them —
  an ordinary automation, so it gets a replay and a trial week.

  Claude is used for exactly one thing and it is the naming. This is not
  BRight and the docs do not compare the two.

### Fixed

- **`shadow.would_do` did not look inside a `choose`.** It skipped one
  along with the delays and the waits, so `_protected_refusal` — whose
  whole job is to read what an automation would *do* — saw nothing at all
  in one and passed it vacuously. It walks `choose`, `if`/`then`/`else`,
  `repeat`, `parallel` and `sequence` now, to a bounded depth.

- **`shadow.passes` did not wrap midnight on a `time` condition.** Core
  reads `after > before` as "from tonight until tomorrow morning", and
  22:00–01:00 is the commonest window anybody writes one for; testing the
  two bounds separately answers `False` at every instant of such a window,
  so a `not`-wrapped one passes at every instant instead.

- **A YAML file holding nothing but a comment was read as unreadable**
  and refused. Home Assistant's own loader answers `None` to both an empty
  document and a broken one, so the distinction is drawn in the writer —
  and a `scenes.yaml` with one header line is the ordinary case on a house
  that has never saved a scene.

- CI pins Playwright. An unpinned `npm install` in the layout job is a
  dependency on whatever was published a minute ago, and a tarball the
  registry could not serve yet failed the job before a single measure ran.

## 1.45.0

**The two items on the ranked twelve that make the house act, and every
line of both is about what they will not do.** #6 overnight self-healing
and #3 emergency playbooks. Everything brAIn has ever done to a house has
been a person's press on a specific card; these are the first two things
that are not, and they are deliberately the narrowest shapes that still
do the job.

### Added

- **`panel/healing.py` — three things brAIn may fix while you are
  asleep.** A *closed* playbook, keyed to findings the house checks
  already file: start an add-on that was set to run at boot and is not
  running, ping a Z-Wave node the controller has marked dead, reload a
  config entry that failed to set up. All three are calls a person would
  have pressed and all three fail into nothing — a ping moves nothing, a
  reload of something already broken cannot make it more broken, and an
  add-on that was meant to be running is being started the way boot would
  have started it.

  **Verification is free, and it is the only kind worth having.** Nothing
  here reads back whether the call worked, because a 200 from the
  Supervisor is a request being *accepted* — the distinction BRight draws
  between a `play_media` call and a speaker making a sound. What proves a
  heal is the **next checks pass**: the row clears or it does not, and
  the morning brief says which, by name and by the clock (*"started the
  Mosquitto broker add-on at 03:10; it is working now"* / *"…it has not
  cleared yet"*).

  Six refusals, each with the mutation `tests/test_healing.py` catches:

  - **Off by default.** `self_healing` ships `false`. A house does not
    start healing itself because it was updated.
  - **Only in the window.** Once a night, inside quiet hours. With none
    set, an hour after the settle time `rhythm` has measured. With
    neither, **not at all** — and `/api/diagnostics` says so in as many
    words, because a self-healer that has never run looks exactly like
    one with nothing to do, and running at an hour nobody set is acting
    on a guess about when nobody is looking. A night is keyed around
    local midnight, so 23:40 and 03:10 are the same night; a key that
    changed at midnight would let two passes run twenty minutes apart.
  - **One attempt per finding per night**, written to disk after *every*
    attempt rather than at the end, so a restart at three in the morning
    does not start the same add-on twice. The unit is the finding rather
    than the target because the finding is what clears, and the clearing
    is the verification.
  - **Never more than three in a pass.** A house with nine broken things
    at once is not a house to fix unattended; it is a house to look at.
    The plan is ordered oldest-first so a night that hits the cap takes
    the same three every time.
  - **Never on a protected entity, area or device.** `call_service` in
    the MCP server is the chokepoint every Claude path reaches the house
    through, and neither a Supervisor request nor an unattended service
    call from this loop is one of its callers — so the same patterns are
    read here, exactly as `automation_writer` reads them. A target that
    cannot be resolved to plain entities is **skipped, not guessed**: an
    older Core carries no `config_entry_id` on its registry rows, and
    reading "I could not tell" as "nothing is protected" is the bypass
    the list exists to prevent. A ping reaches the *box*, so every entity
    on the node's device is checked and not only the sensor named.
  - **Never a row a person has touched.** `open` only — `fixing` is a
    conversation somebody is already having with brAIn.
  - **Never off a snapshot key that could not be fetched.** `NEEDS` is
    the same claim `checks.run_all` makes about a check: a Supervisor
    that did not answer would otherwise read as every add-on having come
    back, which is `clear_resolved`'s "I could not look is not it went
    away" in the half that acts.

  What is deliberately **not** here: **no power-cycling of anything** (a
  plug switched off and on again has a freezer behind it), **no restart
  of Home Assistant or of brAIn**, and **no Claude run anywhere on this
  path** — a model choosing what to restart is a guess wearing a
  remediation. Every attempt is a `journal.record` line (`healed`,
  `heal_failed`, `heal_skipped`), a row under `healing` in
  `/api/diagnostics` with the skips and their reasons, and a line in the
  next morning brief. A failed call is recorded and never retried the
  same night, which needs no machinery: the attempt is written whatever
  happened to it, and the store is what the next pass reads.

- **`checks/system.py` gains `sys.entry_failed`**, which is the finding
  the third remedy stands on. An integration that fails setup takes
  everything it provides out of the house at once — there is no state to
  look wrong, because there are no states — so nothing else on the
  Findings tab can see it. `config_entries` joins the checks snapshot and
  goes **unavailable rather than empty** when Core will not answer: "no
  entry is failing" and "I could not ask" are different claims and only
  the first may clear a row. A **disabled** entry is somebody's decision
  and an **ignored** one is a discovery somebody waved off; reporting
  either is how this check would fire on a healthy house.
  `migration_error` is deliberately out — that is a restore or a
  downgrade, and a reload cannot touch it.

- **`panel/playbooks.py` — the automation brAIn would write for a bad
  night, offered as a proposal.** Smoke or CO, a water leak, and a freeze
  with the heating stopped. **brAIn never runs one**: it writes it,
  offers it on the Proposals tab, and Home Assistant runs it if — and
  only if — the person accepted it, through 1.44.0's write-reload-verify
  path with every refusal that already carries.

  **Nothing unlocks anything, ever.** The capability page lists doors
  unlocked under smoke and it is wrong: a lock is the canonical protected
  entity, a smoke detector is the sensor most likely in a house to fire
  on burnt toast, and opening the house on a false alarm at three in the
  morning is the worst outcome anything on that page could produce. The
  rule is asserted over **every action of every generated config** rather
  than over the branch that would have written one, because a rule
  checked where the config is built is a rule that holds for the branches
  somebody remembered.

  **Composed deterministically from the registries.** No model picks
  which valve closes — that is a guess wearing a config, and one nobody
  can check afterwards because the automation looks the same either way.
  Claude is used for exactly one optional thing, the paragraph on the
  card, and a run that fails leaves the deterministic sentence in place.

  **Every entity it would act on is listed on the card by name**, grouped
  by what happens to it, and a protected one is rendered as *skipped:
  protected* rather than silently dropped — seeing that brAIn knows the
  valve is there and knows it may not touch it is the point of showing
  it. A playbook with nothing left to do after protection is **not
  proposed**: what remains is a notification, and brAIn already sends
  those. `freeze` is the exception and says so, because nothing here may
  turn a boiler on.

  **A switch is a water shutoff when the word is the whole word.** The
  match is on `water`, `valve`, `stopcock`, `mains` and `shutoff`, and
  **not** on a bare `main` — `switch.main_bedroom_lamp` matches that, and
  a leak playbook that turns the bedroom lamp off is one somebody
  deletes. A shutoff called only "Main" is missed, which costs a line on
  a card somebody can read; the other way round costs trust.

  `proposals.key_for` hashes the config, so the key moves when the sensor
  set moves and a declined playbook comes back when a detector is fitted
  — and rewording the card does not re-offer it. The written automation
  keeps the playbook's own id (`brain_playbook_smoke`), which says what
  it is when somebody opens `automations.yaml` in six months;
  `automation_writer` takes a config's id only when it carries the
  `brain_` prefix, because the duplicate-id refusal is what makes a
  stable id safe.

- **Rehearsal: `GET /api/playbook/{ts}/rehearsal`.** Every call the
  playbook would make, with each target's state right now — *"12 lights →
  on (3 already on), 1 valve → closed (open now)"*. It **executes
  nothing**, and it deliberately does not use `automation.trigger`, which
  would run the actions: that is not a rehearsal, it is the emergency.
  A real rehearsal is setting the detector off on purpose and reading the
  trace afterwards, and the card says so.

### Panel

- The Proposals tab renders a **playbook card**: a Playbook pill, the
  grouped list of what it would act on, the skipped-protected rows, the
  rehearsal as a disclosure that fetches on open (it reads every state in
  the house, and a tab of five playbooks would ask five times before
  anybody looked at one), and the sentence saying it will not unlock a
  door. **No trial button**, and the reason where the button would have
  been: a trial replays the week you lived through, and that week had no
  emergency in it — a button that cannot help is worse than a sentence
  saying why.
- The Diagnostics section under ⚙ shows the healing pass: whether it is
  on, what it did last night, and — when it did nothing — which of the
  three silences that was.

### Notes

- `checks/devices.py` grows `zwave_dead_nodes` beside the set the two
  device checks already share, and `checks/system.py` exports the text of
  the row `addon_down` files: that check writes two rows and only one of
  them is startable, and a finding's text is the one stable id it has.
- The config-entry reload goes through `homeassistant.reload_config_entry`
  — the documented service — so it rides the `call_core_service` the
  accept path already uses, where a domain and a service name are checked
  against the shape one can have. Home Assistant's own frontend reloads
  an entry over REST rather than the WebSocket API; read the call site,
  never the first name that sounds right.

### The chat keeps every open conversation alive

**"I'm trying to switch conversations and it keeps giving me a 409 error
that Claude is still responding. I thought the whole point was like a hot
swap between these conversations."** They were right, and the refusal was
honest rather than lazy: `chat_session.session()` was a module singleton,
one `ChatSession` holding one `claude` process, so switching conversations
was a stop and a `--resume` — and refusing mid-answer was the only
alternative to throwing an answer away. Native Claude Code has never
worked that way. Three terminal tabs are three processes, each answering
on its own, which is exactly the thing the chat was being asked for. The
fix is not a better refusal. It is to stop having one process.

- **`chat_session.SessionRegistry` — many sessions, one attached.**
  `ChatSession` is unchanged in what it *is*: one process, one transcript,
  its own subscribers. What is new is that there are several of them and
  that `attach` — which changes which one the stream serves and which one
  `send` goes to — **stops nothing**. Walk away from a conversation
  mid-answer and it goes on answering: its events land in its own
  transcript and reach its own subscribers, and it is finished and waiting
  when you come back. `session()` still means "the attached one", so
  every caller that only knows about one conversation kept working
  unchanged.
- **The cap is on processes, not on conversations** — `chat_max_sessions`,
  a panel setting rather than a `config.yaml` option because it is the
  sort of number somebody changes while looking at the chat. Three by
  default, one to eight. You may have as many conversations as you like;
  Claude Code keeps every one of them, and one with no process costs
  nothing but a file.
- **Eviction takes the least recently active IDLE session, never a busy
  one.** An LRU that could take the busy one would break precisely the
  thing this exists to protect. The evicted session keeps its transcript,
  keeps its row, and gets a **notice** saying why its process went — so
  switching back is instant and explains the gap instead of looking like
  something that crashed, and the next message there resumes the
  conversation exactly as it always could.
- **One 409 is left, and it is about the cap.** Every live chat busy and
  nothing idle to close: it names how many are open and the setting that
  changes it, rather than blaming an answer you can still watch being
  written. A model pick still refuses mid-answer — the model is an argv
  flag and applying it is a restart that would lose the reply — but the
  sentence now says which conversation is busy and offers the thing that
  works, which is to go and talk in another one.
- **One transcript file per conversation** (`/data/chat/<session id>.json`,
  and `backup_exclude` names the directory). A single file was the shape
  of a single session; two live ones writing it would each hold half a
  scrollback. The old single file is migrated once, when the directory is
  created, so an upgrade does not blank the pane somebody was reading. A
  session the CLI has not named yet is deliberately not persisted at all:
  everything worth keeping already has an id by the time it has anything
  in it.
- **The rail and the ⋯ dialog say what each session is doing.** Three
  states and two of them draw anything — nothing at all for a row with no
  process (which is most of them, and is not news), a quiet
  **answering…** while a turn runs in the background, and **Needs your
  OK** for one waiting on an approval. The join happens server-side, once:
  the listing is Claude Code's store and the marks are ours, and two
  surfaces each doing that join is two chances to disagree about whether a
  row is answering. Marks are pushed down the stream rather than polled,
  because the answer only changes when something already had an event to
  send.
- **A background approval reaches you.** A `can_use_tool` in a
  conversation nobody is looking at declines itself after ten minutes, so
  the badge on the row is only half an answer — there is no rail at all on
  a phone. The attached chat gets a toast naming the conversation, with a
  press that opens it.
- **Deleting a conversation any session is holding is refused**, not only
  the one on screen, and the ✕ offers the way out rather than leaving a
  no: close the session, then delete. It asks first, because closing one
  mid-answer loses what it was writing. `/api/diagnostics` carries the
  registry — live, busy, held, the cap and how many the cap has stopped —
  because a session closed to make room and one that crashed leave the
  same silence otherwise.

`tests/test_chat_terminal.py` gains `TestManySessions`, driving the real
fake CLI through the real registry: the old failure reproduced first
(`ChatSession.resume` during a busy answer still raises, because it is
still the destructive path) and then the same moment through the registry,
where it succeeds and the abandoned answer lands in *its* transcript and
nowhere else. Every refusal above was verified by mutation.

## 1.44.0

**1.42.0's last two steps did nothing.** It shipped the proposal lifecycle —
`proposed → trialling → accepted | declined` — and the two that make it mean
anything were unimplemented. "Try it for a week" set a status and an end date,
and nothing ever looked at the week: `proposals.trial_due` and
`proposals.record_trial` had no caller outside their own tests. Accept recorded
a status, wrote a memory line and deleted the row, and **the automation was
never created**. A feature that does nothing is indistinguishable from one that
is broken, and both of these read from the tab as the second.

### Added

- **`panel/trials.py` — a trial is a replay of the week you lived through,
  graded against what you actually did.** There is no live-event subscription
  behind this and there does not need to be: `shadow.replay` already says when
  the automation would have fired over a window the recorder holds, and
  `panel/routines.py`'s ledger already says what a *person* did in it. So the
  whole trial is arithmetic over two things that exist, and nothing here
  fetches, writes or decides — the split `baselines.py`, `closures.py` and
  `thermal.py` keep.

  It is re-run on **every checks pass** rather than once at the end. A replay
  costs one history fetch, so *"three days in: it would have fired three times
  and you did the same twice"* is free, where a report that only exists on the
  seventh day is a week of a card saying nothing. When the week is up the row
  stays `trialling` with its result attached: ending a trial is a person's
  press, which is exactly what `record_trial` already refused to do for itself.

  **Three verdicts, and the third is the one worth having.** *Agreed* is a
  press to the same state within `AGREE_WINDOW_S` of the firing. *Disagreed* is
  nothing happening, which is weak evidence either way and says so by its name.
  *Contradicted* is the person putting the entity to the **opposite** state in
  that window — they would have undone it, and folding that into "disagreed"
  reports a change somebody actively did not want as merely unproven, which is
  `auto.overridden`'s argument one layer earlier. Each firing lands in exactly
  one bucket, decided by the **nearest** press, so a verdict cannot depend on
  the order the ledger happens to be in.

  **A refusal is carried, never zeroed.** *"It would never have fired"* and
  *"brAIn cannot replay this"* are different answers and only one of them is
  about the automation. The same holds for an action this cannot read as one
  entity going to one state — `routines.service_for` is the authority on that,
  so the reader cannot drift from the producer that wrote the config.

- **`panel/automation_writer.py` — a yes becomes an automation, and it can be
  taken back.** This is the first code in the add-on that changes `/config`
  **without a Claude run and without somebody pressing Fix it**, so it is the
  narrowest thing that can do the job.

  **Snapshot first, append never rewrite.** The snapshot goes into the same
  edit journal `scripts/brain-edit-snapshot.py` writes, in the same line shape,
  so `brain undo` reverts this exactly as it reverts a Claude edit — there is
  no second undo mechanism to keep true, and `tests/test_automation_writer.py`
  drives the real shell script rather than asserting a shape it might not read.
  The append is *text*: `automations.yaml` is somebody's file, with their
  ordering, their comments and their quoting, and a writer that re-serialised
  the whole list would hand back a diff nobody asked for on every accept. The
  test asserts the prefix of the file is **byte-identical**, not merely that it
  still parses.

  **Four refusals, each a sentence rather than a guess.** A **protected
  entity** is asked about here because `protected_entities` is enforced at the
  MCP server's `call_service` and a YAML file the panel writes is not one of
  its callers — same patterns, same wildcards; an **area or device target** is
  refused outright while the list is non-empty, because resolving one needs
  registries this has none of and a protected entity reached through its area
  is the bypass. A house with no `automation: !include automations.yaml` keeps
  its automations somewhere this cannot find, and appending to a file Core does
  not read is a change that silently does nothing — the refusal **names the
  line it looked for** rather than guessing at another file. A file that is not
  a list of automations is somebody's config in a shape this does not
  understand. And a duplicate `id` is a config Core refuses to load, where a
  duplicate `alias` is a house where nobody can tell the two apart.

  The `alias` is added at write time rather than in `routines.to_config`, which
  deliberately carries none: that config is what `proposals.key_for` hashes,
  and a title holds the entity's name and the time, either of which can move
  without the change moving.

- **Accept writes it, reloads, verifies, and only then settles.** Three claims,
  and they were being reported as one. *The file was written* is the writer.
  *Home Assistant read it* is `automation.reload`. *The automation exists* is a
  state in Core — and only the third is what somebody pressing Accept meant. A
  `mode:` Core does not recognise, a trigger a custom integration owns and has
  not loaded, a read-only `/config`: each of those leaves a file on disk and a
  reload that returns 200 and no automation. The same distinction BRight draws
  between a `play_media` call being accepted and a speaker making a sound.

  Any of the three failing puts the file back, reloads again and returns a
  **409 with the sentence**. A yes that could not be honoured is not a yes that
  was recorded: the proposal is exactly where it was, with no memory line and
  no settled key.

  **Undo reverses all three effects or says which one it could not** — the
  file, the reload, and the row (`proposals.reopen`, keyed on the original
  `ts`, refusing over an occupied one and dropping the settled key as
  `unsettle` does), plus the queued memory line. A trial that was running when
  it was accepted comes back as a *proposal* rather than as a trial whose week
  has since passed, because "try it for a week" is a promise about the next
  seven days. And an undo that claimed success while the automation was still
  running would be worse than one that reported the failure, so `undone` is all
  three or none.

  The settled entry carries the `automation_id` and `entity_id`, because
  "accepted" and "accepted, and here is what it became" are different claims
  and only the second can be checked against the house six months later. The
  change is announced as **its own message** rather than as a finding — nothing
  is wrong, there is no severity and no button on it that could end anything —
  and it is sent rather than held, which is the one sender here with somebody
  awake by construction. `journal.OUTCOMES` gains `applied`.

- **`ha_data.call_core_service` and `ha_data.entity_exists`.**
  `ha_data.call_service` is `brain.*`-only by construction — it hardcodes the
  domain, which is what stops a caller turning a request for brAIn's own
  service into a request for anybody's. The general one has exactly one caller,
  and both halves of its path are checked against the shape a service name can
  have, because pasting a name off the wire into a URL is what made
  `history_params` a partial SSRF. `entity_exists` reads a 404 as *the answer*
  and anything else as an error: "Core did not answer" and "Core says it is not
  there" are different claims.

- **`/api/diagnostics` reports trials apart from results.** "3 trialling, 0
  with a result" is the exact shape of the failure this release fixes, and it
  is unreadable from a single count.

### Panel

- **A trial that reports nothing is a trial nobody can tell is running, and
  that is what the card showed for a release.** The Proposals tab now says
  where a trial has got to and what the week has found, in words somebody
  would use: *"Day 3 of 7 · would have fired 6 times · you did the same on 4
  · nothing happened on 1 · you did the opposite on 1"*. Every number comes
  off `trial_result` — `firings` is capped at 50 where the counts are not, so
  adding the list up in the browser would be a second answer that goes wrong
  in exactly the week busy enough to matter. The three states a trial can be
  in are three different sentences, because they are three different answers:
  graded; **not graded yet**, for a row that started trialling since the last
  checks pass, where zeros would read as *"it would never have fired"*; and
  **refused**, carried whole, which is about brAIn rather than about the
  automation — and that card keeps its buttons, since a trial that could not
  be graded is still a person's decision and the replay evidence is still on
  it. Past `trial_ends_at` the line becomes *"Trial over:"*, the row stays on
  the list (ending one is a press) and Accept becomes the primary action. The
  "re-graded every few hours" sentence appears once for the list rather than
  once per card, because three open trials would otherwise carry it three
  times and it would be read on none of them.

- **A yes that Home Assistant would not honour is read on the card, not in a
  toast.** The 409 carries a sentence and the whole list with the row still on
  it, so the panel re-renders from the payload and puts the refusal *where the
  buttons were* — the arrangement the decline reason box already uses, for the
  same reason: what you are reading about has to stay on screen while you read
  it. Dismiss brings the buttons back. A yes that landed takes the row away
  and says *"Added ‹name› to your automations"* with **Undo** on the same
  toast every finding ending uses; undoing reverses the file, the reload and
  the row, and when it cannot, the toast says which half failed in the
  server's own words — an "undone" over an automation still running would be
  worse than the failure it hid. Undo is a 44px target on touch: it takes back
  a change to somebody's house and the offer expires with the toast.

- **`tests/manual/measure-proposals.mjs` drives all of it** against the real
  renderer behind a stubbed fetch, with a proposal in each trial state. It
  fails on a missing progress line, on the store's vocabulary reaching the
  card (`contradicted` is nobody's word), on an ungraded trial rendering
  zeros, on a refused accept that does not leave its sentence on the card, on
  an accepted one that stays on the list or offers no Undo, and on anything
  under the touch floor at 390, 430, 768 and 1200px.

### Fixed

- **"Nothing brAIn writes is ever enabled without a trial" was not true, and the
  docs said it in four places.** The panel has always offered Accept on a
  `proposed` row and `decide` takes any open status, so a person could skip
  the week — which is right: it is their house and their yes, and a
  mandatory trial would be the same paternalism as a required reason box.
  What must never happen is enabling *on its own*, and every doc now says
  exactly that and what skipping the trial costs (the evidence). The store's
  own docstring also still described the 1.42.0 trial that never ran —
  "evaluating against live events… within three minutes" — and now describes
  the one that does.

- **A protected entity is dropped at the producer as well as at the writer.**
  `routines.mine` now takes the patterns (read by the caller — the miner stays
  pure) and skips a habit on an entity `automation_writer.apply` would refuse.
  The writer has to refuse one, being the last gate before `/config`, but a
  card offering something brAIn will not do is a wasted no.
## 1.43.1

Three things that ran, quietly, and did the wrong thing.

### Fixed

- **The morning brief never saw the health verdict.** `_send_brief` awaited
  `_diagnostics_payload()` — a plain function returning a dict — so every
  call raised, the `try` around it logged at *info* and carried on with an
  empty verdict, and the "brAIn itself is degraded" reason in
  `brief.worth_saying` could never fire. It runs on a thread now, and a test
  drives a degraded verdict through to `worth_saying` rather than grepping
  for the line.
- **`every day` was granted at the weekday hour for a house that sleeps
  in at weekends.** `routines._best_shape` earns `every day` only when both
  halves of the week hold up on their own — right — but it never asked
  whether they hold up at the *same time*, and the merged set could not
  tell it: the spread is a median deviation, so fifteen weekday presses at
  07:00 hid six weekend ones at 10:00 completely and the union came out
  as `every day at 07:00`, spread zero. That is the exact trigger the
  function exists to refuse. The halves have to agree on the hour now, and
  when they do not the answer is the narrower true claim rather than
  nothing (the old code also dropped the habit outright whenever the
  union was refused).
- **The fixer had no Home Assistant.** Every other Claude path runs from
  `/config` and inherits `.mcp.json` and `settings.local.json` for free;
  the engine runs card and fix runs from CLAUDE_HOME on purpose (so their
  transcripts stay out of the Chats rail) and inherited neither. So the
  analyst had no tools, and "Fix it" answered — accurately — *I have no
  working Home Assistant connection … this session is confined to
  /data/home*. The project is lent by flag now: `--mcp-config` for both,
  `--add-dir` and `--settings` for the fixer alone, because the analyst's
  allow-list is asserted from both ends and a file pre-approving Bash and
  Write would widen it.
- **A finding's title was sliced at 200 characters, mid-word.** The model
  wrote the whole argument into `text`, the store kept the first 200
  characters and threw the rest away, so the card read *"something you
  int"* and the sentence saying what to do was gone. An over-long title is
  cut at its last sentence end and the remainder leads the detail; the
  contract now says the title is one sentence and where the argument goes.
- **"Claude account connected 🎉" on every return to the tab.** The
  sign-in poll toasted whenever the server reported `done`, which it does
  for as long as the credential lives, and the tab-visibility handler
  re-ran the poll for that phase. The toast is for *arriving* at done from
  a phase this page watched, and a return to the tab no longer polls a
  finished sign-in at all.
- **Discuss opens its own conversation.** Handing a finding to the chat
  appended it to whatever conversation was open — the garage lights under
  a half-finished question about the heating. It starts a fresh one; the
  old chat stays in the list.
- **Switching the chat to the classic terminal froze the panel.** The
  handoff ran `tmux new-window` with a blocking `subprocess.run` directly
  on the event loop, so every request, SSE stream and the terminal bridge
  stalled for up to ten seconds. It runs on a thread.

## 1.43.0

Signing in, from the panel. brAIn could sign you in **once**, and after that
had nothing to say about it: the sign-in screen was gated on `authenticated`
alone, so the moment a credential existed there was no route back to it — and
`authenticated` is true for a credential that has **stopped working**, because
the panel's own store records no expiry and the only liveness signal a pasted
token has is a 401 when something uses it. So the exact state that needed the
screen (a token that died on a Tuesday, the chip reading *Claude auth failed*)
was the one state with nothing to press. `/api/auth/logout` had existed since
the first release and nothing in the UI ever called it.

The command line was the other half, and it had three separate ways of telling
somebody a true thing that read as a false one.

### Added

- **⚙ Settings → Claude account.** The first section of the dialog, because
  everything else in there is a preference and this is what decides whether
  the add-on works at all. It names the credential in use, **which of the
  three stores it came from**, when it was saved, and the verdict of the last
  real check — then **Sign in again**, **Check it now** and **Sign out**.
- **All three credential stores, always** (`GET /api/auth`). A surface that
  can see only its own file answers *"signed in and shared"* with *"not signed
  in"*, which is exactly what `ha login --status` did to somebody who had
  signed in through the panel perfectly well.
- **Sharing a login is a button** (`POST /api/auth/share` / `/unshare`, and
  `ha login --share`). Writing `/config/.brain/secrets/claude_auth.json` — the
  one store outside the add-on that other BRUH add-ons can read — used to be
  `ha login`'s alone, so a panel sign-in could not be shared without a fresh
  OAuth round trip through a command you had to already know about. It stays
  **off unless you turn it on**, and the dialog says why: `/config` rides in
  Home Assistant backups, which are unencrypted unless you opted in.
- **`brain login`**, the same command as `ha login`. The split is *brAIn's
  faculties* vs *Home Assistant operations* and a credential is neither, so
  the rule cannot settle it; what does is that both spellings are things
  people type.
- **`ha login --share`** publishes a login you already have, and
  **`ha login --status`** now reports all three stores with the CLI's expiry
  read, so *"signed in"* and *"signed in **and** shared"* are different lines.
- **Check it now** re-earns the auth verdict on demand
  (`POST /api/auth/recheck`). It was otherwise only ever re-earned lazily on a
  six-hour ageing — right for an unattended poll, useless to somebody who has
  just fixed their login in the terminal and is looking at a chip that still
  says it failed.
- `tests/manual/measure-account.mjs`, in CI's `layout` job: it drives the real
  renderers and fails when the sign-in screen is unreachable, when a store
  goes unlisted, or when a target in the section is under the touch floor.

### Fixed

- **`ha login` with no terminal hung forever instead of refusing.**
  `claude setup-token` prints a link and then blocks reading a code from
  stdin; with nothing attached there is nothing to paste into, so it sat
  there until something killed it — and the last thing printed was
  *"Starting the Claude OAuth token flow..."*, which is indistinguishable
  from working. Anything non-interactive (a script, CI, an agent) hit it. It
  now refuses immediately, naming the routes that **do** work without a
  terminal. The test holds it with stdin as an open pipe that never delivers,
  not `/dev/null`: `/dev/null` is an instant EOF, so the old script fails fast
  there and the test would have passed against the bug.
- **The auth chip is a control.** It renders only for trouble, and trouble is
  exactly when there is something to press — it was a `<span>` with no
  handler (and unreachable from a keyboard). It presses through to the
  sign-in screen, which is now reachable with a credential stored.
- **Signing out while a login was shared left you signed in.** `get_auth`
  reads the shared file two branches below the panel's own, so a sign-out
  that spared it handed the very next request the credential it had just
  removed. The dialog now says a shared copy exists and ticks the box to
  take it with you; the default is unchanged, because that file may have been
  published from a terminal by somebody else.
- **Three places named `ha-share-login`, which has never been a command.**
  It is this script's *filename*; only `brain` and `ha` are copied onto PATH.
  `--status`, the failure hint and `run.sh`'s startup tip all told people to
  run something that answers *command not found*.
- **Claude Code's own session token is refused for sharing, in a sentence.**
  Its `accessToken` is short-lived and the CLI refreshes it for itself; the
  shared file records no refresh token, so a copy works for a few hours and
  then breaks every add-on reading it, silently. It is also the store most
  likely to be the only one present — which is exactly when somebody reaches
  for the button.

## 1.42.0

The capability map's **shadow runner**, and the fifth kind of knowledge it
exists to serve. Everything ranked above the forecasts on that map stands on
one thing brAIn could not do: try a change without committing the house to it.

### Added

- **`panel/shadow.py` — what an automation would have done.** Takes an
  automation, evaluates its triggers and conditions against the **recorded
  past**, and reports when it would have fired and what it would have done. It
  calls no service and touches nothing. *"Over the last 30 days this would have
  fired 26 times; on 4 a condition would have blocked it."*

  **The scope is four trigger kinds and the refusal is the feature.** `time`,
  `state`, `numeric_state` and `template` are what the recorder can
  reconstruct. Anything else is refused **whole**, naming the kind — never
  trimmed to the replayable subset, because reporting "this would have fired
  twice" about an automation whose webhook fires forty times a day is a
  confident wrong number that reads exactly like a right one, and it is the
  number somebody would decide on.

  A template is replayed only when every entity it names is in the timeline,
  and only a named set of Home Assistant's own helpers is allowed. Rendering
  against a half-built world gives a blank; a blank reads as `unknown`, which
  reads as `false`, which is a confident *no*.

  The details that decide whether a number is right: `for:` is a promise about
  a stretch, answered from the **next** sample rather than this one;
  `numeric_state` is a **crossing**, never a level; a template fires on the
  **edge**, not on every moment it stays true; and an area or device target is
  recorded and deliberately **not** resolved, because expanding one needs the
  registry as it was at the time.

- **`panel/proposals.py` — what could be better.** The fifth kind of knowledge,
  with its own store and its own tab: a list of things you might want sitting
  beside a list of things that are broken makes both worse. The lifecycle is
  `proposed → trialling → accepted | declined`, and **nothing brAIn writes is
  ever enabled without a trial**.

  Its decisions are refusals: the key is the **change** and not the sentence,
  so a miner that rewords its explanation is still offering what you declined;
  a declined key is remembered forever while the row is prunable; past
  `MAX_OPEN` the tab **refuses** a new proposal rather than pushing an
  unanswered one out; `record_trial` does not end the trial, because a store
  that ended one by writing its own result would be deciding the thing it is
  reporting on; and a decline **with** a reason is a fact about the house while
  one without is a preference about a suggestion, which memory has no use for.

- **`panel/routines.py` — what you already do by hand, and the offer it earns.**
  A store with a surface and nothing filling it is a feature that does nothing,
  which is indistinguishable from a broken one, so the first producer ships
  with it. The checks pass keeps the changes a **person** caused — the second
  deliberate exception to `actions.py` persisting nothing, and the same
  narrower claim `override_ledger` makes: tens of rows a day, not the timeline.
  An automated move is kept as **one timestamp per key**, because the only
  question asked of it is *does something already do this*.

  Five floors, each asserted in `tests/test_routines.py` against the case it
  must NOT fire on before the case it must find. **Six separate days**, not six
  presses — twelve presses on one Monday is one Monday. **A share of the days
  it could have happened on**, which is the denominator `auto.overridden`
  shipped without: six times in a fortnight is a habit and six times in two
  months is a coincidence, and a count reports both identically. **A time
  rather than a stretch of evening**, on `rhythm.py`'s own circular arithmetic,
  because a straight median of times either side of midnight is noon. **It has
  to still be happening.** And **nothing may already do it**, or the proposal
  is `auto.conflict` written on purpose.

  `every day` has to be earned **twice**, once on each half of the week: a
  habit on ten weekdays and one Sunday clears the whole-window share
  comfortably, and calling it daily builds a trigger that fires on two mornings
  nobody wanted it. The cost is that a genuinely daily habit reads as
  `weekdays` for three weeks, which is the cheaper mistake and is asserted
  rather than described.

  What it writes is a plain time trigger and a weekday condition when the habit
  has one — never a condition it did not measure. The config carries **no
  `alias`**, because `proposals.key_for` hashes it and a title carries both the
  entity's name, which a rename moves, and the time, which the median moves by
  a minute: either would re-offer at 18:41 what was declined at 18:40. The
  trigger time is rounded to five minutes for the same reason, and because it
  then reads like a time somebody would have chosen.

- **The API**: `GET /api/proposals`, `POST /api/proposal/{ts}/trial`,
  `POST /api/proposal/{ts}/{accept,decline}` and `POST /api/replay`. A decline's
  note goes through the same `_submit_memory` path a finding's "Wrong" uses, so
  an answer teaches the same thing whichever list it was given on. A replay
  refusal is a **422 with the reason in words**, because "it would never have
  fired" and "brAIn cannot replay this" are different answers.

  Both doors — the Replay button and the habit miner offering a proposal — go
  through one `_replay_config`, because "how often would this have fired" asked
  two ways is two answers waiting to disagree.

- **`/api/diagnostics` carries the miner and the store.** A tab with nothing on
  it reads the same whether the miner found no habit or the ledger has been
  empty since March, and "I could not look" versus "there was nothing" is the
  distinction every check in this add-on carries. The empty state names the
  floor rather than leaving somebody to wonder whether it is broken.

  **The replay does not use `ha_data.get_history`.** That helper downsamples
  numeric series into hourly buckets, drops `unavailable`/`unknown` and caps how
  many changes it keeps — correct for handing a model a summary, fatal here. A
  replay counts **edges**, and an hourly bucket has already thrown away the
  moment a sensor crossed its threshold.

### Fixed

- **The image did not ship Jinja, and only a comment said it did.** The
  template branch of the replay carried `# pragma: no cover — the image ships
  jinja2` and `brain/Dockerfile` installed no such package, so **every
  template trigger refused on every real install** while three tests passed on
  machines that happened to have Jinja from somewhere else. A comment cannot
  fail — the same shape as a grep for a line standing in for a test of what
  the line does. `py3-jinja2` is in the image, `jinja2` is in the test
  requirements, and `test_the_image_ships_what_a_template_needs` fails if
  either goes; a second test renders a template through `shadow`'s own path
  rather than asking whether `jinja2` imports.

- **`_num` guards on `math.isfinite`, not on the `f != f` NaN idiom.** CodeQL
  reads that idiom as a comparison of identical values and it was right to ask
  — and the wider guard it named catches the case the idiom missed:
  `float("inf")` parses happily and satisfies `above:` for ever, so a sensor
  reporting it would fire the trigger and then hold it against every later
  crossing. A state that is not a *finite* number is not a number a replay can
  answer with.

- **The history query was built by pasting entity ids into a URL, in three
  places.** `ha_data.get_history`, `closures.fetch_history` and
  `shadow.fetch_history` each wrote `?filter_entity_id={','.join(ids)}` — and
  `_rest_get`'s own docstring already said not to, and said why: *"nothing a
  caller passes can steer the request into being a different request… equally
  how an ordinary entity id with an odd character in it would silently corrupt
  the call."* All three were written past it.

  On the replay path the ids come out of an automation config that arrived in
  an HTTP body, so an id carrying `&` is a **second parameter** rather than a
  value — a partial SSRF (`py/partial-ssrf`), and CodeQL was right to call it
  critical. Off that path the ids come from the registry and the same
  character corrupts the call quietly instead, which is the failure nobody
  would ever have traced.

  One `history_params` builds it now, out of ids checked against
  `ENTITY_ID_RE`, handed to aiohttp as `params` so it does the encoding; a bad
  id is **dropped, not escaped**, because an id that is not an id names
  nothing and would spend a request asking Core about a made-up string. The
  shapes are asserted against a real aiohttp server rather than against a
  string the test wrote — the valueless flags Core wants are exactly the
  detail a hand-written expectation gets wrong the same way the code does —
  and a grep-level test fails a fourth copy, the way `atomic_write`'s does.

- **The template allow-list moved onto the render path.** `render_template`
  renders a Jinja string that arrived in an HTTP body, and the allow-list that
  makes that safe ran only in `check_replayable` — an earlier and separate
  pass, so the sandbox was reached safely only while every caller remembered
  to validate first. That is the same shape as asking `protected_entities`
  anywhere but the chokepoint. It validates for itself now; validating twice
  on the replay path costs one regex sweep of a short string.

- **The sandbox renders with `autoescape=True`.** Its output never reaches a
  browser and cannot change the verdict — the result is compared against a
  fixed set of words — so the safe setting is free, and the day somebody puts
  that output on a page is the day the missing escape matters.

- **The seventh tab moved the top bar's breakpoint, and broke its touch floor
  at 320px.** A tab is ~90px of row, so the single-row shape stopped fitting
  the two trouble states (1302px paused, 1328px on a failed login): the band
  moves from 1240 to **1340**, taken from what `measure-topbar.mjs` reports
  rather than guessed. And seven 44px tabs plus their gaps need 320px exactly,
  leaving nothing for the bar's own padding — every tab came out 42px on the
  narrowest phone. The strip **wraps** now, with `min-width` on the tab making
  the fit binary, so the row gives way at whatever width stops holding it and
  the labels and the targets both survive; only 320px pays for it, and the
  panel remeasures `--bar-h` to match.

### Tests

- `tests/test_shadow.py` (41), `tests/test_proposals.py` (30) and
  `tests/test_routines.py` (30), with every guard verified by **mutation** —
  break it, watch the test fail, restore it. That caught one test whose name
  claimed something it did not measure: the numeric-crossing fixture never had
  two consecutive samples above the bar, so "fires on the crossing" and "fires
  on the level" gave the same answer.

- `tests/manual/measure-proposals.mjs` joins the `layout` job, and
  `test_no_width_gets_a_row_of_bare_glyphs` now names its tabs instead of
  counting them — a count says nothing about whether the tab added last kept
  its label.

## 1.41.1

### Fixed

- `thermal.RECENT_BUCKET_S`, a constant assigned and read nowhere, removed —
  CodeQL's finding on the 1.41.0 pull request, and a correct one. The number
  was written as documentation of the five-minute bucket, but the resolution
  is already stated in prose one line above it and expressed as
  `"period": "5minute"` in the query three lines below, so it recorded a fact
  nothing needed it for.

  It is the same query `TestNoLoggerNothingLogsThrough` is a narrow slice of,
  so the obvious move was to widen that guard — measured, and it does not
  hold. File-local it reports 163, nearly all of them `const.py` names that
  exist precisely to be imported somewhere else; repo-wide it reports 11, and
  three of those are `CONFIG_SCHEMA`, which Home Assistant reads off an
  integration module *by name* at setup, so nothing here refers to it and
  deleting it would break all three integrations. A rule with exceptions no
  test can tell from real dead code is a rule that needs a hand-maintained
  allow-list, and that is a guard that rots. The reasoning is recorded in
  `tests/test_code_scanning.py`'s docstring instead.

## 1.41.0

### Added

The rest of the capability map's **#11**. 1.40.0 measured how each room holds
its heat; this is what the measurement is *for* — three findings, each
answering a question no single state in Home Assistant can.

- **`climate.preheat` — the heating starts too late.** A schedule set to a
  fixed hour warms the bedroom to its setpoint at 07:40 in a house that is up
  at 07:00, every weekday, and nothing anywhere records a fault: the
  automation ran, the thermostat called, the room got warm. Three of brAIn's
  own measurements have to agree before it will say so — `rhythm` for when
  this house actually gets up, `baselines` for what the room reads at that
  hour of an ordinary week, and the thermal model for how long the climb takes
  — and then it names the time the call would have to come.

  It reports **weekday mornings only**, because that is where a schedule
  exists and where `rhythm` has the days behind it (a weekend accrues two days
  a week and takes about five weeks to measure). And it says nothing at all
  until the wake time is measured rather than guessed: a preheat time pinned
  to a typed-in 07:00 is a guess wearing a number. **The proof that the
  heating *does* arrive is required**, not optional — a room still short two
  hours later is `climate.underheated`'s finding, and "start earlier" is
  advice that cannot work on one.

- **`climate.window` — a room losing heat faster than it can.** More than
  twice what its own `k` allows is a route the walls do not have. This check
  is only *sayable* because the model exists: the same half-degree in ten
  minutes is a draught in one room and an ordinary evening in another, and no
  fixed threshold can tell them apart. The room's allowance is read where the
  fall **started** rather than where it ended — a room's allowed loss shrinks
  as it cools, so the end sets a lower bar, and the start is the reading that
  gives the model the benefit of the doubt.

- **`climate.freeze` — the pipes.** From the current reading and the current
  outdoor temperature, when this room reaches 5 °C: where water in an outside
  wall starts to be at risk, well before the room's own thermometer reads
  freezing. It only reports a room that is **already falling**, rather than
  assuming nothing heats it — `coast` describes an unheated room and no state
  anywhere says the heating is off, so the fall is the evidence.

- **`thermal.recent`** is the live half of the snapshot key, the way
  `appliances` already does it: the nightly store says how a room behaves, and
  the checks pass fetches what it is doing now — the modelled rooms and their
  outdoor reference, over four hours. **Five-minute statistics, not hourly**,
  because an hourly mean cannot see a window opened forty minutes ago: it is
  still inside the hour that has not closed. One fetch, two checks.

- `climate.freeze` and `climate.window` ride at **`now`** urgency and may
  break quiet hours — a freeze warning at 3am is exactly when it is wanted,
  and an open window costs money for as long as it stays open. `climate.preheat`
  stays `whenever`: a schedule that starts late will start late again tomorrow.

- Both live checks **stand down for the room the other claims**, freeze first.
  A room freezing because a window is open is one problem, and the sentence
  that names the freezing is the one worth waking somebody for — the same
  arrangement `climate.underheated` and `climate.heat_loss` already keep.

### Tests

- 26 more cases in `tests/test_thermal.py` (83 total), and each new guard is
  verified against the failure it exists for rather than only against the fix:
  dropping freeze's "already falling" evidence makes it forecast a heated
  room; dropping preheat's "it does get there later" proof makes it advise an
  earlier start on a room that never arrives; removing `recent_fall`'s span
  floor turns a thermometer's own 0.1 step into a rate; and reading the window
  allowance at the end of the fall instead of the start reports a room the
  model can account for.
- The clean fixture in `tests/test_house_checks.py` gained live readings — a
  cold evening with every room easing down well inside what its insulation
  allows — so both live checks run their whole loop over four rooms and are
  asserted silent, rather than silent for want of data.

## 1.40.0

### Added

- **A thermal model of the house** (`panel/thermal.py`), roadmap item **#11**'s
  larger half. Every climate capability people actually want — start the
  heating so the bedroom is warm *when we get up*, tell me a window is open
  rather than that it is cold, warn me the pipes will freeze by morning, say
  what a 17°C setback would cost — is the same two numbers about a room, and
  brAIn held neither. Without them each of those is a threshold somebody
  guesses at, and a threshold that is right in one house is wrong in the next:
  a stone cottage and a new flat lose heat an order of magnitude apart, and so
  do two rooms of one house.

  The two numbers are Newton's. **`k`**, the loss coefficient, is how fast a
  room falls towards outside; its reciprocal is the time constant, which is
  the number people have an intuition for ("this room holds its heat for about
  eight hours"). **`h`**, the gain, is how fast anything puts the heat back.
  Both are measured per room, nightly, from a month of hourly statistics,
  against one outdoor reference — and the reference brAIn chose is recorded in
  the payload, because every `k` in the house is measured against that one
  choice and a reference nobody can check is a reference nobody can correct.

  Five rules keep it honest, and each answers a way it would otherwise be
  confidently wrong:

  - **The sun is the confounder, and night is the gate.** A south-facing room
    warms with the heating off, so a fit that includes an afternoon reports a
    room that gains heat as it gets colder outside. `k` is measured only in
    the deep-night hours — the same shape of gate as the `state_class` one on
    `baselines.trend`: a measurement that would be wrong in every house
    belongs in the build, not in the check that reads it.
  - **A fit is not a measurement until it is graded.** A month whose outdoor
    temperature barely moved has no leverage — every point sits at the same x
    and the line through them is whatever the noise says, which looks exactly
    like a real answer. The delta has to span something, the fit is graded
    against the scatter about its own line, and a slope that does not clear
    that scatter is no slope.
  - **A number outside physics is not a room.** A time constant of twenty
    minutes is a thermometer in a draught and one of a fortnight is a
    thermometer inside a wall; both are reported unmeasured rather than
    measured badly.
  - **Indoors and outdoors have to agree about what a degree is.** `k` is
    unit-free only while both halves of the difference are in the same
    degrees, so a Fahrenheit reference against a Celsius room is a loss rate
    wrong by 1.8 with nothing downstream able to tell. That room gets no
    model.
  - **A freezer carries `device_class: temperature` too**, and so does a hot
    water tank. A room is a reading that spends the month inside a band people
    live in.

  And, as with `baselines.py` and `closures.py`, **nothing here decides
  anything**. It answers how fast a room loses heat, how fast it can gain, and
  what those imply for a given night; whether any of that is worth telling
  somebody is the check's.

- **Two findings that read it** (`panel/checks/thermal.py`). Both are
  invisible from any single state, which is why nothing could report them
  before.

  - **`climate.underheated`** — a room asked for a temperature it never
    reaches. Nothing errors: the thermostat calls, the valve opens, the boiler
    runs, and the room sits two degrees under its setpoint all winter. It
    requires the arithmetic **and** the evidence — the room must never once
    have been seen at the temperature it is asked for, over a month of hours —
    because a thermostat that switches off at its setpoint never lets a room
    show what it could have done, so a well-heated room's measured ceiling
    understates it and a check reading the ceiling alone would fire on the
    healthiest houses first. It also stands down entirely when the month held
    no cold night, rather than extrapolating a January answer out of an
    August.
  - **`climate.heat_loss`** — a room that empties much faster than the rest of
    the house. It needs four measured rooms before one can be unusual against
    the others, and the room has to be fast in absolute terms as well as
    relatively, because twice the loss rate of a very well insulated house is
    still a good room. Past two rows it says nothing, because a cold snap or a
    purged recorder moves every room at once.

  The two share `underheated_rooms`, so a draughty room that also never
  reaches its setpoint is one card with one fix rather than two — the same
  arrangement `dev.unavailable` and `dev.zwave_dead` keep.

- Both ride at `whenever` urgency (`check:climate.` in
  `notify_router.PRODUCER_URGENCY`): a room that has been two degrees short all
  winter is not two degrees shorter at three in the morning, so quiet hours may
  hold them.

- `⚙ Diagnostics` and `/api/diagnostics` carry the store's summary, including
  the one field that is not a count: with no outdoor sensor there is no model
  at all, and that is a **sentence** rather than a zero. "No climate findings"
  and "no room could be measured against anything" look identical from every
  other surface, and only one of them is a house that is fine.

### Tests

- `tests/test_thermal.py` (57 cases) builds rooms whose physics is *known* and
  checks the number that comes back is the one that went in — 0.10 per hour
  recovered as 0.10, a 1.5°C/h gain as 1.5 — rather than asserting that a
  number came back. The night gate, the evidence half of `climate.underheated`
  and the shared standing-down are each verified against the failure they
  exist for: removing the gate moves the recovered loss rate off the physics,
  and removing the evidence makes the check fire on a room that has been at
  its setpoint all month.
- The clean fixture in `tests/test_house_checks.py` gained a four-room thermal
  store and a thermostat, so both checks are asserted silent on a healthy
  house before they are asserted to find a planted one.

## 1.39.0

### Added

- **Appliance state tracking** (`panel/appliances.py`), the measurement the
  roadmap's chore engine stands on and the last third of **#7**. Nothing in
  Home Assistant says a wash finished, and every rule anybody writes on top
  of a smart plug is a wattage typed into a box: `> 10 W` is a running
  dishwasher in one house and a phone charger in the next. So the numbers are
  measured, per machine, from its own ten days of five-minute statistics —
  the argument `baselines.py` makes about the word "unusual", applied to a
  distribution that is a different shape. A power reading is not a band with
  a middle and a spread; it is **bimodal**, and a sensor that does not have
  that shape (a router, a standing draw) gets **no profile** rather than a
  guessed threshold.

  Five rules, four of them about being confidently wrong:

  - **The floor is a low percentile, never the minimum.** One zero during a
    power cut would otherwise set the idle level for good.
  - **"Below the threshold" is not "finished".** A dishwasher's dry phase
    draws almost nothing for twenty minutes, so a machine that reports done
    the moment the draw drops reports done three times a cycle. The wait is
    measured too: the gaps between draws are *themselves* bimodal — lulls of
    minutes inside a cycle, idles of hours between them — and **the widest
    jump in that sorted list is the appliance saying how long its own quiet
    phases last**.
  - **A blip is not a cycle.** Every compressor, kettle and inrush clears a
    threshold for a moment.
  - **"Unloaded" cannot be seen from power at all**, and this does not
    pretend otherwise: an emptied machine and a full one draw exactly the
    same watts. Three states are measured — `idle`, `running`, `finished` —
    and the fourth is a person saying so, which is what 1.38's To-do list and
    notification buttons are for.
  - **And nothing here decides anything**, the same split the baselines keep.

  It rides the nightly baseline pass: one `/states` fetch, three measurements
  of the same house. `GET /api/appliances` is where somebody checks whether
  their washing machine was measured at all, and ⚙ Diagnostics carries how
  many machines have a shape against how many are chores — nine profiled
  sensors and no chores means nothing here is *named* like a machine somebody
  has to empty.

- **`chore.waiting`** — the washing that finished and is still in the
  machine. It is the first check whose question no state answers, and it
  carries three floors of its own. **Only what a person has to empty**: the
  measurement is universal, the chore is narrowed by NAME to a washer, a
  dryer and a dishwasher — the one guess here, made in the direction where
  being wrong is cheap, because a missed chore costs nothing and a
  notification telling somebody to go and empty their television is how the
  whole feature gets turned off. **It waits** `QUIET_MIN` on top of the
  machine's own measured settle time, because a cycle that ended four minutes
  ago is somebody standing at the machine. And **it stops asking** past
  `STALE_HOURS`: yesterday's washing is a fact about the week, not something
  to do. Its notification urgency is `whenever` — a chore arrives in the
  evening by construction and an emptied dishwasher at eight in the morning
  is the same dishwasher, so quiet hours have to be able to hold it.

## 1.38.0

### Added

- **brAIn's work list, in Home Assistant's own To-do app** (`todo.brain`).
  The Findings tab is behind ingress, so a critical finding was a panel
  somebody had to open; `sensor.brain_open_findings` answered *how much* and
  nothing answered *what* anywhere a person already looks. **One list, two
  views** — not a copy: every item is derived from the mirror the add-on
  already publishes, nothing about a finding is stored on the Home Assistant
  side, and the item's uid is the finding's own id.

  Three decisions, each of them a refusal:

  - **Adding an item is not offered.** An item created there would have
    nothing behind it and would vanish on the next poll, and a list that
    silently deletes what you put on it is worse than one that does not
    offer to take it — so `CREATE_TODO_ITEM` is absent and the app hides the
    button.
  - **Completing is "I've fixed it" and deleting is "not a problem here".**
    The tab's own two endings and no new vocabulary; each writes the memory
    line it always did.
  - **No due dates yet, deliberately.** A forecast's date lives in the prose
    of its `detail` ("about 9 days left"), and a date parsed out of a
    sentence is a guess with a calendar entry attached to it. The forecast
    checks have to carry a real one first.

  The platform is looked up rather than named (`getattr(Platform, "TODO")`):
  `todo` arrived in core 2023.11 and this integration's floor is 2023.6, so
  on an older core the list is simply absent — a missing platform is a
  missing entity, where naming one the core has never heard of fails the
  whole entry.

- **Findings on a phone arrive with buttons** — *I've fixed it*, *Not a
  problem*, *Later* — and pressing one ends the finding without opening
  anything. Two gates, and both of them are about not breaking something
  that works:

  - **Only the companion app.** Every other notifier takes `data` and means
    something different by it or nothing at all, and a payload built on a
    guess is how a working notification stops arriving. The gate is the one
    signal that is not a guess: a `mobile_app_*` service. A notify *group*
    containing mobile apps is deliberately not detected — it cannot be, from
    a name.
  - **Only a message about exactly one finding.** A digest is several
    problems in one notification and a button on it would have to guess
    which, so a held batch arrives as it always did.

- **One route back into the store, for both** (`panel/finding_requests.py` +
  `custom_components/brain/requests.py`). The panel owns the findings store
  and Home Assistant cannot reach it — 8099 is `null` in `ports:` on purpose
  and stays that way — so what crosses the gap is a **request**, not a
  write: a small JSON file on the shared volume, picked up within seconds
  and applied **through the same code the tab's own buttons use**
  (`_end_finding`, extracted for exactly this). A second implementation
  would be the same answer teaching brAIn two different things depending on
  where it was given.

  Four rules, and every one of them is about the two sides being a few
  seconds apart rather than about anything going wrong. **A request naming a
  finding that is gone is an ordinary race**, not an error and not a reason
  to retry or resurrect. **Applying twice is harmless** — settling an
  already-settled finding changes nothing — which is why the delete being
  able to fail needs no ledger of applied ids. **Every field is data from
  another process**: the id is an int or the request is dropped, the verb is
  one of a closed set, the note is capped. And **the queue is bounded**, so
  an add-on that was off for a week does not spend its first minute on a
  directory nothing drained.

- ⚙ **Diagnostics** carries what has come in from outside the panel and what
  is stuck: "nothing has been ticked this week" and "the loop died on
  Tuesday holding four answers" look identical from every other surface.

### Changed

- The findings mirror now carries `detail` and `fix`, cut harder than the
  store keeps them (240 characters each). A to-do item's description is read
  on a phone before deciding whether to get up, and it wants the evidence
  and the suggested fix — but fifty rows of the store's full 600 would be
  60 KB of mirror for two paragraphs nobody scrolls to the end of.

## 1.37.0

### Added

- **The weekly report** (`panel/weekly.py`), the last piece of the roadmap's
  #10. One message a week: what the house used against the week before, what
  was found and answered, what brAIn learned, and the one thing worth doing
  this week. Off by default (`weekly_report`), on the day you choose
  (`weekly_report_day`, Sundays), to whatever notify service the findings
  already use — so pointing that at `notify.notify` is what makes it the
  report that goes to everyone.

  **It is not the morning brief with a longer timer**, and building it as one
  is how weekly reports end up unread. The brief asks *is there anything* and
  its whole design is a refusal; a report asks *what happened*, and its
  failure mode is the opposite one — a report that lists everything is the
  dozen unread cards with the covers off. So every section is gathered
  deterministically and **capped** before any model runs, and the model's job
  is to say four things rather than to choose which four.

  **"One thing to do this week" is chosen before the model, not by it.** Asked
  to pick, a model picks the row it can write the best sentence about, which
  is the one carrying the most detail rather than the most consequence. It is
  the worst open severity, then the longest open, and the prompt says which
  one it is writing about.

  **"Still open" is not "filed".** A finding raised and settled inside the same
  week has left the store, so nothing can count what was filed without
  counting it twice or not at all — the number is named for what it actually
  is rather than dressed up as the one nobody can compute.

  **The day is the gate and the hour is only a preference.** Unlike the brief,
  whose window shuts 45 minutes after the house gets up because a brief at
  lunchtime is not a morning brief, a weekly report delivered on Sunday
  afternoon is still that week's — so the window only ever opens, and
  skipping a week to protect an hour is the trade this deliberately does not
  make.

- **What the house used, week over week** (`panel/energy.py`). The arithmetic
  is the easy half; **which meters** is the half that produces a number nobody
  can tell is wrong. Summing "every sensor with `device_class: energy`"
  double-counts by construction — a whole-home clamp, the inverter and every
  smart plug behind them all carry that class — so a house with six plugs
  would report roughly twice what it used, silently. The set is **Home
  Assistant's own** (`energy/get_prefs`, the grid sources somebody actually
  declared), and a house with no energy configuration gets a sentence saying
  so rather than a plausible group picked here.

  Three more rules, each against a total that looks right: **cost only where a
  cost statistic exists** (a price to multiply means HA made its own sensor
  under an id we would have to guess, and a guessed id quotes somebody else's
  number); **both windows are seven complete local days**, ending at midnight
  and never at `now`, because half of today against seven full days is a 45%
  fall that is nothing but the clock; and **a negative day is a meter reset**,
  dropped rather than added, which shortens the window and stands the
  comparison down instead of reporting a plausible fall. Where the recorder
  can answer consumption itself (`types: ["change"]`) it is asked; the
  cumulative `sum` is the fallback, and deriving from it is why the fetch
  reaches one day further back than the report does.

- **`brain weekly`** — the week's numbers and the last report sent, and
  `brain weekly send` to write one now. `GET /api/weekly` and
  `POST /api/weekly/run` are the same answers for the panel. Sending by hand
  **moves the week** rather than adding to it: two reports about overlapping
  weeks make the numbers in both meaningless.

### Fixed

- **A restart is not a new morning, and it was** (`panel/schedule_store.py`).
  Both scheduled messages are guarded by a "once a day" / "once a week" stamp
  and both kept it in memory only, so restarting the add-on set it back to
  zero and the next time the window came round the message went out again — a
  second brief on the same morning, and (had it existed) a second weekly
  report about the same week. Restarting is the first thing anybody does
  after changing an option, which makes that the ordinary case rather than
  the unlucky one. Both stamps now live in `/data/schedule.json`, and every
  way of failing to read one reads as "never sent": a lost stamp costs one
  duplicate message, where a stamp wrongly read as *sent* would silence a
  real report.

### Added

- ⚙ **Diagnostics** carries the report's own state — whether it is on, which
  day, when it last went, and what the last gather held. A report that has
  never sent because no week was worth reporting reads, from outside, exactly
  like one whose loop died in March.

## 1.36.0

### Added

- **What is normally open here** (`panel/closures.py`). `baselines.py` answers
  "is this reading unusual" and cannot answer it for a door, because it
  measures medians and spreads over numbers and a door has neither. So the
  one thing people most want a house to notice at bedtime — *is anything open,
  unlocked or ajar that usually is not* — had no measurement behind it at all,
  and any rule for it would have been a threshold somebody guessed.

  What a binary entity has instead of a median is **how much of the time it is
  open**: for each hour of the week, the seconds it spent open over the
  seconds it was observed. A back door open at 23:40 is news in a house that
  has it shut then on 49 nights out of 50, and is nothing in one where it
  stands open all summer.

  Four things keep it bounded and honest. **Only closures** — doors, windows,
  locks, covers and garages, by device class and domain; a hall motion sensor
  being on at midnight is not something anybody wants told about, and
  including it would bury the row that matters. **Time-weighted, never
  sampled**: a door open for ten minutes and one open for ten hours look
  identical to a sampler that catches each once. **A bucket has to have been
  watched** — below an hour of observation it says nothing rather than
  reporting a fraction of a fraction, and `usual_open` returns `None` for it,
  which is a different answer from "never open then". **And it decides
  nothing**, the same split `baselines.py` keeps.

  The interval walk is the part that had to be right: a door shut on Friday
  and opened on Monday is *one* interval across sixty buckets, so it walks the
  hour boundaries rather than charging the whole span to the hour it started
  in — which is how a rarely-changing entity would otherwise report almost
  every hour as unwatched. It advances even across a daylight-saving boundary,
  where a clock that does not move is an infinite loop.

- **`evening.left_open` — open at bedtime, and usually shut.** Every other
  check reads a state and knows whether it is wrong; a door being open is not
  wrong, and this is the first check whose entire answer is a measurement of
  this particular house.

  It only speaks at bedtime, and bedtime comes from `panel/rhythm.py` — when
  this house actually settles, weekdays and weekends apart — falling back to a
  late hour until there is a measurement, exactly as the morning brief does.
  It only speaks about an hour it has watched. And past a handful of rows it
  says nothing, because a house being aired out moves every closure at once.

  Four open doors are **one row**, not four: this is a single thing to do
  before bed, and four rows to dismiss one at a time is a chore.

- **A bedtime pass.** The scheduled checks run every `checks_interval_hours`
  from whenever the add-on started, so on most houses they would simply never
  be awake in the evening window — the check would have been unreachable. The
  panel now runs one pass around the measured settle time, using the same
  `brief.due` window logic rather than a second copy of "is this the moment".

  Its notification urgency is `now`, and that is load-bearing: this check
  fires *inside* quiet hours by construction, since bedtime is when the quiet
  window opens. Anything else holds it until morning, which is the one
  delivery that makes the check pointless.

## 1.35.0

### Added

- **The house's own clock** (`panel/rhythm.py`). Everything brAIn does on a
  schedule happens at a time somebody typed into a box, which is the
  definition of a timer rather than a rhythm: 07:00 is early on a Sunday and
  late on a Tuesday in the same house, and somebody who keeps correcting when
  a message arrives stops reading it.

  The house already answered this and nothing was asking. The action miner
  files every change under a cause, and the first one caused by a **person**
  is the house waking up — not a motion sensor (which fires for a cat and for
  the heating), not a light (an automation does that at dawn), but somebody
  actually doing something. Two numbers a day, kept; not a timeline.

  Four floors, and they are the ones the baselines and the override ledger
  already carry. A fortnight of days before it says anything. **Weekdays and
  weekends measured apart**, because one number over both is wrong on all
  seven days rather than on none — the cost being that a weekend answer takes
  about five weeks to exist, which looks like a bug from outside and is the
  floor doing its job. A spread wider than an hour and a half means there is
  no usual time, and saying so beats a confident number over data that holds
  none.

  **And the median is circular.** Settle times sit either side of midnight,
  and four of them inside forty minutes of it have a straight median of
  **12:00** — not a small error, the opposite side of the day. Everything
  here is measured around the clock, and the test asserts that failure
  against the arithmetic that produces it rather than describing it.

- **A morning brief** (`panel/brief.py`, `morning_brief`, off by default).
  One short message a day, at the hour this house actually starts moving.

  **The decision to send is made before any model is asked.** "All quiet"
  every morning is the message people mute, and it costs a Claude turn — the
  most expensive thing the add-on does — to produce. `worth_saying` is
  deterministic and reads what is already counted: findings filed since the
  last brief, a health verdict that is not `ok`, a night with an unusual
  share of changes nothing can attribute. An empty answer costs nothing at
  all and sends nothing.

  What the model is for is the sentence: under eighty words, one paragraph,
  no greeting and no markdown, because this is read on a lock screen. It gets
  the reasons and read-only tools to make them specific, and it is not handed
  the house. A reply too short to be a brief is not sent, because sending
  that is worse than the silence it replaced.

  The window opens at the measured wake (or the fallback hour until there is
  a measurement) and closes 45 minutes later, so a panel restarted at 09:00
  does not deliver breakfast at lunchtime; the send is stamped *before* the
  run, because a pass that takes three minutes must not let the next tick
  start a second one.

### Changed

- ⚙ Diagnostics reports what the rhythm has measured and what the brief last
  did with it. A rhythm that never gathered enough days looks exactly like
  one that did and chose 07:00, and the difference has to be readable from
  outside.

## 1.34.0

### Fixed

- **`auto.overridden` counted overrides with no denominator, and reported two
  opposite things identically.** Three undos of a rule that ran three times is
  a rule that does not fit this house; three undos of one that ran three
  hundred times is somebody having an unusual Tuesday. The check could not
  tell them apart, which is the shape of finding people learn to ignore.
  `actions.automation_moves` counts what each automation actually did over the
  same window off the same mined list, the check fires on a *share* once there
  are enough runs for a share to mean anything, and the detail says "3 of the
  4 times it acted" rather than "3 times". Below that floor the count stands
  alone, because 3 of 3 is 100% and says nothing the count did not.

### Added

- **The slow override — the one that never reaches three in a day.** Somebody
  putting the same thing back once a day for a month is the clearest signal a
  house gives about a rule not fitting it, and a check that only ever looks at
  today is structurally unable to see it. `panel/override_ledger.py` keeps
  overrides — and only overrides — so that the sentence *"you undo this every
  weekday morning"* can be said at all.

  This is a deliberate exception to `actions.py` persisting nothing, and a
  narrower claim than the rule that made: what that rejected was keeping the
  **timeline**, tens of thousands of rows a day and a second copy of Home
  Assistant's own logbook. Overrides are a handful of rows a week.

  And a pattern has to still be **happening**, not merely be well shaped.
  The ledger keeps two months so a shape has room to appear, but a rule
  somebody fixed goes on having a beautiful shape in that history — and a
  finding that cannot clear for eight weeks after the problem is gone is
  the list nobody reads. Nothing is reported unless the last override was
  within the last week.

  Two more details are load-bearing. Passes overlap — every six hours over a
  twenty-six hour window — so the same override is offered four or five times
  and a ledger that appended what it was given would report one disagreement
  as five; the id is the **event**, not the offering. And a pattern is about
  **days**: four overrides in one evening is one evening, and nothing here
  reports a shape that does not span several distinct days, whatever the count.

- **When you override it is the condition the automation is missing**, so the
  finding names it: *"almost always between 08:00 and 09:00 and only on
  weekdays"*. The hours reported are the ones that are **occupied**, not the
  window that found them — the first cut searched four-hour windows and took
  whichever start it tried first, so fifteen overrides all at 08:10 came back
  as "between 05:00 and 09:00", which is not a slightly loose answer but a
  condition somebody would write that stands the automation down for three
  hours nothing happens in. A day that has no shape gets no sentence, rather
  than a coincidence dressed as a pattern.

- **`auto.conflict` — two automations undoing each other.** Named as a separate
  finding when the override rules were written, and deferred then. Both ran,
  neither errored, and the entity is in whichever state the later trigger left
  it — so which one "wins" depends on the order two triggers happened to fire
  in, which is not something anybody designed, and the result is different from
  one day to the next. No check that reads Core can see it and no trace shows
  it, because nothing went wrong in either run.

  `find_conflicts` carries the same three rules as `find_overrides` for the
  same reasons (inside the window, the state has to actually differ, one move
  is undone once) plus a fourth that is new: **an automation cannot conflict
  with itself**, or a rule that sets a light on and then off inside one run
  reports itself as its own opponent. A pair is keyed unordered, or A-undoes-B
  and B-undoes-A count as two disagreements between the same two rules and each
  half sits under the floor.

## 1.33.0

### Added

- **The drift the band cannot see** (`baselines.trend`, `forecast.decline`).
  The failure with no bad reading in it: a freezer 6°C warmer than it was a
  month ago has never once been outside its usual range, because the range is
  built from the same weeks the drift happened in and moved along with it.
  Measured on a real-shaped month, that freezer reads **2.3 spreads** to
  `base.unusual` — which needs six — and **16** to the trend. It is not that
  the band is badly tuned; it is structurally incapable of seeing a drift,
  however far the drift goes, and nobody notices until something spoils.

  So a line is fitted through the month, to what is left once the week's own
  pattern is taken out (each hourly mean minus the median for its hour of the
  week — subtracting a constant per bucket removes the daily and weekly shape
  without touching a slope). The noise it is measured against is the spread
  *about that line*, which is the one estimate a drift cannot inflate.

  Four floors answer "does this fire on a healthy house". A window that
  **turned around in the middle** is not a drift and a step change is not
  weeks of drifting — both halves have to agree on a direction. A move
  smaller than the noise it sits in is not a move, and one too small to act
  on is not either. **Five thermometers drifting together is the weather
  rather than a device**, so the whole device class stands down and what is
  left is the one room doing something the others are not. And past a
  handful of rows it says nothing at all, the same rule `base.unusual`
  caps itself with.

- **Quiet hours, and urgency as its own axis** (`panel/notify_router.py`).
  Before this there was a sender and no router: five callers each handed new
  findings straight to one notify service, and the whole policy was a service
  name and a severity floor. So `sys.disk_low` at 03:40 was a phone lighting
  up a bedroom about something that would still be true at breakfast, and the
  second time that happens the notification is gone for good.

  Between `notify_quiet_start` and `notify_quiet_end` (22 to 7 by default, in
  the house's own timezone) only urgent findings get through. **Urgency is
  not severity**: a `critical` battery forecast is three weeks out and a
  `warning` about a boiler that has stopped answering is now, so it is
  declared per **producer** — a line of code — rather than per row, whose
  wording a model or an f-string would change out from under it.

  **A quiet hour is a hold, not a silence.** Held rows queue on disk and leave
  together as one message when the quiet ends; dropping them would mean a
  notifier silently deciding some problems were not worth mentioning. Anything
  settled or cleared while it waited is dropped from the queue rather than
  announced — being told at seven about a problem that went away at four is
  how these messages stop meaning anything — and a findings store that cannot
  be read sends everything, because not knowing whether a problem is over is
  not evidence that it is.

### Fixed

- **`base.unusual` was quiet on energy meters by accident rather than on
  purpose.** A `total_increasing` total is higher than it has ever been every
  hour of its life — that is what the class means — so "far outside its usual
  range" is a statement about arithmetic. What kept it quiet was that the
  band's own spread widens along with the ramp, which is not a guarantee: a
  meter that resets has no such protection. Both baseline checks now require
  `state_class: measurement`, and the trend is never even computed for a
  total, since a trend nothing should read is a trend nothing should store.
- **A reading far outside its band on a sensor that has been drifting for a
  month is now reported once, as the drift.** The two checks share
  `baselines.trend` and one eligibility question, so they cannot disagree
  about it — the same rule `dev.unavailable` and `dev.zwave_dead` follow for
  a dead Z-Wave node.

### Changed

- One least-squares fit, in `baselines.least_squares`. `checks/forecasts.py`
  had its own copy for the battery runway; two implementations of "the slope
  of these points" is two answers to a question that has one, and nothing
  would ever have noticed them disagreeing.
- The ⚙ Diagnostics section reports what the router is holding and for which
  window. A hold queue nobody can see is a queue that silently swallows, and
  "quiet hours are working" has to be tellable from "the flush loop died
  holding four findings since Tuesday".

## 1.32.0

### Added

- **The baseline engine: what is normal for this house** (`panel/baselines.py`).
  "Unusual" is the word behind most of what people want a smart home to
  notice — water running at night, a freezer drifting, a boiler on for twice
  as long as it usually is — and until there is a number behind it, every
  rule that uses it is a threshold somebody guessed. brAIn now measures, for
  every numeric sensor, what it normally reads at **this hour of this day of
  the week** and how far it normally strays, from a month of the house's own
  long-term statistics. It runs overnight, costs no Claude turn, and decides
  nothing by itself.

  Five rules keep it honest. **The bucket is an hour of the week in the
  house's own timezone** — a weekday 7am is not a Sunday 7am, and UTC would
  smear every household's morning across two buckets and move it twice a
  year; a timezone that cannot be read falls back to UTC and says so.
  **Spread is a median absolute deviation, not a standard deviation** —
  one meter that spiked when the oven came on would otherwise set a band
  nothing can ever fall outside. **A reading that never moves has no
  spread**, and dividing by it makes every change infinite, so there is a
  floor under the spread and an entity whose whole history is one value is
  reported as having no useful baseline rather than an exquisitely
  sensitive one. **A bucket with too few samples says nothing** — an hour
  seen twice is an anecdote. And **nothing here decides anything**: it
  answers "how far outside its own normal is this, in units of its own
  spread", and the checks and the model decide what is worth saying.

- **`base.unusual`** — a reading well outside what this house normally does
  at this hour. Six spreads (a MAD runs about two thirds of a standard
  deviation, so the bar is higher than the number looks), nine when the
  answer had to come from the entity's whole history rather than this hour,
  and never for a move too small for a person to notice. It stands down for
  a reading `dev.implausible` already claims — a thermometer at 99°C is
  impossible before it is unusual, and two checks on one sensor under two
  different fixes is how a list stops being read; they share the question so
  they cannot disagree about it. And it says nothing at all when it would
  say too much: more than a handful of rows means the *baseline* has stopped
  describing the house (a heating season starting, a meter replaced), and
  reporting fifty rows would be reporting the measurement rather than the
  home.

- **`base.stale`** — the measurement itself has stopped being taken. Not a
  fact about the house but about brAIn, and it belongs on the list because
  every baseline check silently says nothing while it is true, which is
  indistinguishable from a house with nothing odd in it.

- **`get_baseline`** MCP tool, read-only and on the analyst's allow-list.
  It is what turns "that looks high" into "4.2 times its normal variation
  for a Tuesday morning" — without it a model asked whether a reading is odd
  has to invent a threshold, and it invents the same one for a freezer and a
  water meter. `GET /api/baselines` and `POST /api/baselines/run` are the
  same answer for the panel and for a person who does not want to wait until
  tonight.

### Changed

- The settings dialog's Diagnostics section and the `brain report` bundle
  both carry whether the house has been measured, how many sensors, and when
  — numbers only, never a month of hourly medians for four hundred sensors.

## 1.31.0

### Added

- **The action miner: who or what changed something** (`panel/actions.py`).
  A state carries no cause — nothing in `light.kitchen` being on says
  whether a person pressed a switch, an automation fired, a voice command
  asked, or brAIn did it, and that is the question behind most of what
  people actually ask their house. The miner reads Home Assistant's own
  logbook, walks each event's context chain, and files every state change
  under a cause. **Proximate and root cause are different and both are
  recorded**: an automation somebody started by hand carries a context
  entity *and* a context user, and reporting only the user turns every
  automation into "you did this" while reporting only the automation loses
  the one fact that explains an unexpected run. **A change with no context
  is `unattributed` in as many words** — a wall switch and a device's own
  integration reach Home Assistant identically, so naming either is a
  guess, and a timeline that guesses is not evidence.

- **brAIn's own actions are recorded rather than inferred.** The MCP server
  calls Home Assistant with the Supervisor's token exactly like every other
  add-on, so a change brAIn made is indistinguishable in the logbook from
  one any integration made. It now appends every service call it makes to a
  ledger (`/config/.brain/actions.jsonl`, trimmed, never rotated) and the
  miner joins against it.

- **The Activity tab.** A day of the house with a cause on every row, the
  hour headings down the side, a filter per cause, and paging back a day at
  a time. Tap any row for that entity's own recent history. The times
  somebody put back what an automation had just done are called out above
  the list rather than left to be spotted in it, because they are evidence
  rather than history. Read straight from the logbook on every visit: no
  Claude run, nothing spent, and nothing cached — a timeline showing the
  house as it was when you last looked is the one thing a timeline may not
  do.

- **`auto.overridden`** — an automation a person has undone three times in
  a day. The automation ran, nothing errored, and the light is off, so it
  is invisible to every other check; it is also the clearest signal a house
  gives about a rule being wrong for it. Agreement is not a fight (a person
  pressing "on" after a rule turned it on), an unrelated decision hours
  later is not an override, and one automation move is undone once however
  many times somebody nudges the dimmer.

- **`explain_change` and `get_activity` MCP tools**, both read-only and on
  the analyst's allow-list, so a card or a chat answering "why did the hall
  light come on" reads the cause instead of guessing from a state. They
  call the panel's own API over loopback rather than re-implementing
  attribution — the same reasoning that sends `brain findings` through the
  API instead of the store files.

- **`sensor.brain_health`** — whether brAIn itself is working, as
  `ok` / `degraded` / `failed`, with the reason and the thing to do about
  it in its attributes. It never goes unavailable: Home Assistant hides the
  attributes of an unavailable entity, and this is the entity somebody
  looks at precisely when the others have gone. A stale verdict fails
  rather than being served as a healthy one, because a reading nothing can
  correct is what took the usage sensors dark. The verdict is derived once,
  in the panel, so the sensor, the settings dialog's Diagnostics section,
  `brain doctor` and `brain report` cannot disagree about it. It is a state
  and a sentence, never a score — one number over a house hides its worst
  problem inside an average — and a switched-off face is never a fault.

### Changed

- `brain doctor` reports the health verdict alongside its own walk of the
  plumbing: a doctor run at 9am cannot see the listener that died at 3am,
  and the verdict can.
- The top-bar measure counted five tab labels by number, which says nothing
  about whether a sixth kept its name; it counts the tabs in the markup now.
  The panel's band test scanned to the end of the stylesheet, so it was
  really testing where the last `@media` in the file sat.

## 1.30.0

### Added

- **Ten more house checks, and the three questions the first set could not
  ask.** 1.29's checks read Home Assistant; these read the registry, the
  radios and the machine underneath. **Registry housekeeping** —
  `reg.hardware_name` finds entities still wearing the serial number their
  integration gave them (an IEEE address, a UUID, a bare hex run; a name
  like `0x00158d0001abcdef Temperature` is unfindable in a picker and
  unsayable to Assist); `reg.no_area` finds devices in no room, which are
  invisible to "turn off the kitchen" and to every area card;
  `reg.unused_helper` finds helpers no automation, script, scene or
  dashboard refers to; `reg.orphan_device` finds device rows with nothing
  behind them. **The radios** — `dev.zwave_dead` reads the Z-Wave node
  status sensor the controller publishes, and `dev.zha_unseen` reads ZHA's
  own `last_seen`, because a sleepy Zigbee sensor is `available` between
  check-ins and availability alone says nothing about it. **The machine** —
  `sys.backup_stale` (nothing backed up, or nothing in a week),
  `sys.addon_down` (an add-on in an error state, or set to start on boot
  and stopped), `sys.disk_space` and `sys.recorder_size`. And
  `auto.trigger_unavailable`, which is the failure with no symptom at all:
  the automation is switched on, nothing errors, no trace is written, and
  it can never fire again because the entity in its trigger has been
  unavailable for days.

- **A Diagnostics section under ⚙.** The run journal has counted every
  Claude run since 1.29 and nothing read it back — it existed only inside a
  bug report somebody else had to ask for. The settings dialog now renders
  `/api/diagnostics`: versions, the sign-in verdict, 24 hours of runs by
  outcome with the recent failures spelled out, and the last house-checks
  pass — including **which checks could not run and why**, since a skipped
  check is not a quiet one and is also the one that may not clear a row.
  "Copy for a bug report" copies the payload, with a fallback that puts the
  text on screen and selected when an ingress iframe is refused the
  clipboard.

- **The bug report template asks for `brain report`.** One field, naming
  where the bundle lands and what is in it — and saying out loud that it
  carries no prompts, no replies and no entity states.

### Changed

- **The house snapshot carries the Supervisor and the recorder.** Backups,
  add-ons, `/host/info` and Core's version, gathered rather than awaited in
  turn; each add-on row is folded together with its own `/info`, because
  the list endpoint does not say whether an add-on was *meant* to be
  running and `boot: manual` is somebody's decision rather than a fault. An
  add-on whose `/info` did not answer keeps no `boot` at all, which reads
  as "I could not look" and files nothing. Plus one `stat` of the recorder
  database and the `purge_keep_days` in `configuration.yaml` — an
  `!include`d recorder block reads as unset, not as a number this made up,
  and a database that is not a file under `/config` (Postgres, MariaDB)
  takes the whole key unavailable rather than reporting as small.

- **A dead Z-Wave node is reported once.** `dev.unavailable` skips a device
  whose node status reads `dead`, because `dev.zwave_dead` has the mesh fix
  on it — re-interview, or remove the failed node — and the same box under
  two different fixes is how a list stops being read.

## 1.29.0

### Added

- **House checks: findings that cost nothing.** Every finding used to come
  out of a Claude run — the analyst sweeping a category on a schedule, or a
  study session — and both are told an empty list is the honest answer, so
  most of those runs spent tens of thousands of tokens to report nothing,
  while the problems that are *deterministically* visible were found only
  when a model happened to look in the right place. `panel/checks/` is a
  set of pure functions over one snapshot of the house (states, registries,
  services, `automations.yaml` and friends, the traces Home Assistant keeps
  in `.storage`, a week of long-term statistics, the dashboards) that file
  findings without calling Claude: automations naming entities that do not
  exist, or calling services that are not registered (the old phone's
  `notify.mobile_app_*`, with the replacement named); automations whose
  last run errored, whose condition never passes, or that keep dropping
  triggers on `mode: single`; automations that have never fired or were
  switched off and forgotten; duplicates; a missing blueprint; devices
  unavailable for more than a day, grouped per device so a dead hub is one
  row; batteries low, or *silent* — a dead device stops reporting its own
  battery, which a threshold never sees; impossible readings; sensors
  frozen on one value for a week; entities left behind by a removed
  integration; dashboards showing entities that no longer exist. They run
  two minutes after startup and every `checks_interval_hours` (default 6;
  0 for never on a timer), on **Run checks now** on the Findings tab, and
  as `brain check`. What they find lands under a "check" label and rides
  into the analyst's prompt block with everything else, so Claude's job on
  the automations card becomes judgement rather than discovery.
- **The first forecast.** `forecast.battery` fits a line through sixty days
  of a battery's statistics and files "… battery is running down" with the
  days left in the detail, three weeks out — a finding with a date on it,
  rather than a threshold that fires the day before it dies.
- **A finding a check no longer reports leaves the list on its own.** A
  device that came back, a battery that was changed, an automation fixed
  by hand: the row is removed, not settled — no memory line, no ledger
  entry — so it can come back if the problem does. Only checks that
  actually *ran* may clear anything: a check whose data could not be
  fetched said nothing, and nothing is not "the problem went away". And
  because a check's finding text is stable on purpose (the store dedupes
  by it), the number that changes lives in the detail and is refreshed in
  place, so a forecast filed a week ago says "about 2 days" today.
- **A producer scorecard.** Every ending on the Findings tab is a label —
  "I did it" and "Got it" say the report was right, "Wrong" says it was
  not — and nothing added them up, because the settled ledger recorded the
  ending and not who raised it. It records the producer now, and a line
  under the filters says how right each one has been ("Device check 11 of
  12 confirmed"), once it has enough endings to mean something. The same
  numbers ride the diagnostics bundle, which is how a check with a bad
  floor gets found across installs rather than argued about.
- **A run journal.** One line per Claude run of any kind — insight, asked
  question, fix, auth check, chat turn — and per checks pass, with who ran
  it, how long it took, what it cost, and how it ended in a fixed
  vocabulary (`ok`, `timeout`, `max_turns`, `unparseable`, `auth`,
  `denied`, `no_cli`, `crash`, `fallback`, `error`). Fallbacks are
  outcomes too, because a fallback nobody counts is a fallback read as the
  real thing. Prompts and replies are never written; error text is
  scrubbed of anything credential-shaped before it lands.
- **Diagnostics, three ways.** `GET /api/diagnostics` is versions, options,
  the journal's last day, the stores' shapes, the last checks pass, the
  daemon roll-call and the auth verdict — no prompts, no entity states.
  The panel mirrors it to `/config/.brain/diagnostics.json` hourly and
  after every checks pass, and the integration now ships a
  `diagnostics.py`, so the standard **Download diagnostics** button on the
  brAIn integration page produces something. `brain report` writes the
  same payload beside `brain doctor --json`, the add-on log tail and the
  versions as one redacted archive under `/share/brain/reports/`, for a
  bug report that arrives with evidence rather than prose.
- **`brain doctor --json`.** The same self-test as one JSON object, so
  `brain report`, the panel and anything else can read a verdict rather
  than scrape a transcript.
- **`protected_entities`.** A list of entity ids or `domain.*` patterns
  brAIn may never act on, from any face — the terminal, the chat, Fix it,
  voice and automations. Enforced in the MCP server's one chokepoint, so
  it covers every `control_*` tool and every direct service call; a
  protected entity can still be looked at. An area or device target is
  resolved through the registry, and a call aimed at an area or device
  that *contains* a protected entity is refused; labels and floors cannot
  be resolved and are refused outright while the list is non-empty.
- **Two design pages** under `docs/design/`: the checks-and-self-tests
  plan this release is the first tier of, and a capability map for what
  comes after.

## 1.28.10

### Fixed

- **A code-scanning sweep, in the two places it found something real.** The
  `Retry-After` parser's "not the delay-seconds form" branch and BRight's
  "no such show version" branch were both silent `pass`es — the query is
  "an `except` that does nothing and has no comment", and in a codebase
  whose comments carry the reasoning the missing comment *is* the finding.
  Each now says what is being ignored and why falling through is the
  answer. Two message strings that sat in a list or a tuple as implicit
  concatenations — the shape that reads as a missing comma — are explicit
  concatenations now. No behaviour changes.

## 1.28.9

### Fixed

- **`brain doctor` warned about a consolidator lock that nothing was
  holding.** The check stat-ed the mtime of
  `/config/.brain/memory/.consolidate.lock` and warned past 15 minutes — but
  that file is an advisory flock target, not a lock-by-existence marker. The
  consolidator takes it with `exec 9>` and releases it with `exec 9>&-`,
  which drops the flock and leaves the file on disk permanently, so its
  mtime records when the last pass *started* and its presence means nothing
  at all. Any home that had not consolidated in the last quarter of an hour
  tripped it, which is nearly every run of the report. The remedy it named
  could not work either: the file lives under `/config` and survives a
  restart, so restarting the add-on left the same warning behind — over a
  memory system that was working the whole time (the panel has always asked
  the right question, so "File into memory now" was never actually
  blocked). The check now probes the flock the way the panel does — shared
  and non-blocking, so asking can never be something a real pass blocks on
  — and it distinguishes a flock that cannot be taken in this image from
  one somebody is holding, which is the confusion that once stopped memory
  updating at all. A warning from it is now worth acting on: an flock dies
  with the process holding it, so a lock still held past any plausible pass
  is a live process genuinely stuck, and restarting really is the remedy.

### Added

- **`brain doctor` reports when a pass last landed, and warns when the queue
  is the thing that is stuck.** The consolidator runs daily, so facts that
  have sat in the inbox for more than 26 hours with nothing filing them are
  a consolidator that is not working — which is the failure the lock warning
  was pretending to look for, asked of the queue rather than of a file
  nobody deletes.

## 1.28.8

### Fixed

- **A passing Claude auth check was never re-earned.** The verification ran
  at panel startup, after a credential was saved, and after the guided
  sign-in — and never again. So a credential that died mid-week was
  reported by nothing: the panel went on serving the startup verdict, the
  auth chip stayed hidden because a working login is not news, and the
  first real symptom was voice, automations and the consolidator failing
  off one credential store while the terminal carried on working off
  another. The verdict now ages out after six hours and is re-earned the
  next time somebody looks at the panel — lazily, off the status the panel
  already polls, because the check is a real Claude turn and an unattended
  timer would spend account tokens forever on a question nobody asked. A
  *failed* verdict ages out too, so fixing a login in the terminal no
  longer needs an add-on restart for the panel to notice.
  The re-check is silent: "Verifying Claude…" answers what a person just
  did, so a six-hourly re-verification leaves the standing verdict on
  screen rather than flashing a chip into the top bar — and shifting its
  layout — while you are reading a card.
- **Two pollers could start two verifications for one question.** The
  in-flight guard read a state its own task had not set yet —
  `asyncio.create_task` only schedules, so nothing inside the coroutine
  runs until the loop yields. It is a flag set synchronously now, in the
  same breath as the check that reads it.
- **The panel wrote `saved_at` in a format the contract does not describe.**
  Both credential files document `"saved_at": <epoch int>`, and
  `ha-share-login` writes an int and greps for one; the panel's own store
  wrote an ISO string. Latent, because each reader happens to read the file
  it wrote — but one documented shape covering two formats is a trap for
  the next one. The shell half has asserted this since it was written; the
  panel half now does too, which is why it drifted.

## 1.28.7

### Fixed

- **The usage sensors sent the wrong one of Claude Code's two User-Agents,
  so the 429 wall 1.28.x was meant to end never ended.** The usage endpoint
  sorts callers into rate-limit buckets by User-Agent, and only Claude
  Code's own gets a bucket that answers a poll. The previous fix read that
  right and then read the bundle wrong: it found `getUserAgent()` —
  `claude-cli/<version> (external, cli)` — which is what the CLI's
  *Messages-API* client sends, while the helper that actually fetches
  utilization sends `claude-code/<version>`. A genuine Claude Code UA sent
  to an endpoint that never sees it is still a stranger, so every poll went
  on landing in the hostile bucket: 429s within hours, an hours-long
  backoff, and four sensors ageing out into unavailable over and over with
  the fix already installed. brAIn now sends `claude-code/<installed
  version>`, and the tests assert it is neither of the two UAs that have
  shipped and failed.
- **A failing tracker looked like a working one showing 0%.** With no
  account numbers the panel falls back to estimating from brAIn's own
  insight runs — which on a home that mostly uses the terminal and the chat
  is 0% that never moves, with the weekly figure simply absent. Nothing on
  screen said the number had changed meaning, and the only note about it
  told you to sign in with your Claude subscription, which is useless
  advice for somebody already signed in. The estimate now reads `~0%` with
  a warning dot, and the popover names the tracker's own reason — a rate
  limit on the endpoint (not your account's usage), an API key that has no
  usage window, an expired credential, a tracker that has not reported yet
  — along with when brAIn will try again.
- **A usage reading with no timestamp could never go stale.** The freshness
  check was skipped whenever `updated_at` was missing rather than treating
  its absence as "this is not a reading", so such a file would have been
  served as current indefinitely.

## 1.28.6

### Fixed

- **The terminal proxy dropped the client's `Authorization` header only if
  it was spelled one of two ways.** ttyd takes a generated Basic credential
  — its port is reachable from the LAN if anyone publishes it — and the
  panel holds that credential and presents it upstream so an ingress user
  never meets a prompt. Whatever the client sent was supposed to be dropped
  first, so a browser holding a credential for the ingress origin could not
  present it to ttyd instead. The drop was two case-sensitive `pop`s over a
  dict keyed by the case the client actually sent, and HTTP considers every
  spelling of a header name identical: `AUTHORIZATION: Basic …` survived
  both and went upstream *beside* the real credential, leaving ttyd to pick
  between them. It is filtered by the same lower-cased pass the hop-by-hop
  headers already got.
- **A terminal websocket that broke mid-frame closed silently.** The two
  pumps race under `asyncio.wait(FIRST_COMPLETED)`, and an exception inside
  a task never reaches `asyncio.wait` — so the proxy's own handler never saw
  it, the log carried no reason for the drop, and Python printed a bare
  "Task exception was never retrieved" traceback into the add-on log at some
  later collection, attributed to nothing. The losing pump was cancelled but
  never awaited, so it was still inside a send when the upstream socket
  closed under it. Both are `_settle` now, which waits the cancellations
  out and reads every task's outcome — the losing pump's own parting
  error must not become the one reported, when the winner's is the
  reason for the shutdown — so the reason lands on the proxy's own
  warning line.

## 1.28.5

### Fixed

- **`brain.disable_device` no longer dies on a device that is its own
  via_device.** The service walks `via_device_id` up to the hub a device
  hangs off, so disabling the last live child disables the lonely parent
  too — and it walked it by recursion. Nothing in Home Assistant makes that
  chain acyclic (`via_device_id` is whatever id an integration reported),
  and `alexa_media` reports every device as its OWN via_device: the walk
  had no end, and the service raised `RecursionError` on each Echo, Wyze
  and Ecobee device it was given, after writing some of the disables. Both
  walks (`disable_device` and `enable_device`) are iterative and carry a
  seen-set now, so a self-reference and a longer A → B → A loop both end
  where they would repeat rather than at the interpreter's stack limit.
  Nothing is lost by stopping there: every device on the cycle has been
  visited by the time it closes.

## 1.28.4

### Changed

- **The Conversations dialog's intro is one line.** The paragraph had grown
  to five sentences and took more of the dialog than the list it was
  introducing. The chips explain themselves on press and the full story
  lives in Docs; the project directory it used to display is still in
  Session details.

## 1.28.3

### Changed

- **"Your chats" is just "Chats".** Under a rail already headed CHATS, the
  possessive answered a question nobody asked; the chip's own tooltip still
  says whose they are (conversations you started — in this chat or the
  classic terminal, including a finding opened for discussion).
- **A finding discussion is titled "Discussing: <the finding>".** A
  conversation's title is its first message, and the discuss prompt used to
  open with the same sentence every time — so a rail of three discussions
  was three copies of "I want to talk about something you flagged…" with
  the finding buried mid-message. The prompt now leads with the finding
  itself, in the rail and in the chat bubble alike.

## 1.28.2

### Fixed

- **"Your chats" is actually yours now.** Two of the worker pool's Claude
  runs never claimed their session ids: the reflection pass that extracts
  facts from voice conversations ("From this smart-home voice conversation,
  extract 0-3 durable facts …") and the one-shot fallback that answers a
  voice request when a stream worker errors ("(Local time: …"). An
  unclaimed id is what "yours" means, so both piled into **Your chats** —
  a person's own conversations buried by the very plumbing meant to sort
  them. Both claim minted ids before running now (reflections under
  *Memory*, fallback turns under *Voice*, with the usual retry for a CLI
  that predates `--session-id`), and a one-time startup pass labels the
  existing backlog by matching brAIn's own shipped prompt openers — your
  list is honest immediately, not in a fortnight when the CLI prunes the
  old files. Genuine chats are never touched: the backfill matches our
  prompts verbatim, nothing a person would type.

## 1.28.1

### Added

- **Card and Fix runs are in the conversation list now, read-only.** Every
  insight run — scheduled or a question you asked — and every Fix-it run is
  a Claude conversation, and until now it was invisible: the engine runs
  them from the add-on's own home directory, so Claude Code filed their
  transcripts where the list never looked. They get chips of their own
  (*Cards*, *Fixes*), and picking one opens a reader showing exactly what
  brAIn sent to Claude about your house, every tool call the run made, and
  what came back. Read-only on purpose: those turns ran under the analyst's
  read-only scoping (or the fixer's), and continuing one under the chat's
  permissions would change the conversation's rules mid-thread. Engine runs
  claim their session ids in the run-sources ledger like every other
  background caller — before the run, so a run that crashes still leaves a
  labelled transcript — and the auth self-check's unclaimed probe is not
  listed at all.

### Fixed

- **Jumping between conversations can no longer land your messages in the
  wrong one.** Two quick picks in the Chats rail raced each other: the
  second pick killed the first one's still-starting process, and depending
  on the interleaving the chat either quietly opened a fresh, invisible
  session or stayed on the *first* conversation while the pane showed the
  second — so everything typed went into a conversation nobody was looking
  at. Switches are serialized now (the last click wins, whole), and
  switching mid-answer is refused with "stop it first" instead of silently
  killing the answer — the same refusal the face switch and the model
  picker already made.
- **Browsing old conversations no longer shuffles the list.** Claude Code
  touches a session file the moment it is resumed, before a word is
  exchanged — and the panel resumes a conversation just to show it. Ordered
  by file time, merely looking at an old conversation shoved it to the top
  stamped "just now". A row's place and age now come from the newest
  timestamped entry in the transcript itself: opening one to look at it
  changes nothing.
- **The conversation you're in is listed again — marked, not hidden.** The
  server excluded the open conversation from the list while the panel
  carried the code to mark it "where you are", so the row you had just
  opened vanished from the rail, which read as the conversation being
  lost. It now shows in both the rail and the ⋯ dialog, highlighted, not
  clickable, and without a delete ✕ (the server refuses that delete
  anyway).

### Changed

- **The chats filter says what it means.** "Yours" is now **Your chats** —
  the conversations you started yourself, in the chat or the classic
  terminal — and the machine chips follow alphabetically: *Automation*,
  *Cards*, *Fixes*, *Memory*, *Study*, *Voice*.

## 1.28.0

### Fixed

- **The usage sensors update every 5 minutes again, and the 429 walls are
  gone with the User-Agent that caused them.** Anthropic's usage endpoint
  sorts callers into rate-limit buckets by User-Agent: the UA Claude Code
  itself sends gets the bucket the whole statusline-tool ecosystem polls
  sustainably, and everything else gets the one that answers 429 after a
  few hours and keeps answering it. The tracker introduced itself as
  `brain/1.0`, which is what every "usage cap nobody hit" actually was —
  and what the 30-minute poll was (wrongly) slowed down to accommodate.
  It now sends the installed CLI's own UA (`claude-cli/<version>
  (external, cli)`, probed from `claude --version`, verified against the
  CLI bundle's `getUserAgent()`), and the poll returns to every 5 minutes,
  so the session percentage tracks within a percent or two of live instead
  of up to half an hour behind. The hour-scale 429 backoff stays as the
  safety net — in the right bucket a 429 is rare enough to mean something.

## 1.27.1

### Fixed

- **`brain memory inbox` and `brain memory clear` are in `brain help` now.**
  Both subcommands existed and were documented on the docs site, but the
  dispatcher's usage text never listed them — and the chat palette is
  parsed from what `brain help` prints, so they could never appear in it.
  `clear` is listed with the `--confirm` it requires.
- **`test_documented_counts.py` names the docs site's real paths.** Its
  failure message pointed at five `src/content/docs/` files that moved to
  `apps/` when the site repo was reorganised.

## 1.27.0

### Added

- **Findings can reach you now.** A critical finding discovered by the 3am
  scheduler used to be completely silent until somebody opened the panel —
  the store lives in the add-on's `/data`, which Home Assistant cannot
  see. The add-on now publishes a mirror of the findings list to
  `/config/.brain/findings_state.json` on every change, and the
  integration builds three things on it: an **Open findings** sensor
  (state = the open count; severity split and the texts as attributes, so
  an automation can put what is actually broken on a lock screen), a
  **`brain_finding` event** per newly-filed finding for automations and
  the logbook, and an optional **push notification** — set
  `findings_notify_service` to any `notify.*` service and
  `findings_notify_min_severity` to the severity that is allowed to ring
  your phone (default `serious`). The store dedupes across every status
  and the settled ledger, so the same problem can never ring twice.

- **`brain findings` — the Findings tab, scriptable.** `list`, `fix`,
  `done`, `wrong`, `ack` and `snooze`, all through the panel's own API, so
  a CLI ending writes the same memory line, settled-ledger key and undo
  token the tab's buttons do. The chat's command palette picks the new
  subcommands up automatically.

- **`brain memory export` / `import` — the learned home, portable.** One
  JSON file carrying the memory document, the findings work list, the
  settled answers and the facts ledger (also downloadable from the Memory
  tab's ⬇ Export button, `GET /api/memory/export`). Import is a
  migration, not a sync: ledgers merge with existing entries winning, the
  memory document replaces only an effectively-empty one unless you pass
  `--replace-memory`, and importing the same file twice changes nothing
  the second time.

- **The scheduler reports itself.** Every category now carries `next_due`
  in `/api/status`, rendered on the card foot ("next in 4 h") so "why did
  my cards stop updating" has an answer on the card instead of one log
  line printed once; `/api/status` also carries the active auto-refresh
  gate (paused / budget reached / not signed in), and the countdown hides
  while a gate holds rather than promising a run that will not come.

- **`/api/health` calls the roll.** The watchdog's liveness endpoint now
  also reports which background daemons are actually running (worker
  pool, listeners, usage tracker, memory consolidator, study watcher,
  ttyd) plus when the last consolidation pass landed — informational
  only, so a dead sibling can never fail liveness and restart-loop the
  add-on. `brain doctor` reads it and compares against its own view.

- **Energy insights lean on Home Assistant's long-term statistics.** The
  analyst is now told explicitly that `get_statistics` reaches back months
  (day/week/month buckets, surviving recorder purges) and is the tool for
  "compared to last week/month" — and the energy category asks for a
  period-over-period anchor instead of extrapolating a month from a few
  days. brAIn deliberately keeps no statistics store of its own: Home
  Assistant already has the sums, so it looks them up.

### Fixed

- **Picking a chat model updates the label under the composer
  immediately.** The label is the only confirmation a pick landed, but the
  event that refreshes it (`init` → `info`) does not arrive until the next
  message — a restarted `--resume` process says nothing until spoken to —
  so the picker looked like it did nothing. The response now carries the
  server-made label (same parser as the info event) and the meta line
  updates on the spot.

- **The four Playwright layout measures now run in CI** (the `layout`
  job) instead of by documented human habit — the two bar shapes, the
  44px target floor, the never-truncated card title, the painted chat
  meta line and the on-screen tooltips are enforced on every PR.

- The facts ledger no longer ships a `remove_fact` function: nothing may
  be deleted from that ledger (deleting is how the analyst re-announces
  what you have already seen), and the one function that could sat there
  called by nothing.

## 1.26.0

### Fixed

- **Usage sensors that went unavailable during a 429 wall now say why —
  and a restart no longer makes the wall worse.** The tracker's rate-limit
  backoff (1/2/4 hours) is deliberately longer than the two-hour window
  after which a reading is too old to trust, so during any streak of 429s
  the four usage sensors *will* go unavailable — that part is by design.
  What was broken: the reason was only written down on the poll *after*
  the reading went stale, which on a four-hour backoff rung is hours
  later. In between, the `Usage tracker` diagnostic sensor said `stale`
  and nothing else — "unavailable for reasons I do not understand". A
  failed poll now records what failed and when it will ask again right
  beside the reading it deliberately left showing, so the moment the
  sensors blank, the diagnostic names the cause (`http_429`, with the
  explanation that this is the endpoint's limit, not your account's
  usage) and `next_attempt_at` says when it retries. And the backoff now
  survives restarts: it lived only in memory, so restarting the add-on —
  the first thing anyone does when sensors go dark — polled the endpoint
  immediately and restarted the ladder from its first rung, retrying
  straight back into the daily meter that caused the outage.

- **A restricted voice assistant could sidestep its service restrictions.**
  Deny-listing `cover.open_cover` did not stop
  `homeassistant.turn_on {"entity_id": "cover.garage_door"}` — Home
  Assistant's meta-services forward to the target entity's own domain, and
  the deny check only matched the spelled name. Meta-calls are now checked
  against their targets and refuse anything touching a restricted domain
  (or targets the check cannot resolve, like whole areas). `fire_event` —
  which can trigger any automation, including one that does exactly what
  the deny-list forbids — is now refused entirely on restricted channels.
  And the one-click deny options now include `brain.*`, so a restricted
  agent can be kept away from the 65 registry-admin power tools
  (including `brain.create_user`, which can mint an admin login).

- **"Voice thinking limit" and "Voice tool access" did nothing in fast
  mode — which is the default.** The worker pool never saw either option:
  it read its environment directly and the values were only written to the
  file the classic listeners re-source. Voice always ran at 5 turns
  (config ships 8) whatever the slider said. Same class of bug as 1.25.2's
  listener fix, in the one consumer that release didn't cover.

- **Voice conversations no longer lose their memory to the pre-warmed
  worker.** A follow-up turn whose worker had been reaped could be handed
  the fresh spare process — which knows nothing — and the stored session
  id was then overwritten, severing the conversation's context for good.
  The spare now only serves conversations that genuinely start from
  nothing; anything with history resumes it, as always promised.

- **Deleting a chat conversation could destroy it while the toast still
  offered Undo.** The trash judged expiry by file modification time, which
  the move into the trash preserves — and a conversation's mtime is its
  last-activity time, routinely older than the 30-minute grace period. A
  just-deleted conversation could arrive "already expired" and be
  unlinked by the very next delete, before Undo was ever pressed. Trash
  entries are now stamped at deletion time, and restore puts the original
  timestamp back so the row keeps its place in the rail.

- **`brain_learned` logbook events now actually fire.** The watcher that
  turns newly-learned facts into logbook entries (documented since it
  shipped, automatable) was never started. Automations triggering on
  `brain_learned` now work.

- **`ha context` always failed.** The dispatcher ran delegated scripts
  with `bash`, which ignores their `with-contenv bashio` shebang — so the
  one delegated script that logs through bashio died with "command not
  found" on its first line, every time. Both dispatchers now exec the
  script itself so its shebang runs it.

- **Automation task notifications never arrived.** The listener posted to
  `notify.persistent_notification` with an `entity_id` key the notify
  schema rejects, so a task with `notify: true` produced a silent 400 —
  no push, no persistent notification, nothing in the log. The requested
  `notify_entity` now picks the notify service, as documented.

- **A failed study session no longer silently doubles its own cost.** The
  study runner misread every failure's exit code as success-shaped, so a
  session stopped by its own timeout triggered a full second session, and
  every failure — auth, rate limit, crash — reported the same unhelpful
  message with stderr thrown away. Failures now report the real reason
  (timeouts by name, anything else with the CLI's own last line), and
  only an old CLI rejecting the session label earns a retry.

- Smaller fixes: two panel writers can no longer silently lose a findings
  update to each other (the store is now locked across read-modify-write);
  the run-sources prune no longer hands the ledger to root and break the
  consolidator's claims until the next restart; the MCP watchdog no longer
  rewrites arbitrary JSON files (chat transcripts included) that merely
  mention `/api/mcp`; notebook edits are now snapshotted before Claude
  changes them so `brain undo` covers them; a malformed terminal handoff
  no longer kills the terminal session at open; a malformed JSON body to
  the findings endpoints gets ignored instead of a 500; a chat stream that
  falls behind now reconnects to a fresh snapshot instead of idling
  forever; `brain.study` is unregistered with the rest when the last
  config entry is removed; a multi-agent install can turn conversation off
  on the entry that still owns the sensors; `memory_max_kb`'s fallback
  agrees with the shipped default.

## 1.25.2

### Fixed

- **"Automation thinking limit" and "Voice thinking limit" did nothing.**
  Whatever you set them to, automation tasks ran at 10 turns and voice ran
  at 5 — the values the add-on falls back on when it can't read your
  settings at all. The settings were saved correctly and written where the
  listeners could find them; the listeners just read the number a moment
  before that file was loaded, so they kept the fallback and never looked
  again. The only visible sign was the `MaxTurns:` line in the automation
  log, which reported the number actually used, not the one you chose.

  This is why an agentic task — anything that searches the web, reads
  several entities, then writes something — would stop early and answer
  with whatever it had. Ten turns is tight for that kind of work, and
  `automation_max_turns` now genuinely ships at 30.

  Study sessions (`/learn` run from the terminal rather than on a
  schedule) had the same fault, so `study_max_turns` and
  `study_timeout_minutes` were ignored on that path.

- **The fallbacks disagreed with the documented defaults.** If the add-on
  ever can't read its saved environment, the listeners now fall back to
  the same numbers `config.yaml` ships (30 and 8) rather than to older,
  lower ones — one answer per setting instead of a second one that only
  appears when nothing is watching.

## 1.25.1

### Fixed

- **The model picker looked like it did nothing.** Choosing a model —
  under the chat box, in ⋯ → Model, or in ⚙ Settings — always did change
  the model that answered you. What it didn't change was the name printed
  under the composer, which is the only place you can see which model is
  running. The panel worked that name out with a pattern that dropped the
  minor version, so Haiku 4.5 read as "Claude Haiku 4" and Sonnet 4.6 as
  "Claude Sonnet 4": any two models of one family printed the same thing,
  and swapping between them left the screen unchanged. (An older id like
  `claude-3-5-sonnet` fared worse — it read the date stamp as the version
  and reported "Claude Sonnet 2".) Names now come from the add-on itself,
  off the model Claude Code reports it resolved.

- **The context percentage kept the old model's window after a switch.**
  Your conversation carries across a model change, so the token count is
  still right — but the window it's measured against belongs to the model.
  Switching to Haiku left the pill dividing by Sonnet's 1M and reporting
  4% of a window it was 21% into, until some later reply happened to
  correct it. It's recalculated the moment the new session starts.

- **The picker's "Default" row named the wrong model.** It read the global
  model once, when the Terminal tab opened. Change that model in ⚙ from
  the same tab and the row — the highlighted one, whenever the chat has no
  override of its own — went on naming the model you had just replaced.

- **The model popover jumped to the corner of the screen** if the window
  resized while it was open from ⋯ → Model. It closes instead.

## 1.25.0

### Added

- **When Claude has a question, the chat shows the question.** Claude Code
  sometimes asks multiple-choice questions mid-task (`AskUserQuestion` —
  which zone did you mean, which approach do you prefer). Those arrived as
  a generic "may I use AskUserQuestion?" permission card, and allowing it
  sent the tool an empty answer sheet that broke the turn. The chat now
  renders the questions themselves — tap an option, pick several where the
  question allows it, or type your own answer — and the answers ride back
  on the CLI's own wire (`updatedInput.answers`, the same contract its
  interactive picker uses). **Don't answer** tells Claude to use its best
  judgement, and renders amber, not as a crash.

- **Unknown control requests are answered, never dropped.** A
  `control_request` is a question the CLI is waiting on; one from a
  feature this panel has never heard of used to disappear into silence,
  which from the chat looked like Claude thinking forever. Anything the
  panel does not implement now gets an error response back so the CLI can
  fail that one feature and carry on with the turn.

- **Delete several conversations in one pass.** A checklist button above
  the chats list — in the rail and in ⋯ → Conversations — turns on
  selection mode: checkboxes per row, **Select all**, and one **Delete**
  with a single Undo that puts the whole batch back. The open conversation
  is skipped and reported rather than failing the batch, and a batch is
  capped at what the trash can restore.

- **The self-test covers the parts that failed quietly.** `brain doctor`
  now also checks: the panel and chat API are answering (with the chat's
  error text when a session failed to spawn), the terminal's password gate
  is actually on (an unauthenticated 200 on :7681 is a FAIL, not a
  curiosity), the Claude CLI itself runs, the usage tracker / memory
  consolidator / study watcher daemons are alive, the run-sources ledger
  is claude-owned (root-owned means background runs get filed as yours,
  silently), a crashed consolidation pass still holding the lock, disk
  space on /data and /config, and how stale the usage reading is.

### Fixed

- **The generated `/config/CLAUDE.md` stopped promising git backups.** It
  still told Claude "YAML edits are auto-backed up via git (if
  auto_backup is enabled)" — a feature removed releases ago — so Claude
  repeated it to people as if it were true. It now teaches what actually
  exists: edits are snapshotted before Claude makes them, and `brain
  undo` reviews and reverts them. (Regenerates on restart, or run
  `ha context`.)

- **The self-test's "tracker polls every ~2 min" hint** predated the
  30-minute poll and sent people waiting on a cadence that no longer
  exists.

## 1.24.0

### Added

- **The chat asks for permission instead of failing silently.** Headless
  Claude Code cannot put a prompt on a TTY, so a tool call outside the
  pre-approved set never ran and the answer was written around the gap —
  the main reason chat answers came up short of the terminal's. The same
  question now arrives as a card in the conversation (what tool, aimed at
  what, **Allow once** / **Don't allow**), carried over the CLI's own
  control channel — the wire the Agent SDK rides. Everything already
  allowed in `settings.local.json` still runs without asking; an
  unanswered card declines itself after ten minutes and says so; a CLI too
  old for the channel just gets the old behavior back.

- **Thinking streams live.** The chat only rendered reasoning when the
  message closed, so a long think was minutes of dots followed by the
  reasoning delivered after its conclusion. Thinking deltas now stream
  into the "Thinking" line as they happen, exactly like answer text.

- **A status line for the whole turn.** The three dots vanished on the
  first token, leaving a tool-heavy minute looking hung. The line now
  stays for the turn and says what Claude is doing — thinking, writing,
  which tool is running, waiting for your approval — with elapsed
  seconds, like the native CLI's bottom line.

- **The docs say why chat sessions don't show in the Claude app.** The
  app's "connected" sessions ride Remote Control, which only supports
  interactive sessions — a Claude Code limitation, not a setting. The
  session popover and the guide now say so, and point at the face switch,
  which moves the same conversation into a terminal session that can
  register.

### Fixed

- **The chat's model picker could apply nothing.** "Is a restart needed"
  was answered by comparing a pick against the panel's *intent*, which is
  refreshed from settings on every request — so after a ⚙ edit the picker
  said "already that model" about a live session still running the old
  one, and a long-lived session never respawns on its own. Every model
  question is now asked of the model the process was actually spawned
  with; a change made anywhere lands on the next message at the latest,
  and `--model` stays on the argv across `--resume`, because a resumed
  session otherwise keeps the model it remembers.

- **Hitting the session turn limit no longer dead-ends the conversation.**
  The cap guards against runaway loops but spans the process, and the old
  answer — "start a new chat to carry on" — charged the person's
  conversation for it. The next message now restarts the CLI with
  `--resume`: the counter resets, the conversation carries on.

- **A session error with a stderr tail could crash the refusal.** The
  message went into an HTTP reason line, which cannot carry newlines, so
  "the session died" surfaced as a 500 about carriage returns.

## 1.23.0

### Added

- **The chat picks its own model.** Press the model name under the composer
  — or ⋯ → Model before a first message has put it there — and choose from
  the same list ⚙ Settings offers. The choice is the chat's own
  (`chat_model`): it never touches the global model option, so the insight
  runs and the listeners keep costing what the Configuration tab says.
  Applying it restarts the CLI with `--resume`, so the conversation carries
  straight across.

- **Conversations can be deleted.** Every row in the Chats rail and the
  Conversations dialog grows a ✕, and the toast grows an Undo — the file is
  moved into a short-lived trash rather than unlinked, so a mis-tap puts
  back exactly what was taken. The conversation that is open is refused
  ("start a new chat first"), and nothing ever edits the CLI's own files:
  deleting a whole conversation is the one mutation, and it is a move.

### Fixed

- **Opening an old conversation could leave a chat that errored on every
  message.** Claude Code prunes old sessions from its store; resuming one
  it no longer holds spawned a CLI that died silently, and the kept resume
  id respawned the same failure forever — which surfaced as "sometimes old
  conversations won't open". The spawn is watched until the CLI says its
  first word now: a resume the CLI refuses drops the id, says so in the
  transcript (the replayed history stays on screen), and opens a fresh
  session, and the panel tells you the context is gone rather than letting
  the next answer reveal it. A fresh session that dies on startup reports
  the CLI's own stderr instead of a shrug.

- **The model and context line under the chat was clipped — at every width,
  and worst on a wide screen.** The Terminal view cancels the page padding
  with negative margins, and a leftover negative *bottom* margin shortened
  the page wrapper, whose `overflow: hidden` then swallowed the bottom
  ~20px of the view: exactly where "Claude Sonnet 5 · 132k / 1000k context"
  lives. A second 6px came from scoping those margins to the top bar's
  breakpoint instead of the one the padding actually changes at. Both are
  fixed, and `tests/manual/measure-chatmeta.mjs` now measures the line with
  `elementFromPoint` — painted, not merely positioned — so it cannot
  quietly go under again.

## 1.22.3

### Fixed

- **The usage sensors worked all night and died by mid-morning.** 1.22.2 cut
  the requests per poll from six to one and slowed the poll from two minutes
  to five, and the sensors still hit a wall of 429s every day — recovering
  at roughly the same hour each night.

  That nightly recovery is the tell. A burst limit clears in minutes; a
  limit that comes back at a fixed hour is a **daily allowance**. And the
  arithmetic matches exactly: nine working hours at a two-minute poll is
  about 270 requests, which is the reported window almost to the minute. The
  previous fix stopped brAIn from *sustaining* a rate limit, which was real,
  but against a per-day cap the only lever is how many requests a day costs.

  The poll is now every **30 minutes** — 48 requests a day instead of 288,
  or the ~4,300 the six-per-poll version could reach. What that costs is
  resolution nobody can see: the five-hour window moves about 1% every three
  minutes at a hard sprint, so a half-hourly reading is never more than a
  percent or two behind, and a sensor slightly behind all day beats one that
  is exact until 10am and unavailable after it.

  The 429 backoff moved from 15/30/60 minutes to **1/2/4 hours** to match.
  Every step must now exceed the poll interval, which is a rule with a test
  behind it: lengthening the poll and leaving the backoff alone would have
  meant a *failing* tracker asking more often than a working one — the exact
  behaviour a daily cap punishes hardest.

## 1.22.2

### Fixed

- **The usage sensors reported a rate limit brAIn had caused itself.** They
  went unavailable with `http_429`, which reads as "you have used up your
  quota" and was nothing of the sort — the *usage endpoint* was refusing to
  answer, with plenty of quota to spare.

  brAIn was asking it six times per poll. The tracker tries each credential
  store in turn, so a token the server refuses gives way to the next one
  rather than speaking for a sign-in that would have worked. But it offered
  a credential per *path*, and the paths are the same file: the add-on
  exports `CLAUDE_CONFIG_DIR` as `/data/home/.claude`, which makes the first
  two identical strings, and symlinks the other two together. One sign-in,
  four identical requests with no pause between them, then two more from the
  panel and `ha login` stores usually holding that same token — every two
  minutes, all day.

  That endpoint is undocumented and limited far harder than anything else
  brAIn touches, and a token hammered on it starts answering 429 and keeps
  answering 429 long after the window that supposedly caused it. Claude Code
  itself only ever calls it when you open its `/usage` screen, never on a
  timer.

  A credential is now offered once however many paths lead to it, so an
  ordinary poll is one request. A 429 is treated as the one failure that
  retrying makes worse: it waits 15 minutes, then 30, then an hour, instead
  of poking the endpoint every five minutes forever and keeping it tripped.
  The endpoint sends `Retry-After: 0` while still refusing, so that header
  can only ever make brAIn wait *longer*, never sooner. The poll itself
  settles at five minutes.

  A rate limit never blanks numbers that are still good — it says nothing
  about your sign-in, so the last reading ages out normally. And the
  **Usage tracker** sensor now carries a `detail` explaining that `http_429`
  is the endpoint's limit and not your account's, because the code on its
  own is read as the thing it isn't.

## 1.22.1

### Fixed

- **Two things saving at once could lose one of them.** Every store in the
  panel wrote its file the same way — write `findings.tmp`, then rename it
  over `findings.json`. That is safe against a *reader*, and exactly wrong
  against a second *writer*: the scratch name is derived from the target, so
  every writer picks the same one. Two writers both create `findings.tmp`,
  the first rename moves it, and the second finds its own file gone. One
  raises, and **the other's write is silently lost** — its bytes went into a
  file the winner had already renamed away.

  It was reachable: pressing **Fix it** writes the findings store from the
  web request while an insight run writes the same store from the
  background worker. Those genuinely overlap, and the loser was whichever
  got there first. The same pattern was in all seventeen places the panel
  saves a file — settings, memory, findings, hypotheses, usage, tags,
  prompts, the chat transcript, insight cards and their history.

  Saving now uses a scratch name nobody else can pick, so concurrent saves
  cannot collide. Two details came along with it, both of which the old code
  got for free and a naive fix would have broken: the file keeps the
  **permissions** it had (several are written by the add-on as root and read
  by the `claude` user, so quietly narrowing them would break the terminal
  and the listeners), and it keeps its **owner** where the add-on is allowed
  to give it away — the old rename silently took `/data/run-sources.jsonl`
  away from the `claude` user every time it pruned.

  Files are also flushed to disk before the rename now, so a power cut
  during a save can no longer leave a file that exists and is empty.

## 1.22.0

### Added

- **Every card now says what it cost.** Generating an insight is the most
  expensive thing brAIn does — a snapshot of your home goes to Claude and a
  whole rendered visualization comes back, typically 25k–45k tokens a card —
  and until now the only evidence of that was the usage pill moving, with
  nothing on screen saying which card moved it. The numbers were already
  coming back from every run and were only ever used to add to a total.

  They are now readable in four places, all reporting the same figure:

  - **While it runs**, the card's spinner line reads `500 entities · ~33k
    tokens sent`, so the size of a run is visible before its answer is.
  - **After it runs**, the card's footer shows `41.2k tokens` beside the
    stopwatch, with the input/output split behind a hover. Seconds and tokens
    are different readings — a fast card over the whole home outspends a slow
    one over eight thermostats.
  - **Across the window**, the usage pill's popover itemizes *What brAIn
    spent, this session*, per card, biggest first.
  - **In the add-on log**, one line per run: `custom-1785807758 cost 41.3k
    tokens (33.2k in + 8.1k out; 0 read from cache, free)`, plus the prompt's
    size as it goes out.

  The itemization is scoped and says so: these are brAIn's own generation,
  fix and setup runs. When the percentage above it is your account's live
  figure it covers your whole subscription — terminal, chat and voice
  included — and a breakdown read as exhaustive is how you conclude a
  terminal session is free.

- **A card now fetches what it needs instead of being handed the house.**
  ⚙ Settings → **How a card gets its data**, and Search is the new default.

  Claude gets a *map* of your home — how many entities of each kind exist,
  which areas they're in, a few anchors like people and thermostats — plus
  **read-only** Home Assistant tools, and it goes and looks up what the card
  actually needs: search by room or by name, read the few entities that
  matter, pull their history. A question about the hallway costs the
  hallway. Measured on a real run: a 1,449-character prompt where the old
  path sent about 100,000.

  It is also the only mode that can afford **history on a question you
  type**. The one-shot path never could — there was no budget left after
  five hundred entities — so typed questions have always been answered from
  a single instant with no trend behind it.

  **Snapshot** is the old behaviour, kept as a setting *and* as the
  automatic fallback: if a search run fails or runs out of turns, brAIn
  falls back to the full snapshot so a card always appears. The fallback is
  logged rather than silent, because a run that keeps taking it is worth
  knowing about.

  **Insight runs can only read.** The analyst's tools are an explicit
  allow-list of the reading half of the Home Assistant MCP server, and every
  acting tool is explicitly denied as well — belt and braces, because
  `--allowedTools` governs what runs without a prompt and a headless run
  cannot be prompted, so an un-listed tool merely *fails* rather than being
  forbidden. Those are not the same guarantee with a real house on the other
  side. `tests/test_security.py` checks the deny list against the MCP
  server's own tool list, so adding an acting tool and forgetting this fails
  in CI rather than in somebody's home. The one path that changes anything
  is still the Findings tab's **Fix it** button, which a person presses.

### Changed

- **A card's data snapshot got 29% smaller, and lost nothing.** A question
  sends every entity in the home, so a character on one row is 500 characters
  on the prompt — and three fields were paying for something nobody read:

  - `lc` is now **minutes since it last changed**, not a 19-character ISO
    timestamp. Staleness is the only thing last_changed was ever read for, and
    the model had to diff the timestamp against `meta.now` to get there.
    Minutes rather than hours because "6 minutes ago" and "an hour ago" are
    different facts and cost the same to say.
  - `n` is **dropped when it is just the entity_id prettified**, which is what
    Home Assistant names an entity by default — a second copy of a string
    already on the row. A renamed entity still carries the name.
  - an **unavailable entity keeps only its id, state and area**. Its unit and
    device class describe a reading that isn't there.

  Measured on a 500-entity home: 72,943 → 52,086 characters, roughly 5k fewer
  input tokens on every card and every question.

- **The docs now say what a card costs**, and which kind is expensive. A
  category card sends that category's slice of the home; a question typed
  into the ask bar sends *every* entity plus device context, because the
  question could be about anything — which is why a few asked questions can
  cost what a dozen scheduled refreshes do. Settings & cost lists it as the
  first lever, above the scheduling ones.

## 1.21.0

### Added

- **Undo, in the toast.** Every press that takes something off the Findings
  list — both endings, **Got it**, **Dismiss**, and either answer to a guess —
  now leaves an **Undo** button in the toast for a few seconds. It puts back
  all of it: the card, the suppression that would have stopped brAIn raising
  it again, and the line it queued for your memory document.

  It exists because those presses delete the row, which is what makes the list
  a list, and because "I fixed it" and "Wrong" sit next to each other meaning
  opposite things — so a mis-tap is not hypothetical and there was nothing to
  put back by hand. It is deliberately short-lived: this is "I pressed the
  wrong one", not a history. Once a consolidation has run, the fact is in the
  document and editing the document is the honest answer — press Undo after
  that and it says so rather than pretending.

  **Fix it has no Undo**, because it has already sent Claude at your actual
  house and taking the card back would be a lie about what was undone.
  **Remind me later** has none either: it took nothing away, and it already
  has *Bring it back now*.

- **"I fixed it" takes a note too.** The same box **Wrong** offers, for a
  different reason — nothing is being corrected, so what you type is simply
  more of the fact:

  > Replaced the CR2032 — it's a 3-monthly job on that one.

  "I fixed it" leaves brAIn knowing a problem is over. That sentence leaves it
  knowing your house. Optional, like the other one, and it lands in memory as
  part of the fix rather than as a correction of anything.

### Fixed

- **"9 things waiting" over four cards.** The Memory tab's filing queue
  counted one thing and listed another. The count read the memory inbox —
  every fact any writer has queued for the consolidator. The list read the
  facts ledger, which only holds what *insight runs discovered*, minus
  anything older than the last consolidation. So corrections, confirmed
  guesses, facts you typed in yourself, voice, study sessions and anything
  another add-on left in `/share` were all counted and never shown. Neither
  number was wrong; they were answers to different questions.

  The list is the inbox now — every row is a line the next pass will actually
  read, labelled with where it came from — and the count is the length of it,
  from the same read. **✕** on a row drops it from the queue and asks the
  consolidator for nothing, because a queued fact has never reached the
  document; the old button was asking to strike a line that, more often than
  not, had never been written.

- **Tooltips ran off the left of the screen.** They were anchored to each
  control's right edge and up to 240px wide, so anything sitting in the first
  ~236px lost its text off the side — four of the six buttons under a finding
  on a phone, and still two of them on a desktop, because the list starts at
  the left margin. They are measured and clamped to the window now, and open
  upward when there is no room below.

- **The toast was squeezed into the right-hand half of the screen.** It was
  positioned from the centre, which on a phone left it about 195px to lay out
  in — so its text wrapped to four lines inside a box with the whole width to
  spare. Nobody noticed until the Undo button had to sit beside it.

## 1.20.0

### Changed

- **One list of things waiting on you, and it's Findings.** brAIn asks you two
  kinds of question: *is this broken?* and *have I got this right?* Until now
  the second one was asked in two other places as well — inline under every
  insight card, and in the Memory tab under "Waiting on you" — while the
  badge on Findings counted neither of them. Answering a guess on the card
  left the same guess sitting in Memory looking unanswered, and a Memory tab
  badged with work you didn't have to do is how you learn to stop reading the
  badge next to it, which counts work you do.

  Guesses now sit at the top of the Findings list with the same **✓ Yes** /
  **✕ No** they always had, and the badge counts everything waiting on a
  decision. The Memory tab is what it should have been all along: a queue that
  files itself and a document to read. It has no badge, because nothing on it
  is waiting for you.

### Added

- **"Wrong" replaces "Ignore" on a finding, and it asks why.** The old button
  said what happened to the row. What people actually mean is usually *you've
  misread my house* — the sensor isn't stuck, it's a contact on a cupboard
  nobody opens — and the old button had nowhere to say so. brAIn learned that
  one sentence was unwanted and nothing about the house, so the next run made
  the same mistake in different words.

  Pressing **✕ Wrong** now opens a box for one sentence:

  > That sensor always reads on. It's not stuck.

  That goes two places: into your memory document at the next consolidation,
  and into what every future analysis is told about this home. **It is not
  treated as an instruction.** brAIn is handed what you said and works out
  what follows from it — usually a standing fact about a device or a habit,
  sometimes nothing at all — so you don't have to phrase a correction
  carefully for it to be useful.

  The box is optional: if it really is just normal here, press Send empty and
  it behaves exactly as Ignore did. The same box is offered when you turn down
  a guess, and from the action strip while you're discussing a finding in the
  chat — telling Claude there reaches that one conversation, and the box
  reaches every future one.

## 1.19.7

### Changed

- **The add-on installs from a prebuilt image instead of building on your
  machine.** `config.yaml` now carries an `image:` key pointing at
  `ghcr.io/bruhautomation/{arch}-brain`, which the add-on's CI has been
  publishing for both architectures on every change. Installs and updates
  become a download rather than a container build — on a Raspberry Pi that is
  minutes of SD-card writes replaced by a pull, and one less thing that can
  fail halfway through on a flaky network. Everyone also gets the identical
  image, rather than whatever their machine happened to resolve at build time.

  Nothing about the add-on itself changes, and no action is needed: the next
  update simply arrives the fast way.

## 1.19.6

### Security

- **The srcdoc height message had no origin check, and could not have had a
  useful one.** Every insight card renders in a sandboxed `srcdoc` iframe, and
  those all report their origin as the string `"null"` — so an origin
  comparison cannot tell one card's frame from another's, or from any other
  opaque-origin window that posts at the panel. The handler checks window
  identity against the frame it is addressed to instead, which is the rule the
  keyboard message from the terminal frame already followed.
- **An insight id containing `</script>` would have escaped the snippet it was
  embedded in.** The height-reporting script is built by interpolating the card
  id through `JSON.stringify`, which does not escape `<`. It does now.
- **The terminal handoff file was world-writable.** `/data/terminal-handoff.json`
  was chmod `0o666` so the `claude` user could read and remove it; it is chowned
  to that user and `0o600` now. Removing a file was always governed by the
  directory it sits in, which that user already owns, so the write bit bought
  nothing and granted it to everyone.
- **Path containment is now proved where the path is built.** Insight ids,
  history stamps and card names were already behind anchored allowlists that
  cannot express a separator, so nothing was reachable — but the guarantee lived
  in a regex somewhere up the call stack. `_under()` joins under a base
  directory and refuses anything that did not stay there. `_unmirror_card` was
  the one that had no allowlist at all, and its directory is under
  `/config/www`, which Home Assistant serves.

### Fixed

- **The bundle collector and the memory writer no longer put exception text in
  a response.** A bare `except Exception` was reporting whatever the Home
  Assistant read hit, and an `OSError`'s text is an errno and a path. Both log
  the detail and answer with the sentence the user can act on.
- **A streaming conversation that ended without a result event had an
  unreachable error branch.** The only way out of the request block without an
  exception is past the status check that marks the stream accepted, so the
  fallback to file IPC was always the right answer and the `RuntimeError` beside
  it could never run.

### Changed

- Every deliberately silent exception handler in the add-on now says what is
  lost when the exception is ignored — 60-odd of them, from a failed cache write
  to a client that disconnected mid-stream. They were all intentional; none of
  them said so.

## 1.19.5

### Fixed

- **`dangerously_skip_permissions: false` did nothing in the session picker.**
  `brain-menu.sh` read the flag as
  `PERMS_FLAG="${BRAIN_CLAUDE_PERMS_FLAG:-$PERMS_FLAG}"` with the variable
  initialised to `--dangerously-skip-permissions`. That failed open twice over.
  A missing `/data/.brain_env` meant "skip every prompt", so the safe state
  depended on a file existing — and `:-` cannot tell empty from unset, while
  `run.sh` writes exactly `export BRAIN_CLAUDE_PERMS_FLAG=""` when the option is
  OFF. So the dangerous fallback fired on the *normal* path: every session
  started from the picker ran with permission prompts disabled regardless of
  what the option said.

  Reachable whenever `auto_launch_claude` is off, which is what puts the picker
  in front of you. The default `auto_launch_claude: true` path was never
  affected — it takes the flag straight from `run.sh`.

  The flag now starts empty and is only ever set to what `run.sh` says. A
  security default may only fail closed.

### Changed

- **The chat says when a tool call was refused rather than broken.** Headless
  `-p` cannot prompt, so a call outside the permission set never runs — but it
  came back as a plain red Error, indistinguishable from a crash. It now renders
  amber, labelled "Not permitted", with a line saying nothing is broken, that
  asking again will not help, and that the terminal can approve a call like this
  where the chat cannot.

  The signal is the CLI's own wording, since nothing structured comes back on
  that path, so the match is deliberately narrow. A bare `Permission denied` is
  **not** treated as a refusal — that is what the kernel says when a perfectly
  permitted `Bash` call touches a file it cannot read, and calling an ordinary
  EACCES a policy decision would send people to change a setting that was never
  in the way.

## 1.19.4

### Fixed

- **"The chat works but the terminal asks me to log in, and the usage sensors are
  dead."** One fault with three faces, and 1.19.3 fixed the wrong half of it.

  Two functions resolve the same credential in opposite order. `engine.get_auth`
  (the chat) reads the panel's store first and consults Claude Code's own
  `.credentials.json` last. `brain-auth-env.sh` (the terminal) reads the CLI's
  file *first* — and decided it was usable with a prefix test,
  `startswith("sk-ant-")`, which says a token is shaped like a credential, not
  that it is one.

  So an expired CLI token won everywhere it mattered. The terminal deferred to
  it, exported nothing, and let the CLI prompt for a login while a working panel
  credential sat unread. The usage tracker walked the same order and got a 401.
  Only the chat, with its own inverted order, kept working.

  And it could not clear on its own: `run.sh` restores `.credentials.json` from
  a backup whenever the live file goes missing, so deleting the dead token
  brought it back on the next boot. The original reasoning — "worst case the
  restored token is stale and the user logs in anyway" — was wrong, because the
  CLI's file outranks every other store for the terminal.

  Fixed by checking the expiry rather than the prefix, in all four places that
  ask the question: `brain-auth-env.sh`, the usage tracker, `engine`'s
  "signed in via the CLI" status, and the backup restore, which now discards an
  expired backup instead of resurrecting it. The CLI's own login still wins when
  it is actually live — a `claude /login` done in the terminal is the most recent
  thing the person did there, and an older pasted token should not override it.

- **A refused credential no longer speaks for the ones behind it.** The tracker
  stopped at the first token it found. It now tries each store in turn and falls
  through on a 401, so a stale token in one place cannot mask a working sign-in
  in another. Anything that isn't a 401 stops the search, because that is about
  the request rather than the credential.

- **`ha selftest` names this failure directly.** It reports the CLI credential's
  expiry, and when that has passed it says so and gives the two files to remove —
  including the backup, without which the next restart puts it straight back.

## 1.19.3

### Fixed

- **Every usage-limit sensor was unavailable if you signed in through the
  panel.** The usage tracker looked for a credential in exactly one place —
  Claude Code's own `.credentials.json` — and reported `no_oauth_token` when it
  wasn't there. But brAIn keeps a credential in three places, and the panel is
  the primary sign-in surface: a panel login is stored under `/data/secrets`,
  and `ha login` shares one under `/config/.brain/secrets`. So the terminal, the
  voice listener and the fixer were all authenticated off a login the tracker
  insisted did not exist, and the sensors said "not authenticated" about the one
  thing that wasn't wrong.

  The tracker now resolves a credential the same way everything else in the
  add-on does, in the same order, and runs as root because two of those three
  stores are root-owned `0700` directories — running it as the `claude` user is
  precisely what limited it to the one store it could read.

- **A sign-in that cannot work now says which one it is.** An Anthropic API key
  bills per token and has no subscription window, so there is no utilization to
  report and never will be; that used to arrive as `no_oauth_token`, which reads
  as "sign in again" and sends people to redo a login that worked.

- **Four sensors going unavailable with no stated reason.** A new
  `Usage tracker` diagnostic sensor sits beside them and never goes unavailable,
  because its whole job is to be readable at the moment the others are not. It
  reports `ok`, or what stopped it: `no_oauth_token`,
  `api_key_has_no_usage_limits`, `http_401`, `network_error`, `stale`,
  `not_running`.

- **Stale utilization was reported as live.** A failed poll left the last
  reading in place indefinitely, so a tracker that had stopped kept answering
  with whatever it last saw. Readings now expire after two hours — the same
  window the panel already applied to the same file — and a single failed poll
  no longer blanks four working sensors, because a fresh reading is left alone
  to age out instead of being overwritten with an error.

- **The chat's context pill claimed more tokens than the window it measured
  against.** Two separate mistakes, compounding:

  The token count came from the `result` envelope, whose `usage` is the whole
  turn added up — every model call the CLI made while working, each of which
  re-sends the conversation. A turn that ran ten tools reported roughly ten
  conversations' worth of tokens. It now reads the per-call `usage` on the
  `assistant` event, so a turn reports the same size whether it took one tool
  call or thirty.

  The denominator was a table where every Opus and every Sonnet was 200K. That
  was true when it was written and is now wrong for every model the add-on
  actually runs — Opus and Sonnet went to 1M at 4.6. The window is read from the
  model's version rather than its family name, so Opus and Sonnet from 4.6
  onward are 1M, Haiku is 200K, and a model whose version can't be read reports
  a token count and no percentage rather than a percentage of a guess.

## 1.19.2

### Fixed

- **The integration page reads "brain brAIn" instead of showing a logo.** Home
  Assistant had no artwork for the `brain` domain, so it fell back to printing
  the raw domain beside the name. The artwork existed and had been staged for
  over a year for a submission to home-assistant/brands that could not be made:
  since Home Assistant 2026.3.0 that repository closes any pull request adding a
  new custom integration automatically, before a human sees it.

  What replaced it is a `brand/` folder shipped beside the integration's own
  manifest, which Home Assistant serves itself and prefers over the CDN. brAIn
  now ships one, so the icon and the wide lockup appear on the integration page
  and in the sidebar with nothing to submit and nobody to wait for.

  The logos are 341×256 and 682×512 rather than the 512×384 the add-on store
  gets. The brand spec caps a logo's *shortest* side at 256 — the staged assets
  were 512×384 and would have failed the validator that submission was aiming
  at, so they had never been in spec either.

## 1.19.1

### Added

- **"Back up Home Assistant first" now says so where it matters.** brAIn edits
  your real configuration — automations, dashboards, helpers, entities. It is
  built to be careful, it snapshots every file before it changes it, and
  `brain undo` puts them back. None of that is a backup you can restore from,
  and the gap between "careful" and "recoverable" is the one worth naming out
  loud. The notice sits on the first-run screen, above every phase of it, so
  it is on screen before brAIn is allowed to change anything — and in the
  README and DOCS for anyone deciding whether to install.

  It is styled as a caution rather than an error. Red in this panel means
  "something went wrong just now", and a permanent notice wearing it teaches
  people to read past red.

## 1.19.0

### The terminal port was a shell anyone on your network could open

`ports: 7681/tcp: 7681` published ttyd to the LAN on every install, and ttyd
was started with `--writable` and no `--credential`. Anyone who could reach
your Home Assistant box — a guest on the Wi-Fi, anything on the IoT VLAN, a
compromised device — could open `http://homeassistant.local:7681` and get a
root shell with `/config` read-write and a Claude Code already signed in to
your Anthropic account. No Home Assistant login was involved at any point.
This is the exposure Home Assistant documented in
[GHSA-gh5m-4m97-c95h](https://github.com/home-assistant/core/security/advisories/GHSA-gh5m-4m97-c95h).

Two things changed, and either alone would have been enough:

- **The port is no longer published.** Ingress never needed it — the panel
  reverse-proxies `/terminal/` to ttyd over loopback, which is what makes
  Terminal a tab. If you were using the direct port for a wall tablet,
  assign it again under the add-on's Network settings.
- **ttyd requires a password now, published or not.** `run.sh` generates one
  into `/data/terminal-credential` on first start and the panel presents it
  upstream on every proxied request, so nothing changes for anyone coming in
  through Home Assistant. The password is printed in the add-on log. The
  proxy drops any `Authorization` header the browser sends before adding its
  own, so a cached credential for the ingress origin cannot be replayed at
  ttyd.

`webui:` is gone with it — it pointed at the raw ttyd port, so the button
would now lead somewhere nothing is listening.

### An AppArmor profile

brAIn shipped without one, which cost a point of the Supervisor's security
rating and left the container unsandboxed. brAIn runs an agent that edits
files and runs commands, so a profile enumerating permitted binaries would
break the first time you asked it to do something new. This one constrains
what brAIn can do to the **host** instead: no mounting, no kernel modules,
no raw sockets, no writes to kernel tunables, no Docker socket, and no
ptracing out of the profile. **brAIn now rates 6/6 in the add-on store.**

### The Claude credential no longer rides into your backups

`/data` holds your signed-in Claude Code session, and Home Assistant backups
are unencrypted unless you opt in — then get copied to cloud storage, NAS
shares and support tickets. `backup_exclude` now keeps the OAuth credential,
the terminal password and the chat scrollback out of them. Restoring costs
you one sign-in.

### Added

- **Every option has a name and an explanation in the UI.** `config.yaml`
  documented all 35 of them in comments nobody installing an add-on reads,
  while the configuration page showed `assist_max_turns` with a blank
  description. `translations/en.yaml` moves that writing to where it is read.
- **A watchdog.** The panel is the ingress target and the foreground
  process, so a hung panel was a dead add-on that still read as "started".
  The Supervisor now polls `/api/health` and restarts it.
- `stage`, `boot` and a minimum `homeassistant` version, declared rather
  than inherited from defaults.

## 1.18.3

### Changed

- **The sidebar icon is a brain.** It was `mdi:home-analytics` — a house with a
  chart in it, which describes the Insights tab and none of the other four.
  Home Assistant only takes an MDI name in that slot, so the sidebar can never
  carry the mark itself; what it *can* do is say what the add-on is, and brAIn
  is the mind you gave the house. `mdi:brain` it is.

## 1.18.2

### Changed

- **The icon says which add-on it is.** `icon.png`, the panel favicon and every
  square brAIn shipped were the gable on its own — which is the *family* mark. It
  says BRUH and says nothing about which add-on you are looking at, so brAIn and
  BRUH Minecraft arrived in the same Home Assistant sidebar wearing the same roof.
  Every square now comes from the full lockup: the parent's `BR` ligature, the
  gable that doubles as the `A`, and `AIN` in smooth caps. Gable-only art is gone
  from the repo, and a test keeps it gone.

## 1.18.1

### "brAIn is filing memory now" that never stopped saying it

The Memory tab could sit forever on *brAIn is filing memory now — this runs
daily, and early when the queue builds up*, long after the pass it was
describing had finished and written the document. Pressing **File into memory
now** did nothing visible: no pass started, nothing failed, nothing said so.

The lock. `with_lock` opened its file descriptor and never closed it, so the
lock was held for the life of the *process* rather than the length of the
*pass*. `--once` got away with that for years because exiting releases the
lock for free — but the daemon calls `with_lock` in a loop and outlives every
pass it runs, so its first consolidation held the lock until its next one, a
day later.

Nothing about that broke consolidation, which is why it hid: one consolidator
at a time is still exactly what happened, and the merges kept working. What it
broke was the *reporting*. The lock is also the panel's only honest answer to
"is a pass running right now", so a lock held forever meant a tab permanently
announcing a merge that had finished, and a button that answered every press
with `{"started": false, "running": true}` because it believed a pass was
already in flight. The one case that still worked was a fresh start, before
the daemon's first pass had taken the lock — which is why it looked like the
terminal worked and the panel didn't.

The lock is now released when the pass ends, in the contention path too, and
the probe `flock_usable` writes no longer leaves a second lock-shaped file in
the memory directory.

### A pass says how long it has been going

"This takes a few minutes" answered a question nobody was asking. A pass is
one Claude call that rewrites the whole document, so its length depends on the
document — and what you want while watching it is not a duration but the
difference between slow and stuck. The banner now counts up: *Filing these
into the memory document now… (2m 10s)*, for the daemon's passes as well as
the button's. The elapsed time is measured on the add-on's clock and sent as a
number of seconds, so a phone whose clock is minutes off still reads right.

## 1.18.0

### A full memory document stopped filing anything, forever

Once memory.md reached its size cap, every consolidation refused itself and
nothing was ever filed again. The pass asks Claude for the whole updated
document and rejects an answer over the cap — but the rejection changed
nothing about the next attempt, so the daemon ran the identical prompt every
five minutes, got the identical over-size answer, and refused it again. The
queue kept growing behind it, which meant each attempt was asked to fit
*more* into a document already full: a loop that got further from succeeding
the longer it ran. The only symptom was a Memory tab that never moved.

An overshoot is now measured and fed back — "your last answer was N bytes
over, drop the oldest and lowest-value facts until it fits" — and only a
second overshoot fails the pass. When it does fail, it says the document is
full and names `memory_max_kb`, instead of reporting a byte count nobody can
act on.

### Memory got room to be memory

`memory_max_kb` now defaults to **32 KB**, up from 8. Voice is unaffected —
it reads the 2 KB `voice.md` distillate on every request, and always did, so
the small cap was never buying speed where speed is felt.

The insight bundle was the other half of that mistake: learned memory and the
CLAUDE.md house context shared one 4 KB budget with memory read first, so a
memory document over 4 KB was silently truncated mid-fact *and* a document
that filled the budget starved the house context entirely. Each gets its own
now, sized so a full memory document arrives whole. When the bundle is over
budget the context is trimmed rather than dropped — dropping it threw away
everything brAIn has learned about the home to save a few hundred bytes.

### Background passes can label themselves again

The run-source ledger is written by the panel (as root) and by the
consolidator and study watcher (started as the `claude` user). Root created
it first, so every daemon claim failed with `Permission denied` and ran
unlabelled — defeating the 1.17.0 change that keeps machine conversations out
of your Chats rail and away from `adopt`. It is created claude-owned up
front. The failure also printed a bash error on every pass despite the
library being documented as silent: `>> file 2>/dev/null` silences the
command, not the shell's own "cannot open" message.

### "File into memory now" logs where you were told to look

A button-started pass had its output captured and discarded unless the script
exited non-zero — while the failure it reported told you to go read those
lines in the add-on log. They now stream there as the pass writes them, the
same as the daemon's.

## 1.17.0

### "File into memory now" actually files

The consolidator gave Claude 120 seconds to rewrite the whole memory
document plus the voice distillate. On a document with anything in it that
was a coin flip, and losing it looked identical to a broken login: `timeout`
killed the CLI, the pass logged *"Claude invocation failed (not
authenticated?)"*, the queue stayed exactly where it was, and the daemon did
it again five minutes later, forever. The one line explaining it sent you to
re-do a sign-in that was fine.

A pass now gets 480 seconds — what an insight run gets, for the same reason —
and says what actually went wrong: a timeout says it timed out and names the
setting to raise, and any other failure carries Claude's own last line of
stderr instead of a guess. The Memory tab shows that reason too, where you
come back to look, rather than only in a toast that has already gone.

The button also stops waiting for the pass it starts. A consolidation takes
minutes; the request carrying it timed out long before it did, which is why
pressing the button appeared to do nothing and then said it had failed while
the pass was still running. It now returns straight away, the tab reports
progress off the consolidator's own lock, and pressing it again while a pass
is in flight joins that one instead of racing it.

### The Chats rail is your chats

brAIn runs Claude Code in `/config` for voice, for automation tasks and for
filing memory, and Claude Code files all of it in the same place your own
conversations go. So the rail filled with machine prompts — forty copies of
the consolidator's opening line — with your own chats somewhere underneath.
Worse, switching back from the classic terminal adopted *the most recent
conversation*, which on a busy house was routinely the consolidator's.

Every background run now claims its session before it starts, so each row
says whose it is and a chip row picks between them. **Yours** is the default,
Voice / Automation / Memory / Study are one press away with a count each, and
only faces that have actually run in your house are offered. Switching back
from the terminal only ever picks up a conversation of yours.

### A quieter log, and a terminal that stays put

The panel logged a line per request, and an open panel polls: thousands of
identical `200`s pushing the one line that explained a failure off the top of
the page. Successful polls are now silent, anything that failed is logged as
a warning, and `log_level: debug` turns every request back on. ttyd's own
notice-level chatter goes the same way.

Most of that chatter was a real bug: nothing pinged the browser half of the
terminal's websocket, so on an idle terminal no bytes crossed it and the
proxy in front — ingress, or Nabu Casa remote — closed it as idle after a
minute or two. ttyd killed the session's process, the client reconnected, and
it repeated for as long as the tab was open. Both halves are pinged now, so a
terminal left open stays connected.

## 1.16.0

### Your conversations, in a rail

On a screen wide enough for it (1100px and up), the chat tab grows a column
of its own listing every conversation in `/config` — whichever face made it —
with **＋** to start a new one and the current one marked rather than hidden.
Picking one resumes it, exactly as the ⋯ menu already did.

Below that width nothing changes: 248px of conversations is most of a phone,
so the rail isn't rendered and **⋯ → Conversations** is still the way in.
Nothing is reachable only from a screen you don't have.

### Which model, and how full

Under the composer, quietly: the model that is actually answering, and how
much of the context window the conversation is occupying — `42k / 200k
context · 21%`, turning amber past 80%.

The token figure is the CLI's own report of what it sent on the last turn,
and what it sent *is* the conversation so far, so it is a measurement rather
than an estimate. Cache reads count, because a cached prompt still occupies
the window; it is only cheaper. A model we have no published window for
reports its token count and no percentage, because a percentage of a guessed
denominator is worse than none.

### A new chat does not lose the old one

"Start a new chat? This one is cleared and Claude forgets its context" was
overstating it. Claude Code keeps the conversation, it stays in the list, and
you can reopen it — so the prompt now says what is actually true.

### Dismiss, next to Ignore

A finding can now be cleared off the list **without** teaching brAIn
anything. **Ignore** settles it: a line into memory, and the analyst is told
never to raise it again. **Dismiss** just deletes the row, so the next
analysis is free to find it again — which is what `forget` in the store has
always done, and it had no button.

The tooltips are shorter too. Ignore's ran to two clauses and a caveat about
wording, next to five other buttons nobody was going to stop and read.

### Fixed

- **The last line of an answer is no longer flush against the composer.**
  Scrolled fully down, the chat log left 8px, which reads as the message
  being cut off rather than as the end of it.
- **The iPhone home indicator no longer overlaps the chat.** The safe-area
  inset was on the composer, which stopped being the bottom-most element when
  the model line was added below it. It is on the container now, which is
  always last whether that line is showing or not.

## 1.15.0

### The full-screen terminal left the bar cut in half

Going full-screen and coming back gave you a sliver of a top bar — and it
stayed a sliver on every other tab, until a reload.

`.topbar`'s height *is* `--bar-h`, and the panel writes `--bar-h` from the
bar it just measured. That is stable at rest and wrong exactly once: the
immersive terminal sets it to `0`, so on the way back out the bar is visible
again but pinned to zero height by the panel's own inline value. It renders
clipped, the next measurement reads the clipped height, and that becomes the
new truth. Measured on a desktop viewport, the 56px bar came back as **1px**.

Measuring now clears the override first, so the bar is always measured
against the stylesheet's value for the current layout rather than against the
previous measurement — and a zero is never written, because the CSS class
already says zero and an inline one would outlive the class that justified
it.

### The findings buttons say what they do, in fewer words

*"Not a problem here"* became **Ignore**, and *"I've fixed it"* became
**I fixed it**. A row of four decisions is read at a glance or not at all,
and the sentences were being skipped. What each ending *teaches* brAIn is
still there, in the tooltip, which is where an explanation belongs. Ignore
also gets a glyph — every other button on the row had one, so the one
without read as the odd one out rather than as the quiet one.

### Answered is gone, because memory is the record

Settling a finding writes a plain fact into `memory.md` and deletes the row.
The **Answered** filter then listed those answers again, which put a pile of
dismissed cards next to a work list that is supposed to empty — and invited
you to treat it as the record when memory already is. It and **Everything**
are both gone; two chips remain, the work and what is waiting.

The settled ledger itself is untouched and still doing its job: it is the
dedup index that stops the analyst re-raising next week what you answered
today. It is simply not a view any more.

### Also

- **The counts we advertise are now tested** (`tests/test_documented_counts.py`).
  "36 native tools" and "65 registry-management services" are derived from
  `TOOL_IMPLEMENTATIONS` and the `PowerTool(...)` registrations, and every
  present-tense claim in the repo is checked against them. They had gone
  stale twice; the site said 56 for six releases after nine more shipped.
- **The docs screenshots are reproducible** (`tests/manual/demo_panel.py`).
  It boots the real panel against a seeded demo home with Claude stubbed
  out, so the pictures on bruhautomation.com stay the actual product.

## 1.14.1

### The guide opens with what brAIn is for

The Docs tab opened by describing what brAIn is made of. It now opens the
way the READMEs and bruhautomation.com do — *your house already has nerves,
now give it a brAIn* — followed by what it actually does: sees the whole
system and can change any of it, keeps a memory you can open and edit,
reachable as a conversation agent or a chat interface or native Claude Code,
and callable from your own automations so the house can ask for help before
you notice anything is wrong.

Five surfaces describe this add-on — two READMEs, `DOCS.md`, the Docs tab and
the website — and they had drifted apart. They now open with the same words.

Text only. No behaviour, no options, nothing to reconfigure.

## 1.14.0

### Switching to chat brought a fraction of the conversation

The measurement, on a real transcript: 1844 replay events, of which 1701
were tool calls and their results — **92%**. The window that carries a
conversation across is 400 events, and it was filled newest-first, so it
carried **3 of the 17 things the person had said** and 24 of 126 replies.

Switching faces showed you the last few minutes of tool chatter and almost
none of the conversation, which is exactly what "not all the messages come
over" looks like, because they hadn't.

The budget is now spent on the conversation first — every word either party
said, then the most recent tool calls with whatever is left. On that same
transcript it now carries **17 of 17 and 128 of 128**. A call and its result
are also kept or dropped together: half a pair renders as a spinner that
never stops, or as nothing at all while still costing a slot.

### The insight card gave its title away to its buttons

The card head was one row: icon, category, title, and **six** icon buttons.
The buttons don't shrink, so on a phone they took about 250px of a 390px
card and left the words 120px — which the category (which wraps) spent on
three lines while the title (which truncates) was cut to "Upstair…".
Backwards: the eyebrow is the part you can afford to lose.

- The title gets the row, and wraps to two lines instead of truncating.
- The category is one line, and it is the one that gives way.
- **⤢ Expand** stays on the card, because it is the only button that acts on
  what is on screen rather than on the card's definition. Regenerate, Edit,
  Give feedback, Add to dashboard and Delete moved into **⋯**, where each of
  them has its name and a line saying what it does — which a row of six
  unlabelled glyphs never had room for.

Measured across seven widths by `tests/manual/measure-cardhead.mjs`, which
fails on a truncated title, a category that wraps, an overflowing head, or
any target under 40px.

### Space back above the first card

- **Tag filters were four rows.** Sixteen chips wrapping is most of a phone
  screen spent on a filter, before the first card. They are one row that
  scrolls now, with **✦ All** pinned to the left so clearing a filter is
  always one press.
- **The ask hint was a four-line paragraph** teaching three features. It is
  one line naming the second verb; asking is what the placeholder already
  invites, and "＋ Make recurring" is a button on the card it applies to.
- **The top bar's ⟳ is gone.** It was an unlabelled circular arrow that read
  like a page reload and in fact queued a Claude run for **every card you
  have** — minutes of work and a real bite out of the usage the pill beside
  it was reporting. Cards run on their own schedule, and **⋯ → Regenerate**
  does one on demand.

### The docs tab could be zoomed and left that way

Not the docs — the search box. iOS Safari zooms the whole page in when you
focus a text control whose font is under 16px, and does **not** zoom back
out when you leave it; inside an ingress iframe that strands the panel at
some arbitrary scale with the bar off screen. The docs search box was
14.4px. So were most of the dialog inputs; the chat composer was 16px
because somebody had already hit this once and fixed it in one place.

Text controls are now 16px on touch devices, asked for once rather than per
control, so anything added later is covered by having been added. Pointer
devices keep the density they were designed at. Long paths in inline code
also wrap now instead of pushing the column sideways.

### The guide describes the buttons that exist

It still taught six icons on a card and a Refresh all in the bar.

## 1.13.0

### Findings end, instead of piling up

"I did it" beside "Not a problem" looked like two ways to make a card go
away, and both of them left it lying there under a filter forever. That is
two problems in one: you couldn't tell which button to press, and pressing
either one didn't actually finish anything.

A finding now **ends**, and ending it deletes the row. Every ending does the
same three things:

* the answer goes into `memory.md` as a plain fact about your home
* the wording is remembered, so the same problem is never reported at you
  twice
* the card is gone

The two buttons say what each one *teaches brAIn*, which is the only
difference that ever mattered:

* **✓ I've fixed it** — it was a real problem and it's sorted now
* **Not a problem here** — it was never a problem; this is normal in this
  house

An automated fix is the third ending, and it works differently on purpose:
the card **stays** and turns green with what brAIn changed and which files
it touched. It altered something in your house, and news you haven't read is
not settled. **✓ Got it** clears it once you have — no second memory line,
because the fix already wrote one when it made the change.

The **Dismissed** and **Fixed** filters are gone. In their place, **Answered**
is one line per ending — what it was, which answer you gave, when — with
**Let brAIn raise it again** if you change your mind. That press stops the
suppression and nothing more: nothing comes back on its own, the next
analysis is simply free to find it, and if it has genuinely stopped
happening, nothing does.

Dismissals you made before this release are folded into the same record at
startup, so nothing you had already waved off comes back.

### The terminal switch carries the conversation

Switching between Chat and Classic changed the renderer and left the
conversation behind, which made two faces of one Claude Code feel like two
rooms. Going one way there was a separate **Continue in the terminal**
button that did carry it — so the switch and the button did different things
and neither of them was obviously the one that moved you.

Now the switch is the only control, and it carries either direction:

* **To Classic** — the chat releases its session and the terminal opens
  already inside that conversation.
* **Back to Chat** — it picks up whatever the terminal was last doing,
  transcript and all.

That second half needs explaining, because the terminal's Claude is not ours
and has no API to ask. What it does leave behind is its transcript, which
Claude Code writes as it goes — so the most recently written conversation in
`/config` *is* what the terminal was last on, and that is what gets resumed.

One honest limit: only one Claude Code process can own a conversation at a
time, so this is a hand-off, not a mirror. The face you leave lets go and the
face you arrive in takes over with the full history. Your shell in the
terminal is never killed to make that happen — it is your shell — and
switching is refused mid-answer rather than throwing away an answer being
written.

### Three fixes for things that only show up on a phone

* **The floating buttons could vanish for good.** Raising the software
  keyboard hid them — including ⤢, the way back out of a folded bar — and
  they only returned when something happened to notice the keyboard had
  gone. On iOS, that something frequently never fired, and the terminal was
  left with no visible controls at all. They are never hidden now: the
  escape hatch may not be behind the state it escapes from.
* **The slash palette stopped filling in.** Typing past the end of the
  filtered list left the highlight pointing at a row that no longer existed,
  and Enter/Tab silently did nothing from then on. The highlight is clamped
  at the moment it's used.
* **Two scrollbars in one pane.** The page scrolled behind the terminal, and
  the memory editor scrolled inside its own already-scrolling box. The
  terminal tab locks the page behind it, and the editor is one scroller.

## 1.12.1

### Memory was never being consolidated at all

This is the actual reason memory stopped updating, and it is embarrassing.

The consolidator takes a lock so two passes can't rewrite `memory.md` at
once. It took it with `flock -w 600` — and `-w` is **util-linux's** flag.
This add-on runs on Alpine, whose `flock` is BusyBox's, and BusyBox accepts
only `-sxun`. Handed an option it doesn't know, BusyBox prints usage and
exits **1** — which is the exact status `flock` uses for *"the lock is
held"*.

So every consolidation pass, from the daily daemon and from **File into
memory now** alike, failed to take a lock that nobody held, decided another
pass must be running, and did nothing. For weeks. The inbox grew, the
document went stale, and the only trace was one line in the add-on log.

The guards added in 1.11.2 were real, but they sat behind a gate that never
opened.

Now: only the portable flags are used. Waiting is `flock -n` polled, and
whether flock can be used at all is **probed with the same flag the real
call uses** — so "flock works here" means the exact thing we're about to do
works here. If it genuinely can't lock, the pass runs anyway and says so,
because refusing forever is the worse failure. Real contention is still
reported as contention.

Any facts that piled up while this was broken are consolidated on the next
pass — nothing was lost, it was queued.

### ...and a wedged consolidator is now visible

The reason this hid for weeks is that nothing on any screen said anything:
the queue just sat there looking like a queue. The Memory tab now says so
when facts have been waiting appreciably longer than the daily pass — with
what to try, and where to look if that doesn't clear it.

It deliberately doesn't detect *this* bug. It detects the symptom every
cause of it shares: facts waiting, and no pass landing.

## 1.12.0

### The two terminals are now one terminal with two faces

Chat and Classic already ran the same Claude Code. What they did not do was
let you move a conversation between them, which made them two places rather
than two views.

**⟲ lists every conversation** in the project directory — started in the
chat, started in the terminal, it makes no difference — with its opening
line and when it was last touched. Pick one and it **replays into the chat
pane** and carries on. Not a blank box with a promise that Claude remembers:
the actual conversation, because Claude Code stores it in the same message
shapes it streams, so it renders through the same code as a live turn.

**Continue in the terminal** now opens the terminal *inside* the
conversation rather than handing you a command to paste. The chat releases
its session, leaves a handoff for the terminal's launcher, and — if the
terminal is already attached — opens it in a new tmux window there and then.
A terminal that has never been opened still comes up in the right
conversation, because the handoff is a file its launcher reads rather than
keystrokes typed at whatever happens to be in front. It expires after ten
minutes, so a restart tomorrow does not silently reopen today's chat.

### Less in the way

Two pieces of clutter that arrived with the features above.

**The chat had five buttons floating over your output.** Five translucent
squares stacked on top of the text you came to read is exactly what this
view exists to get away from. There are two now: **⤢**, which keeps its own
place because it is also the way back from a folded bar, and **⋯**, which
holds New chat, Conversations, Session details and the switch to the classic
terminal. Things you do occasionally, and decide about once.

**The top bar stopped saying the same thing twice.** "Usage budget reached"
was a chip sitting immediately beside a usage pill already reporting the
very number it was about — and on a phone the pair wrapped the bar onto a
third row to do it. The pill carries that state itself: its dot goes
warning-coloured, and pressing it says plainly that automatic insights are
paused, what the budget is, and when the window rolls over.

What is left beside the pill is the one thing a press can undo: **Auto
insights off**. In the ordinary case the bar is back to two rows on a phone
— status and actions, then the tabs.

### Findings you can argue with, and put off

A finding had three answers: fix it, I did it, or never mention this again.
Two things were missing, and both are things people actually want to say.

**💬 Discuss** hands the finding to the chat with everything it knows about
it — the detail, the suggested fix, the entity, the severity — and asks
Claude to look into it and say plainly whether it really is a problem *here*.
The prompt tells it explicitly not to change anything: "explain this to me"
and "go change my house" are different consents, and **Fix it** is still the
only button that gives the second.

So that button travels with the conversation. While you are discussing a
finding, a strip above the composer names it and keeps **Fix it**, **I did
it**, **Later** and **Not a problem** one press away — because agreeing to a
fix at the end of a conversation about it should not mean going back to the
other tab to find the card again. It survives a reload, since a conversation
is not over because the page reloaded.

**⏰ Remind me later** takes a finding off the list for an hour, until
tomorrow, next week or next month. It is deliberately *not* a status change:
dismissing is permanent and is fed back into every future analysis so the
same non-problem is never raised again, and using that for "not right now"
would quietly throw away a real problem you meant to come back to. The
finding stays exactly as open as it was — it just stops asking. It sits
under a **Later** filter while it waits, with the date it returns and a
"bring it back now", because something you cannot find has not come back.

*Also fixed on the way past:* any control other than a top-bar chip that
tried to open a popover had it closed again by the same press, because the
dismiss-on-outside-click listener only recognised the chips as legitimate
openers.

### The palette knows about `brain` and `ha`

Type **/** and you get Claude Code's commands. Type **brain** or **ha** and
you now get brAIn's own — `brain memory add`, `ha reload`, all of them, with
the same descriptions and argument hints the dispatchers print.

The list is parsed from `brain help` and `ha help` rather than written down
here, so a subcommand added to a dispatcher appears in the palette without
anything in the panel being touched. It gets out of the way once you start
typing arguments.

## 1.11.2

### Home memory cannot be erased by a consolidation any more

**This is the important one.** The consolidator asks Claude for the whole
updated `memory.md` and then checks the answer before writing it: not empty,
still has its `##` headings, still under the size cap. A document that came
back as *nothing but those headings* passed every one of those checks — it
is not empty, it has headings, and it is very much under the cap. So a pass
where the model rewrote instead of merging could replace a year of learned
facts with the blank template, and nothing would object.

Two guards now stand in front of that write:

- **Coming back with no content at all, over a document that had some, is
  refused outright** — at any size. There is no document small enough for
  that to be a real merge.
- **Losing most of the content in one pass is refused** while the document
  is comfortably under its cap. Consolidation adds: it merges the inbox in
  and dedupes, and it only sheds lines when the document is near the cap,
  which is the one case the guard steps aside for.

Either way the document is left exactly as it was and the inbox stays
pending, so the next pass tries again. A stale memory is recoverable; a
wiped one is not.

**And a failed write no longer eats the facts.** The script runs without
`set -e`, so if writing `memory.md` failed — a full disk, a permission
problem — execution fell straight through to the step that archives the
inbox. The document would be unchanged and the queue emptied: the one
combination where nothing anywhere says something went wrong. The write is
checked now, and a failure leaves both alone.

### The Memory tab says when it is filing

Consolidation runs daily, and early once the queue passes 20 facts. None of
that reached the panel — only passes started with the **File into memory
now** button did — so the queue could empty while you were looking at it
with nothing on screen accounting for where the facts went.

The tab now shows a running pass whoever started it, with a spinner and a
line saying whether it is yours or the schedule's. It reads the lock the
consolidator already takes, with a shared lock, so asking the question can
never be something a real pass waits on.

## 1.11.1

### The terminal now stands where the chat does

Claude Code files every conversation under
`~/.claude/projects/<the working directory>/`, and `claude --resume` only
lists the ones belonging to the directory you are standing in. The panel's
chat terminal runs in `/config`; the tmux session inherited whatever
directory the add-on's init happened to give it. When those differ, the two
faces of the same tab keep their conversations where the other one cannot
see them — which is why a chat conversation could not be resumed from the
terminal.

Every session the terminal starts is now pinned to `/config` explicitly. The
same directory is what makes `/config/CLAUDE.md` load and what makes
`/config/.claude/settings.local.json` the project settings the whole add-on
is documented as running under, so inheriting it by luck was never a good
idea either.

The chat's **ⓘ** button now shows the session id, the model, the project
directory and how you are being billed — with **Copy the command** and
**Continue in the terminal**. The second one releases the session first,
because while the panel holds a conversation open the terminal is being
asked to resume something still in use.

### No more price tag on a subscription

Every answer ended with something like `$0.012`. That figure is what those
tokens would have cost had you bought them from the API — on a Pro or Max
plan it is not a charge, and printing it after every message is a number
that looks like money and isn't.

The CLI tells us which case it is (`apiKeySource`), so the figure now
appears only when an API key is genuinely being billed per token. On a
subscription you get the duration and the turn count, which are the parts
that mean something.

### Slash commands

Claude Code advertises its own command list over the stream, and runs a
command when it arrives as an ordinary message. So the chat terminal now
has them: type **/** and the palette lists what *your* install actually has
— including anything in `/config/.claude/commands` — with descriptions and
argument hints. ↑/↓ to move, Enter or Tab to pick.

The list is never hardcoded, so a command you add appears without brAIn
being told about it. A few commands are REPL-only (`/help` among them) and
say so politely rather than failing.

## 1.11.0

### The terminal stops being a window inside a window

A terminal is a grid of fixed-width cells. On a phone that grid is about 40
columns wide, and a grid cannot reflow — so sentences broke mid-word, a
single tool call spent twenty lines saying what one line could say, and the
whole thing sat inside ttyd inside tmux inside an iframe.

The Terminal tab now has **two faces**, and a button on the tab switches
between them (⚙ Settings has the same control). Both run the same Claude
Code, on the same login, in the same `/config`, under the same permissions —
the difference is entirely how you see it.

**Chat** is the new default. Claude Code's own `stream-json` output rendered
as ordinary DOM:

- **Text reflows** to the screen it is on, because it is text and not a grid.
- **Code blocks keep their grid** — inside their own horizontal scroller, so
  a 200-column log line never makes the page slide sideways.
- **Tool calls fold into one line each** — `Read /config/automations.yaml`
  with a dot that goes green or red. Open one for the arguments and the full
  result; a failed one opens itself, because it is the reason the next thing
  Claude says will look strange.
- **Reasoning folds away** behind a "Thinking" line.
- **The composer is a real text box**, so dictation, autocorrect and
  selection behave — there is no hidden xterm helper element to fight with,
  and no iOS diff-fix needed because there is nothing to fix.
- **⏹ stops an answer** and **＋ starts a new chat**. Stopping asks the CLI
  politely first and kills it if it does not answer; either way the
  conversation survives, because Claude Code is what persisted it.
- The transcript survives a reload, a locked phone, and an add-on restart.

**Classic** is the terminal exactly as it was — ttyd over tmux — and is the
right answer for anything that draws its own screen: a TUI, `htop`, an
installer, or running shell commands yourself.

Nothing about what Claude may do changed. The chat session runs in `/config`
under the same `settings.local.json` permissions as the Assist listener, the
Automation listener and the Findings fixer, so there is still one answer to
"what may Claude do here" rather than two.

## 1.10.0

### The bar is one size now

Between roughly 960 and 1240 pixels the top bar had a third shape: one row,
tab labels deleted, tabs shrunk to bare glyphs. That is the width a laptop
with the Home Assistant sidebar open actually renders at — so the
compromise was the shape most people saw, and widening the window made the
tabs *grow*, which reads as a bug whatever the intent.

Gone. There are two shapes and no third: one labelled row at 1240px and up,
and the two-row bar below it, with all five tabs still named. The tabs stop
growing at 168px and centre themselves, so five equal shares of a wide
window isn't five oversized targets with a small glyph adrift in each.

### Every control in the bar does its own job

Three of them opened Settings, so a bar that reported three different things
answered all of them with the same dialog.

- **The usage pill opens its own numbers.** Press it and you get both
  windows with when each one resets, and what the budget actually gates.
  It's a press rather than a hover because the reset times used to live in a
  tooltip — a fact that exists and cannot be read on a phone, which is where
  that pill is most often the only thing worth reading.
- **"Auto insights off" is now the switch.** One press turns them back on
  and the chip goes away, because the thing it was reporting is no longer
  true. A usage budget that has been reached isn't a switch, so that one
  explains itself instead — what you've spent, what the budget is, and when
  the window rolls over.
- **⚙ is the one route to Settings.**

### The terminal gets the screen back on a phone

With the keyboard up, the terminal was getting about a third of the display:
Home Assistant's header, then brAIn's two rows, then the tab strip, then the
keys.

The bar now folds away while you're typing and comes back when you dismiss
the keyboard — the ttyd frame is the only thing in the stack that can see an
iOS keyboard from inside an iframe, and it already had to work that out for
its own toolbar, so it reports it rather than the panel guessing a second
time, worse. **⤢** over the terminal folds the bar away for good, and the
same button brings it back.

tmux also drops its status line below 90 columns. One row out of about
twenty, spent on the session name and the date.

### The documentation says what brAIn actually is

Rewritten around the whole capability rather than around three components:
brAIn administers Home Assistant — every entity, device, area, floor, label,
dashboard, helper, automation and add-on — and the docs now say so, with the
36 native tools, the 65 registry services and the shell all in one page. A
new **What brAIn can do** section opens the in-panel guide.

References to the two add-ons brAIn replaced are gone from the
documentation. They meant nothing to anyone arriving now.

## 1.9.0

### A top bar you can actually hit

The bar was a fixed 48px row at every width, and it stayed one row by deleting
text until it fit — tab labels first, then the words inside the status chips.
On a phone that left five unlabelled glyphs and a bare amber dot, with the only
explanation in a hover, on the one device that cannot hover.

It now has two shapes. On a desktop it is a single 56px row. On a phone the
tabs move to a full-width strip of their own with **each name under its icon**,
and every target — tab, button, status pill — is at least 44px. Nothing hides
its words to fit any more; what gives way is the row.

The measurement script behind it (`tests/manual/measure-topbar.mjs`) now fails
on a target under 44px as well as on an overflow, across all three bar states.

### The usage pill says which number is which

It read `19% · 100%`: two percentages, a dot between them, and nothing saying
that the first is your 5-hour session and the second is your week. It now reads
**Session 19% · Week 100%**, labelled in the bar itself.

The **amber dot beside it is gone** — that was the "auto insights off" /
"budget reached" chip with its words hidden, which is a warning that declines
to say what is wrong. It keeps its words at every width now.

Hovering the pill gives you **the reset times, and nothing else**. It used to
also recite both percentages you can already see, the budget threshold, and
"tap for settings" — four facts in a tooltip, three of them already on screen.

### The Memory tab stops repeating itself

**Already in memory — 23 discoveries** is gone. Once a discovery is filed it is
part of the memory document on the right, and that is where you read it, edit
it, or take it out. Listing it a second time underneath the queue meant a
drained queue never looked drained. Nothing was deleted: the dedup ledger still
holds every announced fact, so brAIn still can't tell you the same thing twice.

The instructions came down with it. Four explanatory paragraphs introduced
lists that were shorter than the paragraphs; what is left is two headings, two
lists and a button. The long version is still in the **Docs** tab.

### Power Tools: nothing is create-only any more

Nine new admin services, closing every gap where you could create something and
then never change or remove it:

- **`rename_label`** and **`update_label`** — a label was create-only. Its
  colour, the thing a label is mostly for, could not be changed after the fact.
- **`delete_device`** — devices could be renamed and disabled but never
  removed. `dry_run` previews the entities that go with it, and names the
  config entries that would recreate it, so a delete that won't stick is
  visible before you make it rather than after.
- **`delete_orphaned_devices`** — the device counterpart of the entity
  cleanup, dry-run by default, for devices whose integration is gone.
- **`delete_integration`** — removing a config entry, with its devices and
  entities. Disable was reversible and there was no delete at all.
- **`set_area_icon`**, **`update_floor`** — an area's icon and a floor's
  icon, level and aliases could be set at creation and never afterwards.
- **`rename_person`** — for the same reason as all the others.

`update_*` services write only the fields you actually name, so changing a
label's colour doesn't blank its description. That is now a test, along with
the rule these services came from: every registry object brAIn can create, it
can also rename and delete.

## 1.8.0

### It's brAIn

The name is spelled **brAIn** everywhere now — add-on, panel, integration,
sensors, CLI help, docs. The wordmark never needed changing: the gable already
doubles as the `A`, and the `A` and the `I` were already the one part drawn in
the accent colour. The letters were saying it before the text was.

The conversation agent, the system health sensor and the usage sensors read
"brAIn" in Home Assistant now. **Entity IDs are unchanged**, so nothing in your
automations, scripts or dashboards breaks.

### "File into memory now" actually empties the list

Pressing it filed the queue and then showed you the same list, unchanged, with
the same "2 things waiting" underneath. Two separate faults:

- **Filed discoveries never left the list.** The list was reading the dedup
  ledger — the record of what has already been announced, which by design
  keeps entries forever. It is now split: **Waiting to be filed** is only what
  is genuinely still queued, and everything already folded into the document
  moves into a collapsed *Already in memory* group below it. The ✕ still works
  in both, because it is the one-click way to make brAIn forget something.
  Nothing was deleted from the ledger, so the analyst still can't re-announce
  a fact you have seen.
- **A pass that filed nothing reported success.** The consolidator exits 0 in
  cases where it deliberately keeps the facts, and being skipped because
  another pass held the lock exited 0 too. The count is now read either side of
  the pass and the response says what actually moved — "the queue didn't move"
  and "another consolidation is already running" are now things the panel can
  tell you, instead of "Filed 2 things" over an unchanged list.

### One usage pill, both windows

The top bar's usage pill showed the 5-hour session and its reset time. It now
shows the **session and the week** — `19% session · 64% week` — because the
seven-day limit is the one that actually ends your week on a Claude plan. The
reset times moved into the hover, where a value that changes once per window
belongs; the numbers, which change all day, stay in the bar. The ⚙ dialog
states the week too.

### The "Claude · subscription" pill is gone

A green pill labelling a state that never changes, sitting in a bar where
space is the scarce thing. The auth chip now appears **only when there is
something to say** — verifying, failed, or not connected — which paid for the
second usage number twice over.

On a 320px screen the bar had been overflowing whenever the login failed;
nothing reported it, because the fit was only ever measured with a healthy
login. `tests/manual/measure-topbar.mjs` now measures three bar states at
every width, and the breakpoints moved to what it reports — five bands now
rather than four. Below 450px the weekly number steps aside, and below 410px
so does the whole pill if a trouble chip needs the room: a login that isn't
working outranks a reading you can check afterwards.

## 1.7.0

### Findings — memory you can act on

Memory tells you what is *true* of your home. A guess asks whether brAIn has
something *wrong*. Neither has anywhere to put the third thing: something that
is **broken**.

**Findings** is a new tab, and it is a work list. A battery that died. A sensor
that has read the same value for six days. A device stuck unavailable. An
automation whose trigger entity was renamed, so it can never fire again.
Insight runs and study sessions both file them, and brAIn reports a given
problem exactly **once** — the same problem in different words is recognised
and dropped.

Every finding has two ways out and no third:

- **✦ Fix it** sends Claude to make the change in your actual Home Assistant.
  It confirms the problem is still real, finds the cause rather than the
  symptom, makes the smallest change that resolves it, verifies the change
  took, and reports back with a list of exactly what it touched. It is bounded
  hard: one finding per run, never deletes anything it didn't create, never
  restarts Home Assistant, never touches secrets, and **nothing runs until you
  press it**. Anything it notices along the way becomes its own finding rather
  than an edit you didn't ask for.
- **Not a problem** dismisses it permanently, and the dismissal is fed back
  into every future analysis. If the garage freezer is *supposed* to sit at
  -30°C, one press ends that conversation for good instead of dismissing the
  same alert every week.

Anything needing hands — a battery, a re-pairing — is marked **needs you**
rather than offered a fix, because inventing a software substitute for a dead
battery is worse than saying so. **✓ I did it** closes those.

Fixed and dismissed findings don't vanish; the filter at the top of the tab is
how you check what brAIn changed in your house last week. Successful fixes are
written into memory too, so a later analysis doesn't rediscover a problem brAIn
resolved itself.

Under the hood the generation contract split in two: what a run *learned* about
the home (durable facts → memory) is now separate from what it *found* wrong
(→ this tab). They were one field, which is why nothing was ever actionable.

### The ask bar does both jobs, so the ＋ button is gone

Asking a question already made a card, and any card can become a recurring
insight with **＋ Make recurring**. A separate "New insight" dialog was a
second, harder path to somewhere you had already been taken — so it's gone from
the header.

The bar now has a second verb. Start a line with **"learn about…"** or
**"study…"** and brAIn runs a study session instead of drawing a card: it digs
through the registry, history and long-term statistics for that corner of the
house, and what it finds lands in Memory and Findings. That was previously
reachable only from the terminal, which meant nobody ran one. The placeholder
and the line under the bar teach both, because the bar is the only place either
is discoverable.

### Tags are yours to edit

Every card carries a few `#tags`, and the chips at the top of the dashboard
filter by them — `#batteries` surfaces every card that found a battery problem,
whatever category it came from. Which was useful right up until a run invented
a bad one, at which point your only option was to hope the next run didn't
repeat it.

Press ✎ on a card's tag row to drop a tag or add your own. What's stored is a
**diff, not a list**: your removals stick across regeneration, but a genuinely
new tag a later run discovers still appears. Storing the final list would have
frozen the card's tags forever.

### File into memory now

The consolidator runs daily, and early once more than 20 things are waiting.
That's the right cadence for a background job and the wrong one for someone who
has just taught brAIn something and wants to see it land. The Memory tab now
has a **⇪ File into memory now** button that runs the same pass immediately —
same script, same safety checks, and it says how much is waiting before you
press it.

### Removed: the removed-cards graveyard

⚙ Settings kept a list of built-in cards you had deleted, offering them back.
That belongs to a version of brAIn that shipped nine cards to every house. This
one studies your home and proposes cards *for that home*, so the way to get a
card back is to ask for it again and have brAIn build it for the house it now
knows — not to resurrect a generic one. ✕ now means the same thing for every
card: gone.

### The header carries the real wordmark

The bar drew the gable alone beside the word "brAIn" set as live text, because
the full lockup has a 132px minimum width and the bar has room for about 52px.
It now draws the actual wordmark — `BR`, the gable that *is* the `A`, `IN` —
as one piece of art, in three brand roles so a single file works in both
themes: the `B`, `R` and `N` follow the theme's ink, the roof stays azure, and
the `AI` and the signal motif always match each other.

A fifth tab and a second tab badge cost real width, so every breakpoint in the
bar moved outward and a fourth was added. The bar still holds one 48px row with
no overflow at every width from 320 to 1440 — verified by rendering it, not by
guessing.

## 1.6.0

### A new mark

brAIn's logo is now a **descendant of the BRUH Automation logo rather than a
cousin of it**. The `BR` ligature, the gable and the signal motif are lifted
unmodified from the parent mark; only the `A`, `I` and `N` are newly drawn, on
the parent's own ratios. The gable *is* the `A`.

The old mark was a neural mesh — a generic AI-brain glyph that could have
belonged to any product. It was also never really chosen: two directions
(mesh and a literal brain profile) sat in `branding/icons/` waiting for a
decision, and the mesh won by being first in the list.

What changed where:

- **The panel's top bar** draws the gable instead of the mesh. The full
  wordmark has a 132px minimum width and the bar has room for about 52px, so
  it uses the gable alone beside the word as live text — which is exactly the
  case the brand kit reserves it for.
- **The favicon** is the 512px app tile.
- **The add-on store icon and logo**, and the four
  home-assistant/brands assets, are re-rendered from the new SVGs.
- **The sidebar icon** is `mdi:home-analytics`. It was `mdi:head-snowflake`,
  picked to rhyme with a mesh that no longer exists. Home Assistant only takes
  MDI names here, so it can rhyme with the mark but never *be* it.
- **The wide lockups are 4:3, not 640×200.** The new mark is 496×342 — near
  enough square that the old banner shape either stranded it in empty plate or
  cropped it.

Every PNG in the repo is now generated by `branding/render.mjs` from the SVGs,
so the two can't drift. The retired mesh and solid-brain sources are deleted,
along with the BRUH Terminal and BRUH Insights icons and the never-submitted
`bruh_claude` brand assets — all art for things that no longer exist.

Nothing about behaviour changes.

## 1.5.1

### Fixed: the header wrapped onto a second row on a phone

The bar is meant to be one 48px row. On a phone it was two: the auth and usage
chips fell below it, outside the bar's own box, with the settings button
stranded next to them.

Two causes, both invisible on a desktop.

- **A rule left over from the old two-bar chrome still said `flex-wrap: wrap`.**
  It was written when wrapping was the intended behaviour ("the usage chips flow
  to a second row instead of clipping") and survived the 1.4.0 redesign that made
  the bar a fixed height. A fixed-height flex container doesn't grow to fit a
  second line — it just spills. The same dead rule also referenced `.brand`, a
  class the 1.4.0 markup no longer has.
- **One breakpoint could never have worked.** The full bar needs **995px**; the
  cut to icon-only tabs was at 780px, which left the 781–1023px band — tablets,
  and any half-width desktop window — overflowing by up to 212px, and still left
  775px of chip text on a 390px phone.

**The bar now sheds text in three measured steps**, each starting before the
previous layout runs out of room: the chip sentences go below 1024px (they cost
287px, more than all four tab labels), tab labels and the wordmark below 780px,
and a little more padding below 400px. Verified by rendering the bar at 24
widths from 320px to 1440px: one row, 48px, no overflow at every one.

What survives to the narrowest screen is what changes: all four tabs, the
coloured status dot, and the usage percentage. What goes is what doesn't —
"Claude · subscription", "used · resets 8:00 AM", and a wordmark that duplicates
the panel title Home Assistant already draws directly above it. Every collapsed
chip keeps its full sentence in `title` and `aria-label`.

Nothing in the bar may shrink any more, either. A shrinking chip compresses its
own text and reads as a rendering glitch rather than as "too narrow" — it fails
silently, and invisibly to a test.

## 1.5.0

### No default cards — it learns your home first

brAIn used to ship nine cards (Overview, Energy, Climate, Lighting, Security, Presence,
Media, Device Health, Automations), all enabled from the moment you installed it. They
generated before brAIn knew anything about the house, so they said generic things about a
home it had never looked at — and cost tokens doing it, on every schedule, forever.

**A fresh install now has no cards at all.** The first run studies the home — naming,
occupancy, energy, climate, device reliability — and only then proposes cards grounded in
what it actually found, each with a one-line reason citing the evidence. You pick which to
keep. Nothing generates, and the scheduler stays idle, until you do.

**There is no canned fallback.** If the home is too sparse to learn from, brAIn says what's
missing and stops. Generic cards about a house it can't read would be noise on every run,
and would teach you to ignore the dashboard.

The flow is resumable — close the panel mid-study and come back — and re-running it never
re-studies a topic it already covered, because a study session is expensive.

## 1.4.1

### Fixed

- **Answering a guess from an insight card never settled it.** When hypotheses replaced
  open questions in 1.3.0, the Memory tab was updated but the card renderer and its
  endpoints were not. Cards still showed a free-text "Answer" box — asking for an essay
  where the answer is yes or no — and the handler wrote to the old question ledger instead
  of the queue. The card looked answered while the guess stayed **open in Memory until it
  expired a fortnight later**. Cards now show the same two-tap ✓/✗, and settle the queue
  by resolving the claim's text (a card carries the text, not the id).
- **Removed the "Answered questions" section from Memory.** It belonged to the model this
  release replaced, rendered `Q: … A: …` — exactly the format removed from memory — and
  nothing populated it any more.

## 1.4.0

### Fixed: confirming a guess settled the wrong one

Clicking ✓ on the second or third pending guess settled the **first** one. Hypotheses used
the current epoch second as their id, and a study session proposes several claims inside
the same second — so they collided, and settling matched whichever came first in the file.
Ids are now unique per entry. (`knowledge_store` had guarded against exactly this; the
hypothesis queue didn't inherit it.)

### A single, compact bar

The chrome was two stacked bars plus a row of labelled buttons — roughly 110px of fixed
furniture above every view, which on the **terminal**, where each pixel is a line of
output, cost real content. It is now **one 48px bar** carrying the mark, the tabs, status
and actions.

- **Monochrome line icons**, inline SVG inheriting `currentColor`, so they follow tab state
  rather than competing with it. Azure is the only colour in the chrome and it marks only
  what is active.
- Toolbar actions are **icon-only** — the labels were noise beside four tabs.
- On narrow screens the tab labels drop and the icons stay, so all four still fit.
- **The Memory tab shows a count** when guesses are waiting. A guess nobody sees is a guess
  that expires unanswered.

## 1.3.0

### Guesses instead of questions

Insight runs no longer ask open-ended questions. They state what they **believe**, phrased
for a yes/no: *"The garage fridge is meant to run 24/7 — right?"* Two taps in the Memory
tab settle it. **Yes** files it as a plain memory line; **No** records a dead end that is
never revisited.

The cap is enforced in code, not just asked for in the prompt — a model that ignores the
budget still cannot grow the queue. Three open at once, 14-day expiry, and a claim already
proposed is never proposed again in any wording.

### Learning you can see from outside the panel

- **Logbook events.** Every new fact fires `brain_learned`, so *"brAIn learned: the hallway
  sensor drops offline around 2am"* appears in your home's timeline next to lights and doors.
- **`sensor.brain_facts_learned`** and **`sensor.brain_last_learned`**.
- **`binary_sensor.brain_waiting_on_you`** — on when a guess needs an answer, with the text
  in `pending`. This exists to be automated: a guess sitting in a panel nobody has open
  expires unanswered, but pushed to a phone it costs one tap.

### Studying on demand

- **`brain.study`** service — with a topic, or without one to study whatever has gone
  stalest. Returns immediately; results arrive in memory, not in a response.
- **`/learn`** and **`/memory`** slash commands in the terminal, where you can watch a
  session work and correct it mid-flight.

### Turn limits were too tight, and failed badly

A turn cap does not degrade — it **truncates**. A run that hits one stops mid-thought and
produces nothing parseable, so the tokens are spent and the result is lost. That made a
tight cap the most expensive setting in the add-on.

- **Study sessions**: 14 turns → **60**, timeout 10 → **30 minutes**, and
  `study_max_turns: 0` now removes the cap entirely.
- **`brain ask`**: 8 → **30** turns.
- **Automation tasks**: 10 → **30** turns. Nobody is waiting on those.
- **Voice**: 5 → **8**. Deliberately still modest — latency *is* the product for voice, and
  the cached area map means most commands take one or two turns anyway.
- Hitting the limit is now reported as hitting the limit, rather than as unparseable
  output — blaming the model for a limit we imposed sends you looking in the wrong place.
- Study prompts now tell the model to land its result if it senses it is running short, so
  a long session degrades to partial instead of losing everything.

## 1.2.0

### A Docs tab

- **A built-in guide**, next to Memory: getting started, the three tabs, how memory
  works, the command line, undo, voice, cost control, and troubleshooting. Searchable,
  with the matched term highlighted in the page. The nav, the search index, and the body
  all come from one source, so navigation can't drift out of sync with the content.
- **Removed the Memory button from the header** — it duplicated the tab.

### Fixed

- **`brain doctor` reported the Assist worker pool as failing when it was healthy.**
  The probe was pinned to port 8099, which the panel took over when the two add-ons
  merged; the panel answered — with a 404 — so the check failed against a perfectly
  working pool. It now reads the port the pool publishes instead of assuming one.
- **`brain doctor` smoke-tested CLI names that no longer exist** (`ha-entity`,
  `ha-addon`, `ha-service`, `ha-yaml-check`), producing five warnings for tools that
  were fine. It now exercises the `ha` dispatcher.
- **The generated `/config/CLAUDE.md` still documented the retired hyphenated commands,
  including `ha-backup`, which no longer exists at all.** That file is how Claude learns
  its own tooling, so a stale entry is a command it will actually try to run. Rewritten
  for the two dispatchers, and a test now fails if a retired name reappears.

## 1.1.1

### Fixed

- **Signing in once is now enough.** Signing in through the panel still left the
  terminal asking for a login. Credential sharing was built when Terminal and
  Insights were separate add-ons and only ran one way: the terminal's
  `ha login` published a credential the panel read. Merged into one add-on the
  panel became the primary sign-in surface, so the arrow has to point both ways.
  A single resolver now hands whatever credential exists to the CLI — used by
  both the `claude-run` wrapper and interactive shells.

  If the CLI already holds its own OAuth login it is left strictly alone: it
  refreshes that credential itself, and injecting a token over the top would
  break the refresh.

## 1.1.0

### The panel is finally one product

- **Three tabs: Insights, Terminal, Memory.** The terminal is the same ttyd
  the add-on already ran, reverse-proxied through the panel, so it is a tab
  rather than a second sidebar entry. The frame only connects when you first
  open the tab — no shell session is started for someone who never does.
- **Memory is a tab, not a dialog.** The same pane, promoted out of the modal
  it was hidden in.

### Fixed

- **The panel still said "BRUH Insights" in its header, and drew the Insights
  bar-chart glyph.** The wordmark is split across HTML tags
  (`BRUH <span>Insights</span>`), so the rename never matched it. It now reads
  **brAIn** with the neural-mesh mark. A test now strips tags before checking,
  so this class of miss can't come back.
- **Several hints told you to go run a command in "the brAIn add-on" — from
  inside brAIn.** They were inherited from when Terminal and Insights were
  separate. They now point at the Terminal tab.
- **Retired CLI names in the UI.** `ha-share-login` and `ha-memory` no longer
  exist; the panel referenced both.
- **A new agent defaulted to the name "Claude Agent"** instead of "brAIn Agent".

### Branding

- Added `logo.png` / `logo@2x.png` for the home-assistant/brands submission.
  Until that PR merges, Home Assistant has no artwork for the `brain` domain
  and shows the raw domain beside the name — which is why a fresh install
  reads "brain brAIn". Nothing in this repo can change that; see
  `brands/README.md`.

## 1.0.1

### Changed

- **Renamed the files that were ours rather than Claude Code's**: `claude_client.py`
  is now `panel/engine.py`, and the session picker and auth helper are
  `brain-menu.sh` and `brain-auth-helper.sh`. `CLAUDE.md`, `CLAUDE_CONFIG_DIR`, the
  `claude` user, and the `claude-run` wrapper keep the name — they *are* Claude
  Code's own file, env var, user, and binary.

### Removed

- **BRUH Terminal and BRUH Insights are removed.** brAIn replaces both; their test
  suites now cover brAIn.

### Fixed

- **Fixed the panel's login failing with `su-exec: claude: No such file or directory`.**
  The CLI was looked up with the root user's `PATH` and then executed as the
  `claude` user. The binary lives at `/root/.local/bin/claude`, which is on neither
  user's `PATH`, so the lookup fell through to the bare name `claude` and su-exec
  couldn't find it. The panel now prefers the `claude-run` wrapper and otherwise
  resolves an absolute path.

## 1.0.0

First release. brAIn replaces **BRUH Terminal** and **BRUH Insights**, which are now
deprecated. It is a clean install — there is no migration from either add-on.

### One add-on, one brain

- **The terminal and the insights dashboard now share a process.** They were two
  containers, which meant authenticating Claude twice, two Claude clients, two settings
  stores, and two writers racing on one memory file. Now it's one of each.
- **One ingress panel** serves everything. The panel owns port 8099 and
  reverse-proxies `/terminal/` through to ttyd (HTTP + WebSocket), so the terminal is a
  tab rather than a second sidebar entry. Port 7681 is still published for direct
  access. `enable_terminal` / `enable_insights` turn either face off.
- **The assist worker pool moved to port 8098**, since 8099 now belongs to the panel.
  Nothing hardcodes it — the integration reads the port from the endpoint file the pool
  publishes.

### Renamed

- Integration domain is **`brain`**: services are `brain.send_prompt`,
  `brain.run_task`, and the rest, including all 56 Power Tools.
- Shared state moved from `/config/.bruh_claude/` to **`/config/.brain/`**.
- Environment variables use the `BRAIN_` prefix.
- The conversation agent appears as **brAIn** in Settings → Voice Assistants.
- `assist_learning` is now just **`learning`** — it governs everything brAIn learns,
  not only the voice channel.

### The CLI is two commands

Fourteen `ha-*` scripts collapse into two dispatchers, split by what they act on:

- **`brain`** — its own faculties: `brain memory`, `brain learn`, `brain ask`,
  `brain undo`, `brain doctor`
- **`ha`** — Home Assistant operations: `ha log`, `ha reload`, `ha entity`,
  `ha service`, `ha addon`, `ha notify`, `ha share`, `ha check`, `ha context`

`brain help` and `ha help` list everything. If a pre-existing `ha` command is ever
found on `PATH`, brAIn installs its own as `hass` instead rather than shadowing it.

### Git auto-backup is gone, replaced by something narrower

- **Removed** `auto_backup`, `backup_interval_minutes`, the 30-minute commit watcher,
  and the `.gitignore` management that came with them. Versioning the whole of
  `/config` inside `/config` duplicated what a real Home Assistant backup already does,
  and the repo it grew was then swept into those backups.
- **Added an edit journal instead.** A `PreToolUse` hook snapshots a file's prior
  contents before Claude writes to it, and **`brain undo`** lists those edits in plain
  English and restores one. It records only what Claude touched, lives under `/data`
  so it never pollutes the config directory, and prunes on `edit_journal_days`
  (default 14).
- Existing `/config/.git` directories are left strictly alone. brAIn no longer writes
  to them; delete yours if you don't want it.
- The `git` binary is still installed — it's useful in a terminal.
