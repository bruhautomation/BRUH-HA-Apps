# BRUH Books specifics

Why it exists, the two doors and who may change the library, the library folder and its inbox, how a dropped file becomes a book, how a video's page turns are found, the three readers, hold-a-word, what is untested.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing what it covers; add a rule here, in two or three sentences, not in `CLAUDE.md`. A rule that ends in […] has more behind it: search for its first words in `docs/notes/detail/books.md` before changing what it holds.

What some of these rules cost to learn is in `docs/notes/history/books.md`.

## What it is for

A house's own books, made with Claude: read-aloud "living picture book" videos, picture-book PDFs, a novel. The reader is a child on an iPad opening `http://<ha>:8109` from a Home Screen icon. There is no integration. brAIn does not drive it; brAIn's development loop watches it and photographs it (*brAIn looks at it*, below).

## Two doors, one server

- `panel/server.py` listens on 8109, which is both `ingress_port` and a published port (`config.yaml`). The published port is unauthenticated on purpose: a child's tablet is not signed in to Home Assistant.
- **Everything under `/api/manage/` is refused unless the request comes from the ingress proxy (172.30.32.2) or loopback**, or the owner turned `manage_from_network` on (`server.py:48` `INGRESS_PEERS`, `server.py:109` `may_manage`). […]
- A reader may: list the shelf, fetch a book's files, POST its own reading position. Nothing else, because the port has no sign-in.
- The add-on has no Supervisor API, no Home Assistant API and no `/config`. `run.sh` reads `/data/options.json` itself rather than `bashio::config`, so it needs no token.
- Every URL in the page is relative (`./api/…`): the same page is served at `/` and under the ingress path.
- `ingress_stream: true`: uploads and video ranges must not be buffered whole by the Supervisor. The page still sends a file in 8 MB pieces (`manage.js:11` `PIECE`, `server.py:325` `upload`), because a proxy may refuse one large body; a piece out of step is answered 409 with how much the server has, and the page carries on from there.

## The library folder

`/media/bruh-books` (HA's media folder, mapped read-write): one folder per book, `book.json` in each. The folder is the truth: `Library.scan` reads it every 15 seconds (`server.py:71` `INBOX_EVERY_S`), so a book copied in or out by hand appears or goes. A `book.json` this app did not write (somebody's unzipped `.bruhbook`, whose pages are names or numbers) is left out and named once in the log (`library._whole`): shown as it was, it made `/api/library` a 500 for every tablet, and stopped the add-on starting.

- **A loose file at the top level is the inbox.** `watch_inbox` takes one once its size and mtime have sat still for 12 seconds (`server.py:73` `INBOX_SETTLE_S`), because a file still being copied over Samba grows. It moves it to `.incoming/in-<hex>-<name>` before reading it so a second look cannot start it twice, and on failure moves it to `could-not-read/` (`library.py:38`). On start, anything `in-*` left in `.incoming` goes back to the inbox under its own name; `up-*` (half an upload) is deleted. Once a day `_tidy` empties the old trash and drops uploads nobody has added to for a day.
- **A book is built in `.work/` and renamed onto the shelf whole** (`Library.add`), so a half-made book is never listed.
- **Nothing a person gave is thrown away**: the PDF/EPUB/CBZ is copied into the book as `original.*`, so a book can be remade from it; a removed book goes to `.trash/<id>.<time>` for 30 days (`library.py:36` `TRASH_DAYS`), with its reading position beside it, and **Put back** in Add books returns it, so a slip of the finger costs nothing. **A dropped file is unlinked only when its book is made** (`Jobs.start`): the `finally` that did it also ran when the add-on stopped half way, and the only copy of a film went with an update.
- **Nothing in an archive is extracted by its own path.** Members are read by name and written under names made in `ingest.py`; a `book.json` path is resolved to an archive member (`_member`), never to the disk, so a crafted archive cannot write outside its book. `Library.file_in` is the one check that a served path stays inside its book.
- Reading positions are `/data/progress.json`, one per book for the whole house, flushed with the inbox loop.
- **A place on a video or picture book's last page is finished** (`BB.readState` in `app.js`: new, started or finished), as much as `done`: the readers mark `done` only past the end, so a child who stopped on the last page left it under Also started as "Page 14 of 14". The shelf, the banner, the star and the opening screen all ask `readState`; the opening screen says where a started book opens, with Keep going and a smaller Start again, and Read again for a finished one. A video's caption always ends "read to you", whatever else it says, and wraps rather than being cut: a book's column is narrower on a laptop (11em of 14px type) than on a phone.

