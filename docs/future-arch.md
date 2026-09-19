# Future Arch-based SimpleMode Port

SimpleMode currently targets Ubuntu because its ISO workflow, GNOME packages, and APT-based curated application catalogue are implemented and tested together. An Arch edition is a future port, not a claim about the current release.

## What can be reused

- The onboarding profile format, GTK hub, assistant, local knowledge base, TF-IDF classifier, and command-safety policy are distribution-neutral Python components.
- The optional Ollama provider remains local and distribution-neutral.

## What must change

| Ubuntu implementation | Arch implementation |
|---|---|
| Cubic ISO customization | `archiso` profile and build scripts |
| `apt-get` transactions | Pacman transaction adapter (`pacman -S --needed`) |
| Ubuntu package names and GNOME extension packages | Arch package names and AUR policy |
| `pkexec`/APT assumptions | Polkit plus explicit Pacman permissions |
| Ubuntu installer and welcome setup | Arch installer/first-boot integration |

## Porting milestones

1. ✅ Introduce a package-backend interface. The current catalogue retains APT; fixed Pacman install arguments are available.
2. ✅ Add a separately reviewed Arch catalogue and explicit Hub runtime selection (`simplemode-center --backend pacman`). Ubuntu still defaults to APT.
3. ✅ Create an `archiso` profile that installs GNOME and accessibility tools without enabling AUR. Copy the SimpleMode payload and boot-test it on a fresh Arch VM before release.
4. Test the onboarding and hub on a fresh Arch VM before enabling any AUR source.
5. Treat AUR applications as opt-in and never install them automatically through the assistant.

The Ubuntu edition remains the reference implementation until the Arch test matrix passes.
