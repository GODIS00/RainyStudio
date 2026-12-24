![Rainy Studio — Wobkey Rainy75 Pro RGB](docs/img/rainy-studio.png)

# Rainy Studio — Wobkey Rainy75 Pro RGB lighting software & firmware

[Download for Windows](https://github.com/GODIS00/RainyStudio/releases/latest) · [Website](https://rainy.godisko.fun/) · [User guide](https://rainy.godisko.fun/guide/) · [Русский](docs/README.ru.md) · [Release notes](docs/releases/1.2.0-beta.md)

**Rainy Studio 1.2.0-beta** is a Windows editor for the **Wobkey Rainy 75 Pro**. Use factory firmware V0111 to record macros, remap keys and control 18 built-in effects. With Rainy Studio V10, you can also paint individual keys and save up to five lighting mixes for playback over USB or 2.4 GHz with the app closed.

![A rainbow wave flows across a Rainy75 Pro as keypresses send ripples of light across the keys](docs/img/lighting.gif)

[Try the interactive keyboard](https://rainy.godisko.fun/). Click a key to send a ripple of light across the board.

| Effects | Layer studio |
|---|---|
| ![Effects](docs/img/effects-en.png) | ![Layer studio](docs/img/constructor-en.png) |

| Per-key colors | Battery settings |
|---|---|
| ![Per-key colors](docs/img/colors-en.png) | ![Battery settings](docs/img/battery-en.png) |

| Macros | Light theme |
|---|---|
| ![Macros](docs/img/macros-en.png) | ![Light theme](docs/img/light-en.png) |

> An unofficial project, not affiliated with Wobkey. This is a beta tested on a single keyboard. You install the firmware at your own risk.

## Features

- 48 animations: flowing colors, a night city, a black hole, key reactions, a light show to your music, system load. Plus the 18 factory ones.
- 15 ready-made mixes and a constructor with up to six layers. Drag to reorder colors and undo layer edits.
- Per-key painting, gradients, saved profiles, .rainy files to share a look.
- Key remapping on the main and Fn layers.
- Record keystrokes or build macros step by step. Edit VIA macros and export them to a file.
- Choose Dark, Light or Same as Windows under **Settings → General**. The theme changes immediately.
- A lighting profile for each program, global shortcuts.
- Battery level, alerts, lights off when nobody types.
- Eight languages.

## Macros

Open **Macros → New macro**. Choose **Record keys** or add steps manually. Drag to reorder steps and press Ctrl+Z to undo. **Test** plays the macro once after three seconds. Switch to the target window during the countdown. Under **Key**, pick a layer and click a key on the diagram.

| | In the keyboard | Through the app |
|---|---|---|
| Capacity | 16 macros sharing 496 bytes | 12 assignments using F13–F24 |
| Steps | Keys, shortcuts, pauses and Latin text typed using the active layout | Also Unicode text, mouse actions, media keys, apps and websites |
| Playback | Once, even with the app closed | Once, a set number of times, while held or until toggled off |

The editor explains when a step requires the app. With app macros assigned, closing the window keeps Rainy Studio in the tray. Choose **Stop macros** to stop app playback or **Exit** to quit.

**Onboard playback limitation.** Let one macro finish before starting another. Interrupting one can leave a key held down. Press and release that key to clear it.

Use **Settings → Configurations → Macros** to transfer macros. Imported macros have no key assignments. Review their steps before testing or assigning them. Shared `.rainy` files exclude macros.

## Requirements

- Rainy 75 Pro ANSI with RGB and factory firmware **V0111**. Other versions, ISO and Lite are not supported, and the app refuses to flash them.
- Windows 10 or 11, 64-bit.

## Installation

1. Download one of the two files from the [releases](https://github.com/GODIS00/RainyStudio/releases) page:
   - `RainyStudio-…-setup.exe`: the installer. It needs no administrator rights, adds the app to the Start menu, and the app starts faster.
   - `RainyStudio-…-portable.zip`: the archive. Unpack it and run `RainyStudio.exe`.

   The executables have no Windows code signature yet, so SmartScreen may warn about an unknown publisher. Before running the file, compare the output of `Get-FileHash FILE` in PowerShell with `SHA256SUMS.txt` from the same release. If the hashes differ, do not run the file.
2. Connect the keyboard with a cable and select USB with **Fn + Tab → Esc**.
3. For per-key RGB and custom animations, see [Firmware](#firmware). Skip flashing for built-in effects, remapping, macros and themes.

The app starts in the language of your Windows if it knows it, otherwise in English. You can change it in the settings.

## Save a mix on V9 and V10

In the constructor, save to the keyboard, choose a slot and keep the keyboard powered for at least five seconds after saving. Assign Fn + 1 through Fn + 5 to switch mixes. Existing bindings are preserved. Press the active combination again to return to the built-in effect. Audio and system load effects still need the app.

## Firmware

This build includes **V10**. The 13 animations added in 1.2.0 need it. Everything else also works on V9.2, so updating the firmware is up to you. App updates never flash the keyboard automatically.

This repository does not contain Wobkey's firmware. It holds only our add-on, and the app takes the factory image from the official file.

1. Open the firmware section on the [Wobkey website](https://www.wobkey.com/pages/rainy_75_support) and download RGB Firmware for Standard/Pro. Do not run it.
2. The setup assistant opens on the first start. Later you find it in Settings → Device. Click Choose file… and pick the downloaded file.
3. Accept the risk, click Install and keep the cable connected until the app confirms CRC `2a239230`.

An interrupted update can disable the keyboard. [Recovery over SWS](https://github.com/scholzri/rainy75-zmk/blob/main/docs/recovery.md) needs a hardware programmer. The receiver keeps its own firmware.

**Back to the factory firmware:** click Factory V0111 in Settings → Firmware, its CRC is `85e44b00`. The same from source:

```powershell
python src/firmware/update.py --source "RGB Firmware 20240121 (Standard Pro Versions).exe" --install stock
```

## If something does not work

The app writes errors and lost connections to `errors.log`. Open its folder in Settings → General → Error log. Easier still, save a report in Settings → Device → Save report…: it includes the log and the facts about the keyboard. Attach the file to your report and mention the app version, shown at the bottom left of the settings. The log contains no key presses, and the path to your user folder is cut out.

## Data and privacy

While you record a macro, Rainy Studio captures keystrokes even in other windows. Stop recording before entering passwords. Macro steps are stored **in plain text** in `%LOCALAPPDATA%\RainyStudio\macros.json`. Full settings exports and pre-update backups include macros. Resetting the app preserves them.

Audio is processed locally. Update checks contact GitHub manually or once a day if enabled. Daily checks are off by default. Macro steps are not sent to GitHub. Playing a macro can open a website or start an application.

## Code signing policy

Releases are not signed for Windows yet. The [code signing policy](docs/CODE-SIGNING.md) describes how release files are built, what will be signed and who approves it.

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
