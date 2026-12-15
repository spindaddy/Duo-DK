#!/usr/bin/env bash
# Launch Duo DK in a MAME window for testing.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
MAME_ROOT="${MAME_ROOT:-$HOME/.local/mame}"
MAME_BIN="${MAME_BIN:-$MAME_ROOT/usr/bin/mame}"
export LD_LIBRARY_PATH="$MAME_ROOT/usr/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
if [[ -n "${DISPLAY:-}" ]]; then
  export SDL_VIDEODRIVER="${SDL_VIDEODRIVER:-x11}"
fi

ROMPATH="$ROOT/roms/patched"
SHARE="$MAME_ROOT/usr/share/mame"
mkdir -p "$ROOT/build/nvram" "$ROOT/snap" "$ROOT/cfg"

exec "$MAME_BIN" dkong \
  -rompath "$ROMPATH" \
  -window \
  -resolution 1120x840 \
  -skip_gameinfo \
  -cfg_directory "$ROOT/cfg" \
  -nvram_directory "$ROOT/build/nvram" \
  -snapshot_directory "$ROOT/snap" \
  -bgfx_path "$SHARE/bgfx" \
  -languagepath "$SHARE/language" \
  -pluginspath "$SHARE/plugins" \
  -artpath "$SHARE/artwork" \
  -hashpath "$SHARE/hash" \
  -autoboot_script "$ROOT/tools/mame_keyboard_assist.lua" \
  "$@"
