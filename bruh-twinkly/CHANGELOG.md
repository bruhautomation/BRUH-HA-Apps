# Changelog

## 0.1.0

### Added

- First release. Twenty calm looks for Twinkly lights (whites, classic colors, gentle effects and a few special ones), an editor to make your own with a live 3D preview, a preview on the real lights, and the looks written into the lights' own memory so they keep playing without Home Assistant.
- Finds Twinkly lights on Home Assistant's network, or adds them by IP address. Works with trees, strings, curtains and icicles, RGB and RGBW, and firmware with one stored effect or many.
- The lights' memory, shown as what is stored and how full it is, with Play for each look, a list of looks to keep on the lights, and an optional switch that lets BRUH Twinkly make room by itself.
- The `bruh_twinkly` integration: a light (on, off, brightness) and a look picker for each set of lights, and the services `play_look`, `turn_on`, `turn_off`, `set_brightness`, `save_look`, `delete_look` and `get_status`.
