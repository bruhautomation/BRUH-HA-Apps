# BRUH Boxes

BRUH Boxes keeps the projects around your house: what to do, when, how long it
should take and what it should cost. It opens in the sidebar as **Boxes**, for
everybody who signs in to Home Assistant.

## Set it up

1. Install the app and select **Start**.
2. Restart Home Assistant, so it loads the Boxes integration the app added.
3. Go to **Settings > Devices & services** and select **Add** on the BRUH Boxes tile
   under Discovered.

The page works before steps 2 and 3. They add the to-do list, calendar,
sensors, actions and cards.

## The list

Type a name and select **Add**. Say more in the same line and Boxes reads it:

> Paint the fence Saturday $40 3h #yard @garden

| Write | It becomes |
| --- | --- |
| `Saturday`, `tomorrow`, `next week`, `Jan 5`, `2027-01-05` | The due date |
| `$40` | The planned cost |
| `3h`, `30 min` | The planned hours |
| `#yard` | A label you have |
| `@garden`, `@sam` | A room, or a person |

What it read is shown under the line. Select one of those to keep it as words.
Select **Details** to fill in the rest first, or select a box later to open it.

The list starts with what is overdue, then today, the next 7 days, later months
and boxes with no date. **Finished** shows what is done, newest first. The
button beside the search groups by label, room or person instead, and sorts by
cost, hours, newest or name.

| Field | What it does |
| --- | --- |
| Label | One of your labels. It colors the ring you tick |
| Room | A Home Assistant area, or any words |
| Who | A person in Home Assistant, or any name |
| Due | The day. A box past it is Overdue |
| Repeat | Every so many days, weeks, months or years |
| Hours and cost, planned | Added up on every heading and in Totals |
| Hours and cost, actual | What it really took |
| Progress | 0 to 100% |
| Steps | A list to tick. The progress follows the ticks |
| Notes | Anything else. A web address becomes a link |

**Active.** A box with progress moves to Active, where it has a slider. Select
**⋯ > Start** on a box to put it there at 0%, and **⋯ > Set aside** to take it
back out. Its progress stays.

**Finished.** Tick a box, move its slider to 100%, or tick its last step. Clear
the tick under Finished to open it again.

**Repeating.** Finishing a repeating box makes the next one. It counts from the
due date and skips dates already past, or from the day you finished when you
choose that in the box.

**Moving.** Select **⋯** on a box for today, tomorrow, next week, next month or a
date you choose. Or drag it: onto another box to give it that box's date and
place, onto a heading, onto the bar at the bottom of the screen, or onto a day in
the calendar. On a phone, hold a box for a moment and then drag. With a keyboard,
Alt and an arrow key moves the box you are on. **Move all to today** is on the
Overdue heading.

**Several at once.** Select **Select**, choose the boxes, then move, start,
finish, label or delete them together, or give them a room or a person. With a
mouse, Shift selects everything in between. One Undo takes the whole change back.

**Undo.** The arrows at the top, Ctrl+Z and Ctrl+Y, and Undo on each message.
**⋯ > History** lists the last 40 changes and who made them. The last 200 can be
undone.

**Labels.** **⋯ > Labels** adds, renames, colors, orders and deletes labels.
Deleting a label keeps its boxes.

**View only.** **⋯ > View only on this device** hides everything that changes a
box, for a wall tablet. It guards against stray taps. It is not a lock.

**Keys.** `n` adds a box, `/` searches, and `1`, `2` and `3` open List, Calendar
and Totals.

## Import and export

**⋯ > Import a file** takes a Boxes export, or any CSV or JSON list whose first
row names its columns. It knows `name`, `due`, `label`, `room`, `person`,
`cost`, `hours`, `done`, `notes` and their usual other names. Columns may be
separated by commas, semicolons or tabs, and an amount may be `$1,200` or
`1.200,50 €`. A row is finished when `done` says yes, when it has a finish
date or when it is at 100%, unless `done` says no. You see what is in the file,
and what could not be read, before anything changes, and Undo takes the whole
import back.

An export from Boxes has an `id` for each box, so importing it again replaces
those boxes and adds none twice. A list without an `id` column is added again
each time.

**⋯ > Export** gives JSON, which holds everything, or CSV for a spreadsheet.

