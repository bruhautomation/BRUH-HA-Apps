# Changelog

## 0.1.1

### Fixed

- An album you remove takes its device out of Home Assistant too. It stayed there as unavailable, and adding the same album again gave its entities names ending in `_2`. Restart Home Assistant once to load this.

## 0.1.0

### Added

- The first release. Paste the link to a shared album from Google Photos or iCloud, and its photos are copied to a folder in Home Assistant's media.
- Albums sync every hour, every 6 hours, once a day, or only when you ask.
- Choose the photo size, all photos or the newest 50 to 1,000, and whether videos come too.
- Photos taken out of the album are removed here too, or kept. Removed photos wait 30 days in `media/bruh-photos/.removed`.
- A Home Assistant integration: a photo count, the last sync, a sync problem sensor and a **Sync now** button for each album.
