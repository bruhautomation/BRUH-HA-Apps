# BRUH Photos specifics

How the two kinds of link are read, what a sync may remove and when, folders and file names, the integration, what is untested.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing what it covers; add a rule here, in two or three sentences, not in `CLAUDE.md`.

## Reading an album (`panel/sources.py`)

- **There is no API for this.** Google's Library API has only ever listed a signed-in person's own albums, and Apple has none, so both readers ask for what the album's public page asks for. When one breaks, open the album in a private window and compare.
- **Google**: the page's `AF_initDataCallback` data is `[_, items, next page token, about, …]`; `google_page` finds it by the album's key (`AF1Qip…`), not by its `ds:1` name. 300 items come with the page; the rest come from `batchexecute` (`snAcKc`) with the token. `about[21]` is how many items the album has, which is how a short read is known (`Album.whole`). An empty album has `null` for its items and 0 there.
- An item's key is its own id and does not change. `76647426` in its last field marks a video. `=d` on its address is the picture as shared, `=w3840-h3840` fits it in that box (never enlarged), `=dv` is the video. A crop or a turn made in Google Photos is seen by its new width and height; any other edit is not.
- **iCloud** (`icloud.com/sharedalbum/#…`): `sharedstreams` answers 330 with the album's own server, then the whole album. Download addresses last minutes, so they are asked for per batch of 25. Apple keeps at most a 2,048 px copy of a photo and 720p of a video in a shared album: "As shared" cannot be better than that.
- **`photos.icloud.com/shared/album/…` (made in iOS 27 and later) is refused in a sentence.** It is a CloudKit share (`records/resolve` with the short GUID), and there was no live album to write the reader against.
- **Every hop is checked against `ALLOWED`**, redirects included, because the app sits on the apps' internal network and a link is typed by a person. 429 is `Busy`: it ends the sync, as every later download would be refused too.

## What a sync may do to files (`panel/sync.py`, `tests/test_photos.py`)

- **Only files in `/data/albums/<id>.json` are ever moved, replaced or removed.** A person may keep other files in the same folder.
- A photo is gone only after two whole reads in a row without it. An album that reads as empty after it had photos changes nothing and says so. A read that is short removes nothing.
- Nothing is deleted at once: `_bin` moves it to `media/bruh-photos/.removed/<folder>` for 30 days. Home Assistant's media browser leaves out names that start with a dot.
- A photo that is still in the album but no longer asked for (the newest 100, videos off) goes at the next sync, under the same **Remove it here too** setting.
- Names are `YYYY-MM-DD_HH-MM-SS_<10 hex of the key>`, in the clock of where it was taken, so a folder sorts by date and a reinstall, whose record is lost, takes its files back by name instead of downloading them again.
- A download goes to a `.bruh-photos-` scratch file in the same folder and is renamed when its length is right. Downloading stops under 2 GB free: Home Assistant itself fails on a full disk.
- **Disk work goes through `in_thread`, not `asyncio.to_thread`**: a cancelled sync (Stop, Settings) must wait for the thread, or it writes into the next file opened under that number.
- One album syncs at a time. After a problem the next try is in an hour, or sooner if the album syncs more often.

## The page and the integration

- The page shows the family's photos and the links to their albums, so `guard` refuses other apps even a read, like Boxes. `/api/ha/summary` never carries a link.
- An album that is gone from a good answer takes its device out of the registry (`__init__.py`, `drop_removed`), before the platforms add anything: a device left behind holds its entity names, and the same album added again was `_2`. An app that does not answer removes nothing.
- The integration has no services: pressing an album's **Sync now** button is the action, and the photo count going up is the event.
- brAIn does not list this app yet (`devloop/siblings.py`, `checks/audit.py` `OWN_DOMAINS`), which needs a brAIn release. It should never photograph the page.

## Untested

- Installed on a real Home Assistant on the day of the first release: the AppArmor profile, discovery and the sidebar page work there. Network storage under `/media` has not been tried.
- Google may send a browser in the EU to a consent page first. That is answered with a sentence, not handled.
