# BRUH Panel (TECHO5's tablet app, forked)

BRUH Panel specifics: why the fork exists, how an add-on in the app takes the screen, the patches, and what has not been tried on a real tablet.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*). Read this file before changing what it covers.

- **Why it exists.** The room controls (`bruh-cast/controls`) need the whole screen and touch. TECHO5's tablet app ran add-ons only as WebAssembly under an interpreter, from a folder that needs root, and had no whole-screen lease. Android 10 and later refuse to run a program an app downloaded, so ours ships as a native library inside the APK.
- **The fork is two patches on two pinned commits** (`techo5-panel/patches/`, `build.sh`), not a copy of the source. The patches carry their own docs: `docs/addons-panel.md` in techo5 (add-ons in the app, `panel.take` with kind `app`) and `docs/screen-protocol.md` in techo5-panel (the second surface's records). The controls' half of the protocol is `bruh-cast/controls/screen/app.go`: change them together.
- **The picture never passes through the daemon.** The add-on writes changed rectangles to the app's socket, and the app copies them to the surface with the CPU, only where they changed. At most two frames are unanswered. Vibration goes on the same socket because API requests are rate limited.
- **Touch goes through the daemon**, as every touch does, because it decides which touches are the add-on's and which end the lease (the swipe down from the top, a voice turn, a call).
- **`com.bruhautomation.panel` is not TECHO5's id**, so it installs beside the official app and can be left again. Only one can run: same abstract sockets, same port 6053. The daemon finds its folder by the id, so the id is stamped into it (`layout.PackageName`).
- **The signing key is not in the repository.** An app signed with another key cannot update the installed one.
- **TECHO5 calls only private addresses "the home network"** (`IsPrivate`), which leaves out a house on 11.x.x.x. That stops its "install from a link", not the add-on in the app, which dials Cast itself.
- **Tested on an emulated Android 10 tablet at 1920x1200, without hardware acceleration**: opening from the clock's card, dragging a light, leaving to another app and back, the swipe out. **Not tried on a real tablet**: speed, the vibration motor, sound, a turn of the tablet under the controls.
