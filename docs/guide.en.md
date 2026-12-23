# Rainy Studio 1.2.0-beta user guide

[Effects](#effects) · [Layer studio](#layer-studio) · [Colors](#colors) · [Keys](#keys) · [Macros](#macros) · [Shortcuts](#shortcuts) · [Settings](#settings) · [Battery](#battery) · [Appearance](#appearance) · [Reconnecting](#reconnecting) · [Русский](guide.md)

## Effects

With factory firmware V0111, you can use the 18 built-in effects, remap keys, record macros and change the app theme. Per-key colors, Layer studio and the battery indicator require Rainy Studio firmware. This release includes [V10](../README.md#firmware).

![Black hole in the Effects tab with its palette, speed and size controls](img/effects-en.png)

**Built-in effects** run on the keyboard. Changing the effect, brightness or speed takes effect immediately. Rainy Studio reads the LED buffer and smooths the transitions between frames in the preview.

**PC effects** include 48 animations that can respond to keystrokes, music or system load. Try **Find effect** to search by name. Each of these four effects has an adjustable palette and speed.

| Group | Effects to try |
|---|---|
| PC · Flow | Double helix and Water glints |
| PC · Motion | Bouncing lights |
| PC · Keypress | Select Discharge and press a letter to send light along its row. |

Version 1.2.0 adds 13 more. Stained glass, Pendulums and Kaleidoscope are in PC · Flow, Gravity in PC · Keypress, Light show in PC · Music, the rest in PC · Motion. They need firmware V10 and are grayed out on V9.2.

Check the preview, then click **Start on keyboard**. **Stop** returns to the built-in effect. If you exit Rainy Studio during playback, the saved mix or built-in effect returns after eight seconds.

### How playback works

- **V8 and later** render up to 30 frames per second on the keyboard over USB or 2.4 GHz. The app sends effect settings and live levels for music and system effects. Playback does not write to flash memory. The PC generates its own preview, so random sparks can appear on different keys.
- **V7 and earlier** receive individual frames from the app. The 2.4 GHz receiver typically delivers 3–4 frames per second, slower than USB. The preview shows the last confirmed target frame at the selected brightness. V5 blends colors between frames, so the keys may briefly show a different shade.

## Layer studio

Open **Effects → Layer studio**. The bottom layer sets the background. Each layer above it adds an effect to the keys you choose.

For a first mix, start with **Aurora** across the keyboard. Add **Solid color** on WASD in **Normal** mode, then put a keypress effect on top in **Screen** mode.

![Layer studio with Trail, Confetti and Fire stacked in the Campfire mix](img/constructor-en.png)

- **Add and arrange layers.** Click **+** to add an effect or **×2** to make an independent copy. Drag a layer or use the up and down arrows to move it. Clear its checkbox to hide it temporarily or click **−** to remove it. A mix can contain up to six layers.
- **Adjust a layer.** Choose its effect, key group, blend mode and opacity. Controls below the keyboard apply to the selected effect. Brightness applies to the whole mix.
- **Choose individual keys.** Click or drag across the keyboard diagram. If all keys are selected, the first click isolates one key. Click a selected key to remove it. Removing the last key restores the layer to the whole keyboard.
- **Edit the palette.** Drag a swatch in **Colors** to reorder it. Click to change the color or right-click to remove it.
- **Undo and redo.** Use the curved arrows above the layer list or Ctrl+Z and Ctrl+Y. The app keeps up to 50 changes for the current session.
- **Try a preset.** Choose **Open → Ready-made mixes…** to preview 15 animated mixes. Click one to edit it. **Disco** uses live PC audio and requires the app to stay open.
- **Keep a copy on your PC.** Click **Save** and name the mix. Use **Open** to load or delete a saved mix. You can keep up to 32 mixes.

If a PC effect is already running, edits appear on the keyboard immediately. Otherwise, click **Start on keyboard**. Leave Rainy Studio running for live playback. You can minimize it to the system tray.

### Play a mix without the app

With V7 or later, click **Save to keyboard** to store a mix on the keyboard. It plays over USB or 2.4 GHz with Rainy Studio closed and resumes after a power cycle.

**Keep the keyboard powered on for at least five seconds after saving.** The firmware checks the mix during playback. If you interrupt this check, the mix will not start the next time you turn on the keyboard. Save it again.

- Equalizer, bass, volume and system load layers need PC data. Rainy Studio warns you and saves the remaining layers.
- **Breathing colors** captures your per-key colors at the time you save.
- On V9 and later, **Save to keyboard** opens five memory slots. You can activate, replace or reopen any stored mix in Layer studio. Reopening **Breathing colors** also restores all 81 saved colors to the editor.
- **Assign Fn + 1…5** maps the number keys to the five slots and preserves existing assignments. The selected number lights up for one second. Press the same shortcut again to return to the built-in effect. You can also assign **Next mix** and **Mix on / off** under **Keys → Mixes**.
- Pressing a mix key stops PC playback and clears the active per-key colors. Starting a PC effect over a saved mix temporarily hides the mix. It returns a few seconds after you exit the app.
- A mix follows the built-in effect that was active when you saved it or selected it with a key. Changing effects on the keyboard hides the mix until you switch back. Choosing another built-in effect in the app or clicking **Built-in effects** turns the mix off.

## Colors

The connection indicator at the top shows the active mode. Press Fn+Tab until F4 lights up for the 2.4 GHz receiver or Esc for USB. On first use, Rainy Studio adds your previous draft to the library as **My profile**. Click **Apply** or press Ctrl+Enter to send the entire layout.

![Colors tab with the Sunset profile and the color picker on the right](img/colors-en.png)

- **Brush** paints keys. **Eraser** turns them off. Right-click a key to sample its color. Enter a HEX value, click **RGB** or use the color picker.
- **Select** lets you drag a rectangle. Hold Ctrl to add or remove individual keys. Quick selections include WASD, arrows, F1–F12 and digits. Click **Fill selection** for a solid color. Esc clears the selection. Delete turns off the selected keys.
- **Gradient** uses the two swatches at the top of the color panel. Set each color, then drag across the keyboard in the direction you want. If you have a selection, only those keys change.
- Ctrl+Z and Ctrl+Y undo and redo edits. Profile brightness combines with hardware brightness. If the keyboard lighting is off or brightness is zero, the colors will stay dark.
- Ctrl+S saves a named profile with its brightness. Use the **…** menu to import, export or delete profiles. The JSON file contains all 81 original colors for compatibility with the first release. Local settings are in `%LOCALAPPDATA%\RainyStudio`.
- **Apply while painting** sends edits after a short pause. **Built-in effects** turns off live painting and clears the last profile queued for automatic restore.

## Keys

Remap keys on the base and Fn layers. The keyboard stores each change in memory. Fn itself is protected.

1. Select **Base layer** or **Fn layer**.
2. Click a key on the diagram.
3. Search for an action, browse the categories or click **Press a key** and press the desired key. Press Esc twice to cancel. Categories cover letters, digits and symbols, F1–F24, controls, modifiers, the number pad, media, system, browser, mouse, languages, layers, lighting and connections.
4. For a combination such as Ctrl+C, select a modifier under **With** and then choose the key. Options include Ctrl, Shift, Alt, Win and **Right** for right-side modifiers.

Rainy Studio reads each assignment back to verify it. Changed keys have orange labels. Purple marks keys with their own Fn function. Teal marks protected keys, including Fn on both layers and reset, Bluetooth 1–3, 2.4 GHz, connection switching, polling rate and service functions on the Fn layer.

The firmware uses QMK 0.19+ keycodes. Test less common mappings such as mouse, browser, language and shortcut actions by pressing the key. A successful readback confirms the saved code, but firmware support varies.

The first time Rainy Studio reads the layout, it saves `%LOCALAPPDATA%\RainyStudio\keymap-backup.json`. **Default** restores one key. **Restore mappings** restores the whole layout. **Undo** or Ctrl+Z reverses up to 20 changes in the current session. Before writing, the app checks that the current layout matches what it expects.

## Macros

A macro runs a sequence of actions with one key. It can type text, send shortcuts, pause, click the mouse or launch programs. Open **Macros → New macro**.

**Before recording, close windows that contain sensitive information.** Rainy Studio also captures keystrokes in other windows while recording. Click **Stop recording** before entering a password.

![Macro editor with the steps and playback controls](img/macros-en.png)

1. Click **Record keys** or add steps manually. Drag, edit, duplicate or delete steps as needed. Ctrl+Z undoes the last change. Choose **Pauses as recorded**, **Equal pauses** or **No pauses**.
2. Click **Test**. You have three seconds to switch to the target window before the macro plays once.
3. Open **Key**, choose a layer and click a key on the diagram. Rainy Studio writes the assignment to the keyboard. If you chose **In the keyboard**, it also writes the macro steps. Click the same key again to remove the assignment and restore its normal action.

If you edit the steps later, click **Save to keyboard** or press Ctrl+Enter.

### Where macros run

| Feature | In the keyboard | Through the app |
|---|---|---|
| Works with Rainy Studio closed or on another computer | Yes | Requires Rainy Studio running on that PC, including in the tray |
| Keys, shortcuts and pauses | Yes | Yes |
| Text | Latin letters, digits and symbols, typed using the active Windows keyboard layout | Any language |
| Mouse, media keys, apps and websites | No | Yes |
| Repeat | No | A set number of times, while held or until toggled off |
| Capacity | 16 macros sharing 496 bytes. A keystroke uses 3 bytes, a shortcut at least 9, a text letter or digit 1 and a symbol up to 9. | 12 assigned macros |

New macros default to keyboard playback. If you add an unsupported step, Rainy Studio switches to app playback and explains why. For these macros, the keyboard sends an F13–F24 keycode that the app listens for. The Rainy75 has no dedicated keys for those codes.

Press the assigned key again to stop a repeating macro. To stop all macros, choose **Stop macros** from the tray menu. Losing the keyboard connection also stops playback. When app macros are assigned, closing the window minimizes Rainy Studio to the tray if available. Choose **Exit** from the tray menu to quit.

### Recording and sharing safely

- Let a long keyboard macro finish before starting another. A second macro interrupts the first and can leave a key held down. Press that key again to release it.
- Rainy Studio preserves macros created in VIA. They appear as **VIA 1**, **VIA 2** and so on. You can edit steps that Rainy Studio recognizes.
- If another app changes the keyboard macros, choose **Keep mine** or **Take the keyboard’s** at the top of the editor. Rainy Studio waits for your choice before writing.
- Windows blocks input from a regular app to windows running as administrator. Keyboard macros still work in those windows.
- Macro steps are stored in plain text in `%LOCALAPPDATA%\RainyStudio\macros.json`. Full settings exports and backups made before updates include them. Review these files before sharing.
- Transfer macros through **Settings → Configurations → Macros**. Imported macros have no assigned keys. Review their steps before assigning them. A `.rainy` file excludes macros.

## Shortcuts

Set up to eight global shortcuts using Ctrl or Alt to switch profiles, select built-in effects or open the editor. With Num Lock on, the number pad and top-row digits count as separate keys.

Click **Save shortcuts**. If a shortcut is taken or the file cannot be saved, your previous assignments stay active. To release a shortcut, clear its field and save again. Keep Rainy Studio running to use global shortcuts.

## Settings

Click the gear at the top to change the language, appearance or firmware. Language changes take effect immediately. Available languages are English, Russian, Polish, German, French, Spanish, Finnish and Italian.

Resetting the app creates a backup in a folder beginning with `backup-` under `%LOCALAPPDATA%\RainyStudio` and disables startup with Windows. Your keyboard layout, layout backup and macros stay in place.

See [Firmware](../README.md#firmware) for installation and factory firmware recovery.

### App profiles

Under **App profiles**, select an EXE and a saved color profile. The rule matches the file name regardless of its folder and applies while that app has focus. Click the profile in the row to change it. Click the trash icon to remove the rule.

### Configurations

Use a **`.rainy` profile** to share per-key colors, a Layer studio mix, a keymap or any combination of the three. You can choose which parts to export and which to import. Drag the file into Rainy Studio to open it. Colors and mixes join your library under the names in the file. The app lists keymap changes before writing them. Exported keymaps replace macro assignments with the original keys. Transfer macros separately.

**Export all settings** saves a single JSON file with editor colors, profiles, effect settings, app rules, shortcuts, language, startup mode, macros and the current keymap. The keymap is omitted if the keyboard is unavailable. You can import the keymap and shortcuts separately. Import any custom profiles referenced by shortcuts first.

**Check full exports before sharing.** They include app names and macro steps.

### Device

Click the connection indicator to open this page. If the keyboard is disconnected, the same button opens the setup assistant.

- The overview shows firmware, connection, battery, current effect, and typical and maximum response times. Click **Check connection** to measure again.
- **Key test** highlights each key in green. Windows cannot see Fn. Remapped keys light up at the position of their new value. The test pauses when another window has focus.
- **Light test** sets every key to one color. Click again or leave the page to restore the previous lighting. Requires V8 or later.
- **Save report…** creates a text file for reporting a problem. It excludes keystrokes, app names and profile names.

### Updates

Click **Check for updates** to check GitHub for a new version and read its release notes. **Check once a day** is off by default.

Rainy Studio verifies the signature on the SHA-256 checksum list and compares the download with its entry. If the signature is missing or invalid, the app will not run the file.

- With the **installed version**, Rainy Studio backs up your settings to `%LOCALAPPDATA%\RainyStudio\backups` and opens the installer.
- With the **portable version**, Rainy Studio opens the folder containing the archive. Extract it over your previous copy.

Updating the app leaves the keyboard firmware unchanged.

### Battery

![Battery settings with alert thresholds, battery saver and the idle lighting timer](img/battery-en.png)

- By default, Rainy Studio checks the battery every 30 seconds and warns at 20%, 10% and 5%. Set a threshold to 0% to disable that alert. Press Fn+Space to check the charge on the keyboard itself.
- The keyboard estimates charge from voltage, which rises during charging. The app displays **Charging** instead of a percentage while connected to power and charging. A drop of a few points just after unplugging reflects the voltage change.
- **Battery saver** dims PC effects when the charge reaches the **Activate at** threshold.
- **Lights off when idle** turns off wireless lighting after one minute without typing by default. Change the timer here. Press any key to turn the lights back on. Mouse movement only counts over the Rainy Studio window. V9 and later remember the timer and run it even with the app closed. V8 requires the app to stay open. The keyboard itself goes to sleep after five minutes without a keypress in wireless mode.

## Appearance

Choose **Dark**, **Light** or **Same as Windows** in **Settings → General** or the palette menu. Dark is the default. Changes apply immediately. **Same as Windows** follows the system theme. The keyboard diagram stays dark to keep the lighting visible.

![Rainy Studio in the light theme](img/light-en.png)

Choose one of six accent colors, pick a custom color or link the accent to the applied color profile.

## Reconnecting

The keyboard holds per-key colors in temporary memory. To restore them after a power cycle or connection change, click **Apply**, turn on **Restore on connection** and leave Rainy Studio running. The app checks the connection every 12 seconds and resends the last successfully applied profile if the colors have reset.

The tray menu lists your mixes, ready-made mixes and, on V9 and later, mixes stored on the keyboard. Selecting one starts playback immediately and replaces the current mix in Layer studio.

If a PC effect is running or app macros are assigned, closing the window minimizes Rainy Studio to the tray when available. Choose **Exit** to quit. PC playback stops and resumes the next time you open the editor. To prevent automatic playback, click **Stop** before exiting.
