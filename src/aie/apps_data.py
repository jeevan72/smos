"""Application aliases and user-facing package guidance, without runtime I/O."""

from __future__ import annotations

import re
from typing import Any

COMMON_APPS: dict[str, str] = {
    # Browsers
    "chrome": "google-chrome-stable",
    "googlechrome": "google-chrome-stable",
    "firefox": "firefox",
    "brave": "brave-browser",
    "bravebrowser": "brave-browser",
    "chromium": "chromium-browser",
    "chromiumbrowser": "chromium-browser",
    "vivaldi": "vivaldi-stable",
    "opera": "opera-stable",
    # Office / Productivity
    "libreoffice": "libreoffice",
    "libreofficewriter": "libreoffice-writer",
    "libreofficecalc": "libreoffice-calc",
    "libreofficeimpress": "libreoffice-impress",
    "onlyoffice": "onlyoffice-desktopeditors",
    "scribus": "scribus",
    "dia": "dia",
    # Code editors / IDEs
    "vscode": "code",
    "visualstudiocode": "code",
    "sublimetext": "sublime-text",
    "sublime": "sublime-text",
    "neovim": "neovim",
    "nvim": "neovim",
    "vim": "vim",
    "emacs": "emacs",
    "gedit": "gedit",
    "nano": "nano",
    "kate": "kate",
    "codeblocks": "codeblocks",
    # Communication
    "telegram": "telegram-desktop",
    "telegramdesktop": "telegram-desktop",
    "signal": "signal-desktop",
    "signaldesktop": "signal-desktop",
    "slack": "slack-desktop",
    "discord": "discord",
    "skype": "skypeforlinux",
    "zoom": "zoom",
    "teams": "teams-for-linux",
    "microsoftteams": "teams-for-linux",
    "thunderbird": "thunderbird",
    "element": "element-desktop",
    # Media players / editors / Audio
    "vlc": "vlc",
    "vlcmediaplayer": "vlc",
    "mediaplayer": "vlc",
    "obs": "obs-studio",
    "obsstudio": "obs-studio",
    "kdenlive": "kdenlive",
    "shotcut": "shotcut",
    "openshot": "openshot-qt",
    "handbrake": "handbrake",
    "audacity": "audacity",
    "lmms": "lmms",
    "ardour": "ardour",
    "spotify": "spotify-client",
    "clementine": "clementine",
    "rhythmbox": "rhythmbox",
    "mpv": "mpv",
    "celluloid": "celluloid",
    "simplescreenrecorder": "simplescreenrecorder",
    "kazam": "kazam",
    # Graphics / Design
    "gimp": "gimp",
    "inkscape": "inkscape",
    "krita": "krita",
    "blender": "blender",
    "drawing": "drawing",
    "darktable": "darktable",
    "rawtherapee": "rawtherapee",
    "shotwell": "shotwell",
    "imagemagick": "imagemagick",
    # System / Utilities
    "htop": "htop",
    "btop": "btop",
    "neofetch": "neofetch",
    "fastfetch": "fastfetch",
    "tmux": "tmux",
    "tree": "tree",
    "curl": "curl",
    "wget": "wget",
    "git": "git",
    "docker": "docker.io",
    "dockercompose": "docker-compose",
    "virtualbox": "virtualbox",
    "gparted": "gparted",
    "synaptic": "synaptic",
    "stacer": "stacer",
    "bleachbit": "bleachbit",
    "timeshift": "timeshift",
    "flameshot": "flameshot",
    "shutter": "shutter",
    "peek": "peek",
    "redshift": "redshift",
    "conky": "conky-all",
    "plank": "plank",
    "nala": "nala",
    "flatpak": "flatpak",
    "snapd": "snapd",
    "gnometweaks": "gnome-tweaks",
    "gnomedisks": "gnome-disk-utility",
    # Development tools
    "nodejs": "nodejs",
    "node": "nodejs",
    "npm": "npm",
    "python": "python3",
    "python3": "python3",
    "pip": "python3-pip",
    "python3pip": "python3-pip",
    "pythonpip": "python3-pip",
    "cmake": "cmake",
    "gcc": "gcc",
    "make": "make",
    "buildessential": "build-essential",
    "golang": "golang",
    "rustc": "rustc",
    "cargo": "cargo",
    "openjdk": "default-jdk",
    "java": "default-jre",
    "jdk": "default-jdk",
    "jre": "default-jre",
    # Networking / Security
    "nmap": "nmap",
    "wireshark": "wireshark",
    "filezilla": "filezilla",
    "opensshserver": "openssh-server",
    "sshserver": "openssh-server",
    "ssh": "openssh-client",
    "openvpn": "openvpn",
    "wireguard": "wireguard",
    "ufw": "ufw",
    "gufw": "gufw",
    # Torrent / Downloads
    "qbittorrent": "qbittorrent",
    "transmission": "transmission",
    "deluge": "deluge",
    # Password / Security
    "keepassxc": "keepassxc",
    "keepass": "keepass2",
    # Reading / Documents
    "calibre": "calibre",
    "okular": "okular",
    "evince": "evince",
    "zathura": "zathura",
    # Gaming
    "steam": "steam-installer",
    "lutris": "lutris",
    "wine": "wine",
    # File managers
    "nautilus": "nautilus",
    "nemo": "nemo",
    "thunar": "thunar",
    "dolphin": "dolphin",
    "doublecommander": "doublecmd-gtk",
    "midnight": "mc",
    "midnightcommander": "mc",
    "mc": "mc",
    # Terminal emulators
    "terminator": "terminator",
    "tilix": "tilix",
    "kitty": "kitty",
    "alacritty": "alacritty",
}


