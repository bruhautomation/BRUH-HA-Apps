# Changelog

## 0.2.8

### Added

- The Boxes list card says beside its title how many boxes are open, with their planned hours and cost when there are any. When it shows only some of them it says so, such as "6 of 40 open". Restart Home Assistant once for the hours and cost. (#3227)
- The Open boxes sensor has the planned hours and cost of every open box in `totals`, and for each label in `label_totals`. (#3227)

## 0.2.7

### Changed

- No longer marked experimental in the app store.

## 0.2.6

### Changed

- The page says BRUH Boxes, with the version number beside it. Select it to read the changelog, which was in the ⋯ menu before.

## 0.2.5

### Added

- **What's new** in the ⋯ menu opens the changelog, with the version you have.

## 0.2.4

### Fixed

- On the Active boxes card, a line separates one box from the next, so each detail line clearly belongs to its own slider. (#2997)

## 0.2.3

### Fixed

- On a dark dashboard, the empty tick boxes on the Boxes card are clear outlines instead of solid blocks, and everything on the card stays inside it on a phone. (#2890)
- Progress sliders are taller to the touch on phones and tablets, on the dashboard card and in the app, so they are easier to grab. (#2891)

## 0.2.2

### Added

- The Finished this month sensor now lists the month's finished boxes, newest first, each with its finish date. (#2610)

### Fixed

- When a list of boxes is cut short, it now says so: how many are listed, how many there are, and how to get the rest. (#2611)
- Installing Boxes for the first time no longer puts an "integration not found" error in Home Assistant's log. The setup tile still appears after Home Assistant restarts. (#2797)

## 0.2.1

### Added

- **Change or delete a box from Home Assistant's calendar.** Open an event on the Boxes calendar to give its box another name, day, place or note, or to delete it. It could only be added there.

### Changed

- **`repeat_unit` works on its own in the actions.** `repeat_every` is 1 unless you give it, so `never` alone stops a repeat.

### Fixed

- **Save works for any number of hours.** A box with hours that were not a multiple of a quarter, such as the 0.33 h that "20 min" becomes, could not be saved at all: the button did nothing. The same happened after setting a repeat to 0 and then to Never.
- **The page no longer freezes after you drag a progress slider away and back.** Nothing was drawn again, tabs included, until another slider was moved or the page was reloaded. The progress card on a dashboard had the same fault.
- **The one-line add no longer takes ordinary words for months.** "Buy 2 marine batteries" became "Buy batteries", due March 2, and "Buy 5 novels" lost its last word to November. Only a month's real name counts now.
- **A year in the one-line add is read.** "Renew passport Jan 5 2028" was filed a year early with 2028 left in its name. A line with both a person and a room, such as "@sam @kitchen", now sets both in either order.
- **Finishing a box while it is open keeps what you typed.** Actual hours, cost and notes were thrown away if you ticked Finished, Start or Duplicate instead of Save. They are saved first now.
- **Search works with keyboards that compose words,** such as Japanese and Chinese, and the ones on Android phones. Each keystroke started the word again.
- **A card for one label shows that label in a long list.** With more than 30 open boxes it could say "Nothing to do." when there was.
- **Home Assistant finds Boxes again after you reinstall it from another repository.** Every Boxes entity stayed unavailable until you removed the integration and added it again.
- **An event you add to the calendar with a repeat becomes a box that repeats.** The repeat was dropped without a word. A repeat a box cannot keep, such as two weekdays, is now refused with the reason.
- **Ticking a leftover step on a finished box no longer reopens it.** It went back on the open list and lost the day it was finished.
- **An import reads amounts with a euro or pound sign and with a decimal comma.** `12,50` came in as 1,250 and `€40` as nothing. Amounts Boxes cannot read are now counted before you import.
- **A CSV with semicolons or tabs between its columns imports,** which is how Excel saves one in much of Europe. It was refused. Accented letters in a file from a Western European Excel come in right too.
- **An import reads dates with dots day first.** `5.1.2027` came in as May 1 unless another date in the file gave it away. Dates in a file with semicolons between its columns are read day first too.
- **An import knows which boxes are finished.** A finish date, 100%, or a column that says Done or Completed counted for nothing, so a list of past projects came in as open boxes. A Status column is read too.
- **A CSV exported from Boxes imports without stray apostrophes.** Notes that start with a dash came back with one in front.
- **A monthly box you move to another day stays on that day.** Moved from the 31st to the 30th, it came back on the 31st. A monthly box with no due date, finished on the 31st, drifted to the 28th for good.
- **An action can clear the actual hours or cost.** `hours_spent` and `cost_spent` refused an empty value.
- **One phone or integration that fails does not stop the morning reminder for the rest.** Some errors ended it for every one after.
- **Escape puts back a box you are dragging, and it stays put.** The next move of the mouse picked it up again.
- **Closing Details without adding keeps the line you typed.** It was emptied as soon as you opened Details.
- **Costs are in your currency from the start.** After a restart they could show in dollars, with no rooms or people to choose from, until something changed.
- **Undo in a message is one word on a phone.** A long box name squeezed the button until it broke in two.

### Security

- **A file you import cannot run script in Home Assistant.** The page wrote a box's id into its HTML unescaped, so a CSV or JSON somebody sent you could act as whoever opened Boxes next.

## 0.2.0

### Added

- **Add a box in one line.** "Paint the fence Saturday $40 3h #yard" sets the date, cost, hours and label. What was read is shown under the line, and selecting one keeps it as words.
- **Change several boxes at once.** Select them and move, start, finish, label or delete them together. One Undo takes it all back.
- **Who a box is for.** Choose a person in Home Assistant or type a name, then group the list and Totals by person.
- **A morning reminder.** The integration can send your phone what is due today and what is overdue. It is off until you turn it on, under the integration's gear.
- **A ⋯ menu on every box**: today, tomorrow, next week, next month, a date you choose, Start, Duplicate and Delete. The Overdue heading can move all of its boxes to today.
- **Sort** by cost, hours, newest or name, beside your own order.
- **Boxes with no date are beside the calendar.** Drag one onto a day to plan it.
- Web addresses in notes are links.
- Keys: `n` adds, `/` searches, `1` `2` `3` change the view.

### Changed

- **A new look**, light and dark. The list starts with Overdue, Today and the next 7 days. Finished boxes have their own view. On a phone the views are at the bottom, a box opens as a sheet, and holding a box drags it.
- The app's name in the store is BRUH Boxes. The sidebar still says Boxes, and nothing about your boxes or entities changes.
- A new logo.

### Fixed

- Closing a box with changes in it asks first. A stray click beside it used to throw the typing away.
- An error while a box is open is shown over it, not behind it.
- The calendar says when a search or label is hiding boxes.
- Undo stays available past the 40 changes History lists.
- Deleting a label you are filtering by no longer leaves the list empty.
- A number that is too large gets an error that says so.

## 0.1.1

### Fixed

- **A spreadsheet's own dates are read on import.** 1/7/2027 was left out without a word. A file with a date like 13/2/2027 in it is read day first. Dates that still cannot be read are counted before you select Import.

## 0.1.0

### Added

- The first release. Projects and to-dos with due dates, planned and actual hours and cost, labels, rooms, steps, notes, repeats and progress.
- A list grouped by month, label or room, with hours and cost added up on every heading, and drag and drop between them.
- A calendar, and totals by month, label and year.
- Undo and redo for every change, and a History that says who made it.
- Import from CSV or JSON, and export to both.
- The `boxes` integration: a to-do list, a calendar, seven sensors, eleven actions, two events and two dashboard cards, with versions of the cards for Morph.
- Tools for brAIn (5.5.185 or later) to read and change boxes, typed or by voice.
