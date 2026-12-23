# Changelog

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
