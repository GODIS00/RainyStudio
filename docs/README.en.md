# Rainy Studio

[Русский](../README.md)

A lighting editor for the **Wobkey Rainy 75 Pro** keyboard and an add-on to its firmware. The keyboard draws the effects itself, so they stay smooth over the cable and over the 2.4 GHz receiver.

![Effects](img/effects-en.png)

> An unofficial project, not affiliated with Wobkey. This is a beta tested on a single keyboard. You install the firmware at your own risk.

## Features

- 35 animations: flowing colors, key reactions, an equalizer, system load. Plus the 18 factory ones.
- 15 ready-made mixes and a constructor with up to six layers. Five of them fit into the keyboard, play without the app and switch with Fn + 1…5.
- Per-key painting, gradients, saved profiles, .rainy files to share a look.
- Remapping of keys and the knob on the main and Fn layers.
- A lighting profile for each program, global shortcuts.
- Battery level, alerts, lights off when nobody types.
- Eight languages.

| Constructor | Colors |
|---|---|
| ![Constructor](img/constructor-en.png) | ![Colors](img/colors-en.png) |

## Requirements

- Rainy 75 Pro ANSI with RGB and factory firmware **V0111**. Other versions, ISO and Lite are not supported, and the app refuses to flash them.
- Windows 10 or 11, 64-bit.

## Installation

1. Download one of the two files from the [releases](https://github.com/GODIS00/RainyStudio/releases) page:
   - `RainyStudio-…-setup.exe`: the installer. It needs no administrator rights, adds the app to the Start menu, and the app starts faster.
   - `RainyStudio-…-portable.zip`: the archive. Unpack it and run `RainyStudio.exe`.

   The files are not signed, so Windows may show a SmartScreen warning.
2. Connect the keyboard with a cable and select USB with **Fn + Tab → Esc**.
3. Install the firmware as described below. Without it the app sees the keyboard but cannot control its lighting or keys.

The app starts in the language of your Windows if it knows it, otherwise in English. You can change it in the settings.

## Firmware

This repository does not contain Wobkey's firmware. It holds only our add-on, and the app takes the factory image from the official file.

1. Open the firmware section on the [Wobkey website](https://www.wobkey.com/pages/rainy_75_support) and download RGB Firmware for Standard/Pro. Do not run it.
2. The setup assistant opens on the first start. Later you find it in Settings → Device. Click Choose file… and pick the downloaded file.
3. Accept the risk, click Install and keep the cable connected until the app confirms CRC `1f947630`.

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

The code is released under the [MIT](../LICENSE) license. Library licenses are listed in [THIRD-PARTY.md](THIRD-PARTY.md).
