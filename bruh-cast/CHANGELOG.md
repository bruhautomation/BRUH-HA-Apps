# Changelog

## 0.4.5

### Fixed

- A page opened with **Show something** on an Echo Show could become its usual dashboard when Cast restarted, or when the device lost its connection for a while. It no longer does. The page stays up until its time is over or you change it, also after a restart. A dashboard you choose on the device is still kept. If an Echo Show already starts on the wrong page, choose the right one under **Settings**. (#3270)

## 0.4.4

### Changed

- No longer marked experimental in the app store.

## 0.4.3

### Added

- A way out of full screen. When a video or a card fills the whole screen, an **✕** in the top right corner closes it. (#3153)

### Fixed

- **Show something**, **Back to its dashboard** and the return after a time without a touch leave full screen first. Showing a page again also brings the screen back if somebody had tapped elsewhere, and loads nothing again if it is still there. (#3153)
- Home Assistant no longer logs an error each time Cast restarts or updates. The screens' entities are unavailable while it is away, and an error is logged after three minutes. Restart Home Assistant once to load this. (#3194)

## 0.4.2

### Fixed

- An Echo Show refused the room controls of 0.4.1 with *the manifest names no version*. They are 0.3.2 now.

## 0.4.1

### Fixed

- A key that turns lights off had its lamp lit while they were at 1%. Room controls on the device are 0.3.1.

## 0.4.0

### Added

- **Cameras on a room's controls**: one large picture and the others beside it. Tap one to make it large, tap that to fill the screen. A new picture comes about once a second, not video. A camera is there only when you add it under **Edit room › Also allowed**.
- **Thermostats**: what each is set to with **−** and **+**, and its mode.
- **A chart of the last 24 hours**, with room temperatures, when the heating ran, and the weather to come. Tap a name to draw or hide its line. The scale resizes to what is drawn, and a finger along it reads a time.
- **An alarm**: a key turns it on, and only a slide turns it off. Alarms that want a code cannot be added.
- **Tabs along the bottom**, with an icon or a live temperature, that change color when a door is unlocked or the alarm is on.
- **Pages under a page**, such as one for each lamp of a group, that open from the slider's name.
- **Color temperatures to tap**: **Candle**, **Warm**, **White** and **Daylight**, or your own.
- **Keys** with icons, keys that set several lights at once, a key that locks every door, and keys that count down before they do something and can be cancelled.
- **Parts that show only sometimes**, such as a red strip while a door is unlocked, and text over several lines with bold words.
- **Vesper's colors**: `look: vesper` is Morph's medium gray by day and dark from 10 PM to 6 AM. The header can have the date, and AM or PM.

### Changed

- A layout can have 16 pages. It was 6.
- Room controls on the device are 0.3.0. A device that still has an older version works. It draws the standard layout when yours uses something new. Update it on its setup page, under **System › Add-ons**.

## 0.3.2

### Fixed

- **Open instead of the dashboard** opened the dashboard after all when you swiped again within a minute of closing the room controls.

## 0.3.1

### Fixed

- **Open instead of the dashboard** also loaded the dashboard, unseen, behind the room controls. It no longer does.

## 0.3.0

### Added

- **A room's controls can look any way you want.** The layout is now a file in your Home Assistant, `/config/bruh_cast/<room>.yaml`: where each slider, dial, blind and key is, its size, colors and words, up to 6 pages, icons, and any sensor's value as text. Save it and the screens draw it about a second later. Nothing is installed again.
- **Controls of your own**, made from circles, boxes, arcs, lines, icons and text, that you tap, drag or turn.
- **Ask brAIn for it**: "make the fan dial bigger", "add a page for the TV", "start over with something minimal". It looks at a picture before it saves. Needs brAIn 5.11.0.
- **Layout**, beside **Edit room**, shows a picture of each page, takes back the last 30 changes, and has the file as text.
- **Also allowed**, in **Edit room**: things from another room, a lock, a switch or a script that a layout may use. A layout cannot give a screen anything else.
- The `bruh_cast.room_layout` action reads, tries, saves and undoes a layout.
- **Open instead of the dashboard**, in a room control's **Settings**: a swipe in from the left of the Show opens the room controls, where it opened the Show's dashboard. Off until you turn it on, and it needs the Show to be one of your Cast screens.

### Changed

- **No card on the Show's clock any more.** The room controls' card shows there only while they wait for something from you, such as their code. **Settings › Show a card on the clock** brings it back. This needs 0.2.0 on the device.
- Room controls on the device are 0.2.0. A device that still has 0.1.0 works and draws the standard layout. Update it on its setup page, under **System › Add-ons**.

### Fixed

- **Putting room controls on a Show failed in homes whose addresses are not private ones** (11.0.0.x, for one): TECHO5 refuses those over plain http. Cast now gives an address on your Home Assistant's private IPv6 address there. Restart Home Assistant once after the update for it to work.
- The steps now say where **Install your own add-on** is: under **System › Add-ons**.

## 0.2.0

### Added

- **Room controls for an Echo Show running TECHO5.** One room on one screen: a slider for each light, a dial for the fan or speaker, blinds you pull, a key for each scene, and one key that changes with the time of day. The Show draws it itself, so nothing is streamed and a slider moves with your finger whatever the network does. It clicks as you turn and slide. Set it up under **Room controls** on the Cast page. Tested on a simulated device, not yet on a real one.
- Cast finds a room's lights, fan, blinds and scenes by itself. **Edit room** changes what is there, its order and names. A lock or a switch is only there when you add it, and a garage door, gate or door never is.

## 0.1.7

### Changed

- The version number is in the header. Select it to read the changelog. It was at the bottom of the page before.

## 0.1.6

### Added

- Select the version number at the bottom of the page to read the changelog.

## 0.1.5

### Added

- **Cast can leave scrolling to the screen.** A TECHO5 device that can move a page itself is sent the rows of the page around what it shows, at full size, so the page goes with the finger and stays sharp. No released TECHO5 does this yet. Every other screen works as before.

### Fixed

- **Sliders and sideways swipes work on a tablet running TECHO5**, and on any screen where the page is zoomed. They often did nothing: Cast took a picture of the page just as the finger set off, and the browser misread which way it went.

## 0.1.4

### Changed

- **A page stays sharp while it scrolls.** Cast sent an Echo Show, a tablet and any large screen half-size pictures while a page moved. It now sends full-size ones, and goes back to half-size for a minute on a screen that takes longer than a twentieth of a second for each.

### Fixed

- A page on an Echo Show or a tablet could stop for up to 0.15 seconds at a time in the middle of a scroll. Cast thought the screen was behind when it was not.

## 0.1.3

### Fixed

- **Dashboards are the right size on a tablet running TECHO5.** A tablet has more pixels than an Echo Show, and Cast drew a page for a desktop of that size: small, with empty sides. A page is now laid out as wide as on an Echo Show 8 and drawn with all of the tablet's pixels. If you raised a tablet's **Zoom** to make up for it, set it back to 100%.
- brAIn's room bar opens with a tap on an Echo Show or a tablet running TECHO5, with brAIn 5.10.3.

## 0.1.2

### Changed

- **A page follows your finger.** Cast did every small movement of a finger one after another, so a page trailed a slow drag by up to two and a half seconds and then caught up. It now goes to where the finger is, about a tenth of a second behind it.
- **A flick carries on**, as it does on a phone. The page is told when the finger was where, so it knows how fast the flick was.
- A page that scrolls is drawn up to 60 times a second, up from about 25, with far less work for your machine. It is a little soft on an Echo Show while it moves and sharp when it stops.

### Fixed

- Pictures no longer pile up on a screen or a network slower than Cast. The next one waits until the screen has nearly caught up, and is then the newest.
- brAIn's room bar works on an Echo Show, with brAIn 5.10.1. It was at the edge of the screen, where the Show takes every swipe for its own drawer.

## 0.1.1

### Changed

- **Far less work for your Home Assistant machine.** Cast asks dashboards for less motion, because every step of an animation is a picture this machine has to draw. brAIn's dashboard kept more than one processor core busy with its small pulsing dots; now a still dashboard costs almost nothing. On a page that keeps moving anyway, small movement is drawn less often while nobody is touching the screen. A camera keeps its pace.
- Cast's browser no longer starts parts it does not use, which saves memory.

### Fixed

- When an Echo Show does not connect, Cast says to wake its screen first. One with its screen off did not connect until the screen came on.

## 0.1.0

### Added

- First release. Home Assistant dashboards on Echo Shows running TECHO5 and on any device with a browser, with touch and typing.
- Echo Shows are found through Home Assistant and connected with one button. A browser is let in with a six-digit code.
- Show a dashboard, a view or a web page on a screen, for good or for a while. Each screen has its own dashboard, zoom, theme and hidden header.
- The `bruh_cast` integration: a dashboard picker, a connected sensor and buttons for each screen, and actions for automations.
- With brAIn installed, ask it to show a dashboard on a screen, add a screen or look at what one shows.