## How a file becomes a book (`panel/ingest.py`)

One at a time (`Jobs.one_at_a_time`, `server.py:140`): an HA box is a small machine and ffmpeg takes all of it.

- **Video**: `ffprobe`; H.264/HEVC with AAC/MP3 (or no sound) is remuxed to `video.mp4` with `+faststart` (HEVC tagged `hvc1` for Safari); anything else is re-encoded to H.264/AAC, and so is H.264 that is not 8-bit 4:2:0 (`COPY_VIDEO`): ffmpeg makes 4:4:4 from a folder of PNGs, which plays on a computer and is a black picture on an iPad. Pages come from, in order: a package's own list, the file's chapter marks (two or more), detection (*Finding the page turns*, below). The cover is the most colourful of three early frames, so it is a book's cover and not a fade-in.
- **PDF**: `pdftoppm` to JPEGs 2200 px on the long side (`ingest.py:44` `PAGE_LONG_SIDE`); `pdftotext -bbox` to `words/NNN.json` (each word's box as fractions of the page), which is what hold-a-word reads. Wide pages get `layout: single`, tall ones `spread` (`ingest.py:153` `_layout`: the median width/height over 1.05 is wide).
- **A booklet PDF is put back in reading order.** A PDF made for printing and folding (saddle stitch) has two half pages on each landscape side, in folding order: side 1 is the back cover and the front cover, side 2 is page 2 and the second-to-last page (`booklet_order`). Shelved side by side it reads as nonsense. […]
- **A picture book's cover** (`make_cover`) is its first page, or the right half of it when `spread_seam` finds a straight line down the middle of a wide page (the columns at the centre differ far more than columns do elsewhere, over most of the height), because a booklet's first sheet is the back and front covers together. One wide painting has no such line and is kept whole. `cover_from` records the choice, Details changes it, and books shelved before this get one look at start-up.
- **CBZ / zip of pictures**: re-saved as JPEG through Pillow (which is also the check that each is a picture). `ComicInfo.xml` gives title, series, number, writer, and an `AgeRating` of teen or above puts it on the grown-ups' shelf.
- **Markdown** (`texts.read_markdown`): one heading above all the others is the title and the chapters are the headings under it, because that is how Claude writes a book; splitting at the top level alone gave one chapter of all the words. Several top headings are the chapters, and the title is the file's name, not the first chapter's. A package's chapter file is one chapter whatever headings it has (`markdown_chapter`).
- **EPUB** (`panel/texts.py`): spine order, names from the nav document or NCX, `linear="no"` items skipped (the cover page).
- **Every chapter is cleaned to a short list of tags** (`clean_html`), because the text ends up in this app's own page, on an unauthenticated port. `script`/`style`/`svg`/`iframe` go with their content; no attribute survives except a reduced `class` and an `img` src the ingest itself saved. The page's CSP (`server.py:76`, `script-src 'self'`) allows no inline script as the second line.
- **`.bruhbook` / zip with a `book.json`**: DOCS.md is the format. It routes to the same three builders, so a package is held to the same checks as a loose file.
- ffmpeg and ffprobe are always given `-protocol_whitelist file` (`ingest.py:163`, `:200`, `:228`): a crafted playlist must not make them read another file or open a URL.

## Finding the page turns (`panel/pagebreaks.py`)

The Blocktown Christmas videos are the model: 14 spreads, each a painting with a slow camera push and things moving on it, a 0.9 second page turn between them, a 5 second ident before the first.

- **A page turn is the only thing that ends on a different painting.** So the measure is the difference between the picture one second after a moment and one second before it (`across`, `pagebreaks.py:39` `REACH_S`), not frame-to-frame motion, which a burst of glitter or a word popping in also has.
- Grey 96×54 frames at 5 a second (`pagebreaks.py:35-36`). Peaks of `across` at least 2.5 s apart (`pagebreaks.py:44` `PEAK_GAP_S`) are split into turns and not-turns by Otsu's threshold over their heights, with a floor (`pagebreaks.py:46` `FLOOR`) so a video that is one painting throughout has no turns.
- **A peak under Otsu's cut is a turn too when it changes as much of the picture as the plain turns do** (`TURN_AREA`). Turns are not one height: in a video of still pages nothing else moves, so Otsu cut the turns themselves in two and half of them were missed (made videos: 364 of 504 found before, 496 after, none false). The cut alone cannot come down, because something that walks on or a word that pops in and stays would then be a turn: 300 false ones against 32. Tell them apart by area.
- Each kept peak is walked back to the first frame of the unbroken run of motion that contains its strongest frame, not to the first motion near the peak, because a gag that ends a second before the turn would be taken for its start.
- A piece shorter than 8 s (`pagebreaks.py:42` `MIN_PAGE_S`: the ident, a title card, the closing hold) joins its neighbour.
- The reader pauses at a page's `end`, which is one sample before the turn's motion, and resumes into the turn, so the video's own page-turn animation and sound are what the child sees on the tap.
- `Page turns` in the manage screen is the correction, because detection has not met the real videos (*Untested*): add, nudge, remove, or detect again at another sensitivity (`pagebreaks.py:51` `SENSITIVITY`; answered, not saved, until Save).

## The painting inside its frame (`panel/pictureframe.py`)

The owner's videos draw the open book itself: a decorated border and a strip of paper round a painting that is about half of the 16:9 picture while a page is read and less than a third when the camera pulls back to turn it. On a phone held sideways the player's bars went round that border, which the owner called double letterboxing.

- **The border is the same on every page and the painting is not**, so the median over time of each spot's distance from its own median separates them (`_painting`).
- **A painting has quiet parts too, and they are not border.** "The Sssilent Night Choir" has the same night sky on every page; only its lines of text moved more than `MOVES`, so the box began halfway down and the reader cut the first line off every page (found on the owner's shelf, 23 Dec 2026). `_edges` finds the loud middle and then goes on through every row that still stirs more than the border's own rows. Measured on the five videos: border rows average at most 0.6 grey levels, the quietest sky row 1.5.
- `video.picture_rules` is `pictureframe.RULES`. Raise it when the detector changes, or books already on a shelf keep the old answer.
- **The camera moves, so one crop is not enough**: the border drawn at 0.6 to 1.25 times its size is matched against each frame by correlation (`_place`). Against the owner's videos it scores 1.0 while a page is read, 0.55 to 0.8 pulled back, and under 0.4 on the closed cover.
- The answer is `video.picture`, keys `[seconds, x, y, w, h]` in fractions, straight lines between. Resting places are snapped to one value (`_rests`, `_steady`), because a painting that shifts by a pixel while the camera is still reads as a shiver.
- **A key a frame late, or a line drawn across a bend, is a shake**: the reader moves the video against the camera, so the two must agree at every frame. So a key's time is its own frame's, read from the file (`_shown_at`) and never worked out from a frame rate or ffmpeg's `fps` filter, which rounds; and where the camera's way bends (`_bends`) a second look takes every frame, because ten a second leave 2 px even with perfect boxes.
- **No median over the camera's way**: it takes the tip off a camera that turns straight round, and the flat tip is then held as a rest. `_without_jumps` puts a single jumped frame (a leaf, a flash) back only where the frames on both sides do not lead to it; a limit in distance instead lets small jumps through and depends on the camera's speed.
- **Smooth it here, not in the reader.** A curve through the keys bends the way of a camera that moves at one speed, and more so with the few keys of an older look. Nor is the reader's `shown` cleared on a seek: the old frame is still on the screen, and would get the new page's box.
- `[]` means looked at and nothing found; a missing key, or an older `picture_rules`, means not looked at, and `server._find_pictures` does that once in the background, one book at a time and behind any import.
- The matcher's plans are capped: each is about 115 KB and a glide makes hundreds.

## The readers (`panel/readers.js`)

### Opening and leaving a book

- A reader is a function given `{ book, root, startAt, save, finish }` that answers `{ close() }`. **Everything it listens to outside its own screen is tied to one `AbortController` and aborted in `close`**, because a listener left on the shared `#reader` element acts on the next book.
- The start screen's button is also the tap that lets a tablet play sound and speak (`BB.voice.wake`), because a tablet only does either after a tap.
- **Leaving a book**: `route` stops the reader (`BB.stopReader`) but leaves its last picture up until the shelf has been drawn and its first covers decoded, then hides and empties it, because emptying it first shows a black flash, then a shelf with no covers.

### The three kinds

- **Video**: watched every animation frame, not on `timeupdate` (four a second is late enough to show the next page). A time far past the page's end is a jump and is followed, not taken for the end of the page. Volume is eased down for the last 0.35 s (`readers.js:671`) where the browser allows it (iOS ignores `volume`).
- **A video with its own music** (`video.music`, a package's `music`): `musicBed` plays it through Web Audio on a loop, at 0.5 under the voice and 0.85 while a page waits (`readers.js:377-378`) unless the book says otherwise (`music_under`, `music_waiting`; **Details** has a slider for each, because no one level suits every book). […]
- **The video is placed by `place`, not by `object-fit`**: every animation frame it puts the painting as large as fits, so the video's own border runs out where the bars were. It uses the time of the frame on the screen (`requestVideoFrameCallback`) because `currentTime` runs ahead and the page shivers in a glide. Outside the keys (the closed cover, the credits) the whole video shows, eased over 1.2 s.
- **Pages**: the turning leaf is a 3D-rotated element whose front is the page leaving and whose back is the page arriving; what it uncovers is put underneath first. In single-page layout the leaf swings to edge-on and fades. Target pictures are decoded before the turn starts, or the leaf shows white.
- **A turn must not start, or end, on a page that is not painted yet.** Safari shows a cached picture blank for a frame when it is first put on screen, and a `filter` on the parent of 3D-turned children makes it redraw them flat for a frame: both were the flicker on a page turn. The leaf and what is under it are `decode()`d and given two frames before it moves, the leaf is removed only after the page under it is painted, and the book's shadow is each page's own `box-shadow` (clipped at the spine), not a `filter`.
- **Novel**: CSS columns one screen wide, moved by `translateX`. The column gap is twice the side margin, so the next page starts exactly where the far margin ends and never shows in this one.

### The screen around the book

- **No empty bars**: `surround` is a 24×14 canvas of the book's own picture stretched over the screen and dimmed. The stretching is the blur; a CSS `filter` over a moving picture is what Safari draws badly.
- **A picture book fills the width of a phone held sideways** (a stage under 500px high) until someone chooses with the button (`pages.fill`). The page is then taller than the screen: `zoomer` takes its height (`tall`) and pans it unenlarged, a side tap or an arrow slides down before it turns, and a swipe always turns.
- **`--safe-side` is the larger of the two side insets, used on both sides**, so what is centred stays centred beside a notch.

- **Full screen**: the Start button asks for it (`fullScreen.enter`, with Safari's `webkit` names), for the whole page and never for `#reader`: only what is inside the full-screen element is drawn, and dialogs, toasts and a held word are in `#layer` beside it. **From the Home Screen icon on iOS the layout viewport is one status bar short of the screen** (`black-translucent`), which leaves a bar along the bottom: `html.standalone` is made that much taller (`style.css:81`) and the fixed layers are `height: 100vh`.
- **The owner's iPad offers no full screen from the Home Screen icon** (`fullScreen.can()` is false there, `readers.js:23`, so there is no button), and nothing removes the status bar in that mode: `.pstage` therefore has no top inset and the page runs under the bar.
- **The Home button** (`.home`) is outside the bars but hides with them (`.quiet`, `style.css:355`), because the owner asked for a clean page.
- **A hidden bar is `visibility: hidden`, not only `opacity: 0`, and nothing in the readers uses `backdrop-filter`**, because iOS Safari goes on blurring what lies behind see-through buttons, a frosted band across the top of the page. (The one `backdrop-filter` left is the dialog scrim, `style.css:291`, drawn by `BB.dialog` in `app.js`, not by a reader.)

### Sound

- **The page-turn sound** is `panel/page-turn.wav`, a recording with the silence before the turn cut off, because a sound that starts late makes the turn feel late. `GET /sounds/page-turn` (`server.py:289` `page_turn_sound`) serves `page-turn.(mp3|wav|m4a)` from the library folder when a house has put one there, and the bundled recording otherwise. The first turn of a session, before it has been fetched, and any device that cannot decode it, get the synthesized one (`paperSound`): low-passed noise whose loudness wanders, a swell, and a soft pat as the page lands.

### Touch

- **Pinch-zoom** (`zoomer`) enlarges `.pzoom`, the book alone, with a CSS transform. The browser's own zoom is turned off (`maximum-scale=1` in `index.html`, `gesturestart` prevented), because it enlarged the whole app, moved everything drawn over the page, and sprang back on the next tap. While enlarged, a drag moves the page and a tap only toggles the bars (`gestures`' `zoomed`); a double-tap or a page turn puts it back.
- **Hold a word**: `gestures` fires `onHold` after 480 ms (`readers.js:246`) without 10 px of movement. Novel: `caretPositionFromPoint` / `caretRangeFromPoint`, widened to the word. Pages: the finger's place as a fraction of the drawn page (the picture is fitted inside its half, so the origin is computed, not assumed), matched to the nearest word box within 3% of the page width (`readers.js:1045`). Speech is the device's own `speechSynthesis`.
- **The light on a held word is a child of the page (or of the text) it is on**, placed in fractions of it (`BB.showWord`, `app.js:199`), because on a fixed layer over the screen it drifts from the word in Safari.
- **Haptics** (`BB.haptic`, `app.js:147`): `navigator.vibrate` where it exists; otherwise a hidden `<input type="checkbox" switch>` is clicked through its label, which ticks on iOS 18+.

## brAIn looks at it

- `bruh-books` is in brAIn's `siblings.CATALOG` (`brain/panel/devloop/siblings.py`; no integration, so its faults are its Supervisor state and its log) and in `screen_targets.PANELS` (`brain/panel/devloop/screen_targets.py`).
- **The screens brAIn opens are `#/look/…` routes** (`app.js` `route`): `shelf` (every shelf), `manage` (Add books, drawn without the manager-only calls), `video`, `pages`, `novel` (the first book of that kind by title, opened inside the book) and each with `/cover` for the opening screen. A house's books have ids nobody can list in a catalog, and the reader needs a tap to start, so a route that picks and starts is what makes a book photographable. A look saves no reading position, so a photograph never moves a child's place.
- brAIn reaches the panel at the add-on's address on the hassio network, on 8109, as a reader: everything it needs is a GET, and `/api/manage/` stays refused.

## UI

`panel/style.css` carries the shared token block and uses the spacing, radius and control tokens. Its headline sizes are three tokens of its own (`--fs-show-1..3`, `style.css:45`): a reading app is read from across a room by a four-year-old.

- **No screen is wider than a 390px phone.** A title is a child's or a file's name and may be one long word, so `body` has `overflow-wrap: anywhere` (a hero title of one word made the shelf 839px wide). […]
- **Touch targets are 44px on a touch screen and under 640px** (`@media (pointer: coarse), (max-width: 639.98px)`): the shelf's header, every small button (Add books and its Page turns dialog), and each video page dot, which stays a 12px dot inside a 44×44 target. The sliders (`.scrub`) are 44px everywhere: a slider in a column needs `flex: none`, or `flex: 1` sets its height aside and it is 16px. Under 640 an Add books row puts its buttons on a line of their own under the title, and the video bar puts its dots on a line above its buttons.
- **The header's name and version never shrink** (`header.top`): with too little room the buttons move to the next line. Under 640px the version sits under the name in the same grid cell, a 44px target. The name's width depends on the phone's font, so check a header with a wide font and a long version (v0.10.19), not only at 390px in Chromium's own font.
- **What stands on the sky is solid** (`--panel`), because stars and snow show through glass as specks among the words. `--glass` is for what lies on a panel, on a dialog, or in a reader, where the sky is not drawn.
- **Everything says so when every book is on the kids' shelf** (`BB.renderShelf`): both choices then show the same books, and the switch looked broken.
- **Words beside or under a cover are `position: relative`** (the rule after `.cover`): a cover is positioned, so its shadow is painted over plain text that comes after it.
- **A shelf that does not fit shows arrows beside its name** (`shelfArrows` in `app.js`), because a row cut between two books looks finished. They stay off the covers: an arrow over a cover takes the tap meant for the book, and brAIn's layout check reports it.

## Untested

- No real iPad, iPhone or Android device has run it: the walk was headless Chromium at tablet and phone sizes. Safari's video, speech, haptic and Home Screen behaviour are written from their documentation; the Home Screen viewport fix and full screen (above) in particular were not seen on a device.
- **Tested only on a synthetic video**: page-turn detection (`tests/test_books.py` builds frames shaped like the brief). The real Blocktown videos were too large to fetch into the session that wrote it; `Page turns` is the correction.
- The music bed's `hold` loop and Turn were driven in Chromium only; the seek at the loop point may show as a hitch on an iPad.
- Filling the screen was seen in Chromium at iPhone, iPad and laptop sizes with a 24 second piece of one of the owner's videos and his own pages; how still the painting stays through a turn was measured on made-up videos whose camera is known (about 1 px a frame on a tablet), not on his. Safari's `requestVideoFrameCallback` and a transformed video were not seen on a device.
- The image has not been built or run under a Supervisor in the session that wrote it; ingress uploads in particular.
