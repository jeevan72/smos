# How to Install and Remove Software

## Using the Software Center (Easiest)

1. Open **Software Center** from the application menu
2. **Browse** categories or **search** for the app you want
3. Click **Install**
4. Enter your password when prompted

## Install via Terminal

```bash
# Search for a package
apt search firefox

# Install a package
sudo apt install firefox

# Install multiple packages at once
sudo apt install vlc gimp libreoffice

# Remove a package (keeps settings)
sudo apt remove firefox

# Remove a package completely (removes settings too)
sudo apt purge firefox

# Remove unused dependencies
sudo apt autoremove -y
```

## Popular Applications

| Application | Install Command | Description |
|------------|----------------|-------------|
| Firefox | `sudo apt install firefox` | Web browser |
| Chromium | `sudo apt install chromium-browser` | Open-source web browser |
| Google Chrome | `wget https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb && sudo apt install ./google-chrome-stable_current_amd64.deb` | Official Google Chrome browser |
| VLC | `sudo apt install vlc` | Video player |
| GIMP | `sudo apt install gimp` | Image editor |
| LibreOffice | `sudo apt install libreoffice` | Office suite |
| Thunderbird | `sudo apt install thunderbird` | Email client |
| OBS Studio | `sudo apt install obs-studio` | Screen recording and live streaming |
| SimpleScreenRecorder | `sudo apt install simplescreenrecorder` | Lightweight screen recorder |

## Installing Google Chrome
Google Chrome is not in default Ubuntu apt repositories, but can be installed easily:
```bash
# 1. Download official Google Chrome 64-bit .deb package
wget https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb

# 2. Install with apt
sudo apt install ./google-chrome-stable_current_amd64.deb

# 3. Clean up the installer
rm google-chrome-stable_current_amd64.deb
```
Alternatively, install Chromium (the open-source foundation of Chrome):
```bash
sudo apt install chromium-browser
# or via snap:
sudo snap install chromium
```

## Screen Recording in Ubuntu

### Built-in Screen Recorder (No install needed)
- Press **Ctrl + Alt + Shift + R** (or press the **Print Screen** key and toggle the video camera icon).
- Click Record to start, and click the red stop timer in the top bar to finish.
- Videos are automatically saved to `~/Videos/Screencasts/`.

### Dedicated Screen Recording Applications
- **OBS Studio**: Professional screen recorder and streamer.
  ```bash
  sudo apt install obs-studio
  ```
- **SimpleScreenRecorder**: Lightweight, easy-to-use screen recorder for Linux.
  ```bash
  sudo apt install simplescreenrecorder
  ```
- **wf-recorder**: Command-line screen recorder for Wayland desktops.
  ```bash
  sudo apt install wf-recorder
  # Example: wf-recorder -f recording.mp4
  ```

### Terminal Screen Recording
- **asciinema**: Record and share terminal sessions as text.
  ```bash
  sudo apt install asciinema
  asciinema rec demo.cast
  ```


## Snap Packages

Some apps are available as Snap packages:

```bash
# Install a snap
sudo snap install spotify

# List installed snaps
snap list

# Remove a snap
sudo snap remove spotify
```

## Flatpak Packages

```bash
# Install Flatpak support
sudo apt install flatpak

# Add Flathub repository
flatpak remote-add --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo

# Install a Flatpak app
flatpak install flathub com.spotify.Client
```

## Windows Applications and Linux Alternatives

Many popular Windows applications are not natively available on Linux, but have high-quality Linux alternatives:

