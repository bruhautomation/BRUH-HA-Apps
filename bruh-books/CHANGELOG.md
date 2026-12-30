# Changelog

## 0.1.22

### Fixed

- On a phone, the version number in the header no longer touches or slides under Add books. It sits under the name, and selecting it still opens the changelog. The Add books page had the same problem and is fixed too. (#3228)
- On a small tablet with a wide font, the header's buttons move to a second line instead of covering the version number. (#3228)

## 0.1.21

### Changed

- No longer marked experimental in the app store.

## 0.1.20

### Changed

- **Everything** says so when every book is on the kids' shelf. It looked the same as **Kids' shelf** before. (#3071)

### Fixed

- The line under a book is shown whole on a laptop. "read to you" was cut off on a video storybook that had been started. (#3072)

## 0.1.19

### Fixed

- The icon in the header and the browser tab is the app's own BRUH icon, the one the app store shows. It was a plain book. The Home Screen icon on a tablet has not changed.

## 0.1.18

### Changed

- The version number is in the header, on the shelf and on Add books. Select it to read the changelog. It was at the bottom of Add books before.

## 0.1.17

### Added

- The app's version is at the bottom of **Add books**. Select it to read the changelog.

## 0.1.16

### Changed

- A book's opening screen says which page it will open at, with Keep going and a smaller Start again, and Read again for a finished book. (#2999)

### Fixed

- A book left on its last page counts as finished: it shows Finished and its star, and no longer sits under Also started or in the Keep reading banner. (#2998)
- Video books always say "read to you" on the shelf, whether they are new, started or finished. (#3000)

## 0.1.15

### Added

- A shelf with more books than fit now has arrows beside its name to bring the rest into view. Swiping works as before. (#2894)

### Fixed

- Stars and snow no longer show through the panels and buttons as specks among the words. They still drift across the open sky. (#2892)
- The page slider in a picture book and the music sliders in Details are easier to press, and every button in Page turns is finger-sized on a touch screen. (#2893)
- On a phone, the first line of a book's title is no longer greyed out by the shadow of the cover above it. (#2896)
- Add books now shows how many pages each picture book has, and how many chapters each novel has. (#2895)

## 0.1.14

### Fixed

- Video books: with the picture filling the screen, the painting now stays still while the page turns, instead of shaking and swelling. Books already on the shelf update themselves. (#2947)

## 0.1.13

### Changed

- Kids' shelf and Everything are now two buttons side by side, with the one you are on marked. Going to Everything still asks the grown-up question. (#2616)
- Everything always shows Add books. On a tablet that can only read, pressing it says where books are added. (#2614)
- Books you have started say how far you are, such as Page 12 of 24 or 40% read, and the row under Keep reading is now called Also started. (#2612)

### Fixed

- Book titles on the shelf show in full: a title of about 45 characters is no longer cut short under a narrow cover. (#2617)

## 0.1.12

### Fixed

- **A book with a night sky on every page fills the screen without losing its first line.** The app took the part of the painting that never changes for the book's border, so the top of each page was cut off. Video books already on the shelf are looked at again once after this update, which takes a few minutes for each.

## 0.1.11

### Added

- **A book you removed can be put back.** **Add books** now ends with **Taken off the shelf**, with **Put back** beside each book for 30 days. A book you remove from now on comes back with its star and the page you were on. Before, you had to find its folder on the disk and know what to rename it to.

### Fixed

- **A file you drop in the library folder is not lost if the app stops while reading it.** Restarting or updating BRUH Books while it was making the book deleted the file. It is now read again when the app starts.
- **Chapters, Aa and a word you hold show again while a book fills the screen.** On a computer, on Android and in Safari on an iPad, a book opens in full screen, and everything the app draws over the page stayed behind it: Chapters and Aa seemed to do nothing, the arrow keys stopped working until Escape, and a held word was not shown large.
- **A folder with a `book.json` you wrote yourself cannot take the shelf down.** Copying an unzipped `.bruhbook` into the library folder made every tablet say the shelf was not answering, and could stop the app starting. Such a folder is now left off the shelf and named in the app's log.
- **Videos made from a folder of pictures play on a tablet.** ffmpeg makes them as 4:4:4 H.264, which only a computer plays, and Books kept them as they were: right pages, black picture on an iPad. They are converted now, and so is 10-bit H.264. Add such a video again to have it converted.
- **A video with an odd width or height can be converted.** It was refused with "This video could not be prepared for playing."
- **A PDF with no title of its own is named after its file.** The program that made it often leaves a placeholder, so books were shelved as *untitled* by *anonymous*, or as *Microsoft Word - something.docx*.
- **A Markdown novel has its chapters and its own name.** A file with one title and a heading for each chapter under it came out as a single chapter, and one with only chapter headings was shelved under the name of its first chapter. The first is now split at its chapters; the second is called what its file is called.
- **A Markdown file saved on Windows shows its first heading as a heading.** It was printed as "# Chapter One".
- **Phone photos stand the right way up.** Photographed drawings in a `.zip` or `.cbz`, and a photo used as a page or a cover, lay on their side with no way to turn them.
- **A video made of still pictures stops at every page.** One strong turn, usually from the title to the first page, made the app overlook the quieter ones, so a six-page book could play as two. For a book already on the shelf, open **Add books › Page turns**, press **Normal** and save.
- **A long video no longer uses up the memory while its pages are found.** A 90 minute one took close to a gigabyte, enough to stop the app on a small machine. It now takes less than a fifth of that.
- **Swiping at the end of a video does not start the last page again.** In a video with no page turns, any swipe sent it back to the beginning.
- **A chapter's title is printed once.** Books converted with Calibre showed it twice at the top of every chapter.
- **A book without a cover or an author no longer has "null" on its cover.**
- **A file with a wrong date is picked up from the library folder.** One dated in the future, from a camera with a wrong clock, was never taken, and nor was one with a very long name. If a file cannot be moved, the app's log says so.
- **Removed books are deleted after 30 days, and unfinished uploads after a day.** It only happened when the app started, so one that ran for months kept them all.
- **Saving page turns keeps the moving picture on the other pages.** In a book made for this app with a `hold` on its pages, moving one turn stopped them all.
- **Log level also covers the lines about page requests.** They were written at every level, *error* included, and *debug* hid some of them.
- **One page is "1 page".**

### Security

- **A bad reading position cannot break the shelf.** The port has no sign-in, and one malformed position sent to it by any device at home made every tablet say the shelf was not answering until a file was edited by hand. It is now ignored, and one saved earlier is repaired when the app starts.

## 0.1.10

### Added

- A video storybook that draws a decorated frame round its picture now fills the screen with the picture. BRUH Books finds it when the book is added and follows it as the camera moves, so the page stays still and large. A button at the top shows the whole video. Books already on the shelf are looked at once after this update, a few minutes in all.
- A picture book fills a phone held sideways. Drag, or tap the right side, to move down the page; a swipe turns it. A button at the top switches between filling the screen and the whole page, on any screen where the whole page leaves the sides empty.
- On an iPhone in Safari, a book's opening screen says how to lose the browser's bars.

### Changed

- The space round a book that is another shape than the screen is filled with a blurred, dimmed copy of its own picture instead of black or blue bars.
- A novel on a phone held sideways starts near the top of the screen instead of under an empty band.

### Fixed

- On a phone held sideways, the buttons, the page dots and a novel's words keep clear of the notch.

## 0.1.9

### Fixed

- On a phone, no page is wider than the screen any more: a title that is one long word breaks onto the next line, a wide cover shrinks to fit a book's opening screen, and the opening screen no longer slides sideways (#2475).
- On Add books, a book's full name shows, wrapping if it is long, and its buttons sit on their own line under it on a phone (#2475).
- The Page turns, Details and Remove buttons and a video book's page dots are now a full finger's size on a phone or touch screen. The dots get a line of their own above the reader's buttons on a phone (#2476).

## 0.1.8

### Changed

- The app's page link in the Home Assistant app store now opens its overview on bruhautomation.com (https://www.bruhautomation.com/bruh-books/) instead of its folder on GitHub.

## 0.1.7

### Added

- brAIn can look at BRUH Books: its development loop watches the app's log for faults and can photograph the shelf, the Add books screen and a book of each kind to review how they look. The pages it opens (`#/look/…`) show a screen and save nothing.

## 0.1.6

### Added

- **Details** on a video book with its own music track has two sliders: how loud the music is while the story is read, and while the page waits.

### Changed

- A book's music is a little louder under the reading voice (half, was 42%) and a little quieter while the page waits (85%, was full), unless the book or its sliders say otherwise.

## 0.1.5

### Changed

- A picture book runs to the very top of the screen. An iPhone or iPad does not let a Home Screen app hide the status bar (the clock and battery), so the page now goes under it instead of leaving a dark strip above the book.

## 0.1.4

### Changed

- Books on the shelf look like bound books: a spine hinge, rounded fore-edge corners, and the pages showing along the edge.
- Opening a book takes the whole screen where the browser allows it (an iPad does; an iPhone does not).

### Fixed

- A PDF laid out for printing as a folded booklet (a "PRINT" copy, with two pages on each sheet in folding order) is put back in reading order: the cover first, then pages 2 and 3 side by side, and so on. Booklets already on the shelf are remade when the app updates and keep their name, series and shelf.
- Going back to the shelf from a book no longer flashes black.
- From the Home Screen icon on an iPhone or iPad, the empty bar along the bottom of the screen is gone.

- A picture book whose first page is the back and front covers side by side now shows only the front cover on the shelf. Books already on the shelf are corrected when the app updates, and **Details › The cover is** chooses the whole page or either half by hand.

## 0.1.3

### Changed

- The page turn is now a recording of a real page, starting the instant the page moves. Your own `page-turn.mp3` in `media/bruh-books` still takes its place.

## 0.1.2

### Added

- Press and hold a book on the shelf to forget where you were in it and start it from the beginning.

### Changed

- A picture book fills the screen: the margins around it are gone and it runs to the bottom edge.
- The Home button steps away with the rest of the controls while you read; a tap on the page brings them back.
- The page-turn sound is a softer, duller rustle with the page landing at the end. To use a recording of your own, put it in `media/bruh-books` as `page-turn.mp3` (or `.wav`, `.m4a`).

### Fixed

- On an iPhone or iPad the top of the page no longer looks frosted: the hidden controls were still blurring what was behind them.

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
