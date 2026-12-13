# Flatpak removal space preview

This prototype estimates how much storage a selected removal plan would reclaim
from one per-user Flatpak installation. It reports the regular-file and
symbolic-link blocks expected to become free after the selected apps are
closed. It leaves installed applications and their data in place. Flatpak may
perform its normal repository metadata initialization when its library opens an
installation.

## Try the preview

The fictional example runs with standard Python, including on Windows.

```sh
python tools/flatpak_space.py --demo org.simplemode.DemoA
python tools/flatpak_space.py --demo --include-unused --json
```

For a real Ubuntu installation, use the system Python and the package manager's
introspection bindings. The app IDs below are examples and must already be
installed for the current user. The `--list` command shows the exact refs to use.

```sh
sudo apt install flatpak python3-gi gir1.2-flatpak-1.0 gir1.2-ostree-1.0
/usr/bin/python3 tools/flatpak_space.py --list
/usr/bin/python3 tools/flatpak_space.py org.gnome.Calculator org.gnome.TextEditor
/usr/bin/python3 tools/flatpak_space.py --include-unused --json org.gnome.Calculator org.gnome.TextEditor
```

By default the plan includes only the named applications. Use
`--include-unused` to also count runtime and extension refs that become unused
because of this plan. Flatpak's own unused-ref calculation accounts for pinned
runtimes and dependencies. Runtimes that were already unused are outside the plan.

## What the estimate measures

The preview compares which OSTree objects are reachable before and after removal
of the proposed refs. It adds deployed files, removed reference files, and
exported links that will become dangling. It counts each inode once, and counts
its allocated blocks only if all of its hard links are covered by the plan. This
avoids double-counting hard links between OSTree storage and deployed apps. The
output includes both the application-only and whole-plan reported installed sizes
for comparison.

