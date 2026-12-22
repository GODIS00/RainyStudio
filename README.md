![Rainy Studio — Wobkey Rainy75 Pro RGB](docs/img/rainy-studio.png)

# Rainy Studio — Wobkey Rainy75 Pro RGB lighting software & firmware

[Download for Windows](https://github.com/GODIS00/RainyStudio/releases/latest) · [Website](https://rainy.godisko.fun/) · [Русский](docs/README.ru.md)

**Rainy Studio 1.0.0-beta** lets you configure 18 built-in effects, keys and the knob on the Wobkey Rainy 75 Pro with factory firmware V0111. With **V9**, the keyboard stores up to five mixes and plays them over USB or 2.4 GHz with the app closed.

![Effects](docs/img/effects-en.png)

> An unofficial project, not affiliated with Wobkey. This is a beta tested on a single keyboard. You install the firmware at your own risk.

## Features

- 35 animations: flowing colors, key reactions, an equalizer, system load. Plus the 18 factory ones.
- 15 ready-made mixes and a constructor with up to six layers. Drag to reorder colors and undo layer edits.
- Per-key painting, gradients, saved profiles, .rainy files to share a look.
- Remapping of keys and the knob on the main and Fn layers.
- A lighting profile for each program, global shortcuts.
- Battery level, alerts, lights off when nobody types.
- Eight languages.

| Constructor | Colors |
|---|---|
| ![Constructor](docs/img/constructor-en.png) | ![Colors](docs/img/colors-en.png) |

## Requirements

- Rainy 75 Pro ANSI with RGB and factory firmware **V0111**. Other versions, ISO and Lite are not supported, and the app refuses to flash them.
- Windows 10 or 11, 64-bit.

## Installation

1. Download one of the two files from the [releases](https://github.com/GODIS00/RainyStudio/releases) page:
   - `RainyStudio-…-setup.exe`: the installer. It needs no administrator rights, adds the app to the Start menu, and the app starts faster.
   - `RainyStudio-…-portable.zip`: the archive. Unpack it and run `RainyStudio.exe`.

   The executables have no Windows code signature, so Windows may show a SmartScreen warning.
2. Connect the keyboard with a cable and select USB with **Fn + Tab → Esc**.
3. For per-key RGB and custom animations, install V9 below. Skip this step for built-in effects and remapping.

The app starts in the language of your Windows if it knows it, otherwise in English. You can change it in the settings.

## Save a mix on V9

In the constructor, save to the keyboard, choose a slot and keep the keyboard powered for at least five seconds after saving. Assign Fn + 1 through Fn + 5 to switch mixes. Existing bindings are preserved. Press the active combination again to return to the built-in effect. Audio and system load effects still need the app.

## Firmware

This repository does not contain Wobkey's firmware. It holds only our add-on, and the app takes the factory image from the official file.

1. Open the firmware section on the [Wobkey website](https://www.wobkey.com/pages/rainy_75_support) and download RGB Firmware for Standard/Pro. Do not run it.
2. The setup assistant opens on the first start. Later you find it in Settings → Device. Click Choose file… and pick the downloaded file.
3. Accept the risk, click Install and keep the cable connected until the app confirms CRC `913041d0`.

An interrupted update can disable the keyboard. [Recovery over SWS](https://github.com/scholzri/rainy75-zmk/blob/main/docs/recovery.md) needs a hardware programmer. The receiver keeps its own firmware.

**Back to the factory firmware:** click Factory V0111 in Settings → Firmware, its CRC is `85e44b00`. The same from source:

```powershell
python src/firmware/update.py --source "RGB Firmware 20240121 (Standard Pro Versions).exe" --install stock
```

## If something does not work

The app writes errors and lost connections to `errors.log`. Open its folder in Settings → General → Error log. Easier still, save a report in Settings → Device → Save report…: it includes the log and the facts about the keyboard. Attach the file to your report and mention the app version, shown at the bottom left of the settings. The log contains no key presses, and the path to your user folder is cut out.

## Data and privacy

The app does not go online on its own. It contacts GitHub only, and only when you click Check for updates or switch on Check once a day in Settings → Updates; the daily check is off by default. It sends nothing about you or the keyboard, though GitHub sees your IP address like any website does. Settings and the error log are stored in `%LOCALAPPDATA%\RainyStudio`. They stay there after the app is removed, together with the backup of the key layout. Key presses are polled only for animations and for switching the lights off, and are never recorded or sent anywhere. Sound for the equalizer is processed locally too.

## Building from source

You need Python 3.14.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r packaging/requirements-dev.txt
python src/studio.py                              # run
python -m unittest                                # tests, no keyboard needed
python tests/verify.py                            # firmware check in a RISC-V emulator
pyinstaller packaging/RainyStudio.spec            # dist/RainyStudio.exe
python packaging/release.py                       # installer, archive, their hashes and signature in dist (needs the author's key)
```

The installer needs [Inno Setup 7](https://jrsoftware.org/isdl.php).

The tests and the firmware check need the factory image. Pass the official file once: `python src/firmware/update.py --source FILE`. Without it most of the tests are skipped.

The firmware code is in `src/firmware/rainy.S` and `src/firmware/mix.c`. After changing effect parameters in `fx.py` run `python src/firmware/keys.py` first. `python src/firmware/build.py` rebuilds the patch and prints its hash, which goes into `src/firmware/update.py`.

## Credits

- [scholzri/rainy75-zmk](https://github.com/scholzri/rainy75-zmk): documentation of the update format and recovery.
- [Nunito](https://github.com/googlefonts/nunito), the interface font, SIL OFL 1.1.
- Early versions of the interface used the optics of [0kzh/glisse](https://github.com/0kzh/glisse) and [nikdelvin/liquid-glass](https://github.com/nikdelvin/liquid-glass).

The code is released under the [MIT](LICENSE) license. Library licenses are listed in [THIRD-PARTY.md](docs/THIRD-PARTY.md).
