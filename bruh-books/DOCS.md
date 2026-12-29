# BRUH Books

BRUH Books is a bookshelf for the books your family makes. It opens in the
sidebar as **Books**, and on any tablet or phone at home at
`http://<your Home Assistant>:8109` (for most houses,
`http://homeassistant.local:8109`).

## Putting it on a tablet

1. Open `http://homeassistant.local:8109` in Safari (iPad, iPhone) or Chrome
   (Android).
2. Safari: **Share › Add to Home Screen**. Chrome: **⋮ › Add to Home screen**.
3. Open it from the new icon. It runs full screen, like an app.

The port is for reading. Anyone on your home network can open the shelf,
read, and have their place remembered. Nobody can change the library from
it unless you turn on **Add and remove books from any browser at home** in
the add-on's Configuration tab. The port is not meant to be opened to the
internet.

The port can be changed, or cleared so that books are read only from the
sidebar, under **Configuration › Network**. The addresses the app shows
always say 8109, so use your own number in its place.

## Adding books

Open **Books** in Home Assistant's sidebar and choose **Add books**. Drop
files on the box or tap it to choose them. Each file becomes one book:

| File | Becomes |
|---|---|
| `.mp4` `.m4v` `.mov` `.webm` `.mkv` | A video storybook, read one page at a time |
| `.pdf` | A picture book with pages that turn |
| `.cbz`, or a `.zip` of pictures | A picture book or comic |
| `.epub` `.md` `.txt` | A novel |
| `.bruhbook` | A book made for this app (see below) |

You can also copy files into Home Assistant's **media/bruh-books** folder
(with the Samba add-on, for example). They become books within a minute. A
file that cannot be read is moved to `media/bruh-books/could-not-read`. A
file of a type that is not in the table is left where it is.

The name of a file fills in what it can. `Blocktown Christmas 3 - The
Sssilent Night Choir.mp4` becomes book 3 of the series *Blocktown
Christmas*, called *The Sssilent Night Choir*. Books in the same series
share a shelf, in order. **Details** changes a book's title, author, series,
number and shelf.

A Markdown novel is split into chapters at its headings. One `#` heading at
the top is the book's title, and the `##` headings under it are the
chapters. When every chapter has a `#` heading, the title is the file's
name (or a `title:` line in front matter at the top).

A PDF made for printing as a folded booklet (two pages on each sheet, in
folding order) is recognised by its page numbers, or by PRINT in its name,
and is put back in reading order. Either copy of a book works.

A picture book's cover is its first page. When that page is the back and
front covers side by side, the shelf shows the front (the right half);
**Details › The cover is** changes that to the whole page or the left half.

A large video is sent in pieces, so it can take a minute or two on Wi-Fi.
A video that a tablet cannot play is converted once, which is slow on a
small computer. That is anything other than H.264 or HEVC with AAC or
MP3 sound, and H.264 in a format only computers play (10-bit, or the 4:4:4
that ffmpeg makes from a folder of PNG pictures).

## The kids' shelf

Every book is on the kids' shelf or the grown-ups' shelf. New books go on
the kids' shelf, except novels. A tablet starts on the kids' shelf and shows
only those books. **Kids' shelf** and **Everything** at the top choose which
books are shown, and going to **Everything** asks a sum only a grown-up can
do. When every book is on the kids' shelf, **Everything** says so. The sum is
a speed bump for a small child, not a lock: do not put anything here that
must stay private from an older one.

## Reading

A shelf with more books than fit on the screen has an arrow beside its name.
Press it, or swipe the books, to see the rest.

To start a book over, press and hold it on the shelf and choose **Start
over**. That forgets the place (and the star) for the whole house.

**Video storybooks.** The book reads a page aloud, then stops and shows
**Turn the page**. Tap it, tap anywhere, or swipe. The buttons at the bottom
go back a page, read the page again, and pause. The ∞ button keeps reading
without stopping, like an ordinary video.

When a video draws a decorated frame round its picture, the picture fills
the screen and the frame runs off the edges. The button beside the page
count shows the whole video instead. The app looks for the frame when a
book is added.

The **Home** button at the top left goes back to the shelf. It steps away
with the other controls while you read; tap the page to bring them back.

**Picture books.** Tap the right side or swipe to turn the page, the left
side to go back, the middle for the controls. Pinch to enlarge a page, drag
to move around it, and double-tap to put it back. On a wide screen a book with
tall pages opens as two pages; the page button at the top switches to one
big page. Held upright, it is always one page.

On a phone held sideways the book fills the width: drag, or tap the right
side, to move down the page, and swipe to turn it. The button with a small
screen on it switches to the whole page and back.

**Novels.** The same taps and swipes. **Aa** changes the theme, the letter
size and the lettering. The list button shows the chapters.

**Hold a word to hear it.** In a novel, and in a picture book made from a
PDF whose words are real text, press and hold a word. It lights up, is shown
large, and the tablet says it with its own voice. Words that are part of a
picture, and words in a video, cannot be read out.

## When a video stops in the wrong place

BRUH Books finds the page turns by watching the video: a page turn ends on a
different picture, and nothing else in a storybook does. It can be wrong,
most often by missing a turn between two pages that look alike. On the
**Add books** screen, **Page turns** shows the video and every turn it
found:

- **Add a page turn here**: pause the video just as a page begins to turn,
  then press it.
