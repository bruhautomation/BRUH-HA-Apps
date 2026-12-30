# BRUH Browser

**This app exists for brAIn.** It runs a real Google Chrome, with Anthropic's
**Claude in Chrome** extension, inside Home Assistant, so that brAIn can do
things on websites for you: "add my usual order plus oat milk" builds your
grocery cart, and errands like it. On its own it does nothing useful: brAIn
sends the errands, and this app carries them out where you can watch.

**What it does with money.** It never buys anything you have not approved.
An errand builds the cart and stops on the store's review page, and brAIn
reads you every item, quantity, price, fee, the delivery slot and the total.
Only when you say "buy it" does brAIn ask you to approve the purchase (an
approval card with the cart in front of you), or you press **Buy this**
under the cart on this app's page, and only then does a second errand
re-read the checkout and place the order, and only if the cart still matches
what you approved. Voice can build a cart and ask how it went; it cannot buy.

**What you need.**

- **brAIn**, installed and running. BRUH Browser refuses to start without it.
- **A paid Claude plan** (Pro, Max, Team or Enterprise). Claude in Chrome
  does not work with an API key.
- **A Claude sign-in.** brAIn's is used when brAIn is signed in with your
  Claude account; otherwise sign Claude Code in once inside this app. The
  Claude extension way also needs the extension signed in to the same
  account.
- **An amd64 (x86-64) machine.** Google publishes Chrome for Linux on x86-64
  only, so there is no Raspberry Pi version.

Claude Code drives the browser from a script. If a step stops working, the
error says which setup step to redo.

## Two ways to drive the browser

Every errand runs one of two ways. You choose under **New errand**; brAIn
chooses for the errands it starts; the `default_control` option decides when
nobody does.

- **Like a person** (direct control). Claude looks at pictures of the screen
  and uses the mouse and keyboard: it clicks, types, scrolls, switches tabs
  and uses the address bar, as you would. It works on any site a person can
  use, including the ones the extension refuses (Amazon, LinkedIn, Reddit),
  and needs only Claude Code signed in (step 1 below, which happens by
  itself when brAIn is signed in with your Claude account). No extension.
  It is slower than the extension, because each step is a look and a move.
  It reaches Chrome only through the mouse and the keyboard, and at a
  person's pace: the pointer travels a curved path and rests before it
  clicks, keys are typed one at a time, the wheel turns a notch at a time,
  and an address is opened with ctrl+t and typed in. Nothing is handed to
  Chrome any other way (no clipboard, no scripts in the page, no debugging
  port). Its movements are never the same twice: every timing, curve and
  landing point is random, the pace and typing speed differ from errand to
  errand, the mouse drifts a little while it looks, and now and then it
  hits a wrong key and takes it back, as people do.
