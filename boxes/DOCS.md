# Boxes

Boxes keeps the projects around your house: what to do, when, how long it
should take and what it should cost. It opens in the sidebar as **Boxes**, for
everybody who signs in to Home Assistant.

## Set it up

1. Install the app and select **Start**.
2. Restart Home Assistant, so it loads the Boxes integration the app added.
3. Go to **Settings > Devices & services** and select **Add** on the Boxes tile
   under Discovered.

The page works before steps 2 and 3. They add the to-do list, calendar,
sensors, actions and cards.

## Boxes

Type a name and select **Add**. Select **Details** to fill in the rest first,
or select a box later to open it.

| Field | What it does |
| --- | --- |
| Label | One of your labels. It colors the box |
| Room | A Home Assistant area, or any words |
| Due | The day. A box past it is marked Overdue |
| Repeat | Every so many days, weeks, months or years |
| Hours and cost, planned | Added up on every heading and in Totals |
| Hours and cost, actual | What it really took |
| Progress | 0 to 100% |
| Steps | A list to tick. The progress follows the ticks |
| Notes | Anything else |

**Active.** A box with progress moves to Active at the top, where it has a
slider. Select **Start** to put one there at 0%, and **Set aside** to take it
back out. Its progress stays.

**Finished.** Tick a box, move its slider to 100%, or tick its last step.
**Show finished** brings finished boxes back into the list. Clear the tick to
open one again.

**Repeating.** Finishing a repeating box makes the next one. It counts from the
due date and skips dates already past, or from the day you finished when you
choose that in the box.

**Moving.** Drag a box onto another to give it that box's date and place, onto a
month's heading, or onto the bar at the bottom of the screen. On a phone, drag
by the dots. With a keyboard, Alt and an arrow key moves the box you are on.

**Undo.** The arrows at the top, Ctrl+Z and Ctrl+Y, and Undo on each message.
**⋯ > History** lists the last 40 changes and who made them. The last 200 can be
undone.

**Labels.** **⋯ > Labels** adds, renames, colors, orders and deletes labels.
Deleting a label keeps its boxes.

**View only.** **⋯ > View only on this device** hides everything that changes a
box, for a wall tablet. It guards against stray taps. It is not a lock.

## Import and export

**⋯ > Import a file** takes a Boxes export, or any CSV or JSON list whose first
row names its columns. It knows `name`, `due`, `label`, `room`, `cost`,
`hours`, `done`, `notes` and their usual other names. You see what is in the
file before anything changes, and Undo takes the whole import back. A box with
an id that is already here is replaced, so importing a file twice adds nothing.

**⋯ > Export** gives JSON, which holds everything, or CSV for a spreadsheet.

## In Home Assistant

| Entity | What it is |
| --- | --- |
| `todo.boxes` | Every open box and the 20 finished last |
| `calendar.boxes` | Open boxes on their due dates |
| `sensor.boxes_open` | Open boxes |
| `sensor.boxes_active` | Active boxes |
| `sensor.boxes_due_today` | Due today |
| `sensor.boxes_overdue` | Past due |
| `sensor.boxes_finished_this_month` | Finished this month |
| `sensor.boxes_hours_to_go` | Planned hours left, less progress so far |
| `sensor.boxes_cost_to_go` | Planned cost of every open box |

Finished boxes cannot be deleted from the to-do list, so **Clear completed
items** does not erase your record. Open the box in Boxes to delete it.

**Actions**: `boxes.add_box`, `update_box`, `complete_box`, `reopen_box`,
`set_progress`, `check_step`, `set_active`, `delete_box`, `undo`, `get_boxes`
and `refresh`. `box` is a name, part of one, or an id. When two boxes match, the
action fails and names them. `get_boxes` answers with the boxes and their hours
and cost added up.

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

## With brAIn

Ask for boxes in your own words, typed or by voice: what is overdue, what the
yard still needs, *"add order gravel for Saturday"*. brAIn changes a box only
when you ask, and its changes are in History under its name. Deleting a box is
typed, never spoken.

## Options

| Option | Default | What it does |
| --- | --- | --- |
| Home Assistant integration | on | Adds the integration to Home Assistant |
| Morph cards | on | Copies the cards to Morph when Morph is there |
| Log level | info | How much the app logs |

## Where the boxes are

In one SQLite database in the app's own storage. Home Assistant's backups
include it, and the app stops for a few seconds while a backup copies it.
Uninstalling the app deletes the database, so export first.
