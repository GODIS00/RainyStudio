# Rust developer guide

Paths are relative to the project root. See the [user guide](../README.md) for setup.

## Source map

- `firmware/mix.c`, `keys.h`: copies from the Python repository (src/firmware), unchanged.
  `build.rs` swaps the lines that name hardware, `host.c` runs the rest for the preview.
- `tools/effects.py`: writes `src/effects.rs` (names, settings, palettes) and `tests/golden.txt`,
  the results `cargo test` compares with. Run it after a change of the effects there.
- `src/fx.rs`: keys, effects, engine. `src/link.rs`: the protocol. `src/pc.rs`, `src/sound.rs`:
  pressed keys, load, sound. `src/config.rs`: %LOCALAPPDATA%\RainyStudio\Rust\effects.json.
- `src/paint.rs`: the colouring, undo and profiles (colours.json there). On the first start it copies
  the profiles of the Python version and leaves its files as they are.
- `src/mix.rs`: the layers of the constructor, undo, the bytes the keyboard takes (mixes.json there; on
  the first start the mixes of the Python version are copied). `tests/mixes.txt` comes from Python too.
- `src/keys.rs`: what the keys do, undo, the layout files; `src/codes.rs` (made by tools/effects.py) has the
  names of all codes, `tests/codes.txt` proves that they are those of Python. How the keyboard was at first is
  in keymap-backup.json there, copied from the Python version if that has one, and is never overwritten.
- `src/macros.rs`: steps of macros, the 512 bytes the keyboard keeps, the plan for one write, macros.json there
  (copied from the Python version on the first start). `src/player.rs` plays those of the program (F13 to F24 start
  them), `src/recorder.rs` records keys, `src/macro_page.rs` and `ui/macros.slint` are the page. `tools/macros.py`
  writes `tests/macros.json`: what the Python version does with the same steps, recordings and writes.
- `src/shortcuts.rs`, `ui/shortcuts.slint`: the eight shortcuts of Windows (shortcuts.json there, copied from the Python
  version on the first start). `tools/shortcuts.py` writes `tests/shortcuts.json`: which words Qt takes for one.
- `src/system.rs`: what it asks of Windows: start with Windows, the light look, a single window,
  the program in front, file dialogs. `src/power.rs`: warnings and saving when the battery is low.
- `ui/app.slint`: the window, `ui/parts.slint`: its colours, buttons, sliders and so on, `ui/windows.slint`: menus and dialogs,
  `ui/tray.slint`: the sign beside the clock. Closing the window while an animation plays leaves
  the program there.
- `src/looks.rs`: .rainy files and the export of all settings. `src/journal.rs`: errors.log.
- `src/firmware.rs`: the images and the update over USB, `src/device.rs` and `ui/device.slint`: the pages for the firmware
  and the device, the first steps. The update runs on the thread of `src/link.rs`.
- `src/updater.rs`, `ui/updates.slint`: releases on GitHub. A file is only taken with the signature of the author's key.
- `src/tray.rs`: the menu of the sign beside the clock, a window of ours.
- `src/lang.rs`, `lang/table.json` (from languages.py of the Python version), `lang/extra.json` (what only this one says):
  Russian is the key. `@tr` in `ui` and `tr()` in `src` use the same files. Tests find words without a translation.
- `packaging`: `release.py pack` makes the installer and the portable archive from dist/RainyStudio.exe, with the
  licenses of all parts. The installer preserves the application ID used by the Python edition. Slint is used under its royalty-free
  license, which asks for the "Made with Slint" badge on the page people download the program from.

## Build and test

Building needs Rust (`x86_64-pc-windows-gnu`) and MinGW in PATH, for gcc, windres and dlltool:

    cargo test --locked
    cargo build --release --locked

`cargo test real_keyboard -- --ignored --nocapture` lights the real keyboard for a moment and reads
its LEDs back; close Rainy Studio first.

`cargo test real_macros -- --ignored --nocapture` in the same way only reads the macros there. `windows_brings` and `the_hook` press
F13, Ctrl+Alt+Shift+F12 and Pause on this computer.

With `--features shot` it never touches the keyboard; `RAINY_SHOT=file.ppm` saves a picture and quits.
`RAINY_FX=id|stock|stack`, `RAINY_MIX=N` (a ready mix), `RAINY_KEYS=file.json` and `RAINY_LAYER=0|1` (a layout), `RAINY_SHORTCUTS=file.json` (an exported file), `RAINY_MACROS=file.json` and `RAINY_VIEW=0|1` (use a copy, it is written), `RAINY_OPEN=page:N|section:N|menu:NAME|colour|name|gallery|storage`, `RAINY_CHARGING=1`, `RAINY_LIGHT=1`, `RAINY_OFFLINE=1`, `RAINY_LANG=0..7`, `RAINY_SWITCH=0..7`, `RAINY_STAGE=0..3`
choose what is on it, `RAINY_DRAG=x,y;x,y,x,y` clicks and drags first.

## Packaging the Rust beta

Use the GNU toolchain above. With the default Cargo target directory, copy the release executable into the staging directory and run the packager with Python 3 and Inno Setup 7 installed. The application version comes from Cargo.toml.

```powershell
New-Item -ItemType Directory -Force dist
Copy-Item target/release/rainy-studio.exe dist/RainyStudio.exe
python packaging/release.py pack
```

For a release, download the verified Actions artifact to a clean `dist` directory. Check both file hashes against the run log. On the maintainer's machine, use `python packaging/release.py seal` with the cryptography package and the existing Ed25519 key outside the repository. Publish the unchanged EXE and ZIP together with `SHA256SUMS.txt` and `SHA256SUMS.txt.sig`. Keep the Made with Slint attribution on the download page.
