# Changelog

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