- **−0.2s / +0.2s**: move a turn earlier or later. The book stops just
  before the time shown.
- **Find them again**: Fewer, Normal or More looks again with a different
  strictness. Nothing changes until you press **Save**.

A page made with a `hold` (below) keeps it if the page still begins where it
did and the next turn still comes after the `hold`.

A video with chapter marks uses those instead of looking.

## Making a book for BRUH Books

Any of the files above works as it is. For more control, make a `.bruhbook`:
a zip file with a `book.json` in it, beside the files it names.

A picture book whose pages have their words and a recording:

```json
{
  "kind": "pages",
  "title": "The Night Santa Got Stuck",
  "author": "Dad",
  "series": "Kaz and Lev",
  "number": 1,
  "shelf": "kids",
  "cover": "cover.jpg",
  "pages": [
    {"image": "pages/01.jpg", "text": "'Twas the night before Christmas…", "audio": "audio/01.mp3"},
    {"image": "pages/02.jpg"}
  ]
}
```

A page's `audio` is played when the page is opened (the speaker button turns
it off). A video with its page turns given, in seconds:

```json
{"kind": "video", "title": "Gus Brings the Snow", "video": "gus.mp4",
 "pages": [0, 31.4, 55.0, 79.2]}
```

### A video whose music never stops

A plain video stops whole when it waits for a page turn, music included. A
book made like this keeps the music going and the picture alive:

```json
{
  "kind": "video",
  "title": "Gus Brings the Snow",
  "series": "Blocktown Christmas",
  "number": 1,
  "video": "book.mp4",
  "music": "music.mp3",
  "music_stops_at": 318.0,
  "pages": [
    {"start": 0.0,  "hold": [27.4, 31.4]},
    {"start": 31.4, "hold": [51.0, 55.0]},
    {"start": 55.0}
  ]
}
```

- `video` holds the picture, the reading voice and the sound effects, and
  **no music**.
- `music` is the score alone, best as a `.wav` cut to loop exactly (an MP3
  or AAC file has a sliver of silence at each end that is heard as a gap).
  The app loops it for as long as the book is
  open, quieter under the voice and fuller while a page waits.
- `music_under` (0.05 to 1, 0.5 if left out) is how much of the music is
  left under the reading voice, and `music_waiting` (0.85 if left out) how
  much plays while a page waits. Both can be changed afterwards with the
  sliders in **Add books › Details**.
- `music_stops_at` is the second the video's own ending takes over (the last
  page can carry its own final chord in `video`); the looping music fades
  out there. Leave it out and the music loops to the end.
- A page's `start` is where the turn INTO that page begins. Its `hold` is a
  stretch at the end of the page, `[from, to]` in seconds, that the app
  loops while it waits: `to` is where the next page's turn begins, and the
  picture at `to` should match the picture at `from` so the loop has no
  jump. Nothing in a `hold` should make a sound that would be heard
  repeating. A page without a `hold` simply stops on its last picture (the
  music still plays).

A novel from chapter files (`.md` or `.html`):

```json
{"kind": "novel", "title": "AILUSION", "author": "Ben Brusche",
 "chapters": [{"title": "Prologue", "file": "01.md"}, {"title": "Chapter 1", "file": "02.md"}]}
```

`shelf` is `kids` or `grownups`. `layout` on a picture book is `spread` or
`single` if you want to choose.

## Where things are kept

- **The library** is `media/bruh-books`: one folder per book. It is part of
  Home Assistant's media, so it is in a full backup, and not in a backup of
  this add-on alone. Copy a book's folder out to keep it; copy it back in to
  put it on the shelf again. A folder you made yourself, with a `book.json`
  you wrote, is not shown: zip it as a `.bruhbook` and drop that in instead.
  The app's log names a folder it leaves out.
- **A removed book** is kept for 30 days in `media/bruh-books/.trash`. Until
  then it is listed under **Taken off the shelf** at the bottom of **Add
  books**, and **Put back** returns it with its star and your place in it.
- **A PDF, EPUB or comic you add** is kept in its book's folder as
  `original.*`. A video is kept as the book's own video.
- **How far everyone has read** is in the add-on's own data, shared by the
  whole house: a book started on one tablet carries on from another.

## Options

- **Add and remove books from any browser at home**: off by default. See
  *Putting it on a tablet*.
- **Log level**: how much the add-on writes to its log.

## Good to know

- The page-turn sound is a recording that comes with the app. To use your own, put it
  in `media/bruh-books` named `page-turn.mp3` (or `.wav`, `.m4a`, up to
  5 MB). The speaker button in a picture book turns the sound off.
- In Safari itself, the browser's own bars lie over the top and bottom of
  the page. Opened from the Home Screen icon there are none.
- The status bar (the clock and the battery) cannot be hidden by an app on
  the Home Screen of an iPhone or iPad. A picture book runs underneath it,
  so it shows only as small white figures over the top edge of the page.
  In a browser that offers full screen (a computer, Android, Safari on an
  iPad), opening a book takes the whole screen.

- A tap you can feel works on Android, and on iPhone and iPad from iOS 18.
- A tablet's volume buttons set the sound. On an iPad the music stops with
  the page rather than fading.
- Full screen from the browser's own button is not offered on an iPhone;
  the Home Screen icon is full screen everywhere.
