# Display orientation, resolution and scaling

Open SimpleMode Hub > Settings > Display orientation, resolution and scaling. On GNOME this opens the native Displays panel. Select the monitor, choose Landscape, Portrait, Landscape flipped or Portrait flipped when supported, then Apply and confirm Keep Changes only if the display is readable. Otherwise wait for the native panel to revert.

On other Linux desktops use their native display settings. Do not use xrandr as a generic Wayland rotation command. In Hyprland configure the intended output using the installed compositor documentation; avoid changing all monitors at once. Use native scaling and resolution controls to diagnose blurry or oversized output.

## Slow or stuttering mouse pointer on Hyprland

If Hyprland logs repeatedly report "cursor blit failed" or "glCheckFramebufferStatus failed", investigate cursor rendering before increasing sensitivity. On the affected machine, use `hyprctl keyword cursor:no_hardware_cursors true` in the desktop terminal to test software cursors. This does not change pointer sensitivity. Move the mouse and compare responsiveness, then inspect the log for new cursor errors. The test lasts until reload or logout. Revert with `hyprctl keyword cursor:no_hardware_cursors false` if it does not help.

If verified, set `no_hardware_cursors = true` inside the existing `cursor` block in the user's Hyprland configuration. Back up that configuration first. The SMOS Hyprland performance configuration contains this workaround; it takes effect only if the desktop loads it. Software cursors can increase rendering work, so use this workaround for the observed cursor-plane failure rather than as a universal speed setting.
