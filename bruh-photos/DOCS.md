# BRUH Photos

The full guide, with pictures, is at
[bruhautomation.com/bruh-photos](https://www.bruhautomation.com/bruh-photos/).

## Add an album

1. Get the album's link.
   - **Google Photos**: open the album, select **Share**, then **Create link**.
     The link starts with `photos.app.goo.gl`.
   - **iCloud**: open the shared album, turn on **Public Website**, then share
     its link. The link starts with `www.icloud.com/sharedalbum`.
2. Open **Photos** in Home Assistant's sidebar and paste the link.
3. Select **Look at the album**. BRUH Photos says how many photos it found.
4. Check the folder and the settings, then select **Start syncing**.

The photos are in **Media › My media**, in the folder you chose.

Anyone who has an album's link can see the album. That is how both services
share by link, and it is why BRUH Photos needs no sign-in.

## Settings for each album

| Setting | Choices | Starts as |
|---|---|---|
| Name | Any | The album's title |
| Folder | Any folder inside `media` | `bruh-photos/<title>` |
| Photo size | As shared, up to 3840 pixels, up to 1920 pixels | As shared |
| Which photos | All, or the newest 50, 100, 250, 500 or 1,000 | All |
| Sync | Every hour, every 6 hours, once a day, only when I ask | Every 6 hours |
| When a photo leaves the album | Remove it here too, keep it here | Remove it here too |
| Videos too | On or off | Off |

Changing the folder moves the photos. Changing the size downloads them again.

## What it removes, and when

- BRUH Photos only touches files it saved itself. Other files in the folder
  are left alone.
- A photo is removed after two syncs in a row do not find it in the album.
- Removed photos go to the hidden folder `media/bruh-photos/.removed` and are
  deleted after 30 days.
- If an album suddenly reads as empty, nothing is removed.
- A photo you delete from the folder yourself comes back at the next sync.
  Take it out of the album instead.
- Downloading stops when less than 2 GB is free.

## In Home Assistant

The app installs an integration called BRUH Photos. Restart Home Assistant
once, then add it under **Settings › Devices & services**. Each album gets:

| Entity | What it says |
|---|---|
| Photos | How many files the folder holds. Its attributes name the folder and its media source address |
| Last sync | When a sync last finished without a problem |
| Sync problem | On when the last sync failed, with the reason |
| Sync now | A button that syncs the album |

### Actions

| Action | What it does |
|---|---|
| `bruh_photos.get_albums` | Answers with every album: its photo count, folder, last sync, problem and settings. Never its link |
| `bruh_photos.sync_album` | Syncs `album`, or every album when you leave it out |
| `bruh_photos.stop_sync` | Stops a sync of `album` that is running |
| `bruh_photos.add_album` | Adds the album at `link`, with any of the settings below |
| `bruh_photos.change_album` | Changes the settings you give for `album`, then syncs it |
| `bruh_photos.remove_album` | Takes `album` off the list. `photos: keep` (the default) leaves the files, `remove` deletes them after 30 days |

`album` is its name, part of its name, or its id. The settings are `name`,
`folder`, `size` (`original`, `large`, `medium`), `newest` (0 for all, 50, 100,
250, 500 or 1000), `videos`, `sync` (`hourly`, `every_6_hours`, `daily`,
`when_asked`) and `when_removed` (`remove`, `keep`). Adding, changing and
removing an album needs an administrator; an automation may do it too.

### With brAIn

BRUH Photos does not need brAIn. With both installed, you can ask brAIn how your
albums are doing, or to add, change, sync or remove one. By voice it only reads
and syncs.

## App options

| Option | What it does | Default |
|---|---|---|
| Home Assistant integration | Installs the integration above | On |
| Log level | How much the app's log says | info |

## Limits

- **iCloud links from iOS 27 and later** start with
  `photos.icloud.com/shared/album`. BRUH Photos cannot read them yet.
- iCloud keeps smaller copies in a shared album: up to 2,048 pixels for a
  photo and 720p for a video.
- Google and Apple do not publish a way to read shared albums. BRUH Photos
  reads the album's public page, so a change they make can stop syncing until
  the app is updated. **Sync problem** turns on when that happens, and the
  photos you have stay.
- A photo cropped or rotated in Google Photos is downloaded again. Other edits
  made after it was synced are not noticed.
- An album is one-way: nothing is ever sent to it.
