# Help develop brAIn (the development loop)

brAIn includes an optional feature that turns the problems it finds on your
install into GitHub issues in a **private repository you own**. It exists to
speed up brAIn's development: the bugs that matter most are the ones that only
show up on real houses, and this is a way to collect them without anybody
having to notice, write up and paste a report.

**It is off by default, and nobody is expected to turn it on.** Nothing in this
feature runs, connects anywhere or sends anything until you switch it on. If you
never do, brAIn behaves exactly as if it were not there.

It is the **Development loop** switch in ⚙ › Features; the repository, token,
streams and limits are set in ⚙ › Developer once it is on. It is not the
**Learning loop** beside it: that one is brAIn improving itself on your house,
and files nothing anywhere. This is the only switch that sends reports about
your house to a repository.

## What it does

brAIn looks at itself on a schedule you set and files what it finds as
issues. Each kind of evidence is a **stream** with its own switch, its own
schedule and its own button to run it now. *Wrong* is what brAIn calls a card you
answered with **Ignore**:

| Stream | What it files | On by default | Costs |
|---|---|---|---|
| **Faults** | The fault list from ⚙ › Diagnostics: a service that stopped, a run that keeps failing. Something Home Assistant or Claude did not answer is filed only when brAIn asked again half an hour or more later and got no answer then either, and a Home Assistant restart that an update still needs is not filed | yes, hourly | nothing |
| **Scorecard** | How right each house check was on this release. One issue per release, rewritten in place | yes, daily | nothing |
| **Wrongs** | A check you have marked Wrong at least 3 times and at least half the time, with the reasons you typed | yes, daily | nothing |
| **Judgement** | Where brAIn's own looks were wrong about this house, from what you answered: a look that keeps raising what you mark Wrong, or passing over what turned out to matter. One issue per thing it is wrong about, with the look's own reasons and what you typed when you answered, for as long as the record stays lopsided | no, daily | nothing |
| **Unmet requests** | Things brAIn told you in the chat it could not do, once the same one has come up in two or more conversations | no | nothing |
| **House shape** | Counts only: how many lights, rooms and so on, and which features are on. Lets a UI audit match a real house | no | nothing |
| **Gaps** | Where brAIn falls short on this house, found by a read-only Claude run that reads the fault list, the scorecard and the reasons you typed when you marked a finding Wrong | no | one run |
| **Ideas** | Features this house would use, from a read-only Claude run | no | one run |
| **Design review** | What brAIn actually showed you (cards, findings as worded, what a look concluded), judged as a product: repeated, generic, developer-only or not worth reading. One Claude run reads the words; the Screens issue carries the pictures | no | one run |
| **Screens** | Pictures of brAIn's own panel (every tab, and a few sections of ⚙ with each release until all have been taken) and of every other BRUH add-on's: BRUH Garden, BRUH Bambu Studio, BRUH Print, BRight and BRUH Minecraft's panels, Morph's dashboard and the add-ons' Lovelace cards. They are drawn on your house's real data, except Ask, which shows an example conversation, and Boxes' cards, which show example boxes. They are taken on your box and redacted (see below), at a phone's width in light and dark and at a laptop's, with the layout faults a script can measure: a page that scrolls sideways, something off the edge, a control too small to tap, a field iOS zooms into, text cut off, controls on top of each other, separate buttons that touch, low contrast. One issue per add-on, rewritten in place by each release, with the pictures attached and labelled for that add-on. A pass that could not look (no browser, a capture that failed, brAIn stopped in the middle of it) is filed by **Faults** as *could not photograph*, and said under the stream in ⚙, until one succeeds. One cut short by an update, a changed option or a restart of the machine is only said in ⚙ | no; once for each new release (at most one capture every 6 hours) and weekly | nothing |
| **Morph** | Problems the Morph dashboard (brAIn's **Morph UI** tab) found in its own code: a card that failed to draw, sections that overlapped, a request brAIn could not carry out. Morph publishes them; this stream files them labelled `devloop:morph`, and the cloud half fixes them in `brain/morph/` and `brain/custom_components/brain/morph/`. Nothing is sent unless the Morph dashboard and the Development loop are both switched on in ⚙ › Features | yes, hourly | nothing |
| **Other BRUH add-ons** | BRUH Garden, BRUH Bambu Studio, BRUH Print, BRight, BRUH Minecraft, BRUH Cooking, BRUH Task Manager, BRUH Twinkly, BRUH Cast, Boxes, BRUH Photos, BRUH Browser and BRUH Books, read from outside through the Supervisor: an add-on stopped although set to start at boot, each distinct error in its log (with the lines around it), and what Home Assistant logged about its integration. Each report starts with the add-on's name and is labelled `devloop:<slug>`, which is where the cloud half fixes it, and is checked against that add-on's own version when it comes back fixed. An add-on may also publish its own faults to `/config/.bruh/devloop/<slug>.json` in Morph's row shape | yes, hourly | nothing |
| **Walkthrough** | brAIn using what it can reach the way a person does, one app at a time: its own screens (as a phone's sidebar shows them and at a laptop's width, light and dark), Morph's cards and rooms, and each other BRUH app you switch on under **Apps brAIn looks at**. It opens every screen through the same read-only capture as Screens, judges it as somebody living here would (clear, calm, in the assistant's own voice, or a monitoring console), and files what it finds for that app | no, daily | one run per app |
| **Liked** | What this household agreed with, thanked and kept, as counts: findings ended Done or moved to To Do by the rule or card that raised them, the assistant's check-ins answered Thanks or switched off by kind, suggestions accepted or declined by kind, fixes kept or undone, Morph changes carried out and things you said to keep, and how many conversations were opened from a finding. One issue per release, rewritten in place. It is the only stream that says what to protect: without it every report is a complaint, and every fix makes brAIn quieter | no, daily | nothing |
| **Canary** | How this house runs for the 24 hours after it installs a new release of brAIn or of another BRUH add-on: new faults, fixed reports that came back, house checks that got less right, and whether it did not finish starting or kept stopping by itself (a restart, an update and a power cut do not count). One issue per release, rewritten in place, so a release that broke something can be taken back | yes, hourly | nothing |
| **Corpus** | First looks that turned out wrong here (you marked the card Wrong, or something it passed over mattered after all), filed as test cases with what that look was shown. Files nothing unless **Save a copy of each insight card run** is on in ⚙ › Developer | no, daily | nothing |