def _normalise_app_name(raw: str) -> str:
    """Lowercase a user-typed name and strip whitespace / hyphens / underscores."""
    return re.sub(r"[\s\-_]+", "", raw.casefold())


def _resolve_package_name(raw: str) -> str | None:
    """Resolve single- or multi-word application aliases without guessing."""
    return COMMON_APPS.get(_normalise_app_name(raw))


UNSUPPORTED_APPS: dict[str, dict[str, Any]] = {
    "msword": {
        "name": "Microsoft Word",
        "description": "Microsoft Word is developed for Windows and macOS and does not run natively on Linux.",
        "alternatives": [
            ("LibreOffice Writer", "aie install libreoffice", "Open-source word processor; full compatibility with .docx and .doc files"),
            ("OnlyOffice Desktop", "flatpak install flathub org.onlyoffice.extra", "Desktop office suite with high Microsoft Office fidelity"),
            ("Microsoft 365 / Word Online", "https://office.com", "Free official web version of Word in any browser"),
            ("Google Docs", "https://docs.google.com", "Free cloud-based document editor in any browser"),
        ],
    },
    "msexcel": {
        "name": "Microsoft Excel",
        "description": "Microsoft Excel is developed for Windows and macOS and does not run natively on Linux.",
        "alternatives": [
            ("LibreOffice Calc", "aie install libreoffice", "Full-featured spreadsheet editor, reads and writes .xlsx files"),
            ("OnlyOffice Desktop", "flatpak install flathub org.onlyoffice.extra", "High compatibility with Excel workbooks"),
            ("Microsoft 365 / Excel Online", "https://office.com", "Free official web version of Excel in any browser"),
            ("Google Sheets", "https://sheets.google.com", "Free cloud spreadsheet editor in any browser"),
        ],
    },
    "powerpoint": {
        "name": "Microsoft PowerPoint",
        "description": "Microsoft PowerPoint is developed for Windows and macOS and does not run natively on Linux.",
        "alternatives": [
            ("LibreOffice Impress", "aie install libreoffice", "Presentation software compatible with .pptx files"),
            ("OnlyOffice Desktop", "flatpak install flathub org.onlyoffice.extra", "High fidelity with PowerPoint slide decks"),
            ("Microsoft 365 / PowerPoint Online", "https://office.com", "Free official web version of PowerPoint in any browser"),
            ("Google Slides", "https://slides.google.com", "Free cloud presentation editor in any browser"),
        ],
    },
    "msoffice": {
        "name": "Microsoft Office",
        "description": "Microsoft Office is developed for Windows and macOS and does not run natively on Linux.",
        "alternatives": [
            ("LibreOffice", "aie install libreoffice", "Complete open-source office suite (Writer, Calc, Impress, Draw, Base)"),
            ("OnlyOffice Desktop", "flatpak install flathub org.onlyoffice.extra", "Office suite with strong Microsoft Office format compatibility"),
            ("Microsoft 365 / Office Online", "https://office.com", "Free web versions of Word, Excel, and PowerPoint in your browser"),
        ],
    },
    "photoshop": {
        "name": "Adobe Photoshop",
        "description": "Adobe Photoshop is developed for Windows and macOS and is not natively available on Linux.",
        "alternatives": [
            ("GIMP", "aie install gimp", "Advanced open-source image editor with layers, filters, and plug-in support"),
            ("Krita", "aie install krita", "Professional digital painting, sketching, and image creation"),
            ("Photopea", "https://photopea.com", "Free in-browser Photoshop alternative supporting .psd files"),
        ],
    },
    "illustrator": {
        "name": "Adobe Illustrator",
        "description": "Adobe Illustrator is not available natively on Linux.",
        "alternatives": [
            ("Inkscape", "aie install inkscape", "Powerful vector graphics editor supporting SVG, AI, and EPS formats"),
        ],
    },
    "premiere": {
        "name": "Adobe Premiere Pro",
        "description": "Adobe Premiere Pro is not available natively on Linux.",
        "alternatives": [
            ("Kdenlive", "aie install kdenlive", "Feature-rich multi-track video editor for Linux"),
            ("Shotcut", "aie install shotcut", "Cross-platform open-source video editor"),
            ("DaVinci Resolve", "https://www.blackmagicdesign.com", "Professional cinema-grade video editor available for Linux"),
        ],
    },
    "acrobat": {
        "name": "Adobe Acrobat Reader",
        "description": "Official Adobe Acrobat Reader is no longer maintained for Linux.",
        "alternatives": [
            ("Evince", "aie install evince", "Default fast and lightweight PDF and document viewer"),
            ("Okular", "aie install okular", "Advanced document viewer supporting annotations and forms"),
        ],
    },
    "itunes": {
        "name": "Apple iTunes",
        "description": "Apple iTunes is not available on Linux.",
        "alternatives": [
            ("Rhythmbox", "aie install rhythmbox", "Default music player and organizer for GNOME"),
            ("Clementine", "aie install clementine", "Feature-packed music player and library manager"),
            ("Spotify", "aie install spotify", "Music streaming client available natively"),
        ],
    },
    "safari": {
        "name": "Apple Safari",
        "description": "Apple Safari is exclusive to Apple platforms and is not available on Linux.",
        "alternatives": [
            ("Firefox", "aie install firefox", "Fast, private open-source web browser"),
            ("Google Chrome", "aie install chrome", "Popular web browser"),
            ("Chromium", "aie install chromium", "Open-source foundation of Chrome"),
        ],
    },
    "notepadplusplus": {
        "name": "Notepad++",
        "description": "Notepad++ is a Windows-only text editor.",
        "alternatives": [
            ("Notepadqq", "sudo apt install notepadqq", "Linux Notepad++ clone with identical look and feel"),
            ("VS Code", "aie install vscode", "Extensible modern code editor"),
            ("Kate", "aie install kate", "Feature-rich text editor with tabs and syntax highlighting"),
        ],
    },
    "onedrive": {
        "name": "Microsoft OneDrive",
        "description": "The official Microsoft OneDrive desktop client is not available on Linux.",
        "alternatives": [
            ("OneDrive in Browser", "https://onedrive.live.com", "Access files in your web browser"),
            ("onedrive CLI", "sudo apt install onedrive", "Open-source Linux client for Microsoft OneDrive"),
        ],
    },
    "outlook": {
        "name": "Microsoft Outlook",
        "description": "Microsoft Outlook desktop app is not natively available on Linux.",
        "alternatives": [
            ("Thunderbird", "aie install thunderbird", "Open-source email and calendar client compatible with Exchange/IMAP"),
            ("Outlook on the Web", "https://outlook.com", "Official web access in any browser"),
        ],
    },
    "onenote": {
        "name": "Microsoft OneNote",
        "description": "Microsoft OneNote is not natively available as a Linux desktop application.",
        "alternatives": [
            ("OneNote on the Web", "https://onenote.com", "Official Microsoft OneNote in any web browser"),
            ("Joplin", "flatpak install flathub net.cozic.joplin_desktop", "Open-source note-taking app with markdown, sync, and encryption"),
            ("Obsidian", "sudo snap install obsidian --classic", "Powerful local-first markdown note-taking and knowledge base"),
        ],
    },
    "publisher": {
        "name": "Microsoft Publisher",
        "description": "Microsoft Publisher is not available for Linux.",
        "alternatives": [
            ("Scribus", "aie install scribus", "Professional open-source desktop publishing and layout tool"),
            ("LibreOffice Draw", "aie install libreoffice", "Vector graphics and document layout editor"),
        ],
    },
    "visio": {
        "name": "Microsoft Visio",
        "description": "Microsoft Visio does not have a native Linux desktop application.",
        "alternatives": [
            ("Draw.io (Diagrams.net)", "https://app.diagrams.net", "Free flowchart, diagram, and network topology editor in your browser"),
            ("Dia", "aie install dia", "Lightweight GTK+ diagramming and flowchart tool for Linux"),
            ("LibreOffice Draw", "aie install libreoffice", "Vector graphics and flowchart creation tool"),
        ],
    },
    "visualstudio": {
        "name": "Microsoft Visual Studio",
        "description": "Full Microsoft Visual Studio (IDE) is Windows-only. Note that VS Code IS available for Linux.",
        "alternatives": [
            ("VS Code", "aie install vscode", "Lightweight, powerful, extensible code editor with full language support"),
            ("VSCodium", "flatpak install flathub com.vscodium.codium", "Community-driven, telemetry-free binary distribution of VS Code"),
            ("JetBrains IDEs", "https://www.jetbrains.com", "Professional IDEs for Linux (PyCharm, CLion, Rider, IntelliJ)"),
        ],
    },
    "paint": {
        "name": "Microsoft Paint (MS Paint)",
        "description": "Microsoft Paint is a built-in Windows utility and does not run natively on Linux.",
        "alternatives": [
            ("Drawing", "aie install drawing", "Modern GNOME drawing application designed as a simple Paint alternative"),
            ("KolourPaint", "sudo apt install kolourpaint", "Easy-to-use KDE paint and drawing application"),
            ("GIMP", "aie install gimp", "Full-featured image manipulation editor for advanced editing"),
        ],
    },
    "paintnet": {
        "name": "Paint.NET",
        "description": "Paint.NET is developed exclusively for Windows using the .NET Framework.",
        "alternatives": [
            ("Drawing", "aie install drawing", "Simple image drawing and editing tool for Linux"),
            ("GIMP", "aie install gimp", "Advanced image editor supporting layers, effects, and plugins"),
            ("Photopea", "https://photopea.com", "Free browser-based photo editor supporting layers and PSD files"),
        ],
    },
    "winrar": {
        "name": "WinRAR",
        "description": "WinRAR is a Windows archiver utility.",
        "alternatives": [
            ("Archive Manager (File Roller)", "Built-in", "Default graphical archive tool; handles zip, tar, gz, and 7z"),
            ("RAR/7-Zip command-line support", "sudo apt install p7zip-full unrar", "Enables full RAR and 7z extraction in terminal and GUI"),
        ],
    },
    "rufus": {
        "name": "Rufus",
        "description": "Rufus is a Windows-only bootable USB drive creator.",
        "alternatives": [
            ("Startup Disk Creator", "Built-in", "Pre-installed Ubuntu/Debian tool for creating bootable USB flash drives"),
            ("BalenaEtcher", "https://etcher.balena.io", "User-friendly cross-platform USB and SD card image flasher"),
            ("Raspberry Pi Imager", "sudo apt install rpi-imager", "Simple, reliable OS image writer for USB and SD cards"),
            ("Ventoy", "https://ventoy.net", "Multi-boot USB creator; copy ISO files directly to USB"),
        ],
    },
    "ccleaner": {
        "name": "CCleaner",
        "description": "CCleaner is a Windows/macOS system cleaner.",
        "alternatives": [
            ("BleachBit", "aie install bleachbit", "Open-source disk cleaner; frees cache, temporary files, and logs"),
            ("Stacer", "aie install stacer", "All-in-one Linux system optimizer, resource monitor, and cleaner"),
            ("APT Autoremove", "sudo apt autoremove -y", "Built-in package manager command to remove unused dependencies"),
        ],
    },
    "utorrent": {
        "name": "uTorrent / BitTorrent",
        "description": "uTorrent desktop is proprietary and discontinued on Linux.",
        "alternatives": [
            ("qBittorrent", "aie install qbittorrent", "Clean, ad-free, open-source BitTorrent client with search engine"),
            ("Transmission", "aie install transmission", "Fast, lightweight BitTorrent client with simple desktop UI"),
        ],
    },
    "idm": {
        "name": "Internet Download Manager (IDM)",
        "description": "Internet Download Manager (IDM) is Windows-only software.",
        "alternatives": [
            ("uGet", "sudo apt install uget", "Multi-source, multi-connection download accelerator for Linux"),
            ("aria2", "sudo apt install aria2", "High-speed multi-protocol command-line download utility"),
        ],
    },
    "camtasia": {
        "name": "TechSmith Camtasia",
        "description": "Camtasia screen recorder and video editor is not available for Linux.",
        "alternatives": [
            ("OBS Studio", "aie install obs-studio", "Professional screen recording and live streaming suite"),
            ("SimpleScreenRecorder", "aie install simplescreenrecorder", "Lightweight, easy-to-use desktop screen recorder"),
            ("Kdenlive", "aie install kdenlive", "Full-featured multi-track video editor for editing recordings"),
        ],
    },
    "coreldraw": {
        "name": "CorelDRAW",
        "description": "CorelDRAW Graphics Suite is developed for Windows and macOS only.",
        "alternatives": [
            ("Inkscape", "aie install inkscape", "Professional vector graphics editor (.svg, .ai, .eps compatible)"),
            ("Vectr", "https://vectr.com", "Free vector graphics editor accessible in web browser"),
        ],
    },
    "autocad": {
        "name": "Autodesk AutoCAD",
        "description": "Autodesk AutoCAD is not natively available on Linux.",
        "alternatives": [
            ("FreeCAD", "flatpak install flathub org.freecad.FreeCAD", "Open-source parametric 3D CAD modeler"),
            ("LibreCAD", "sudo apt install librecad", "Open-source 2D Computer-Aided Design application"),
            ("AutoCAD Web", "https://web.autocad.com", "Official AutoCAD browser version"),
        ],
    },
    "solidworks": {
        "name": "SolidWorks",
        "description": "Dassault Systèmes SolidWorks is Windows-only CAD software.",
        "alternatives": [
            ("FreeCAD", "flatpak install flathub org.freecad.FreeCAD", "Open-source parametric 3D CAD modeler"),
            ("Onshape", "https://www.onshape.com", "Professional cloud-native 3D CAD running entirely in browser"),
        ],
    },
    "flstudio": {
        "name": "FL Studio (FruityLoops)",
        "description": "FL Studio does not have an official Linux native version.",
        "alternatives": [
            ("LMMS", "aie install lmms", "Linux MultiMedia Studio: music production software with FL Studio style workflow"),
            ("Ardour", "aie install ardour", "Professional digital audio workstation (DAW) for recording and mixing"),
            ("Audacity", "aie install audacity", "Multi-track audio recording and editing tool"),
        ],
    },
    "ableton": {
        "name": "Ableton Live",
        "description": "Ableton Live is not natively available on Linux.",
        "alternatives": [
            ("Bitwig Studio", "https://www.bitwig.com", "Modern DAW developed by former Ableton engineers with full native Linux support"),
            ("Ardour", "aie install ardour", "Full-featured professional open-source digital audio workstation"),
            ("LMMS", "aie install lmms", "Music production software with beat and synth sequencing"),
        ],
    },
    "evernote": {
        "name": "Evernote",
        "description": "Evernote does not provide an official native Linux desktop application.",
        "alternatives": [
            ("Joplin", "flatpak install flathub net.cozic.joplin_desktop", "Open-source note-taking app with sync, encryption, and Evernote import"),
            ("Obsidian", "sudo snap install obsidian --classic", "Modern markdown knowledge base and notes app"),
            ("Evernote on Web", "https://evernote.com", "Access your Evernote notebooks via any web browser"),
        ],
    },
    "aftereffects": {
        "name": "Adobe After Effects",
        "description": "Adobe After Effects is not available on Linux.",
        "alternatives": [
            ("Blender", "aie install blender", "Professional 3D creation suite with VFX compositing and motion tracking"),
            ("Natron", "https://natrongithub.github.io", "Node-based open-source digital compositor similar to Nuke and After Effects"),
            ("DaVinci Resolve / Fusion", "https://www.blackmagicdesign.com", "Industry-standard visual effects and motion graphics for Linux"),
        ],
    },
    "indesign": {
        "name": "Adobe InDesign",
        "description": "Adobe InDesign is not available natively on Linux.",
        "alternatives": [
            ("Scribus", "aie install scribus", "Professional open-source page layout and desktop publishing application"),
        ],
    },
    "lightroom": {
        "name": "Adobe Lightroom",
        "description": "Adobe Lightroom is not available natively on Linux.",
        "alternatives": [
            ("Darktable", "aie install darktable", "Open-source photography workflow application and non-destructive RAW developer"),
            ("RawTherapee", "aie install rawtherapee", "Powerful RAW photo processing and non-destructive image editor"),
        ],
    },
    "audition": {
        "name": "Adobe Audition",
        "description": "Adobe Audition is not available on Linux.",
        "alternatives": [
            ("Audacity", "aie install audacity", "Widely-used multi-track audio recording and editing tool"),
            ("Ardour", "aie install ardour", "Professional digital audio workstation with multi-track recording"),
        ],
    },
    "garageband": {
        "name": "Apple GarageBand",
        "description": "Apple GarageBand is exclusive to macOS and iOS and is not available on Linux.",
        "alternatives": [
            ("LMMS", "aie install lmms", "Music production workstation with built-in synths, beats, and instruments"),
            ("Ardour", "aie install ardour", "Full-featured audio recording and MIDI sequencing workstation"),
            ("Audacity", "aie install audacity", "Easy audio recording and editing software"),
        ],
    },
    "finalcut": {
        "name": "Apple Final Cut Pro",
        "description": "Apple Final Cut Pro is exclusive to macOS and is not available on Linux.",
        "alternatives": [
            ("Kdenlive", "aie install kdenlive", "Powerful multi-track non-linear video editor for Linux"),
            ("DaVinci Resolve", "https://www.blackmagicdesign.com", "Hollywood-grade video editing, color correction, and audio post-production"),
            ("Shotcut", "aie install shotcut", "Cross-platform open-source video editor"),
        ],
    },
    "imovie": {
        "name": "Apple iMovie",
        "description": "Apple iMovie is exclusive to Apple devices.",
        "alternatives": [
            ("Kdenlive", "aie install kdenlive", "Multi-track video editor with transitions, titles, and effects"),
            ("Shotcut", "aie install shotcut", "Intuitive video editor for quick clips and exports"),
            ("OpenShot", "sudo apt install openshot-qt", "Simple, user-friendly video editor with drag-and-drop timeline"),
        ],
    },
    "pages": {
        "name": "Apple Pages",
        "description": "Apple Pages is exclusive to Apple platforms.",
        "alternatives": [
            ("LibreOffice Writer", "aie install libreoffice", "Full-featured open-source word processor (.docx compatible)"),
            ("Pages on iCloud Web", "https://icloud.com", "Use official Apple Pages in any web browser with free Apple ID"),
        ],
    },
    "keynote": {
        "name": "Apple Keynote",
        "description": "Apple Keynote is exclusive to Apple platforms.",
        "alternatives": [
            ("LibreOffice Impress", "aie install libreoffice", "Presentation software with transitions and slide deck tools"),
            ("Keynote on iCloud Web", "https://icloud.com", "Use official Apple Keynote in any web browser"),
        ],
    },
    "numbers": {
        "name": "Apple Numbers",
        "description": "Apple Numbers is exclusive to Apple platforms.",
        "alternatives": [
            ("LibreOffice Calc", "aie install libreoffice", "Spreadsheet editor with formulas, charts, and pivot tables"),
            ("Numbers on iCloud Web", "https://icloud.com", "Use official Apple Numbers in any web browser"),
        ],
    },
}

