# BRUH Books specifics

Why it exists, the two doors and who may change the library, the library folder and its inbox, how a dropped file becomes a book, how a video's page turns are found, the three readers, hold-a-word, what is untested.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing what it covers; add a note here, not in `CLAUDE.md`.

## What it is for

A house's own books, made with Claude: read-aloud "living picture book" videos, picture-book PDFs, a novel. The reader is a child on an iPad opening `http://<ha>:8109` from a Home Screen icon. There is no integration. brAIn does not drive it; brAIn's development loop watches it and photographs it (below).

## brAIn looks at it

- `bruh-books` is in brAIn's `siblings.CATALOG` (no integration, so its faults are its Supervisor state and its log) and in `screen_targets.PANELS`.
- **The screens brAIn opens are `#/look/…` routes** (`app.js` `route`): `shelf` (every shelf), `manage` (Add books, drawn without the manager-only calls), `video`, `pages`, `novel` (the first book of that kind by title, opened inside the book) and each with `/cover` for the opening screen. A house's books have ids nobody can list in a catalog, and the reader needs a tap to start, so a route that picks and starts is what makes a book photographable. A look saves no reading position.
- brAIn reaches the panel at the add-on's address on the hassio network, on 8109, as a reader: everything it needs is a GET, and `/api/manage/` stays refused.

## Two doors, one server

- `panel/server.py` listens on 8109, which is both `ingress_port` and a published port. The published port is unauthenticated on purpose: a child's tablet is not signed in to Home Assistant.
- **Everything under `/api/manage/` is refused unless the request comes from the ingress proxy (172.30.32.2) or loopback**, or the owner turned `manage_from_network` on. `may_manage` is the one place that decides; the page hides Add books from the same answer but the server does not rely on that. `tests/test_books.py` drives it.
- A reader may: list the shelf, fetch a book's files, POST its own reading position. Nothing else.
- The add-on has no Supervisor API, no Home Assistant API and no `/config`. `run.sh` reads `/data/options.json` itself rather than `bashio::config`, so it needs no token.
- Every URL in the page is relative (`./api/…`): the same page is served at `/` and under the ingress path.
- `ingress_stream: true`: uploads and video ranges must not be buffered whole by the Supervisor. The page still sends a file in 8 MB pieces (`manage.js` `PIECE`, `server.py` `upload`), because a proxy may refuse one large body; a piece out of step is answered 409 with how much the server has, and the page carries on from there.

## The library folder

