# Changelog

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