UNSUPPORTED_APP_ALIASES: dict[str, str] = {
    "word": "msword",
    "msword": "msword",
    "microsoftword": "msword",
    "winword": "msword",
    "word365": "msword",
    "excel": "msexcel",
    "msexcel": "msexcel",
    "microsoftexcel": "msexcel",
    "excel365": "msexcel",
    "powerpoint": "powerpoint",
    "mspowerpoint": "powerpoint",
    "microsoftpowerpoint": "powerpoint",
    "ppt": "powerpoint",
    "pptx": "powerpoint",
    "powerpoint365": "powerpoint",
    "office": "msoffice",
    "msoffice": "msoffice",
    "microsoftoffice": "msoffice",
    "office365": "msoffice",
    "ms365": "msoffice",
    "access": "msaccess",
    "msaccess": "msaccess",
    "microsoftaccess": "msaccess",
    "outlook": "outlook",
    "msoutlook": "outlook",
    "microsoftoutlook": "outlook",
    "onenote": "onenote",
    "msonenote": "onenote",
    "microsoftonenote": "onenote",
    "publisher": "publisher",
    "mspublisher": "publisher",
    "microsoftpublisher": "publisher",
    "visio": "visio",
    "msvisio": "visio",
    "microsoftvisio": "visio",
    "visualstudio": "visualstudio",
    "msvisualstudio": "visualstudio",
    "microsoftvisualstudio": "visualstudio",
    "vs2022": "visualstudio",
    "vs2019": "visualstudio",
    "paint": "paint",
    "mspaint": "paint",
    "paint3d": "paint",
    "microsoftpaint": "paint",
    "paintnet": "paintnet",
    "paintdotnet": "paintnet",
    "winrar": "winrar",
    "rufus": "rufus",
    "ccleaner": "ccleaner",
    "utorrent": "utorrent",
    "bittorrent": "utorrent",
    "microtorrent": "utorrent",
    "idm": "idm",
    "internetdownloadmanager": "idm",
    "camtasia": "camtasia",
    "techsmithcamtasia": "camtasia",
    "coreldraw": "coreldraw",
    "corel": "coreldraw",
    "autocad": "autocad",
    "autodeskautocad": "autocad",
    "autodesk": "autocad",
    "solidworks": "solidworks",
    "solidwork": "solidworks",
    "flstudio": "flstudio",
    "fruityloops": "flstudio",
    "ableton": "ableton",
    "abletonlive": "ableton",
    "evernote": "evernote",
    "photoshop": "photoshop",
    "adobephotoshop": "photoshop",
    "illustrator": "illustrator",
    "adobeillustrator": "illustrator",
    "premiere": "premiere",
    "adobepremiere": "premiere",
    "premierepro": "premiere",
    "aftereffects": "aftereffects",
    "adobeaftereffects": "aftereffects",
    "indesign": "indesign",
    "adobeindesign": "indesign",
    "lightroom": "lightroom",
    "adobelightroom": "lightroom",
    "audition": "audition",
    "adobeaudition": "audition",
    "acrobat": "acrobat",
    "adobereader": "acrobat",
    "acrobatreader": "acrobat",
    "adobeacrobat": "acrobat",
    "itunes": "itunes",
    "appleitunes": "itunes",
    "safari": "safari",
    "applesafari": "safari",
    "garageband": "garageband",
    "finalcut": "finalcut",
    "finalcutpro": "finalcut",
    "fcpx": "finalcut",
    "imovie": "imovie",
    "appleimovie": "imovie",
    "pages": "pages",
    "applepages": "pages",
    "keynote": "keynote",
    "applekeynote": "keynote",
    "numbers": "numbers",
    "applenumbers": "numbers",
    "notepadplusplus": "notepadplusplus",
    "notepadplus": "notepadplusplus",
    "onedrive": "onedrive",
    "microsoftonedrive": "onedrive",
}


