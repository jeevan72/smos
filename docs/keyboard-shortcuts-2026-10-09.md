# Keyboard shortcuts and window arrangement — 2026-10-09

The changes apply to the Ubuntu/GNOME project and the owner's running Hyprland desktop, as requested. The project has not been installed over the current desktop.

## SimpleMode OS project

- Super+S shows or hides a dedicated keyboard-shortcut window; Escape closes it.
- Super+D opens or hides the app center on its Applications page.
- The Hub keeps one instance with reusable windows. Both installers prepare it in the background at GNOME login. The launcher first sends a GApplication action to that running instance, and falls back to starting it if needed. `simplemode-center --quit` stops it.
- Desktop setup enables GNOME edge tiling and Super+Left/Right half-screen tiling, sets key repeat to a 250 ms delay and 20 ms interval, and disables desktop animations. Slow Keys accessibility preferences remain user-controlled.
- Custom bindings preserve existing shortcut paths and remove only the conflicting Super+S overview and Super+D show-desktop bindings. All affected settings and custom-binding values are included in the desktop snapshot and restored on setup failure.
- The separate Pacman catalogue retains a separate application instance so the APT background app cannot intercept `--backend pacman`.

Apply the updated desktop setup in the target GNOME installation to register the shortcuts. The chroot image also receives the repeat, animation, and tiling defaults. Boot testing on the target Ubuntu/GNOME release remains pending.

## Current Hyprland desktop

- Super+D toggles the original Fuzzel app menu, as requested in the final correction. It retains the owner's existing menu appearance and configuration. Super+Tab toggles the Quickshell workspace overview.
- Super+S opens the launcher's searchable shortcut view, populated from `hyprctl -j binds`. Press it again to close. The exporter is maintained in `tools/hyprland_keybindings.py` and installed at `/home/j/.local/bin/hypr-keybindings-json`.
- The Quickshell shortcut service previously read nonexistent Lua binding files; it now reads the active compositor bindings and refreshes after configuration reloads.
- Arrow keys and H/J/K/L repeat when held for moving focus and arranging tiled windows. Super+Shift plus those keys moves windows; Super+Ctrl+arrows resizes.
- The duplicate Super+H voice-typing action moved to Super+Alt+H. Super+J now moves focus down; changing the tiling split moved to Super+Ctrl+J.
- Key-repeat delay decreased from 300 to 200 ms. Existing-window movement animation is disabled; workspace transitions are shorter.

Replaced files were backed up at `/home/j/.config/hypr/shortcut-backup-20261009-103609`. Hyprland and Quickshell reloaded successfully. No logout or reboot is needed.

The follow-up app-launcher/overview separation is backed up at `/home/j/.config/hypr/appcenter-fix-backup-20261009-111853`. The first Super+D mapping called the same overview action as Super+Tab. An intermediate applications-only Quickshell view was then replaced on Super+D with the original Fuzzel menu after the owner clarified the desired menu. `tools/hyprland_app_menu.py` toggles only normal app-menu processes, leaving Fuzzel dmenu dialogs such as the Alt+Tab switcher alone.

## Validation

- OS assistant/onboarding suite: 129 passed, 2 skipped in the isolated Python environment; the skipped modules require GTK.
- Real GTK validation: 7 existing responsive-layout checks and 4 shortcut/window lifecycle checks passed. Checks cover background preparation, a single reused Hub, application-page selection, shortcut-window independence, close/reopen, fast application actions, and 360-pixel minimum content width.
- Separate-process command-line and GApplication-action checks passed, including shutdown. Warm direct-action dispatch measured a median 61.9 ms across six commands on this host, versus 1199.5 ms for the Python command route. These are dispatch round trips, not end-to-end display latency or target-OS benchmarks.
- Desktop rollback tests verify shortcut installation failure restores all captured values and preserves preexisting shortcut paths and alternate bindings.
- Live Hyprland check: 73 shortcut entries, exactly one binding for Super+S/D/H/J, and correct voice-typing modifier. The help view rendered with all 73 results, stayed open through capture, and closed on the next toggle. App-launcher open/close and a clean compositor configuration were also checked.
- Installer preflight, generated-launcher checks, shell syntax, Python compilation, and whitespace validation passed.

The fast Hub action route follows [GApplication actions](https://docs.gtk.org/gio/method.Application.activate_action.html) and the persistent application follows [GNOME's GtkApplication lifecycle guidance](https://developer.gnome.org/documentation/tutorials/application.html). Hyprland repeat bindings use its [bind flags](https://wiki.hypr.land/0.54.0/Configuring/Binds/).
