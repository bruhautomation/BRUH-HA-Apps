# Changelog

## 0.4.24

### Changed

- Each item's link says which site it opens, and an item whose page was not recorded says so. (#3238)
- Things an errand only looked up are listed as found, with their prices and links, and never as a cart to approve. (#3238)

### Fixed

- An errand is now asked for the page of every item it finds, also when it only looked something up or stopped partway, so you can open the item from the Last errand card. (#3238)
- A long product address full of tracking parameters is no longer lost. The tracking is taken off. (#3238)

### Security

- An address on your own network that a web page hands to an errand is never made a link. (#3238)

## 0.4.23

### Changed

- No longer marked experimental in the app store.

## 0.4.22

### Changed

- How this works says that every errand shows where it was asked, and that an older one with nothing recorded shows nothing. (#3091)

### Fixed

- The Last errand card says where the errand was asked, such as "Asked here", "Asked in brAIn's chat" or "Asked by voice", without opening it. An errand with nothing recorded no longer claims it was brAIn. (#3091)
- A delivery offer whose days are over is left out of an old errand, and "not confirmed at checkout" is said once. (#3092)

## 0.4.21

### Fixed

- The icon in the header and the browser tab is the app's own BRUH icon, the one the app store shows. It was a plain window.

## 0.4.20

### Changed

- The header shows the app's icon beside the name, and the version number sits right after it, the same as in every BRUH app.

## 0.4.19

### Added

- Items an errand finds can be opened at the store: tap an item's name to open its product page in a new tab. (#3018)

### Fixed

- A delivery that has passed is said once and plainly: no double full stop, "not confirmed at checkout" only beside the total, and "The dates have passed" when the store offered more than one day. (#3016)

## 0.4.18

### Fixed

- The Last errand card shows your whole request, and an unfinished errand also shows the delivery it was offered, marked as seen then and not confirmed. (#2914)

## 0.4.17

### Fixed

- The live screen comes back by itself after one of its helper programs crashes, and a damaged sign-ins file is reported and kept instead of being overwritten. (#2880)

## 0.4.16

### Fixed

- When the Claude usage limit has reset, brAIn and its sensor say the stopped errand can be run again now, instead of still saying to wait. (#2637)
- The closed Saved sign-ins row now always says something: how many are saved, none yet, or that they could not be read. (#2635)
- Older errands stored without a name now show a short one made from what was asked, on the page and in brAIn's sensor. (#2636)

## 0.4.15

### Changed

- **Follow up says what it can really carry on from.** The browser of an errand driven like a person (the default) is deleted when the errand ends, but the page said the follow-up carries on in the same tab, and the errand went looking for that tab. It now knows to open the site and sign in again; a cart kept in your shop account is still there. With the Claude extension it still carries on in the same tab.

### Fixed

- **Only the cart an errand ends with can be bought.** When an errand stopped to ask you something and then changed or emptied the cart after your answer, the page could still offer Buy this for the old cart and its old total.
- **A purchase that stops partway tells you to check your orders first.** It may already have pressed the order button, but the page and brAIn only said that it had stopped and to try again, which could buy everything twice. A purchase that ends without saying whether it ordered now says the same, instead of claiming nothing was ordered.
- **A sign-in you did by hand is kept while the errand waits its turn.** If another errand was ahead when you pressed I've done it, carry on, the browser you had just signed in to was deleted and the errand asked again.
- **Naming another computer's browser now uses it.** With errands driven like a person (the default), "use my laptop's Chrome" ran on this app's own screen and nothing said so. It runs through the Claude extension now.
- **Test the extension tests this app's Chrome, whatever your default browser is.** With a laptop as the default, the test passed on the laptop and marked this app's setup steps as done.
- **Stop works while the browser is being chosen.** The errand used to carry on and ask which browser to use.
- **A passed setup Test stays passed.** After about forty errands Setup went back to "Not tested yet", because the Test was cleared away with the old errands.
- **The screen's logs no longer grow without end.** Each is cut to its last megabyte when its program starts, and they are left out of backups. When one of those programs stops, the log now gives its real exit code instead of always 0.

### Security

- **A web page can no longer trick an errand into typing a saved password on the wrong site.** Before typing, the app reads the address bar with the keyboard, and a hostile page could answer that itself, or hold a fake address in a dialog, so its own page was taken for your shop's. The app now proves the address is Chrome's own, and types nothing when it cannot, or when the sign-in page is in a popup window or fullscreen.
- **A product or shop name can no longer change what an approved purchase may spend.** A name with a line break in it could write its own "Approved total" line into the instructions of the errand that places the order. Every name copied from a shop's page is now one plain line, marked as data.
- **An approval without a real total is refused.** A total that is not a number passed the check that compares it with the cart, because no comparison with it ever fails.
- **An errand driven like a person is told never to type a payment card number or its security code.** Only errands driven through the Claude extension had that rule. When a page asks for one, the errand stops so you can enter it in the live browser.
- **A website an errand opens can no longer reach this app's own page.** Chrome runs inside the app, and the app treated anything calling from inside it as you in the sidebar. A hostile website could start errands in your name and take control of the live browser, from where a finished cart could be bought. Now only Home Assistant's sidebar counts as you.

## 0.4.14

### Fixed

- A failed, stopped or old errand's card says how old its price is ("seen 6 days ago") beside the total, and greys a delivery promise whose day has passed, saying so (#2502).
- With every setup step done, Setup is one short "All set, last tested …" line with Test again and Show the steps, instead of two Test cards and the whole list; a step that is not done still opens the list (#2503).

## 0.4.13

### Changed

- The total of an errand that failed or was stopped says it was not confirmed at checkout (#2420).

### Fixed

- Last errand lists the items an errand that failed or was stopped had found, each with its price (the first few, then how many more), and says the prices were not confirmed at checkout and nothing was bought (#2420).

## 0.4.12

### Fixed

- Redone and checked again after 0.4.11 took it out: Setup's steps are numbered in the order shown and every message that names a step uses the new numbers; errands stored before are renumbered (#2340).
- Redone, and now also for errands stored with no failure code: a failed errand's Last errand card says why from what was recorded, with what to do; a usage limit says when it resets, a setup problem names its step, the raw error is folded under Details and a model's own report is shown once (#2341).

## 0.4.11

### Removed

- Reverted the changes of #1092 for now: the development loop's own monitor found that the run which made them used a test-runner flag its rules forbid. They are being redone and checked again (#2340, #2341).

## 0.4.10

### Fixed

- Setup's steps are numbered in the order they are shown (1 Claude Code's sign-in, 2 install the extension, 3 sign the extension in, then 4 and 5), and every message that names a step uses the new numbers; errands stored before are renumbered (#2340).
- A failed errand's Last errand card says why it failed from what was recorded, with what to do: a usage limit says when it resets, a setup problem names its step, and the raw error is folded under Details. Claude Code's "limit reached · resets" message is now recognised as the usage limit (#2341).

## 0.4.9

### Changed

- Setup shows Claude Code's sign-in once, at the top, with one Test button per way of driving it ("Test like a person", "Test the extension"), and no section points at another's step number (#2252).
- Live browser is folded while nothing is running, opens by itself when an errand runs or needs you, and can still be opened by hand (#2255).

### Fixed

- A passed Test says it passed and when, with the report folded away; the sandbox note moved from Setup into the documentation (#2251).
- New errand's Claude extension choice no longer says it needs setup when every step is done; with a step missing it names that step and offers Show it in Setup (#2253).
- A failed Last errand says why in one plain line (for a usage limit, when it resets), mentions a cart it had started, and offers Try again and Follow up (#2254).

## 0.4.8

### Changed

- The app's page link in the Home Assistant app store now opens its overview on bruhautomation.com (https://www.bruhautomation.com/bruh-browser/) instead of its folder on GitHub.

## 0.4.7

### Fixed

- An errand that stopped because the Claude plan was at its usage limit says so in plain words and when it can run again, including one stored before 0.4.6; an errand more than half a day old is one row with its age ("Failed 3 days ago"), not the page's main card (#2146).
- An errand is named by a short task line instead of the chat's opening words ("Great, can you …"); the words it was asked in are kept under "As it was asked", and brAIn can send its own title (#2147).
- Setup is shown on its own at the top of the page, with the errand cards hidden while it is open, and the header stays on one row on a phone (#2148).

## 0.4.6

### Changed

- The live browser keeps the shape of its screen, so on a phone it is no taller than the screen it shows and How this works is a short scroll below it (#2053).
- How this works says once, in one bullet, when an errand stops to ask you, where the question shows and how to answer (#2054).
- Driving like a person no longer waits on its own Test: an errand that already drove the screen that way counts as the Test passing, with when, and otherwise the Test is marked optional and says why you would run it (#2055).
- The follow-up box's example fits on one line on a phone (#2056).

### Fixed

- An errand stopped by the Claude usage limit says in plain words that brAIn's usage ran out and when it can carry on, offers Carry on now once the usage has reset, and says whether the items listed are in the cart or were only found (#2051).
- A cart that never reached a total reads "Not confirmed at checkout" in its Total row instead of an empty amount (#2052).

## 0.4.5

### Fixed

- The primary buttons (Start, Send, Run the Test, Save and the setup links) are dark enough to read in the light theme, at 4.5:1 or better (#2016).
- On a phone the small buttons (the version, Change, Remove, Not now, Close) are a full finger tall, and the top bar wraps onto a second row instead of pushing Hide setup past the edge of the window (#2016).

## 0.4.4

### Added

- Each errand records what was asked, in your words, and a one-line summary naming what was found and the total, ready for brAIn's status sensor (#1953).
- brAIn's token may now read BRUH Browser's page (never the live screen or saved sign-ins, and never a change), so brAIn can photograph it for the development loop (#1955).

### Fixed

- An errand that ends with the shop signed out (including one driven like a person, whose fresh browser is wiped afterwards) now shows what it found with no Buy this button and says the buying is up to you; it can no longer be approved for a purchase (#1952).
- A failed errand writes one error line with its id and a plain reason to the add-on's log, and keeps that reason on the errand so it can still be read later (#1954).
- An errand that is stopped, replaced by a new one, times out, runs out of steps or is dropped by a restart keeps that ending and its title instead of looking idle (#1956).

## 0.4.3

### Added

- **Answer an "are you human" check with one tap.** When an errand driven like a person stops at the plain "I'm not a robot" / "Verify you are human" checkbox, you are asked, never the errand: press **Yes, I'm here: click it** on your phone's notification (with brAIn 5.5.121 or later) or on this page, and the box is ticked with the same human mouse movement and the errand carries on. One tap is one click, the phone's button works once and for five minutes, and nothing is clicked if the page has changed since it asked. A picture puzzle is still yours to do in the live browser.

## 0.4.2

### Added

- **Saved sign-ins.** A new section on the page keeps usernames and passwords for sites. An errand driven like a person signs in with them: it checks the address bar first and types a sign-in only on that site's own secure page. The errand never sees a password, which is typed in for it. Nothing reads them back out: not the page, not brAIn, not the errand's report. They are left out of Home Assistant backups.
- **What's new.** The version in the header opens this list of changes.

### Changed

- The browser now uses Home Assistant's time zone instead of UTC, so a page's clock agrees with where the house is.

## 0.4.1

### Changed

- **Like a person now means only a mouse and a keyboard, used at a person's pace.** The pointer travels a curved, eased path (sometimes a little past and back) and rests before it clicks; buttons and keys are held as a finger holds them; text is typed one key at a time at an uneven pace, with Shift pressed as its own key; the wheel turns a notch at a time. An address is opened by pressing ctrl+t, typing it and pressing Return, instead of being handed to Chrome on its command line.
- **Like a person is now random, never scripted.** Each errand is a different person (pace, aim, typing speed, how often a key slips); every timing, curve and landing point is drawn at random; the mouse drifts a little while it looks; a slipped key is noticed and taken back with Backspace, so the field still ends with exactly what was meant.
- **Like a person now runs in a fresh, anonymous Chrome.** No cookies, sign-ins, passwords, history, cache or extensions: sites are seen in their default state, as a first-time visitor sees them. The household's Chrome is closed meanwhile and comes back when the errand ends; the anonymous profile is deleted before the next errand. Setup buttons wait until it is over.

### Removed

- The page-text shortcut of the "like a person" way (select all, copy, read the clipboard). Pages are read from the screen, by scrolling and zooming, as a person reads them. One call types at most 800 characters.

## 0.4.0

### Added

- **A second way to drive the browser: like a person.** Claude looks at the screen and uses the mouse and keyboard, with no extension. It works on sites the Claude extension refuses (Amazon, LinkedIn, Reddit) and needs only Claude Code signed in. Choose it under New errand; brAIn can choose it per errand.
- **A picture on your phone when an errand needs you.** When an errand stops for a sign-in, a CAPTCHA, a code or a question, brAIn (5.5.110 or later) sends a notification with a picture of the browser's screen; tap it to open the page.
- Options `default_control` and `notify_when_stuck`.
- Setup shows what the new way needs (one thing) and has its own Test.

### Changed

- A new errand drives the browser like a person unless you choose the extension or set `default_control` to `extension`.

## 0.3.2

### Fixed

- When brAIn is stopped or still starting, the errand and setup step 3 now say so in plain words instead of showing a connection error.

## 0.3.1

### Added

- **One Claude sign-in.** When brAIn (5.5.100 or later) is signed in with your Claude account, BRUH Browser uses that sign-in by itself and setup step 3 is done without a second login. If brAIn is signed in with a token or an API key, step 3 says so and the sign-in window still works as before. A sign-in you made here is kept.

## 0.3.0

### Added

- **New errand** at the top of the page: type what it should do and press Start. Until now only brAIn could start one.
- **Stop** in the top bar, always in the same place while an errand is running, waiting or asking you something.
- **Stop the current errand and start this**: swap straight to a new errand instead of waiting for the one that is running.
- **Up next** lists the errands waiting their turn, each with Cancel.
- **What it did**: every step an errand takes, with its time, as it happens: the pages it opened, what it looked for, what it said to itself, the question it stopped on and the answer it got. It stays with the errand afterwards.
- **Follow up in the same tab**: when an errand has finished, tell it what to do next ("also add bananas") and it carries on where it was instead of starting over. A follow-up never buys, and the cart is reported again in full before it can be approved.
- **Run it again** on a finished errand.
- Every errand says who asked for it: you on this page, brAIn's chat, brAIn by voice, or Claude Code in brAIn's terminal.
- **Recent errands** open: press one to see its whole report, cart and steps.
- **How this works**, on the page: who can start an errand, what happens then, and how to stop one and start another.
- **Waiting for you** shows an errand that stopped to ask you something even while another one is running. It used to be hidden behind the running one.
- For brAIn and other callers of the errand API: `replace` on a new errand, `POST /api/tasks/<id>/follow_up`, and `?wait=<seconds>` on an errand's status, which answers when the errand finishes or asks something instead of being polled.

### Changed

- The live browser folds away. Shut, the page stops streaming the screen, which matters on a phone.
- On a phone the New errand box and its button stack, rows of recent errands fit the width, and the step list uses the full line.

### Fixed

- The message that pops up at the bottom of the page no longer blocks taps on the buttons under it.
- A purchase that is refused no longer counts against the errands waiting.

## 0.2.0

### Changed

- The page is no longer one endless scroll. The errand and the live browser stay up front; Your shopping profile, Browsers this account has connected and Recent errands are now folded away, each saying what is inside (for example "1 store", "2 connected", "4 errands"). Open one and it stays open while the page refreshes.
- The top bar lines up with the page: its content sits on the same left and right edges as the cards under it on every screen size.
- Text is 14px, with 12px for the small grey lines, instead of 16px everywhere; headings and the errand's question are 16px.
- On a phone every row of buttons behaves the same way (Use by default, Check again, Clear profile and the rest share the row instead of some stretching and some not).
- Spacing, rounded corners and button heights follow the shared BRUH standard.

## 0.1.3

### Fixed

- On the errand page, the errand's prompt, its details, the report and the cart table now have room between them, and the same for the browser and shopping-profile lists; they used to touch.
- The Send button next to the answer box keeps its normal height instead of stretching to the box.
- Shopping-profile rows have the same spacing as the other lists, and the cart table's text lines up with the rest of the page.

## 0.1.2

### Added

- A shopping profile for each store. Ask brAIn to look at your past orders and the errand saves what you usually buy (each item, its size, how many and how often), the brands you prefer and anything to avoid, read only from the orders the site shows. Later cart errands for that store start from it, so "my usual" means your usual. It lives in the add-on, never leaves it except into those errands and to brAIn, and is on the page under "Your shopping profile" with Remove on every line and Clear profile. A profile never approves a purchase (#899).

### Fixed

- A long errand report is kept whole. It used to be cut to its first 4,000 characters, so the end of what an errand found was lost (#899).

## 0.1.1

### Added

- When an errand stops to ask you something, the page now gives you a way to answer: a button for each choice (or Yes and No), a box to tell it what to do instead, and **Stop this errand**. When it needs you to sign in, solve a CAPTCHA, type a code or close a pop-up, it points you to the live browser and **I've done it, carry on** picks up where it stopped.
- brAIn can answer those questions too, in the chat or by voice ("it's asking whether to swap the oat milk"). By voice it answers only a choice or a yes/no that doesn't change what you spend.
- A finished cart now has **Buy this** and **Don't buy** right under it. Buy this asks once more with the total ("Buy for 11.30 GBP?") and goes through the same checks as buying through brAIn. Don't buy means that cart can never be bought.
- **Browsers this account has connected**: the page lists every Chrome with the Claude extension on your Claude account, marks this app's own, and lets you pick which one errands use by default.
- A new setup step, **Let it act without asking**, with a button to the extension's site permissions page, and the Test now checks it.

### Changed

- Errands always use this app's own Chrome unless you or brAIn pick another. If this app's Chrome isn't connected, or it can't tell which browser is its own, the errand stops and asks which to use instead of quietly using a Chrome on another computer.
- Errands tell the Claude extension in this app's Chrome to act without asking, so a run no longer stalls on a permission question in the extension's side panel that nobody could see. A Chrome on another computer still asks its own person, and nothing is ever bought there.
- The errand's instructions now say that searching, opening pages and filling the cart are the job: it no longer stops to ask permission for them, and never asks you to "approve" something without giving you the choices.

### Fixed

- An errand could stop with "approve this or don't approve this" and the page had no way to answer it; the only button said you had done something in the browser.
- When the extension was waiting for permission in its own side panel, the errand just hung until it timed out. It now stops and says exactly where the question is and how to open it.

## 0.1.0

### Added

- First release, experimental, amd64 only. BRUH Browser is brAIn's hands on the web: a real Google Chrome with Anthropic's Claude in Chrome extension on a virtual screen in the sidebar, running one errand at a time for brAIn (`claude --chrome -p`), a grocery cart first.
- Setup page with four live steps read from the real state: the extension (force-installed by Chrome policy), its claude.ai sign-in, Claude Code's own sign-in in a terminal window on the same screen, and a harmless Test.
- Errands as jobs: `POST /api/tasks`, `GET /api/tasks/<id>`, `POST /api/tasks/<id>/stop`, with a bearer token in `/config/.bruh_browser/api_token`; one running, three waiting, Continue after a login or CAPTCHA.
- A purchase is always a second errand after a reviewed cart: refused without an approval the panel can check (a finished cart from this add-on, under 30 minutes old, used once, and its exact total), and a spending guard (a Claude Code hook) that refuses order-placing clicks in any errand without that approval.

### Security

- The screen, its websocket and the setup routes answer Home Assistant's ingress only; other add-ons reach the errand routes only with the token. Chrome runs with remote debugging off by policy.