def _lookup_unsupported_app(raw_name: str) -> dict[str, Any] | None:
    """Check for a known Windows/Mac application unsupported on Linux."""
    key = UNSUPPORTED_APP_ALIASES.get(_normalise_app_name(raw_name))
    return UNSUPPORTED_APPS.get(key) if key else None


def _extract_package_target(query: str) -> tuple[str, str]:
    """Extract (action, target_name) from direct or conversational requests."""
    words = query.strip().split()
    clean_words = []
    for w in words:
        low = w.lower()
        if not clean_words and low in ("sudo", "apt", "nala", "aie"):
            continue
        clean_words.append(w)

    verb_idx = -1
    action = "install"
    for i, w in enumerate(clean_words):
        if w.lower() in ("install", "remove", "uninstall", "purge"):
            verb_idx = i
            action = {"install": "install", "remove": "remove", "uninstall": "remove", "purge": "purge"}[w.lower()]
            break
    if verb_idx == -1:
        return action, ""

    raw_targets = clean_words[verb_idx + 1:]
    trailing_fluff = {
        "for", "me", "please", "pls", "on", "my", "computer", "pc", "laptop",
        "linux", "system", "now", "app", "application", "software", "package",
        "the", "a", "an", "thanks", "thank", "you", "u",
    }
    while raw_targets and raw_targets[-1].lower() in trailing_fluff:
        raw_targets.pop()
    return action, " ".join(raw_targets).strip()