`/media/bruh-books` (HA's media folder, mapped read-write): one folder per book, `book.json` in each. The folder is the truth: `Library.scan` reads it every 15 seconds, so a book copied in or out by hand appears or goes.

- **A loose file at the top level is the inbox.** `watch_inbox` takes one once its size and mtime have sat still for 12 seconds (a file still being copied over Samba grows), moves it to `.incoming/in-<hex>-<name>` before reading it so a second look cannot start it twice, and on failure moves it to `could-not-read/`. On start, anything `in-*` left in `.incoming` goes back to the inbox under its own name; `up-*` (half an upload) is deleted.
- **A book is built in `.work/` and renamed onto the shelf whole** (`Library.add`). A half-made book is never listed.
- **Nothing a person gave is thrown away**: the PDF/EPUB/CBZ is copied into the book as `original.*`; a removed book goes to `.trash/<id>.<time>` for 30 days.
- **Nothing in an archive is extracted by its own path.** Members are read by name and written under names made in `ingest.py`; a `book.json` path is resolved to an archive member (`_member`), never to the disk. `Library.file_in` is the one check that a served path stays inside its book.
- Reading positions are `/data/progress.json`, one per book for the whole house, flushed with the inbox loop.

## How a file becomes a book (`panel/ingest.py`)

One at a time (`Jobs.one_at_a_time`): an HA box is a small machine and ffmpeg takes all of it.

- **Video**: `ffprobe`; H.264/HEVC with AAC/MP3 (or no sound) is remuxed to `video.mp4` with `+faststart` (HEVC tagged `hvc1` for Safari); anything else is re-encoded to H.264/AAC. Pages come from, in order: a package's own list, the file's chapter marks (two or more), detection. The cover is the most colourful of three early frames.
- **PDF**: `pdftoppm` to JPEGs 2200 px on the long side; `pdftotext -bbox` to `words/NNN.json` (each word's box as fractions of the page), which is what hold-a-word reads. Wide pages get `layout: single`, tall ones `spread`.
- **A booklet PDF is put back in reading order.** A PDF made for printing and folding (saddle stitch) has two half pages on each landscape side, in folding order: side 1 is the back cover and the front cover, side 2 is page 2 and the second-to-last page (`booklet_order`). Shelved side by side it reads as nonsense, which is what the owner's first import did. `is_booklet` reads the page numbers printed at the foot of sides 2 and 3 (`pdftotext -bbox`): left 2 and right N-1 is something no book in reading order has. With no numbers to read, PRINT in the file's name decides. The sides are drawn tall enough that each half is a full-size page, cut down the fold, renamed by page number, and the words are split the same way. `book.booklet` records the answer; `_remake_booklets` remakes, once at start-up, any shelved picture book whose kept `original.pdf` turns out to be one, carrying over its name, series, number and shelf.
- **A picture book's cover** (`make_cover`) is its first page, or the right half of it when `spread_seam` finds a straight line down the middle of a wide page (the columns at the centre differ far more than columns do elsewhere, over most of the height): a booklet's first sheet is the back and front covers together. One wide painting has no such line and is kept whole. `cover_from` records the choice, Details changes it, and books shelved before this get one look at start-up.
- **CBZ / zip of pictures**: re-saved as JPEG through Pillow (which is also the check that each is a picture). `ComicInfo.xml` gives title, series, number, writer, and an `AgeRating` of teen or above puts it on the grown-ups' shelf.
- **EPUB / Markdown** (`panel/texts.py`): spine order, names from the nav document or NCX, `linear="no"` items skipped (the cover page). **Every chapter is cleaned to a short list of tags** (`clean_html`): the text ends up in this app's own page, on an unauthenticated port. `script`/`style`/`svg`/`iframe` go with their content; no attribute survives except a reduced `class` and an `img` src the ingest itself saved. The page's CSP allows no inline script as the second line.
- **`.bruhbook` / zip with a `book.json`**: DOCS.md is the format. It routes to the same three builders.
- ffmpeg and ffprobe are always given `-protocol_whitelist file`: a crafted playlist must not make them read another file or open a URL.

## Finding the page turns (`panel/pagebreaks.py`)

The Blocktown Christmas videos are the model: 14 spreads, each a painting with a slow camera push and things moving on it, a 0.9 second page turn between them, a 5 second ident before the first.

- **A page turn is the only thing that ends on a different painting.** So the measure is the difference between the picture one second after a moment and one second before it (`across`), not frame-to-frame motion, which a burst of glitter or a word popping in also has.
- Grey 96×54 frames at 5 a second. Peaks of `across` at least 2.5 s apart are split into turns and not-turns by Otsu's threshold over their heights, with a floor so a video that is one painting throughout has no turns.
- Each kept peak is walked back to the first frame of the unbroken run of motion that contains its strongest frame. **Looking for the first motion near the peak was wrong**: a gag that ends a second before the turn was taken for its start.
- A piece shorter than 8 s (the ident, a title card, the closing hold) joins its neighbour.
- The reader pauses at a page's `end`, which is one sample before the turn's motion, and resumes into the turn, so the video's own page-turn animation and sound are what the child sees on the tap.
- **Tested only on a synthetic video** shaped like the brief (`tests/test_books.py` builds the frames). The real videos were too large to fetch into the session that wrote this. `Page turns` in the manage screen is the correction: add, nudge, remove, or detect again at another sensitivity (answered, not saved, until Save).

## The readers (`panel/readers.js`)

- A reader is a function given `{ book, root, startAt, save, finish }` that answers `{ close() }`. **Everything it listens to outside its own screen is tied to one `AbortController` and aborted in `close`**: a `pointermove` listener left on the shared `#reader` element made the previous book's bars toggle the next book's.
- The start screen's button is also the tap that lets a tablet play sound and speak (`BB.voice.wake`).
- **Video**: watched every animation frame, not on `timeupdate` (four a second is late enough to show the next page). A time far past the page's end is a jump and is followed, not taken for the end of the page. Volume is eased down for the last 0.35 s where the browser allows it (iOS ignores `volume`).
- **Pages**: the turning leaf is a 3D-rotated element whose front is the page leaving and whose back is the page arriving; what it uncovers is put underneath first. In single-page layout the leaf swings to edge-on and fades. Target pictures are decoded before the turn starts, or the leaf shows white.
- **Novel**: CSS columns one screen wide, moved by `translateX`. The column gap is twice the side margin, so the next page starts exactly where the far margin ends and never shows in this one.
- **A video with its own music** (`video.music`, a package's `music`): `musicBed` plays it through Web Audio on a loop, at 0.5 under the voice and 0.85 while a page waits unless the book says otherwise (`music_under`, `music_waiting`; **Details** has a slider for each, because the owner found 0.42 too quiet and full too loud). Web Audio and not an `<audio>` element because iOS ignores `volume` on media elements and loops them with a gap. `music_stops_at` fades it out for the video's own ending. A page's `hold` is looped by seeking back to its start while waiting (the video is not paused); Turn seeks to the page's `end`. Both were driven in Chromium only; the seek at the loop point may show as a hitch on an iPad.
- **Leaving a book**: `route` stops the reader (`BB.stopReader`) but leaves its last picture up until the shelf has been drawn and its first covers decoded, then hides and empties it. Emptying it first was a black flash, then a shelf with no covers.
- **Full screen**: the Start button asks for it (`fullScreen.enter`, with Safari's `webkit` names). **From the Home Screen icon on iOS the layout viewport is one status bar short of the screen** (`black-translucent`), which left a bar along the bottom: `html.standalone` is made that much taller and the fixed layers are `height: 100vh`. Neither was seen on a device by the session that wrote it. **The owner's iPad offers no full screen from the Home Screen icon** (`fullScreen.can()` is false there, so there is no button), and nothing removes the status bar in that mode: `.pstage` therefore has no top inset and the page runs under the bar.
- **The Home button** (`.home`) is outside the bars but hides with them (`.quiet`): the owner asked for a clean page. **A hidden bar is `visibility: hidden`, not only `opacity: 0`, and nothing in the readers uses `backdrop-filter`**: iOS Safari went on blurring what lay behind the see-through buttons, a frosted band across the top of the page.
- **The page-turn sound** is `panel/page-turn.wav`, a recording with the 0.66 s of silence before the turn cut off (a sound that starts late makes the turn feel late); `GET /sounds/page-turn` serves it unless the house has its own. The first turn of a session, before it has been fetched, and any device that cannot decode it, get the synthesized one (`paperSound`): low-passed noise whose loudness wanders, a swell, and a soft pat as the page lands. The first version swept a band-pass upward and read as a whoosh. `GET /sounds/page-turn` serves `page-turn.(mp3|wav|m4a)` from the library folder when a house has put one there and that is played in its place.
- **Pinch-zoom** (`zoomer`) enlarges `.pzoom`, the book alone, with a CSS transform. The browser's own zoom is turned off (`maximum-scale=1`, `gesturestart` prevented): it enlarged the whole app, moved everything drawn over the page, and sprang back on the next tap. While enlarged, a drag moves the page and a tap only toggles the bars (`gestures`' `zoomed`); a double-tap or a page turn puts it back.
- **A turn must not start, or end, on a page that is not painted yet.** Safari shows a cached picture blank for a frame when it is first put on screen, and a `filter` on the parent of 3D-turned children makes it redraw them flat for a frame: both were the flicker on a page turn. The leaf and what is under it are `decode()`d and given two frames before it moves, the leaf is removed only after the page under it is painted, and the book's shadow is each page's own `box-shadow` (clipped at the spine), not a `filter`.
- **The light on a held word is a child of the page (or of the text) it is on**, placed in fractions of it (`BB.showWord`). On a fixed layer over the screen it drifted from the word in Safari.
- **Hold a word**: `gestures` fires `onHold` after 480 ms without 10 px of movement. Novel: `caretPositionFromPoint` / `caretRangeFromPoint`, widened to the word. Pages: the finger's place as a fraction of the drawn page (the picture is fitted inside its half, so the origin is computed, not assumed), matched to the nearest word box within 3% of the page width. Speech is the device's own `speechSynthesis`.
- **Haptics** (`BB.haptic`): `navigator.vibrate` where it exists; otherwise a hidden `<input type="checkbox" switch>` is clicked through its label, which ticks on iOS 18+.

## UI

`panel/style.css` carries the shared token block and uses the spacing, radius and control tokens. Its headline sizes are three tokens of its own (`--fs-show-1..3`): a reading app is read from across a room by a four-year-old.

## Untested

- No real iPad, iPhone or Android device has run it: the walk was headless Chromium at tablet and phone sizes. Safari's video, speech, haptic and Home Screen behaviour are written from their documentation.
- The real Blocktown videos' page turns (above).
- The image has not been built or run under a Supervisor in the session that wrote it; ingress uploads in particular.