Flatpak runs an OSTree prune after the removal. The preview includes the downloaded
summary files that OSTree will evict and reports their contribution separately as
`estimated_summary_cache_bytes_reclaimed` in JSON. OSTree keeps filenames that
match a configured remote, with or without a `.sig` suffix. Flatpak's `.idx` and
`.sub` summary filenames usually fall outside that set. This cache can be
downloaded again by later package operations. [Flatpak uninstall transaction](https://github.com/flatpak/flatpak/blob/1.16.6/common/flatpak-transaction.c) · [OSTree summary pruning](https://github.com/ostreedev/ostree/blob/main/src/libostree/ostree-repo-prune.c)

Start on ext4 using a regular per-user Flatpak repository. The estimate excludes
app data, unrelated orphaned objects, generated desktop caches, directory
allocation, and filesystem metadata. It conservatively keeps objects referenced
by mirror refs and deployments outside the plan. Filesystem-wide free space can
also reflect background writes. Treat the number as an estimate, especially on
filesystems with compression, block sharing, or snapshots. System-wide
installations and repositories with parent stores or a custom local collection ID
are outside this prototype's scope.

## Benchmark real removals

The offline integration test builds two tiny apps that share a file and runtime,
installs them into a temporary user installation, and checks predictions against
real uninstalls on the Linux home filesystem. It requires the same dependencies
as the preview and runs without downloading Flatpak apps.

```sh
dbus-run-session -- /usr/bin/python3 -m unittest tools.test_flatpak_space_integration -v
```

Run on an idle Ubuntu VM with a populated user installation and enough free space
for a full copy. For a useful group case, select two apps that share a runtime
which no other installed app needs. Run the same cases with cleanup disabled and
enabled. Use a scratch directory on the filesystem you want to measure.

```sh
mkdir -p "$HOME/flatpak-benchmark-scratch"
/usr/bin/python3 tools/benchmark_flatpak_space.py \
  --scratch "$HOME/flatpak-benchmark-scratch" --include-unused \
  --case org.gnome.Calculator \
  --case org.gnome.TextEditor \
  --case org.gnome.Calculator org.gnome.TextEditor > flatpak-results.json
```

Each case copies the same installation, preserving internal hard links, and
uninstalls the chosen refs only in that temporary copy. It measures the change in
allocated file bytes under the copied installation and records the change in
filesystem-wide available space separately. The JSON includes commit IDs, Flatpak
version, filesystem type, preview time, and signed errors for the estimate and
the reported-size baseline. A positive error means the preview overestimated the
space recovered. Compare the error across single-app and grouped removal plans,
and report both absolute error and the rate of overestimation.

## Original Ubuntu WSL results

The offline fixture passed on Ubuntu 26.04.1 under WSL 2 with Flatpak 1.16.6.
All numbers below are allocated file bytes. Each case started from an identical
copy and the original fixture still contained both apps after all three cases.

| Removal plan | Reported installed size | Preview | Measured recovery |
|---|---:|---:|---:|
| First app only | 786,944 | 290,816 | 303,104 |
| Both apps, runtime retained | 1,573,888 | 1,110,016 | 1,134,592 |
| Both apps and newly unused runtime | 2,622,976 | 2,187,264 | 2,220,032 |

The same environment ran four removal plans on two Flathub apps using GNOME
Platform 51 on ext4. The table uses MiB and the measured change in allocated file
bytes under the copied installation. All four cases ran against copies of the
same populated user installation.

| Removal plan | Reported installed size | Preview | Measured recovery |
|---|---:|---:|---:|
| Both apps, runtime and extensions retained | 7.22 | 11.02 | 18.73 |
| Calculator and its newly unused extension | 9.21 | 13.83 | 21.51 |
| Text Editor and its newly unused extension | 3.74 | 5.84 | 13.52 |
| Both apps and seven newly unused runtime and extension refs | 3,538.72 | 2,474.12 | 2,481.88 |

The estimate was closer than the installed-size baseline in every case. It still
underestimated recovery by 7.68–7.76 MiB across the four cases. The error was
0.31% when the shared runtime was removed and
36–57% for the three smaller cases. This is one app pair on one filesystem.
See the [raw benchmark results](../tools/benchmarks/flatpak-space-wsl-2026-12-03.json)
for exact byte counts, commit IDs, and preview timings.

## Shortfall diagnosis

An inode trace of the apps-only removal accounted for the original 8,081,408-byte
shortfall. OSTree dropped three downloaded Flathub summary files totaling
8,007,680 allocated bytes. Flatpak removed 16,384 bytes of refs and 53,248 bytes
of exported symlinks. The last 4,096 bytes came from a generated icon-theme
cache. The corrected preview includes the first three groups. The benchmark also
flushes a new copy before prediction so delayed ext4 allocation does not skew the
block count.

## Corrected Ubuntu WSL results

The four Flathub cases were repeated on Ubuntu 26.04.1, Flatpak 1.16.6, and
OSTree 2025.7. The fifth case used a separate copy with only the three evictable
summary files moved out before uninstall. All values are allocated file bytes.

| Removal plan | Preview | Measured recovery | Signed error |
|---|---:|---:|---:|
| Both apps, runtime and extensions retained | 19,632,128 | 19,636,224 | −4,096 |
| Calculator and its newly unused extension | 22,556,672 | 22,556,672 | 0 |
| Text Editor and its newly unused extension | 14,172,160 | 14,172,160 | 0 |
| Both apps and newly unused runtime and extension refs | 2,602,442,752 | 2,602,446,848 | −4,096 |
| Both apps, runtime retained, summary cache precleared | 11,624,448 | 11,628,544 | −4,096 |

Preclearing the summaries reduced measured recovery by exactly 8,007,680 bytes
and the preview counted zero bytes of summary cleanup in that control. All five
cases were within one 4 KiB block. These results describe allocated file bytes,
and the raw report records the filesystem-wide free-space delta separately.
See the [corrected benchmark results](../tools/benchmarks/flatpak-space-wsl-shortfall-fix-2026-12-03.json).

## 30-app Flathub benchmark

The workload included 27 GNOME apps and three KDE apps. Four main runtimes
served the apps: GNOME 49 (one app), 50 (five apps), and 51 (21 apps), and KDE
6.11 (three apps). Flatpak 1.16.6 installed 45 runtime and extension refs in
total. Each trial used a fresh ext4 copy of the same per-user installation on
Ubuntu 26.04.1 under WSL 2. The original apps and runtime refs were verified
after the six trials.

| Removal plan | Runtime and extension refs removed | Reported size (bytes) | Preview (bytes) | Measured recovery (bytes) | Signed error (bytes) |
|---|---:|---:|---:|---:|---:|
| GNOME Calculator | 1 | 9,652,224 | 22,548,480 | 22,548,480 | 0 |
| KCalc | 1 | 3,065,856 | 12,738,560 | 12,738,560 | 0 |
| All 21 apps sharing GNOME 51 | 26 | 4,035,227,136 | 1,873,149,952 | 1,873,149,952 | 0 |
| Five apps spanning all four main runtimes | 7 | 2,737,867,776 | 694,087,680 | 694,087,680 | 0 |
| All 30 apps, runtimes retained | 0 | 330,625,536 | 337,264,640 | 337,268,736 | −4,096 |
| All 30 apps and newly unused runtimes | 45 | 13,330,265,088 | 6,268,243,968 | 6,268,248,064 | −4,096 |

Measured recovery is the change in allocated file bytes under the installation.
Preview calculations took 6.1–12.5 seconds. The trial measured uninstall
storage and verified the installed app inventory. See the [raw 30-app results](../tools/benchmarks/flatpak-space-wsl-30-apps-2026-12-03.json)
for the app IDs, exact commit IDs, preview timings, and filesystem-wide
free-space deltas.
