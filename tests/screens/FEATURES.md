# What the panel does, how to reach it, and what proves it works

`walk.mjs` does the rows marked **walked** on every pull request, about eleven
seconds on a demo house with no Home Assistant and no Claude account:

```bash
node tests/screens/walk.mjs               # everything
node tests/screens/walk.mjs --only undo   # one job
node tests/screens/walk.mjs --shots DIR   # and a picture of every screen
```

It fails on a job that did not do its thing, a script error, a route that
answered 500, a screen that scrolls sideways or is empty, and a control past
the edge. Each screen is opened at 390px with touch and at 1200px.

When you add a feature, add its row. When it is something a person does most
days, add a job to `JOBS` in `walk.mjs` and mark it walked.

| Feature | How to get to it | What proves it works | |
|---|---|---|---|
| Answer a card | Insights › Needs you › the blue button | it leaves the list and arrives where it said (To Do) | walked |
| Undo | the toast after any answer | the card is back, and the to-do item is gone | walked |
| Answer a question | Needs you › Questions for you › Yes or No | still answered after a reload | walked |
| Sign in | Ask › Sign in to Claude (signed out), or ⚙ › Account › Sign in again | the link appears, and the code signs the house in | walked |
| Ask brAIn | Ask › type › Send | the answer appears in the chat | walked |
| Change a setting | ⚙ › any section › a switch | still changed after a reload | walked |
| Every settings section | ⚙ | each opens, on a laptop | walked |
| Find a fact | Memory › Knowledge › Search facts | the list narrows to it | walked |
| Every pane | the tabs | opens at both widths, no errors | walked |
| Snooze or ignore | Needs you › Snooze, Ignore | `api/cases` no longer lists it; History does | by hand |
| Fix it | Needs you › Go ahead | the plan is shown and nothing has changed until Apply | by hand: needs Claude |
| Undo a change brAIn made | Insights › History › Changes brAIn made › Undo | the file or state is what it was | by hand: needs a house |
| Restore something ignored | Insights › History › Restore | it is back on Needs you | by hand |
| Make a card | Insights › New insight | the card is drawn when the run ends | by hand: needs Claude |
| Put a card on a dashboard | a card › ⋯ › Share | the card is on the dashboard | by hand: needs a house |
| Teach a fact | Memory › type a fact › Add | it is listed under its room or device | by hand |
| Timeline | Memory › Timeline | what changed today, and what changed it | by hand: needs a house |
| House book | Memory › House book | each page names where a line came from | by hand: needs Claude |
| House pages | Memory › House book › a page | lines that cite nothing are dropped, your own line is kept | `walk.mjs` |
| Terminal | Ask › Options › Open the terminal | a shell answers | by hand: needs the app |
| Scheduled events | ⚙ › Scheduled events | a timed action is listed and Stop ends it | by hand: needs a house |
| Morph dashboard | the sidebar's Morph UI tab | the page draws, a card opens in place | by hand: needs a house |

## Gotchas

- The demo house is `tests/manual/demo_home.py`. A job that needs something to
  press needs that thing in the demo house.
- The chat is answered by `claude_standin.py`, always with the same line.
- The panel trusts only Home Assistant's ingress. The demo pretends to be it
  (`DEMO_AS_INGRESS`), so the walk cannot tell you whether a door is locked:
  `tests/test_ingress_guard.py` does that.
- The jobs share one house and run one after another. A job that cannot undo
  what it did must leave enough for the ones after it.