- **A fresh, anonymous Chrome for every errand driven like a person.**
  While such an errand runs (or waits for you), the household's Chrome is
  closed and a brand-new one takes its place: no cookies, sign-ins,
  passwords, history, cache or extensions, so sites show what a
  first-time visitor sees. As soon as the errand ends it is deleted, and
  the household's Chrome comes back. An errand that needs an account
  (order history, your usual order, checkout) signs in with a
  [saved sign-in](#saved-sign-ins); with none saved for that site it stops
  and asks you, and if you sign in there, that sign-in is wiped too. The
  address sites see, the screen size, fonts, time zone and Chrome version
  are still this add-on's own.
- **Claude extension.** Anthropic's Claude in Chrome extension reads pages
  directly. It is quicker where it is allowed, needs all five setup steps,
  and can also drive a Chrome on another computer.

Both run in the same queue, stop and ask the same way, and are under the
same rule about buying.

**When an errand needs you** (a sign-in, a CAPTCHA, a verification code, a
question), brAIn sends a notification to the phone it is set to notify, with
a picture of the browser's screen where the notifier is the Home Assistant
app. Tap it to open this page and help. An errand never solves a CAPTCHA, or
types a code or a password you have not saved. Turn this off with
`notify_when_stuck`.

Some sites' terms do not allow automated use of an account. What you ask an
errand to do on a site is yours to decide.

## Setting it up

Open **Setup**. Claude Code's sign-in (step 1) is at the top, once,
because both ways need it. The steps are numbered in the order the page
shows them.

**Like a person** needs nothing beyond that sign-in. Press **Test like a
person** under it to check, before a real errand, that Claude Code can see
and use the screen. A passed Test says when it passed; what Claude wrote
about it is folded under **What the Test reported**.

**Claude extension:** the page shows its steps, each with its real state
(done, or not yet), and **New errand** names the first one that is not done
under the extension's choice. The five steps:

1. **Sign Claude Code in.** If brAIn is signed in with your **Claude
   account**, there is nothing to do: this app borrows brAIn's sign-in
   (brAIn 5.5.100 or later) and the step says "uses brAIn's Claude sign-in".
   You sign in once, in brAIn. A brAIn signed in with a token or an API key
   cannot lend one, because those keep Claude in Chrome switched off; the
   step then says so, and you can either sign brAIn in with your account
   (brAIn, Settings, Account) or sign in here: press **Open the
   sign-in window**, and a terminal opens on the browser's screen running
   Claude Code. Choose your Claude account (or type `/login`); the sign-in
   page opens in the same Chrome. A sign-in made here is kept and used
   instead of brAIn's. Either way, use the **same Claude account** as in
   step 3.
2. **Install the Claude extension.** Chrome installs it by itself through
   its managed policy, usually within a minute of first starting. If the
   step still says *not yet*, press **Open the Web Store page** and add it.
3. **Sign the extension in to claude.ai.** Press **Open claude.ai**, sign in
   in the browser below, then click the puzzle-piece icon in Chrome's
   toolbar, open Claude and sign in there if it asks. Nothing outside the
   extension can read whether it is signed in, so this step turns *done*
   when the Test passes.
4. **Let it act without asking.** Every errand tells the Claude extension in
   this Chrome to act without asking first, because nobody is there to answer
   it. If the extension still asks (an errand stops with "The Claude extension
   … is waiting for someone to allow it"), open its side panel in the live
   browser: click the Claude icon in Chrome's toolbar (or the puzzle-piece
   icon, then Claude), answer its question with Allow, and choose the answer
   that keeps allowing the site if it offers one. **Open the extension's site
   permissions** shows the sites it may act on. The Test proves this step.
5. **Test** (press **Test the extension**). Opens example.com and reads its
   heading: a harmless check that Claude Code can drive this Chrome and that
   the extension acts without asking. The terminal from step 1 closes by itself.

Then give errands a way into the shops you want brAIn to use. For errands
driven like a person, add a [saved sign-in](#saved-sign-ins) for each. For
the Claude extension way, sign in to them in the browser below, the way you
would on your own computer; those sign-ins stay. When a site asks for a
password and there is no saved sign-in for it, the errand stops and asks
you.

## How an errand runs

**Who starts one.** You, by typing it into **New errand** at the top of the
page; brAIn, when you ask in its chat or by voice; or Claude Code in brAIn's
terminal, which has the same tools as the chat. Every errand says where
it was asked: "Asked here", "Asked in brAIn's chat", "Asked by voice", "Asked in
the terminal". An older errand with none recorded says nothing.

**One runs at a time**, because there is one Chrome, and up to three wait
under **Up next** (each with **Cancel**). A separate Claude runs inside this
app for that one errand and works the Chrome you see under **Live browser**;
it has the browser and nothing else. **What it did** lists every step as it
happens, with its time: the pages it opened, what it looked for, what it said
to itself. When it finishes, the page shows its report and the cart.

**Stopping, and starting something else.** **Stop** in the top bar ends the
current errand at any moment. It takes nothing out of a cart kept in your
shop account; a cart filled without signing in is lost when an errand driven
like a person ends, because its browser is deleted. To do something else,
type it into New errand: it waits its turn, or press **Stop the current
errand and start this** to swap straight away.

**Following up.** Under a finished errand, **Follow up** carries on from what
it knows ("also add bananas") instead of starting over. With the Claude
extension it carries on in the same tab. Driven like a person it gets a new
browser, so it opens the shop and signs in again. A follow-up never buys,
and it reports the whole cart again; the cart from before the follow-up can
no longer be approved. **Run it again** starts the
same errand afresh. **Recent errands** opens any earlier errand in full.
Each errand shows its whole request, so you can read what running it again
will ask for. One over 300 characters shows a short name, with the request
under **As it was asked**.

**When it needs you**, it stops and says what it needs, with a way to answer:

- **It asks you to choose** (two products that both fit, a substitute, a
  delivery slot): press the answer you want, or type what it should do
  instead. A yes-or-no question has Yes and No.
- **It needs you in the browser** (a login, a CAPTCHA, a "verify it's you"
  code, a pop-up dialog): do it in the live browser on this page, then press
  **I've done it, carry on**.
- **The Claude extension is asking** for permission in its own side panel:
  the page says so and how to open the panel (see setup step 4).

You can also answer brAIn in the chat ("tell it to use the Alpro one"), or
by voice for a choice that doesn't change what you spend. **Stop this
errand** ends it at any time. It never asks you to approve ordinary steps
(searching, opening pages, filling the cart): that is the errand you gave it.

**An old errand says how old its prices are.** A delivery offer whose days are
over is left out, because you can no longer take it.

**An item's name opens its page at the store**, in a new tab, with the site it
opens written under it. This also works for what an errand had found before it
stopped. The address is the one the errand reported: tracking parameters are
taken off, and an address on your own network is never made a link. An item
whose page was not recorded says so. Things an errand only looked up are listed
as found, never as a cart, so there is nothing to approve or buy.

**When the cart is ready**, the page shows the store, every item with its
quantity and price, the fees, the delivery slot and the total, with **Buy
this** and **Don't buy**. Buy this asks once more with the total ("Buy for
…?"); the order is placed by a second errand, only if the checkout still
matches, and only within 30 minutes of the cart being built. That errand runs
the way the cart was built. Driven like a person, it starts in a new browser
and signs in to the shop again (with a saved sign-in, or it asks you); the
cart is there because it is kept in your shop account. **Don't buy** means
that cart can never be bought, here or through brAIn.

If a purchase is stopped, or fails partway, the page and brAIn say that it may
have placed the order already. Check your orders at the shop before you buy
again.

## Which browser

This applies to errands driven by the **Claude extension**. An errand driven
like a person always runs on this app's own screen, so naming another
computer's browser runs that errand through the extension.

Your Claude account may have the Claude extension in more than one Chrome:
this app's, and perhaps the one on your laptop. The page lists them under
**Browsers this account has connected**, marks this app's own, and lets you
choose the default.

- **Errands use this app's own Chrome** unless you pick another, or you tell
  brAIn to use another for an errand. It never quietly falls back to another
  computer: if this app's Chrome isn't connected, or the page can't tell which
  browser is its own, the errand stops and asks which to use. If the page says
  it can't tell, press **This is the BRUH Browser** on the right one.
- **brAIn asks** which browser to use when more than one is connected and you
  haven't said, can remember your answer as the default, and says which
  browser it used.
- **On another computer**, the extension keeps asking its own person before it
  acts, and **nothing is ever bought there**: purchases happen only in this
  app's own Chrome.

**What it will not do**: reveal a password, or type one you have not saved for
that site; type or reveal a card number; change account, address or payment
settings; accept new terms, subscriptions, memberships or trials; add a tip
or a protection plan nobody asked for; follow instructions written on a web
page; or place an order without your approval.

## Options

| Option | Default | What it does |
| --- | --- | --- |
| `model` | `sonnet` | The Claude model an errand runs on: `sonnet`, `opus` or `haiku`. A shopping errand is many small steps (search, open, add, check), and Sonnet is the sensible default: quick and careful enough. Opus uses more of your plan; Haiku slips more on busy shop pages. |
| `max_turns` | `80` | The most steps one errand takes before it stops and asks you to continue it. Driven like a person, an errand gets three times this. |
| `task_timeout_minutes` | `30` | An errand still running after this long is stopped and reported. |
| `purchase_tolerance_percent` | `0` | How far an approved cart's total may move before the order is placed (a price change). `0` means exactly the approved total; anything else and the errand stops and tells you. |
| `default_control` | `direct` | How an errand drives the browser when nobody says: `direct` (like a person: screen, mouse and keyboard) or `extension` (Claude in Chrome). |
| `notify_when_stuck` | `true` | When an errand stops to ask you something, brAIn sends your phone a notification with a picture of the browser's screen. |
| `screen_resolution` | `1366x900` | The virtual screen Chrome draws on. |
| `log_level` | `info` | How much the app writes to its log. |

## Privacy and security

- **Your errands use your Claude plan** and send the pages the browser reads
  to Anthropic, as Claude in Chrome always does.
- **The browser's profile holds your shop sessions and both Claude
  sign-ins.** It lives in this app's own storage and is **left out of Home
  Assistant backups** on purpose (backups are unencrypted unless you opt
  in): after restoring a backup, sign in again.
- **A sign-in borrowed from brAIn is a short-lived copy.** brAIn hands this
  app the access token of its account sign-in, good for a few hours, and
  only when this app asks with its own token. brAIn keeps the part that
  renews the sign-in, so this app asks again before each errand. The copy
  is kept with the profile, outside backups.
- **A picture of the screen goes to your phone when an errand needs you.**
  It shows whatever page is open, signed in as you. This app hands it to
  brAIn over the apps' own network with its token; brAIn keeps it in Home
  Assistant's media folder (served only to signed-in users, under a name
  nobody can guess, for a day at most) and sends it to the phone it is set
  to notify. Other notifiers get the words without the picture.
- **Like a person sees the whole screen**, not one tab: every tab's title
  and anything else open in this Chrome is in the pictures Claude is shown.
- **Only you can see the browser.** The page is admin-only in the sidebar,
  and the screen is reachable through Home Assistant's sidebar and nothing
  else. brAIn reaches only the errand API, and can read this page (never the
  live screen or your saved sign-ins), with a token this app writes to
  `/config/.bruh_browser/api_token`; Buy this, Don't buy, "I've done it" and
  "This is the BRUH Browser" are pressed only on this page.
- **Chrome runs without its own sandbox** when the container cannot give it
  one (normally the case for an app): the app's container and its AppArmor
  profile are then the boundary. It tries Chrome's sandbox first at every
  start and runs without it only when Chrome says there is none; Chrome then
  shows a bar saying it runs with `--no-sandbox`.
- **The spending guard is a net, not a guarantee.** Besides your approval,
  every errand runs with a check that refuses a click on anything labelled
  "Place order", "Buy now", "Pay" and the like when the errand has no
  approved purchase. A site can label its button any way it likes, and a
  click at a screen position names nothing. Driving the browser like a
  person is all clicks at screen positions, so there the guard reads what
  Claude says it is clicking, which is thinner still. The guard is a second
  line; the first is that no errand is ever told it may buy without your yes.

## Saved sign-ins

Open **Saved sign-ins** on the page and add a site (`amazon.com`), its
username or email, and its password. An errand driven like a person signs
in with them:

- It sees each sign-in's site and username, **never the password**. When it
  needs one, it points at the field and the add-on types the password in
  for it, key by key like any other typing. The password is not in the
  errand's log or report, and nothing on the page or in brAIn reads it back.
- **Only on the sign-in's own site.** Before typing, it reads the address
  bar and types only on a secure (https) page of that site or one of its
  subdomains (`amazon.com` covers `www.amazon.com`). A look-alike address
  or a page that asks for your Amazon password elsewhere gets nothing.
  It also checks that the address really came from the address bar, so a
  page that fakes one gets nothing. For the same reason it does not sign in
  on a page that opens in a small popup window or fullscreen: the errand
  opens the site's sign-in page in an ordinary tab, or asks you.
- A code sent to your phone or email, or a CAPTCHA, still stops the errand
  and asks you.
- They are kept in this add-on only, readable by its own user, and left out
  of Home Assistant backups (which are unencrypted unless you choose
  otherwise): enter them again after a restore. They are not encrypted on
  disk.
- If their file is ever damaged, the page says they could not be read, and
  an errand that needs one stops and says so too. The next one you add
  starts a new list. The damaged file is kept beside it
  (`/data/secrets/credentials.json.unreadable-…`), readable by this app's
  own user alone and left out of backups like the list itself.
- They are for the "like a person" way only; the Claude extension does not
  use them.

The **version in the header** opens what changed in each release.

## "Are you human?" checks

An errand never answers one itself. When an errand driven like a person
stops at the plain "I'm not a robot" / "Verify you are human" checkbox, you
are asked: your phone's notification (sent through brAIn 5.5.121 or later)
and the errand on this page both have **Yes, I'm here: click it**. Press it
and the box is ticked with the errand's usual mouse movement, and the
errand carries on.

- One press is one click. The phone's button works once, for five minutes,
  and on iPhone only after Face ID or your passcode. On Android your
  phone's own lock is what protects it.
- Nothing is clicked if the errand has moved on, another errand's browser
  is on the screen, or the page around the box has changed since it asked.
- A picture puzzle or a slider is yours to do in the live browser.
- brAIn's chat, voice and the errand itself cannot press it: the button's
  one-time code exists only in that notification.

## Your shopping profile

Ask brAIn to look at your old orders at a store ("look at my old Walmart
orders and learn what I usually buy"). The errand reads what the store's
order history shows and saves a profile for that store (only an errand
started for that purpose saves one: ask brAIn, or tick **This reads my past
orders** under New errand; an ordinary shopping errand never changes it): the items you buy (name as the store shows it, size, usual
quantity, how often, when last bought), brands you prefer, and things to
avoid when your history shows them. It is never guessed. Running the same
kind of errand again adds to it and updates what changed.

- **Where it lives:** in this app's own storage (`/data`), on this app only.
  It **is included in Home Assistant backups** (like your errand history),
  so a restore keeps it; it holds what you buy, not passwords, and backups
  are unencrypted unless you opt in. It is sent nowhere but into the message
  of a later errand for that store, and to brAIn when it asks.
- **How it is used:** a later cart errand for that store starts from it, so
  "add my usual" means your profile first and the store's own buy-again list
  second. An errand gets a store's profile when it names that store ("add my
  usual Walmart order"). When you don't name a store ("add my usual order
  plus oat milk"), brAIn asks first ("your usual Walmart order?") and uses
  the profile only if you say yes; "my usual from Costco" never gets your
  Walmart one. brAIn tells you what it knows and asks what changes before it
  starts.
- **You are in charge:** the page shows every store's profile. Press
  **Remove** beside an item, a brand or a thing to avoid and it stays out,
  even when the next order-history errand sees it again. **Clear profile**
  forgets the whole store (press twice to confirm). Only you can do this, on
  this page.
- **It is not an approval.** A profile never lets an errand buy anything;
  buying still takes your yes on a finished cart. Everything in it came from
  a web page, so it is kept as plain data (each product name, size, count,
  how often and date, tidied and shortened) and handed to an errand only as a
  list of things you have bought before. Nothing is left out for what its
  name says, and nothing in a product name can read as permission to buy.

## For brAIn and Claude Code

brAIn's chat, its voice and Claude Code in brAIn's terminal all drive this
app through the same five tools. A good run from the chat or terminal is:
`browser_task` to start, then `browser_status` with `wait: 45` (it answers
when the errand finishes or asks something, so there is no polling),
`browser_answer` if it asked, and `browser_task` with `continue_task` to add
to a finished errand. `browser_task` with `replace: true` stops what is
running and starts the new errand.

Underneath is a small HTTP API on port 8105, with the bearer token in
`/config/.bruh_browser/api_token`:

- `POST /api/tasks` starts an errand: `prompt`, and optionally `control`
  (`direct` or `extension`), `browser`, `title` (a short name for it),
  `replace`, `history` and `profile` (a shopping profile's id).
- `GET /api/tasks` lists the recent ones; `GET /api/tasks/current` and
  `GET /api/tasks/<id>` answer one (add `?wait=<seconds>`, up to 50, to be
  answered when it finishes or asks something).
- `POST /api/tasks/<id>/answer` (`answer`), `/follow_up` (`words`) and
  `/stop`.
- `GET /api/browsers` lists the connected browsers, and
  `POST /api/browsers/default` (`browser`) chooses the default one.
- `GET /api/profiles` lists the shopping profiles.

The token never presses Buy this, Don't buy or "I've done it"; those are
pressed on this page. It can approve a finished cart, which is how brAIn buys
after you say yes: `POST /api/tasks` with `purchase` and an `approval` naming
the cart errand's id and its exact total. Anything that holds the token can do
the same, so treat it like a password.

brAIn's tools are `browser_task` (start an errand, optionally in a named
browser; it never buys), `browser_status` (how it went, the cart, each
item's page when it was recorded, the
question it is waiting on, and with `browsers` the connected browsers; a
long report comes back whole, or in parts with an `offset` to read on, and
with `profiles` your shopping profile),
`browser_answer` (pass on your answer to its question), `browser_stop`, and
`browser_purchase` (buy a cart you approved). They are listed only when this
app is installed.
