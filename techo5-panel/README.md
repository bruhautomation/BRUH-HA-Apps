# BRUH Panel

TECHO5's Android tablet app, with one thing added: an add-on that ships inside the app can take the whole screen. It carries the room controls from [`bruh-cast/controls`](../bruh-cast/controls), so a wall tablet shows the same faders and keys an Echo Show does, drawn on the tablet at its own resolution.

This is not a Home Assistant app. It is an APK you install on a tablet.

## What is different from TECHO5's own app

- **Room controls are built in.** Android 10 and later do not run a program an app downloaded, so the add-on comes with the app. Switch it on or off on the tablet's setup page, under **System › Add-ons**.
- **A second surface.** The add-on sends its picture straight to the app, uncompressed, and only the part that changed.
- **The vibration motor.** Controls click under the finger on a tablet that has one.
- **Its own name.** The application id is `com.bruhautomation.panel`, so it installs beside TECHO5's app instead of failing to replace it.

Everything else is TECHO5's: the wake word, the clock, the dashboard, the Home Assistant device.

## Build it

You need Go, a JDK, Python 3, and the Android SDK with `platforms;android-34`, `build-tools;35.0.0` and `ndk;28.2.13676358`. Build-tools 34 fails under JDK 21.

```bash
export ANDROID_SDK_ROOT=/opt/android
export KEYSTORE=~/keys/panel.jks KEYSTORE_PASS_FILE=~/keys/panel.txt
techo5-panel/build.sh
```

The app looks for updates in this repository's `panel` release. Nothing is published there yet, so it finds none. Set `PANEL_UPDATE_URL` to look somewhere else.

The signing key is never in this repository. Android updates an app only with the key it was installed with, so losing it means uninstalling the app to install the next one.

## Move a tablet over

Only one of the two apps can run at a time: they use the same ports.

1. In TECHO5's app, save the settings file from the setup page, under **System**.
2. Install BRUH Panel and restore that file on its setup page. Passwords and keys are not in the file, so enter those again.
3. Force stop TECHO5's app and choose BRUH Panel as the home app.
4. In Home Assistant, delete the old ESPHome device and add the new one. The app makes up a new address for itself, so Home Assistant sees a new device. Give it the old name first to keep the old entity names.

To go back, choose TECHO5's app as the home app again. Its settings are untouched.

## Taking a newer TECHO5

`build.sh` pins one commit of each TECHO5 repository, and `patches/` holds the changes to each. Move the pin, apply the patch, fix what does not apply, run TECHO5's own tests (`go test -tags panel ./...` in `echod`, not as root), and write the patch again with `git diff`.

## License

MIT, as TECHO5 is. See [LICENSE](LICENSE).
