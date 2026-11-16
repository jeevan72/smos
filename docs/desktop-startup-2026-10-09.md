# Installed desktop startup and window arrangement — 2026-10-09

These changes are active on the owner's installed SimpleMode OS, running Hyprland 0.53.3 on Ubuntu 26.04. They are separate from the GNOME image source. No logout or reboot is required. Existing applications stayed running; isolated test windows were closed and the original workspace/focus restored.

## Applied changes

- Super+Enter and Alt+T now open Alacritty 0.16.1, a Rust terminal. The Ubuntu package was downloaded and extracted into the user account, with its licence, launcher icon/entry, and matching terminal definitions. No system packages or repositories were modified. Ptyxis remains available through the app launcher, including its preferences and tabs.
- The Quickshell terminal preference points to Alacritty. Terminal application/action launches now quote individual command arguments instead of passing a whole command as a single executable name.
- The GTK icon theme changed from Papirus-Dark to Yaru after a controlled comparison showed substantially lower terminal startup time. The shell's own appearance remains controlled by Quickshell. This changes icons in GTK applications.
- The launcher's opacity/scale transitions and search-results height transition now take 100 ms, formerly 300/400/500 ms. A read-only launcher timing endpoint supports repeat measurements.
- Hyprland opening/closing, movement, layer, and fade animations are explicitly disabled. Workspace and border transitions take 100 ms. Existing monitor, graphics-device, blur and accessibility preferences remain in place. Hyprland animation speed is measured in 100 ms units, and unset animations inherit their parent values: [version-matched documentation](https://wiki.hypr.land/0.53.0/Configuring/Animations/).
- Super+Shift+arrows and H/J/K/L now swap adjacent windows directly. With the existing dwindle configuration, the former `movewindow` action rebuilt the split and reset its size without changing the tested window's position. `swapwindow` moved it to the adjacent position. Floating windows can still be dragged with Super+left mouse; Super+Ctrl+arrows resize windows.
- The accessibility-bus service was running with a missing socket. Restarting that service recreated its socket and removed the reproduced connection error. Accessibility was kept enabled. The stale user icon cache was also rebuilt.

## Measurements

Same host: Intel i5-10300H, Intel UHD graphics plus Nvidia GTX 1650 Ti, 1920×1080 displays at 120 and 60 Hz. Fresh application processes used warm filesystem/graphics caches. This is a measured application/configuration replacement, not evidence that changing a language alone produces the improvement.

| Workload | Before | Final | Change |
|---|---:|---:|---:|
| Terminal process launch to mapped window, median of 7 | 3404 ms, Ptyxis/Papirus-Dark | 434 ms, Alacritty/Yaru | 7.84× faster, 87.2% less time |
| Launcher open to settled QML opacity/scale, median of 7 | 828 ms | 436 ms | 47.4% less time |
| Main terminal process RSS, final Yaru theme | 161.2 MiB, Ptyxis, 4 samples | 125.4 MiB, Alacritty, 7 samples | 35.8 MiB less, 22.2% reduction |

A separate check using the actual Super+Enter command and the normal interactive shell mapped in **706 ms** (one sample). The seven-repeat 434 ms comparison uses a controlled `sleep` command, so it does not include interactive shell initialization.

Keeping Ptyxis and changing only the icon theme reduced its median mapping time from about 3380 ms to 1513 ms in a four-repeat controlled comparison. With the final settings it measured 1560 ms. Before the icon change, a Files launch took 3664 ms in one diagnostic sample; Files was not repeatedly benchmarked afterwards, so no general speedup is claimed for every app.

The tiling dispatcher acknowledged commands in roughly 1 ms both before and after. Final visible checks passed for two tiled terminal windows, resize, direct adjacent swapping, and floating/tiled round trips. A resize request plus reading its target geometry took 3.0 ms in the recorded check. These measurements are **not display-frame latency**: Hyprland's client geometry reports the animation target, not the presented geometry. The [0.53.3 implementation](https://github.com/hyprwm/Hyprland/blob/v0.53.3/src/debug/HyprCtl.cpp) makes that distinction explicit. No input-to-photon benchmark or compositor rewrite was performed.

GTK OpenGL-renderer and Vulkan-disable experiments remained around 3.3–3.4 seconds and were not applied. The accessibility service and icon-cache repairs were valid repairs but did not measurably remove the terminal delay on their own. [GTK documents these renderer options](https://docs.gtk.org/gtk4/running.html); [Alacritty's documentation](https://alacritty.org/) describes its OpenGL terminal and configuration.

Raw samples: [startup comparison](benchmarks/desktop-startup-2026-10-09.json), [visible arrangement check](benchmarks/desktop-visual-smoke-2026-10-09.json).

## Validation and reproduction

- Hyprland reloaded without configuration errors. Super+Enter resolves to the installed Alacritty executable; Super+D/S remain the launcher and shortcut help.
- All 73 existing shortcut entries remain available, with updated swap labels. Terminal definitions resolve through `infocmp alacritty` and the rendered test reported 256-color support.
- The terminal's text, colors and resized window were visually inspected. User windows were not closed. Python compilation, TOML parsing and whitespace checks passed.
- The rollback checker validated all 15 saved targets plus the icon preference without restoring them. It refuses to overwrite subsequent user edits. Full rollback was not executed, since that would undo the requested fixes.
- The project graph was refreshed with AST-only extraction.

Run in the installed graphical session, with the read-only QML probe present:

```sh
python3 tools/benchmark_desktop.py --terminal-binary "$HOME/.local/bin/alacritty" --output /tmp/desktop-current.json
```

The tool creates isolated terminal windows on an unused workspace and closes its own test windows. `--renderer gl` and `--disable-vulkan` are diagnostic comparisons for Ptyxis; they are not recommended settings from these results. Reusing an existing application instance is a different workload and is labelled in the output.

## Backups and source assets

Live backups and the rollback manifest are at `/home/j/.config/hypr/performance-backup-20261009-104937`. To check them:

```sh
python3 tools/restore_desktop_performance.py --backup /home/j/.config/hypr/performance-backup-20261009-104937
```

Add `--apply` only when intentionally restoring the old settings. Service/socket and generated-cache repairs remain in place.

Reusable configuration and the exact live patch are in `config/desktop/`: Alacritty preferences, Hyprland responsiveness settings, Hyprland shortcut changes, and the Quickshell patch. The patches are specific to this installed configuration and include its account paths; inspect/adapt them before using another account. The terminal binary is installed in the user account and is not committed to this project. A future update should use the Ubuntu package or a reviewed user-local replacement; this extraction is not managed by system package upgrades.

Boot-time, sustained rendering performance, every installed application's startup, and the source ISO remain unmeasured. Active browser/Codex rendering also consumed CPU during diagnosis, so the numbers describe this live session, not an idle-machine guarantee.