## In Home Assistant

| Entity | What it is |
| --- | --- |
| `todo.boxes` | Every open box and the 20 finished last |
| `calendar.boxes` | Open boxes on their due dates. A new event becomes a box, with its repeat. Changing or deleting an event does the same to its box |
| `sensor.boxes_open` | Open boxes |
| `sensor.boxes_active` | Active boxes |
| `sensor.boxes_due_today` | Due today |
| `sensor.boxes_overdue` | Past due |
| `sensor.boxes_finished_this_month` | Finished this month |
| `sensor.boxes_hours_to_go` | Planned hours left, less progress so far |
| `sensor.boxes_cost_to_go` | Planned cost of every open box |

The first five sensors list their boxes in the `items` attribute. Open leaves out
the active ones, which are on Active. Finished this month is newest first, with
the finish date of each box that has one. A list holds the first 30 boxes and
the first 30 of each label. When there are more, `items_shown` and `items_total`
say how many it holds and how many there are, and `get_boxes` reads the rest.
`totals` on Open is the planned hours and cost of every open box, the active
ones included, and `label_totals` is the same for each label.

Finished boxes cannot be deleted from the to-do list, so **Clear completed
items** does not erase your record. Open the box in Boxes to delete it.

**A morning reminder.** Go to **Settings > Devices & services > BRUH Boxes** and
select the gear. Turn on **Send a reminder**, choose a time and the phones. It
names what is due today and what is overdue. A day with neither sends nothing.

**Actions**: `boxes.add_box`, `update_box`, `complete_box`, `reopen_box`,
`set_progress`, `check_step`, `set_active`, `delete_box`, `undo`, `get_boxes`
and `refresh`. `box` is a name, part of one, or an id. When two boxes match, the
action fails and names them. `get_boxes` answers with the boxes and their hours
and cost added up. It lists 50 unless you set a `limit`, up to 500, and says so
when there are more.

**Events**: `boxes_added` and `boxes_finished`, each with the box and who did it.

```yaml
triggers:
  - trigger: event
    event_type: boxes_finished
actions:
  - action: notify.notify
    data:
      message: "{{ trigger.event.data.by }} finished {{ trigger.event.data.text }}"
```

**Cards**: **Boxes: active** and **Boxes: list** are in the dashboard's card
picker. With Morph, use `custom:morph-boxes-active` and
`custom:morph-boxes-list`.

Beside its title, **Boxes: list** says how many boxes are open, with their planned
hours and cost when there are any. When it shows only some of them it says how
many, such as `6 of 40 open`. The figures cover every open box, the active ones
included, or every open box with the card's label. A card with no title has none.

## With brAIn

Ask for boxes in your own words, typed or by voice: what is overdue, what the
yard still needs, *"add order gravel for Saturday"*. brAIn changes a box only
when you ask, and its changes are in History under its name. Its Boxes tool
deletes a box only when you type, never by voice.

## Options

| Option | Default | What it does |
| --- | --- | --- |
| Home Assistant integration | on | Adds the integration to Home Assistant |
| Morph cards | on | Copies the cards to Morph when Morph is there |
| Log level | info | How much the app logs |

## If something is wrong

| What you see | What to do |
| --- | --- |
| BRUH Boxes is not under Discovered | Check that the app is running and **Home Assistant integration** is on, then restart Home Assistant |
| The to-do list, calendar and sensors are unavailable | Start the app. If they stay that way, open **Settings > Devices & services > BRUH Boxes** and select **⋮ > Reload** |
| The app refused the token | Restart the app, then reload the integration |
| The cards are not in the card picker | Refresh the browser. In the phone app, close it and open it again |
| No morning reminder | A day with nothing due and nothing overdue sends none. Otherwise check that **Send a reminder** is on and your phone is still chosen |
| Undo says something else changed since | That button undoes only the change it is under. Use the arrow at the top, or **⋯ > History** |
| A repeating box did not come back | Its Repeat was Never when it was finished. Reopen it under Finished, set Repeat, and finish it again |

## Where the boxes are

In one SQLite database in the app's own storage. Home Assistant's backups
include it, and the app stops for a few seconds while a backup copies it.
Uninstalling the app deletes the database, so export first.
