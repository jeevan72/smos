#!/usr/bin/env bash
set -euo pipefail
# Build the local CPU engine and install the one English model in the user's home.
root="${XDG_DATA_HOME:-$HOME/.local/share}/simplemode-voice"
script_dir="$(cd -- "$(dirname -- "$0")" && pwd)"
for command in git cmake c++ curl pw-record wtype wl-copy; do
    command -v "$command" >/dev/null || { echo "Missing dependency: $command" >&2; exit 1; }
done
/usr/bin/python3 -c 'import gi; gi.require_version("Gtk", "3.0"); gi.require_version("GtkLayerShell", "0.1")' || { echo 'Install python3-gi, gir1.2-gtk-3.0 and gir1.2-gtklayershell-0.1.' >&2; exit 1; }
/usr/bin/python3 -c 'import gi; gi.require_version("AyatanaAppIndicator3", "0.1")' 2>/dev/null || echo 'Optional: install gir1.2-ayatanaappindicator3-0.1 for the top-bar icon.' >&2
mkdir -p "$root" "$HOME/.local/bin" "$HOME/.local/share/applications"
build_dir="$(mktemp -d)"
trap 'rm -rf "$build_dir"' EXIT
git clone --quiet --depth 1 --branch v1.8.3 https://github.com/ggml-org/whisper.cpp.git "$build_dir/whisper"
cmake -S "$build_dir/whisper" -B "$build_dir/build" -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DBUILD_SHARED_LIBS=OFF -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_SERVER=OFF
cmake --build "$build_dir/build" --target whisper-cli -j 2
install -m 755 "$build_dir/build/bin/whisper-cli" "$root/whisper-cli"
model="$root/ggml-base.en-q8_0.bin"
if ! printf '%s  %s\n' a4d4a0768075e13cfd7e19df3ae2dbc4a68d37d36a7dad45e8410c9a34f8c87e "$model" | sha256sum -c --status; then
    curl -fL --retry 2 -o "$build_dir/model" https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en-q8_0.bin
    printf '%s  %s\n' a4d4a0768075e13cfd7e19df3ae2dbc4a68d37d36a7dad45e8410c9a34f8c87e "$build_dir/model" | sha256sum -c
    install -m 644 "$build_dir/model" "$model"
fi
install -m 755 "$script_dir/simplemode_voice.py" "$HOME/.local/bin/simplemode-voice"
cat > "$HOME/.local/share/applications/simplemode-voice.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=SimpleMode Voice
Comment=Offline English voice typing
Exec=$HOME/.local/bin/simplemode-voice
Icon=audio-input-microphone
Categories=Utility;Accessibility;
Terminal=false
EOF
printf 'Installed. Start SimpleMode Voice from the application menu.\n'