def _format_unsupported_app_message(app: dict[str, Any]) -> str:
    lines = [
        f"{app['name']} is not natively supported on Linux.",
        "", app["description"], "",
        "Recommended Linux alternatives and options:",
    ]
    for alt_name, cmd_or_url, desc in app["alternatives"]:
        if cmd_or_url.startswith("http"):
            lines.append(f"  • {alt_name}: {desc} ({cmd_or_url})")
        else:
            lines.append(f"  • {alt_name}: {desc}")
            lines.append(f"    Command: {cmd_or_url}")
    lines.extend([
        "", "• Browse to get info:",
        "  Open the Software Center from the application menu to search and browse available apps.",
        "", "Nothing has run.",
    ])
    return "\n".join(lines)


def _format_package_not_found_message(raw_name: str, action: str = "install") -> str:
    if not raw_name:
        return (
            "For safety, package actions must specify a valid package name, for example:\n\n"
            "  aie install cmake\n"
            "  aie remove htop\n\n"
            "• Browse to get info:\n"
            "  Open the Software Center from the application menu to browse available software.\n\n"
            "• Search for packages:\n"
            "  apt search <term>\n\n"
            "Nothing has run."
        )
    return (
        f"Package '{raw_name}' was not found in the system repositories.\n\n"
        f"• Check the spelling or search available packages:\n"
        f"  apt search {raw_name}\n\n"
        f"• Browse to get info:\n"
        f"  Open the Software Center from the application menu to browse and search for software.\n\n"
        f"• Standard package command format:\n"
        f"  aie {action} <package-name>\n\n"
        f"Nothing has run."
    )


def _format_conversational_package_message(action: str, resolved_pkg: str, raw_name: str) -> str:
    search_term = raw_name or resolved_pkg
    return (
        f"For safety, conversational requests are not run automatically.\n\n"
        f"Did you mean:\n"
        f"  aie {action} {resolved_pkg}\n\n"
        f"• Run standard command:\n"
        f"  aie {action} {resolved_pkg}\n\n"
        f"• Browse to get info:\n"
        f"  Open the Software Center from the application menu or search with 'apt search {search_term}'.\n\n"
        f"Nothing has run."
    )