**Apps brAIn looks at** (under the streams) is one switch per app for the
Walkthrough: brAIn and Morph are on, and BRUH Garden, BRUH Bambu Studio, BRUH
Print, BRight, BRUH Minecraft, BRUH Cooking, BRUH Task Manager, BRUH Twinkly,
BRUH Cast, Boxes, BRUH Photos, BRUH Browser and BRUH Books are off until you switch them on. A look
is one Claude run from the daily limit, so an app you do not use costs nothing. An app is looked at when its version
is one brAIn has not looked at, the app looked at longest ago first, and
what the day's limit does not cover is first the next day. **Look at …**
beside each app looks once, switch on or off, and says so when the day's
runs are spent. An app that is not installed cannot be switched on.
**Report everything without asking does not switch these on**: which apps
are worth a run is yours to say. The free streams about the other apps
(their faults, the canary, Screens pictures) are not changed by these
switches.

**What do you want to fix?** is the last: say it the way you would to a
person ("the settings page is too crowded", "the brief never mentions the
boiler") and press **Send**. One read-only Claude run works out what is
really wrong behind it, and files **one** issue (two if you named two
separate problems) with your words quoted, the real problem, and what
"fixed" looks like. An issue about a screen is labelled `devloop:ux`, which
tells the cloud half to look at that pane: in the house's own pictures from
the latest **Screens** issue, and on a test fixture before and after its
fix.

**From the chat.** Tell brAIn something is broken ("BRUH Garden's harvest page
won't load", "the label printer card is blank") and it looks with
`bruh_addon_status` and the add-on's log, does what can be done on the box
(restart it, fix its options or your own config), and, when the cause is in
the add-on's code, files it with `report_bug`: its diagnosis, the log lines
and your words, as one report in the same queue, under the same review
setting, caps and redaction. brAIn tells you it is filed only when it
has the issue's number; until then it says the report is kept and what it
waits for. The same problem reported twice in a day is not filed twice:
brAIn names the first issue, and what it learned since goes there as a
comment. brAIn never patches another add-on's code inside
its container: the next update would wipe it, and the fix would never reach
the repository. The fix comes back as an update, and the loop checks it held
against that add-on's own version.

When the problem is how something looks ("the BRUH Garden table runs off my
phone", "the print card is cramped"), brAIn **looks at it**:
`screenshot_panel` photographs any screen of brAIn or another BRUH add-on,
Morph's dashboard or a Lovelace card, at a phone's width or a laptop's, in
light or dark, redacted and guarded exactly as the Screens stream is, and
hands the picture to the chat with the layout faults measured beside it.
Nothing is kept or sent, so it works with the loop switched off; a report
it files from what it saw carries `ui: true`. The *What do you want to
fix?* run can use it too.

**Autopilot** (**Report everything without asking**, the switch at the top
of the section) is the one choice
for somebody handing brAIn's development to the loop: every stream on, on
its own schedule, nothing waiting for you to press Send, and at least 8
Claude runs a day. It leaves **Apps brAIn looks at** as you set it.
Switching it off puts back exactly the
switches you had. It changes what the HOUSE sends; what the cloud may
change is `.claude/devloop.json`'s.

A request you type into *What do you want to fix?* is never lost: if the
run that writes it up fails or answers nothing, your sentence is filed as
you typed it. It is never held back because an earlier report about the
same screen was declined, and the line under the box says which issue it
became and what the cloud said when it closed it.

Two daily limits, in ⚙ › Developer › Daily limits:

- **New issues a day** (default: no limit): every report that is ready goes
  out on the next pass, all of them. Set a number only if you want one;
  past it, new reports wait for the next day rather than being dropped.
  Screens and Canary issues do not count and do not wait.
  Leave the field empty for no limit.
- **Claude runs a day** (default 4): covers Gaps, Ideas, Design review, the
  Walkthrough (one run for each app it looks at) and *What do you want to
  fix?*.
  Scheduled runs also stop when automatic insights are paused or the usage
  budget is spent. Running one by its button skips the budget but still counts
  against this cap.

For each finding brAIn:

1. **Files one issue**, and keeps using that issue for as long as the finding
   exists. "3 of 12 runs failed" and "4 of 13 runs failed" are the same fault,
   and the number changes in the issue rather than creating a new one.
2. **Waits for you first.** With *Ask before sending each new report* on (the
   default), a new report sits in ⚙ until you press **Send** or **Delete**.
   **View** shows exactly the text that would be sent. **Delete** means that
   finding is never reported. The one exception is **Canary**, whose issue
   goes out without a press. It quotes a new fault only once that fault's own
   report has been released; until then it says that there is one and
   nothing about it. Switch the stream off if you want nothing to go out
   unasked. The list holds 60 reports. When all 60 are waiting to be sent, a
   new one is turned away, and ⚙ › Developer says how many were.
3. **After that, only says when.** For faults and wrongs, brAIn adds short
   comments that contain only dates and version numbers, and these are posted
   without asking:
   - *Not seen since …*: it stopped happening.
   - *Back again on brAIn x.y.z*: it returned. brAIn reopens a closed issue
     only on evidence: the problem went away and came back after the close,
     or has gone on for a day on a release installed after the close. An
     update on its own reopens nothing.
   - *Still happening on brAIn x.y.z*: an update came out and did not fix it.
     The issue's description is rewritten with what the house sees now.

   An issue closed as not brAIn's, a duplicate or declined gets no more
   comments at all; reopen it by hand if you disagree. When a new release's
   scorecard is filed, the previous one is closed with a pointer to it. A
   Morph report is dated by when Morph last saw it, not by when brAIn read
   it.

   - *Held: not seen since … on brAIn x.y.z (fixed in x.y.z)*: the fix
     is installed here and the problem stopped. This is the one line that
     says a fix worked.

   These comments are what tell anyone whether a fix actually worked on your
   house. A stream you switch off never claims anything stopped: it was not
   looking. And brAIn reads which release each fix shipped in off the
   comment it was closed with, so a problem still seen on a release OLDER
   than the fix is never reported as the fix failing: it waits. ⚙ says how
   many fixed reports are waiting for an update and to which release, and
   the Scorecard issue lists them, because a fix nobody has installed is
   otherwise indistinguishable from one that held.
4. **Asks you whether your own request was fixed.** A *What do you want to
   fix?* report (or an unmet request from the chat) has no fault that
   stops on its own, so once the release that fixed it is installed here,
   ONE question appears in **Insights › Needs you**: *brAIn x.y.z was meant to fix this. Is it
   fixed here?* Yes puts *The owner confirms this is fixed* on the issue;
   No sends what you type back with it and reopens it, so the next run
   looks again. Nothing is written to memory either way, it is asked once
   per fix, and it is never asked about a report a model wrote (a gap, an
   idea), which would be a quiz about somebody else's sentence.
5. **Says how much it matters.** Every new issue opens with a short
   **Impact** section: how often it was seen and over how many days, how
   many rows or runs it touched where brAIn knows, and what you did about it
   (marked Wrong, confirmed). When the day's cap holds reports back, the most
   impactful are sent first. An issue a Claude run wrote (Gaps, Ideas,
   Design review, *What do you want to fix?*) also says what "fixed" looks
   like (**Done when**) and the run's own estimate of how much it touches.
   A run whose answer could not be read files nothing, and is counted
   against its stream in the loop's status (`unreadable` in
   `/api/devloop`) rather than passing for a run that found nothing.
6. **Listens to the answer.** Whoever works through your reports closes each
   issue with a label: fixed, declined, not brAIn's, or a duplicate. Once an
   hour brAIn reads those back, using the same issue listing it already
   reads, and shows the tally beside each stream. A Gaps, Ideas, Design
   review, Walkthrough or Unmet report closed as declined, not brAIn's or a
   duplicate is not filed again for 90 days, even reworded. The first line
   of the comment it was closed with is kept beside the verdict, and the next Gaps, Ideas and Design review
   run is shown what was closed and why, so it learns from the reason and
   not only from the title. If 6 of a stream's last 8 closed reports were noise
   like that, the stream runs half as often (but at least once a
   fortnight), and ⚙ says so with an **Undo**. A fix
   is never counted as noise, and a fixed fault that comes back is still
   reported as *Back again*.

The same controls are in the terminal as `brain devloop status`,
`brain devloop run [stream]` and `brain devloop look "<what to fix>"`.

## What leaves your house, and what never does

**Sent**, inside the issue:

- the finding's description, and for a fault about a run, the journal
  rows behind it (when, which job, the error's own words) and the
  trouble lines of the add-on's own log (errors, tracebacks), with
  credentials and addresses taken out, so a fix can be aimed at a line
  rather than guessed at from a sentence;
- for **Judgement**, the look's own reasons and what you typed when you
  answered a card, aliased like everything else;
- your answer to *Is it fixed here?*, with what you typed if you said No;
- for **Unmet requests**, the sentence brAIn answered with when it could
  not do something, and how many times and in how many conversations it
  said it. What you typed is not sent;
- for **Liked**, numbers beside brAIn's own names for its rules, cards and
  kinds (`check:battery_low`, `arrival`, `automation`). No finding's text,
  nothing you typed, no person and no entity: a rule keyed on one device
  is counted under its family, and a check-in is counted by kind, never
  by who it was for;
- for the **Walkthrough**, what the Claude run wrote about the screens it
  opened, and which app it was looking at;
- for **Gaps**, **Ideas** and **Design review**, what the Claude run wrote;
  for *What do you want to fix?*, your words and what the run wrote;
- for the **Canary**, the release, how many new faults it brought and what
  those already released to the repository said, which fixed reports came
  back, which house checks got less right and by how much, and whether it
  kept restarting;
- for the **Corpus**, what one of brAIn's first looks was shown: the changes
  in the house it was judging, the lines of memory it was given about them,
  the cards open at the time and your earlier answers about the same things.
  It is the most detailed thing the loop can send, which is why it is off
  and also needs the copies switched on;
- brAIn's version and health verdict;
- an abridged diagnostics summary: versions, run counts by outcome, the last
  checks pass, and which background services are up;
- the Impact section's counts;
- for **Screens**, pictures of the panel, uploaded as files to the same
  private repository and shown in its issue.

**Taking a picture changes nothing.** The other add-ons' panels are opened
the way Home Assistant's own ingress opens them, at their address on the
add-ons' internal network, and while one is photographed every request
that is not a read is stopped in the browser and no WebSocket may open: a
tab is pressed, a label is never printed and a show never starts. The
issue lists what was held back, so a part that says it could not save or
connect is read as the guard and not as a bug. Morph and the Lovelace
cards live inside Home Assistant's own pages, which a browser here cannot
sign into, so brAIn draws them in a preview page of its own, handing them
your house's states through a proxy that answers reads only; a Lovelace
card Morph hosts is drawn as a labelled box there. A card that cannot be
drawn shows one sentence saying so.

**What a picture shows, and what is taken out first.** brAIn opens the
panels in a browser on your box (nothing outside the box and your
add-ons is loaded). Ask shows a made-up conversation, never one of yours.
Before each picture is taken brAIn rewrites every piece of text on the page,
in every frame it can reach and inside every card's own shadow DOM:

- anything containing one of your **calendar events** (an event's title,
  description or location, and the occasions brAIn read off the calendar)
  is blacked out whole;
- **addresses** are blacked out: street addresses, postcodes, email
  addresses, phone numbers, coordinates, and anything Home Assistant holds
  that reads as an address (a phone's geocoded location, for one). The name
  of every place except Home is blacked out where it stands, and the rest of
  the sentence stays;
- **what somebody typed into a box**, and what brAIn keeps about each person,
  is dotted or blacked out whole;
- **passwords, keys and tokens** are blacked out: password fields, anything
  credential-shaped, and any long run of letters and digits that looks like
  a key;
- names, rooms and entity ids get the same aliases as the issue text.

Whatever is not text cannot be read, so it is covered with a grey box
saying *kept out of the preview*: canvases, video, images that are not brAIn's own
icons, and any frame brAIn could not get into. If brAIn cannot read your
calendars and states first, it takes no pictures at all, and a screen whose
text could not be rewritten is left out. With *Ask before sending each new
report* on, **View** on the report shows the pictures exactly as they would
be uploaded.

**Replaced with aliases before sending:** every entity id, friendly name and
room name, everyone with a person in Home Assistant, and every name you list
under **Names to keep out** in ⚙ › Developer (a surname, a child, a
neighbour). `light.bedroom_lamp` becomes
`light.light_07`, *Master Bedroom* becomes *Room 3*, and so on.

- A person's name is replaced however it is written. A place or a device with
  an everyday name (*Work*, *Phone*) is replaced where it is the name, and
  "brAIn does not work on a phone" stays readable.
- Somebody who only has an account in Home Assistant, and no person, is not
  replaced by it: put their name on your list.
- The numbering is stable, so two issues about the same light can be matched
  up.
- The map from aliases back to real names, and your list of names, stay in
  `/data/devloop` on your box. They are never sent.
- File names (`server.py`) and service names (`light.turn_on`) are left as
  they are, because they say nothing about your home and a developer needs
  them.

**Never sent:**

- credentials of any kind: Claude, Home Assistant or GitHub tokens, and
  anything else brAIn recognises as one. It finds them by their shape and by
  the word in front of them, so read a report with **View** before you send
  it;
- `secrets.yaml`;
- camera images (a camera picture on a screen is covered);
- calendar events and addresses (blacked out of every picture);
- where people are;
- your memory document as a whole.

Even with aliases, a fault list describes the *shape* of a home. That is why
reports only go to a **private** repository, and brAIn refuses to send to a
public one.

## Turning it on

1. Create a **private** repository on GitHub, for example
   `you/brain-house-reports`.
2. Create a **fine-grained personal access token**: GitHub → Settings →
   Developer settings → Fine-grained tokens.
   - **Repository access:** *Only select repositories*, then just that one.
   - **Repository permissions:** **Issues: Read and write**. *Metadata:
     Read-only* is added automatically. If you switch **Screens** on, also
     **Contents: Read and write**, because the pictures are files in that
     repository (under `screens/`). Add nothing else.
   - **Expiration:** your choice. When the token lapses, brAIn shows the
     error in ⚙ and stops sending until you paste a new one.
3. In brAIn, switch on **Development loop** in ⚙ › **Features**. Then, in
   ⚙ › **Developer** under **Development loop**, enter `owner/repo` and the
   token, press **Save**, then **Recheck**.

Where the token is kept:

- It goes in `/data/secrets`, which Home Assistant backups leave out.
- The panel never shows it again; it only says that one is saved.
- It can do nothing but read and write issues (and, with Contents, files)
  in that one repository. It cannot reach brAIn's code or any other
  repository.

## Sharing a report with the brAIn project

Your reports stay in your repository. If one looks like a brAIn bug and you are
happy to share it, open an issue on
[bruhautomation/BRUH-HA-Apps](https://github.com/bruhautomation/BRUH-HA-Apps/issues)
and paste the parts you are comfortable with. You are never expected to share
anything; this feature is only here to make that easier if you want to.

## Going further: brAIn fixing itself

Your reports repository can be the input to a loop that needs nobody in it.
It also tells you how the other end is doing: ⚙ says when the cloud last
closed one of this house's reports, so a loop whose cloud half has stopped
running is a date going stale rather than a silence.
This repository ships the cloud half:

- `.claude/skills/fix-from-house/SKILL.md`: instructions for a scheduled
  [Claude Code routine](https://code.claude.com/docs/en/claude-code-on-the-web).
  Each run works until every open issue is closed: it reproduces each one,
  fixes them in a few pull requests grouped by area, and merges each when CI
  is green and an independent reviewer agrees. An issue it should not fix is
  closed with the reason. It also watches the house's *Back again* comments and reverts
  a fix that did not hold.
- `.claude/devloop.json`: names the reports repository, the manifests an
  automated pull request may change only the version line of, and the files
  that judge a fix.
- `devloop-guard`: a CI check that fails any `devloop/` pull request that
  changes more than the version in a manifest, or touches one of the files
  that judge it (the guard itself, the workflows, the instructions above and
  the tests in `tests/`). The fixer reads the failure and changes its fix;
  nothing waits for a person.

With the add-on's **Auto update** on in Home Assistant, a merged fix reaches
the house that reported it. The house's next *Not seen since* or *Back
again* says whether it worked. Running that loop against the public
repository means every fix ships to everybody who installed brAIn, so it is
for whoever maintains that repository. Anyone else should point it at a
fork.
