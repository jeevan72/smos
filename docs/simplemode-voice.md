# SimpleMode Voice

SimpleMode Voice is a small Wayland/Hyprland dictation indicator, informed by
Handy's MIT-licensed recording overlay and focus handling. It uses one local
English model, `ggml-base.en-q8_0` (78 MB), with whisper.cpp on the CPU. Audio
and transcription stay on the machine. Accuracy and speed depend on hardware,
accent, and microphone quality.

On Ubuntu, install `python3-gi`, `gir1.2-gtk-3.0`,
`gir1.2-gtklayershell-0.1`, `gir1.2-ayatanaappindicator3-0.1`, `pipewire-bin`, `wtype`, `wl-clipboard`, `git`,
`cmake`, `g++`, and `curl`; run `tools/setup_simplemode_voice.sh`. This downloads
and checks the model and builds whisper.cpp. Launch **SimpleMode Voice** from
the application menu. In Hyprland bind a free shortcut to
`~/.local/bin/simplemode-voice toggle`, for example:

```
bindd = ALT, SPACE, Toggle dictation, exec, ~/.local/bin/simplemode-voice toggle
```

Click a text field, press the shortcut, speak English, and press it again. The
indicator shows Listening and Transcribing. The result is copied to the
clipboard and pasted with Ctrl+V; terminal applications that use Ctrl+Shift+V
may need a manual paste. This overwrites the clipboard. On GNOME Wayland, the result is copied to the clipboard; press Ctrl+V to paste it. If the indicator reports an error, check the microphone, model and output tools. It uses the default PipeWire input device.

Handy: https://github.com/cjpais/Handy (MIT, Copyright 2025 CJ Pais).
whisper.cpp: https://github.com/ggml-org/whisper.cpp (MIT).

The top-bar microphone icon shows the current state. Right-click it for recording controls and Quit; the floating indicator also remains available. The tray icon requires Ayatana AppIndicator and a desktop system tray.

On GNOME Wayland the tray icon replaces the unsupported floating layer-shell indicator. Set a GNOME custom shortcut to `simplemode-voice toggle`; Alt+Space normally opens the window menu, so assigning it to dictation overrides that shortcut.

The microphone window displays a rolling preview of recent speech every few seconds. The preview is approximate and may lag; stopping dictation runs a final pass on the complete recording. On GNOME it is a regular window, and the completed text is copied for manual pasting.
