# SiMod Branding Guide

SimpleMode OS uses the SiMod mark in separate layers. Update the source asset once, then rebuild or run the live-apply script so each layer receives the correct size and colour variant.

## Source assets

| Purpose | Source file | Intended treatment |
| --- | --- | --- |
| Light surfaces and application menus | `debian/branding/icons/simplemode.svg` | Black SiMod mark |
| Dark dock, boot, and dark UI | `debian/branding/icons/simplemode-white.svg` | White SiMod mark |
| Plymouth splash | `debian/branding/plymouth/simplemode/simplemode-white.png` | 300 × 320 transparent white raster, generated from the supplied PNG |

Keep the SVG files as the master artwork. The Plymouth PNG is intentionally smaller so the startup logo remains legible rather than filling the screen.

## Size rules

| Location | Size rule |
| --- | --- |
| Plymouth boot splash | Fixed 300 × 320 px raster, centered |
| GNOME dock/app grid | Symbolic SVG; GNOME chooses the user’s dock scale |
| GTK onboarding sidebar | 34 × 36 px |
| GTK hub header | 28 × 30 px |
| Browser onboarding card | 58 × 62 px within an 80 px tile |
| Browser start button | 24 × 26 px |
| Browser menu bar | 18 × 20 px |

Do not use the original 3005 × 2670 PNG directly in an interface. It is a source export and will look oversized or show its original background.

## Where the branding appears

| Surface | Configuration/source |
| --- | --- |
| OS name in Settings and `neofetch`-style tools | `debian/branding/os-release` |
| Boot menu name | `GRUB_DISTRIBUTOR` in `chroot-setup.sh` |
| Loading screen after firmware | `debian/branding/plymouth/simplemode/` |
| Login/startup shell artwork | `debian/branding/apply-live.sh` rebuilds the GDM and Yaru GNOME resource bundles with the SiMod mark |
| GNOME dock and app-grid button | Yaru action icons installed by `apply-live.sh` and the dock favourites in `chroot-setup.sh` |
| Application menu and desktop launchers | `simplemode-center.desktop`, `simplemode-onboarding.desktop`, and `install.sh` |
| GTK onboarding and hub | `onboarding/app.py` and `onboarding/hub.py` |
| Browser prototype | `demo/branding/`, `demo/js/desktop.js`, and `demo/js/onboarding.js` |

## Applying branding

For an ISO build, run `./chroot-setup.sh` inside the Cubic chroot. It installs the icon theme, selects the SiMod Plymouth theme, and rebuilds the initramfs.

For an existing installation, run:

```bash
cd /home/j/Desktop/smos/smos
sudo ./debian/branding/apply-live.sh
sudo reboot
```

The live script saves replaced system files under `/var/backups/simod-branding-<timestamp>` before modifying them.

## Important limitation: Dell logo

The Dell logo shown at the earliest power-on stage comes from the computer firmware, not Ubuntu or SimpleMode. The OS cannot replace it. The SiMod Plymouth splash appears only after firmware hands control to the operating system. Disable the firmware logo in BIOS/UEFI if the computer exposes that option.

## Future checklist

When changing the logo later:

1. Replace the black and white SVG source files.
2. Regenerate `debian/branding/plymouth/simplemode/simplemode-white.png` at roughly 300 px high with transparency.
3. Test on both light and dark GNOME themes.
4. Run the live script or rebuild the ISO, then reboot to test the boot and login screens.
5. Restore from `/var/backups/simod-branding-*` if a distribution upgrade overwrites a system theme file.
