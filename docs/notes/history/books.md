# BRUH Books specifics: history moved out of docs/notes/books.md

What some rules in `docs/notes/books.md` cost to learn: the first version that got them wrong and what the owner saw. None of it is needed to follow the rules; it is here for the next person who wonders why the page-turn finder, the readers or the sound read the way they do. The add-on has not yet run on a real tablet, so most of these lessons came from headless Chromium, the owner's own books, or the owner's iPad.

## Making a book

- **A booklet PDF is put back in reading order.** The owner's first import of a booklet PDF was shelved side by side in folding order and read as nonsense; that is why `is_booklet` exists and why `_remake_booklets` looks once at start-up at every picture book shelved before it.

## Finding the page turns

- **Looking for the first motion near the peak was wrong**: a gag that ends a second before the turn was taken for its start. That is why each kept peak is walked back to the first frame of the unbroken run of motion that contains its strongest frame.

## The readers

- **Everything it listens to outside its own screen is tied to one `AbortController` and aborted in `close`.** A `pointermove` listener left on the shared `#reader` element made the previous book's bars toggle the next book's.
- **A video with its own music.** The waiting level has a slider in **Details** because the owner found 0.42 too quiet and full too loud.
- **Leaving a book.** Emptying the reader before the shelf was drawn was a black flash, then a shelf with no covers.
- **From the Home Screen icon on iOS the layout viewport is one status bar short of the screen.** It left a bar along the bottom before `html.standalone` was made taller.
- **A hidden bar is `visibility: hidden`, not only `opacity: 0`, and nothing in the readers uses `backdrop-filter`.** With `opacity: 0` alone, iOS Safari went on blurring what lay behind the see-through buttons, a frosted band across the top of the page.
- **The page-turn sound.** The recording had 0.66 s of silence before the turn, which was cut off. The first synthesized sound swept a band-pass upward and read as a whoosh; it became low-passed noise with a wandering loudness, a swell and a pat.
- **Pinch-zoom.** The browser's own zoom enlarged the whole app, moved everything drawn over the page, and sprang back on the next tap, so it was turned off for `zoomer`.
- **The light on a held word is a child of the page (or of the text) it is on.** On a fixed layer over the screen it drifted from the word in Safari.
