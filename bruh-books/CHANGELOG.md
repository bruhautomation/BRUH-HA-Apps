# Changelog

## 0.1.1

### Added

- A Home button that stays on the screen in every book, whatever the bars are doing.
- Pinch to enlarge a picture-book page, drag to move it, double-tap to put it back. It stays enlarged when you tap.
- A video storybook can carry its music as a separate track that keeps playing while the page waits to be turned, and a page can keep moving while it waits (`music` and `hold` in a `.bruhbook`; see the documentation).

### Fixed

- The page turn no longer flashes in Safari.
- The light around a held word sits on the word in Safari, at any zoom.

## 0.1.0

### Added

- The first version: a bookshelf for the house, opened from Home Assistant's sidebar or by any tablet at `http://<your Home Assistant>:8109`.
- Video storybooks: a read-aloud video plays one page, stops before the page turns and waits for **Turn the page**. Where the pages turn is found when the video is added, and can be corrected under **Page turns**.
- Picture books from a PDF or a comic archive, with a page that turns like paper, as a two-page spread on a wide screen and one page at a time upright.
- A novel reader for EPUB and Markdown: paper, sepia and night themes, seven letter sizes, chapters, and time left in the chapter.
- Press and hold a word in a novel or a PDF picture book to hear it.
- A kids' shelf that hides the grown-ups' books, series that share a shelf, "Keep reading", and a star on finished books.
- Swipes, a tap you can feel on phones and tablets that allow it, and a Home Screen icon for iOS and Android.
- Books are added from the sidebar, or by copying files into `media/bruh-books`.