| Windows Application | Linux Alternative | Command / Access | Description |
|---------------------|-------------------|------------------|-------------|
| Microsoft Word | LibreOffice Writer | `sudo apt install libreoffice` | Full-featured word processor (.docx compatible) |
| Microsoft Excel | LibreOffice Calc | `sudo apt install libreoffice` | Spreadsheet application (.xlsx compatible) |
| Microsoft PowerPoint | LibreOffice Impress | `sudo apt install libreoffice` | Presentations (.pptx compatible) |
| Microsoft Office (Suite) | LibreOffice / OnlyOffice | `sudo apt install libreoffice` | Complete office suite |
| Microsoft 365 | Office Online | `https://office.com` | Free web browser version of MS Office |
| Microsoft OneNote | Joplin / Obsidian | `https://joplinapp.org` | Note-taking and markdown knowledge base |
| Microsoft Publisher | Scribus | `sudo apt install scribus` | Professional desktop publishing and layout |
| Microsoft Visio | Draw.io / Dia | `sudo apt install dia` | Flowcharts and diagramming editor |
| Microsoft Visual Studio | VS Code / JetBrains | `sudo apt install code` | Modern extensible code editor |
| Microsoft Paint / 3D | Drawing / KolourPaint | `sudo apt install drawing` | Simple image drawing and sketching |
| Paint.NET | Drawing / GIMP | `sudo apt install drawing` | Image editor with layer support |
| WinRAR | Archive Manager / 7-Zip | `sudo apt install p7zip-full unrar` | Full extraction support for rar and 7z |
| Rufus | Startup Disk Creator / Etcher | Pre-installed | Bootable USB flash drive creator |
| CCleaner | BleachBit / Stacer | `sudo apt install bleachbit` | System cleaner and disk space optimizer |
| uTorrent / BitTorrent | qBittorrent / Transmission | `sudo apt install qbittorrent` | Clean, ad-free BitTorrent client |
| Internet Download Manager (IDM) | uGet / aria2 | `sudo apt install uget` | Multi-connection download accelerator |
| TechSmith Camtasia | OBS Studio / Kdenlive | `sudo apt install obs-studio` | Screen recording and video editing |
| CorelDRAW | Inkscape | `sudo apt install inkscape` | Vector graphics editor (.svg, .ai, .eps) |
| Autodesk AutoCAD | FreeCAD / LibreCAD | `sudo apt install librecad` | 2D and 3D CAD modeling |
| SolidWorks | FreeCAD / Onshape | `https://www.onshape.com` | Parametric 3D CAD modeling |
| FL Studio / Ableton | LMMS / Ardour | `sudo apt install lmms` | Complete digital audio workstations (DAW) |
| Evernote | Joplin / Obsidian | `https://joplinapp.org` | Notes with sync and Evernote import |
| Adobe Photoshop | GIMP / Krita | `sudo apt install gimp` | Image manipulation and digital painting |
| Adobe Illustrator | Inkscape | `sudo apt install inkscape` | Vector graphics editor |
| Adobe Premiere Pro | Kdenlive / Shotcut | `sudo apt install kdenlive` | Multi-track video editing |
| Adobe After Effects | Blender / Natron | `sudo apt install blender` | 3D VFX compositing and motion tracking |
| Adobe InDesign | Scribus | `sudo apt install scribus` | Page layout and desktop publishing |
| Adobe Lightroom | Darktable / RawTherapee | `sudo apt install darktable` | Photography RAW development workflow |
| Adobe Audition | Audacity / Ardour | `sudo apt install audacity` | Audio recording and multi-track editing |
| Notepad++ | Notepadqq | `sudo apt install notepadqq` | Linux text editor with Notepad++ interface |
| Apple iTunes | Rhythmbox / Spotify | `sudo apt install rhythmbox` | Music player and streaming |
| Apple GarageBand | LMMS / Ardour | `sudo apt install lmms` | Music production and MIDI sequencing |
| Apple Final Cut Pro / iMovie | Kdenlive / Shotcut | `sudo apt install kdenlive` | Video editing suite |
| Apple Pages / Keynote / Numbers | LibreOffice / iCloud Web | `sudo apt install libreoffice` | Office productivity suite or iCloud in browser |

### Finding and Browsing Software
- **Software Center**: Open the application menu and launch **Software** to visually browse categories (Games, Graphics, Productivity, Utilities) and install apps with one click.
- **Search via terminal**: Run `apt search <keyword>` to search all official repositories.

## Troubleshooting

| Problem | Solution |
|---------|----------|
| "Package not found" | Run `sudo apt update` first |
| "Dependency problems" | Run `sudo apt --fix-broken install` |
| "Permission denied" | Make sure to use `sudo` before the command |
| App won't start after install | Try running it from terminal to see errors |
