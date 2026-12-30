# BRUH Task Manager

Task Manager for Home Assistant OS: what each app is using, and a way to
restart or stop what is running too hard. It opens in the sidebar as
**Task Manager**.

It works at two levels. **Level 1** is on from the moment you install it and
needs nothing from you. **Level 2** is off until you turn it on, and asks you
to change one security setting first. Read [Level 2](#level-2-every-process)
before you do.

## The top bar

Four figures for the whole machine: **CPU** (with the last few minutes as a
line), **Memory** (used of total), **Load** (the 1-minute load average beside
the number of CPUs), and how long the machine has been **Up**.

The line under them is **Swap**, the space the machine moves memory to when it
runs short, and whether anything needs doing about it. Open it to read why.
Full swap is not a problem on its own: it often holds memory that was put
aside once and has hardly been needed since. What counts is how much memory is
free and how fast memory is being read back from swap, both averaged over the
last five minutes:

- **Short of memory**: under 10% of memory is free, or at least 1 MB a second
  is being read back while less than half the memory is free. A banner says
  so on every tab and names the two apps that use the most memory. Stopping or
  restarting one of them helps.
- **Nothing needs doing**: anything else. When almost no swap is left (or the
  machine has none), it also says what to watch for: if memory fills up too,
  the system may close an app. It gives the level at which it changes to short
  of memory, and names the app using the most memory now, with its size.
- **Not known**: the first minute after the add-on starts, or when the
  machine does not say.

With [Level 2](#level-2-every-process) on, it also names the apps that hold the
most swap. Without it that cannot be seen.

## Level 1: every app

The **Apps** tab lists every app, Home Assistant, the Supervisor and the
Supervisor's plugins (DNS, audio and so on), busiest first. For each one:

- **CPU** — its share of the whole machine. 50% on a four-core machine is
  two cores' worth. The line under it is the last few minutes.
- **Memory**, and **network** and **disk** traffic per second.
- **Restart**, **Stop** and **Start**. Each asks first, and the question says
  what will happen: which Home Assistant integrations talk to the app (they
  will show as unavailable while it is down), whether its sidebar panel will
  stop opening, and whether it starts again when the machine restarts. Home Assistant and the
  Supervisor can be restarted but not stopped. BRUH Task Manager does not
  offer to stop itself.

Level 1 uses the Supervisor's own figures — the same ones behind Settings →
System → Hardware — and needs no special permission.

## Level 2: every process

Level 2 lists every process on the machine — Home Assistant's Python and the
ffmpeg it starts for a camera, each app's programs, the Supervisor, Docker,
the operating system's services — grouped by the app it belongs to.

### What it needs

1. Turn on **Show every process** on the Settings tab (or the *Level 2: show
   every process* option on the Configuration tab).
2. Turn **Protection mode off** on this add-on's **Info** page. Only you can
   do this; an add-on cannot change its own Protection mode.
3. **Restart** the add-on, because Protection mode only takes effect when the
   add-on starts.

The Settings tab ticks off each step as it is done, and says which one is
missing.

### What turning Protection mode off does

- It lets **this one add-on see every process** on the machine and its
  command line. Command lines occasionally contain a password somebody typed
  into a setting.
- It lets this add-on **send signals to processes in other apps**, which is
  how End process works.
- It does **not** let it read other apps' passwords or tokens: its security
  profile blocks reading another process's environment and memory, whatever
  Protection mode says.
- It does **not** open any network port, and changes nothing about your other
  apps.
- The add-on store rates this add-on's **security 5 of 8**. Asking for the
  machine's process list costs two points, whether Protection mode is on or
  off.

When you are finished, switch Level 2 off and turn Protection mode back on.
If Protection mode is off but Level 2 is switched off, the add-on reads
nothing and says so in its log and on the Settings tab.

### Reading the Processes tab

Each app is a group with its total CPU, memory and number of processes; open
one to see its processes, busiest first. **Memory** is resident memory (what
is in RAM now). Where the operating system lets the add-on read it, it is
*proportional* memory instead, which splits shared libraries fairly between
the processes using them; hover the figure to see which. Kernel threads are
hidden unless you tick **Kernel threads**.

A group called **Unknown container** is a container the add-on could not
match to an app. It is shown, but nothing in it can be ended.

## Ending a process

**Allow ending processes** is a second switch on the Settings tab, off by
default, and only available with Level 2 on. With it on, **End** appears on
processes that belong to an app.

- **End asks the process to stop** (SIGTERM), so it can save and exit cleanly.
- If it is still running five seconds later, **Force end** is offered
  (SIGKILL), which stops it immediately without letting it save anything.
- **Never offered** for Home Assistant, the Supervisor, Supervisor plugins,
  the operating system, the kernel, BRUH Task Manager itself, an unknown
  container, or the process that keeps an app running (its init or process
  supervisor). Each of those says why in words, and where there is a gentler
  answer — Restart on the Apps tab — it says that instead.
- Anything on your **Never end these** list is never offered either. One
  entry per line: a process name or an app's slug; wildcards work
  (`mosquitto`, `*_frigate`).

**Could ending a process break something?** Ending a helper process inside
an app (a worker, an ffmpeg stream, an editor's extension host) usually
leaves the app running; many restart the helper themselves. Ending an app's
main program usually stops the app, and the Supervisor restarts it if its
watchdog is on. That is why the add-on refuses the processes whose loss
would take down the machine, and why **Restart** on the Apps tab is the
better answer when you are not sure. Some apps' own security profiles refuse
signals from other apps; when that happens the add-on says so and points at
Restart.

Every process ended and every app restarted is written to the add-on's log.
So are the version and what it is watching when it starts, each runaway
episode as it starts and ends, and the Supervisor failing to list the apps
and recovering. A measurement on its own is not logged.

## Runaway apps

An app using at least the **threshold** share of the machine's CPU (default
80%) for at least the **time** (default 10 minutes) is marked as running away:
a banner on the panel, a mark on its row, and the **Runaway app** binary
sensor turns on. Every reading in that time has to be that high, and one below
starts the time again. So a short burst, like an update or a backup, does not
count, and neither does an app that works in bursts, even when its average is
high; the sensor's `not_counted` attribute names such an app and says so. A
reading the Supervisor could not take does not reset the clock.

Every figure is a share of the WHOLE machine, so on a machine with several
cores an app stuck in a loop on one core is a small share (12.5% on eight
cores) and would never reach the threshold. So an app that keeps one core
busy for the same time is marked as running away too. The reason says which
of the two it was, and how much of the machine the app used at its most. The
threshold still means what it says.
**Nothing is stopped automatically.** What to do is your decision, or an
automation's.

Every episode is kept for a week, also when the add-on or the machine restarts.
**Runaway apps** on the Settings tab says how often each app did it and which
was the last, and the sensor lists the newest ten with their start, end,
highest share of the machine and reason. One that was still going when the
add-on stopped is in the list and says so. An app counts once each time it is
marked as running away, which is each time the sensor turns on (two apps running
away at once count as two). Home Assistant restarting in the middle of one can
show the sensor turning on again; that is still one. The count goes back a week, or to
when the add-on began counting; with more than a hundred episodes in a week it
goes back to the oldest of the last hundred, and the date beside it says so.
An episode that began before that date can still be in the list, and then its
reason says that it is not in the count.

## Home Assistant integration

With **Home Assistant integration** on (the default), the add-on installs the
`bruh_task_manager` integration. Restart Home Assistant once after installing,
and it offers to set it up. The integration adds, on one *BRUH Task Manager* device:

| Entity | What it is |
|---|---|
| Machine CPU | The whole machine's CPU, %, not this add-on's own |
| Machine memory used | The whole machine's memory, % (used and total bytes as attributes) |
| Machine swap used | The whole machine's swap, %. 0% on a machine without swap. Its attributes say whether that matters: `swap_state` (`fine`, `full`, `short` of memory, `none` or `unknown`), `swap_says` in words (also as `verdict`), `needs_attention` (true when the machine is short of memory), `held_by` and `apps` (the apps holding the most swap, with Level 2 on), how many bytes a second are read back from swap and put aside there, and used and total bytes |
| Busiest app | The app using the most CPU, averaged over the last five minutes, held steady: another app takes its place only after its average leads clearly for a few minutes, and when no app averages 5% of the machine it reads *Nothing notably busy* (short spikes over 5% do not count). Its slug, average CPU and memory, and the top ten by the same average (not kept in history), as attributes; while the app named is not the top of that list, a `note` says who is higher and why the name has not changed yet. `checked_at` is when the reading shown was taken |
| Busiest app CPU | That app's CPU averaged over the same five minutes, % (while nothing is notably busy, the highest app's), with the app's name and `checked_at` as attributes. It is always from the same reading as Busiest app |
| Most memory | The app using the most memory, with its size in MB and its share of the machine's memory, and the top ten by memory (not kept in history), as attributes |
| Runaway app | On while an app is running away; the apps (with their slugs and why), the threshold, the time and the `rule` in words as attributes, and `not_counted`: any app whose average is over the limit but that is not running away, when it was last below the limit, and why it does not count. `last_episode` is the last app that ran away (peak, start, end), or `none_since` says since when none has. `recent_episodes` lists the newest ten of the last week (app, start, end, peak, reason; one still going has no end), `episodes_by_app` counts that whole week's for each app, one for each time the sensor turned on, `episodes_since` is when that count begins and `episodes_note` says what it leaves out (an episode in the list that began before then says so in its reason). `checked_at` is when the add-on last checked |

The names say whose figures they are: Machine CPU, Machine memory used and Machine swap used are the whole
machine's, the app sensors are about your other apps. A new install gets ids like
`sensor.bruh_task_manager_cpu`; an entity set up earlier keeps the id Home Assistant
gave it then (which can start with the device's area, if the device has one) until
you rename it, so your automations keep working.

The three app sensors and Machine swap used refresh their figures, lists and
words at least every five minutes, and sooner when they move clearly.

The measurements go unavailable if the add-on stops measuring. The three
app sensors read *unknown*, with a `reason` attribute, whenever not every
running app could be measured (the Supervisor did not answer, or an app has
just started): a ranking that leaves an app out could name the wrong one. **Runaway
app** goes *unknown* rather than off, with the reason as an attribute,
because "the add-on could not look" is not "nothing is running hot".
The sensors write a new reading to history at most once a minute, and only
when it moved by a point or more, the app it names changed or the five-minute
refresh is due, not every 15 seconds.

An automation that restarts a runaway app uses Home Assistant's own action:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.bruh_task_manager_runaway_app
    to: "on"
conditions:
  - condition: template
    value_template: >
      {% set app = (state_attr('binary_sensor.bruh_task_manager_runaway_app', 'apps') or [{}])[0] %}
      {{ (app.slug or '') not in ['', 'dns', 'audio', 'multicast', 'observer', 'cli'] }}
actions:
  - action: hassio.addon_restart
    data:
      addon: "{{ state_attr('binary_sensor.bruh_task_manager_runaway_app', 'apps')[0].slug }}"
```

`hassio.addon_restart` only restarts apps. The condition skips Home Assistant
and the Supervisor, which have no slug, and the Supervisor's plugins, whose
slug is the plugin's own name.

## Options

| Option | Default | Range | What it does |
|---|---|---|---|
| Home Assistant integration (`enable_ha_integration`) | on | | Install the companion integration and its sensors |
| Level 2: show every process (`process_view`) | off | | See [Level 2](#level-2-every-process) |
| Level 2: allow ending processes (`allow_ending_processes`) | off | | See [Ending a process](#ending-a-process) |
| Never end these (`protected_processes`) | empty | | Process names or app slugs never offered End. Wildcards work |
| Runaway threshold (% of CPU) (`runaway_cpu_percent`) | 80 | 10–100 | % of the machine's CPU |
| Runaway time (minutes) (`runaway_minutes`) | 10 | 1–240 | Minutes above the threshold, or with one core held busy |
| Measure every (seconds) (`sample_seconds`) | 5 | 2–60 | Seconds between measurements |
| Log level (`log_level`) | info | | The add-on's own logging. At `error` and `fatal` the log does not say what was ended or restarted |

Everything except the integration switch and the log level can also be
changed on the panel's Settings tab, and takes effect without a restart.
