# Changelog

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
