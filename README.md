![Rainy Studio — Wobkey Rainy75 Pro RGB](docs/img/rainy-studio.png)

# Rainy Studio 1.2.0-beta for Wobkey Rainy75 Pro

**Rainy Studio has been rewritten in Rust.** The Windows app now uses Slint for its interface, with a light keyboard in the light theme, a dark keyboard in the dark theme and a new color picker. The installer upgrades the previous Python edition in place. No Python or Rust installation is needed to run it.

[Русский](docs/README.ru.md) · [Release notes](docs/releases/1.2.0-beta.md) · [Downloads](https://github.com/GODIS00/RainyStudio/releases/tag/v1.2.0-beta) · [Build from source](docs/DEVELOPMENT.md)

[Website](https://rainy.godisko.fun/) · [User guide](https://rainy.godisko.fun/guide/) · [Code signing](docs/CODE-SIGNING.md)

[<img src="https://raw.githubusercontent.com/slint-ui/slint/master/logo/MadeWithSlint-logo-whitebg.png" alt="Made with Slint" width="160">](https://slint.dev/)

![A rainbow wave flows across a Rainy75 Pro as keypresses send ripples of light across the keys](docs/img/lighting.gif)

[Try the interactive keyboard](https://rainy.godisko.fun/)

| Effects | Layer studio |
|---|---|
| ![Effects](docs/img/effects-en.png) | ![Layer studio](docs/img/constructor-en.png) |

| Colors | Battery |
|---|---|
| ![Colors](docs/img/colors-en.png) | ![Battery](docs/img/battery-en.png) |

| Macros | Light theme |
|---|---|
| ![Macros](docs/img/macros-en.png) | ![Light theme](docs/img/light-en.png) |

| Keys | Shortcuts |
|---|---|
| ![Keys](docs/img/keys-en.png) | ![Shortcuts](docs/img/shortcuts-en.png) |

## Get started

This unofficial beta targets **Windows 10 and 11 x64** and the **Wobkey Rainy 75 Pro ANSI RGB** with the V0111 firmware family. Do not use the firmware patch on Lite, ISO or other models.

1. Quit the Python edition from its tray menu. Closing the window alone may leave it running.
2. On the releases page, look for **1.2.0-beta**. Run the setup EXE for a per-user installation or extract the entire portable ZIP and open `RainyStudio.exe`.
3. Connect the keyboard by USB and select **Esc** with **Fn + Tab**. For the 2.4 GHz receiver, select **F4**. Start with a built-in effect to check the connection.

### Coming from Python

The Rust app keeps its settings in `%LOCALAPPDATA%\RainyStudio\Rust`. On first use it can copy existing color profiles, mixes, macros, shortcuts and the original keymap backup. It leaves the Python files in place. Check startup, appearance and battery preferences after the upgrade.

## What you can do

- **Lighting.** Choose from 48 custom animations on V10, paint individual keys or combine effects in layers. Set colors and parameters per layer. Use the tray menu to switch mixes.
- **Keyboard memory.** Save up to five compatible mixes to the keyboard and assign **Fn + 1–5** to switch between them over USB or 2.4 GHz with the app closed. Audio and system load effects need the app running.
- **Keys and macros.** Remap the main and Fn layers, record macros, set global shortcuts and switch profiles by foreground application. Keep the app running for Windows shortcuts and PC macros.
- **Profiles.** Drop a `.rainy` file into the window to import colors, a mix or a layout. The app backs up the current layout in `backups` before importing a replacement. You can also export all settings.
- **Preferences.** Configure battery alerts and Windows startup. Switch between English, Russian, Polish, German, French, Spanish, Finnish and Italian without restarting.

## Firmware

| Installed firmware | Lighting support |
| --- | --- |
| Factory V0111 | 18 built-in effects. Remapping and macros also work without flashing. |
| Rainy Studio V8 | Per-key RGB and 35 custom animations. No automatic idle shutoff in this edition on V8. |
| V9 / V9.2 | The same 35 animations, plus keyboard-controlled idle shutoff. |
| V10 | All 48 custom animations, including the 13 new effects. |

**Flashing is optional and can disable the keyboard. Recovery may require a hardware programmer.** The Rust app has a V10 patch. The original Wobkey firmware is distributed separately.

1. Download **RGB Firmware (Standard/Pro)** from [Wobkey support](https://www.wobkey.com/pages/rainy_75_support). Do not run the downloaded file.
2. Connect by cable, select **Fn + Tab → Esc** and open **Settings → Firmware**. Select the downloaded file and check that the app recognizes it.
3. Choose V10 or restore factory V0111. Keep USB connected and the PC awake until the app confirms the CRC. Expect `2a239230` for V10 or `85e44b00` for V0111.

## Troubleshooting and privacy

If the keyboard is unavailable, quit the Python edition and check the connection under **Settings → Device**. Unavailable effects appear dimmed. If an audio effect is silent, check the reason shown next to **No sound**.

The settings folder contains `errors.log` and any damaged settings preserved with a `.broken` suffix. Macro steps are stored as plain text in `macros.json`. Avoid recording passwords and review exported files before sharing. The updater verifies an Ed25519 signature on the GitHub release checksums and checks the download against its SHA-256 hash.

[MIT license](LICENSE) · [Third-party notices](packaging/THIRD-PARTY.txt) · [Report an issue](https://github.com/GODIS00/RainyStudio/issues)
