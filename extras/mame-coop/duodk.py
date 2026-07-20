#!/usr/bin/env python3
"""
Duo DK — simultaneous 2P Donkey Kong for MAME on macOS / Linux.

Launches two synced MAME sessions with the coopkong plugin (DK Bros by
Jon Wilson / 10yard). Session 1 is on screen; session 2 runs headless and
feeds player 2 into the shared playfield.

You must supply your own legally obtained dkong.zip ROM.
"""

from __future__ import annotations

import argparse
import atexit
import os
import signal
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ROM_PATH = ROOT / "roms" / "dkong.zip"
SESSION_DIR = ROOT / "session"
PLUGINS_DIR = ROOT / "plugins"
CFG_P1 = ROOT / "config" / "dkong_p1"
CFG_P2 = ROOT / "config" / "dkong_p2"

# Map P2 bindings from the visible session cfg onto P1 ports for the hidden session.
CONTROL_REMAP = [
    (":IN0", ":INX"),
    ("P1_", "PX_"),
    (":IN1", ":IN0"),
    ("P2_", "P1_"),
    (":INX", ":IN1"),
    ("PX_", "P2_"),
]
CONTROL_KEYS = (
    "P1_JOYSTICK_LEFT",
    "P1_JOYSTICK_RIGHT",
    "P1_JOYSTICK_UP",
    "P1_JOYSTICK_DOWN",
    "P1_BUTTON1",
)

CHILDREN: list[subprocess.Popen] = []


def find_mame() -> str:
    env = os.environ.get("MAME")
    if env and shutil.which(env):
        return env
    for name in ("mame", "mame64"):
        path = shutil.which(name)
        if path:
            return path
    sys.exit("ERROR: mame not found on PATH. Install MAME or set MAME=/path/to/mame")


def ensure_layout() -> None:
    SESSION_DIR.mkdir(parents=True, exist_ok=True)
    CFG_P1.mkdir(parents=True, exist_ok=True)
    CFG_P2.mkdir(parents=True, exist_ok=True)
    for name in ("s1.dat", "s2.dat"):
        path = SESSION_DIR / name
        path.touch(exist_ok=True)
    if not ROM_PATH.is_file():
        sys.exit(
            f"ERROR: Missing {ROM_PATH}\n"
            "Place your dkong.zip in the roms/ folder (do not commit it)."
        )
    if not (PLUGINS_DIR / "coopkong" / "init.lua").is_file():
        sys.exit("ERROR: plugins/coopkong is missing.")


def sync_p2_controls() -> None:
    """After exit: copy P2 bindings from session 1 cfg into session 2 as P1."""
    src = CFG_P1 / "dkong.cfg"
    dst = CFG_P2 / "dkong.cfg"
    if not src.is_file():
        return
    text = src.read_text(encoding="utf-8", errors="replace")
    if not all(key in text for key in CONTROL_KEYS):
        return
    for old, new in CONTROL_REMAP:
        text = text.replace(old, new)
    dst.write_text(text, encoding="utf-8")


def kill_children() -> None:
    for proc in CHILDREN:
        if proc.poll() is None:
            proc.terminate()
    deadline = time.time() + 3
    for proc in CHILDREN:
        while proc.poll() is None and time.time() < deadline:
            time.sleep(0.05)
        if proc.poll() is None:
            proc.kill()


def find_bgfx_path() -> Path | None:
    """Locate MAME's BGFX asset tree (Homebrew puts it under share/mame/bgfx)."""
    candidates: list[Path] = []
    mame_bin = Path(find_mame()).resolve()
    # e.g. .../Cellar/mame/0.288/bin/mame → .../share/mame/bgfx
    for parent in mame_bin.parents:
        candidates.append(parent / "share" / "mame" / "bgfx")
    candidates.extend(
        [
            Path("/usr/local/share/mame/bgfx"),
            Path("/opt/homebrew/share/mame/bgfx"),
            ROOT / "bgfx",
        ]
    )
    for path in candidates:
        if (path / "chains").is_dir() or (path / "shaders").is_dir():
            return path
    return None


def video_args(bgfx_path: Path | None) -> list[str]:
    if bgfx_path is not None:
        return [
            "-video",
            "bgfx",
            "-bgfx_path",
            str(bgfx_path),
            "-bgfx_screen_chains",
            "unfiltered",
        ]
    return ["-video", "opengl"]


def build_common_args(mame: str, params: str) -> list[str]:
    return [
        mame,
        "dkong",
        "-rompath",
        str(ROOT / "roms"),
        "-pluginspath",
        str(PLUGINS_DIR),
        "-plugins",
        "-plugin",
        "coopkong",
        "-skip_gameinfo",
        "-throttle",
        "-nosleep",
        "-autoframeskip",
        "-background_input",
        "-volume",
        "0",
        "-homepath",
        str(ROOT),
    ]


def launch(args: argparse.Namespace) -> int:
    ensure_layout()
    mame = find_mame()
    params = " ".join(p.upper() for p in args.params).strip()
    window = args.window or "WINDOW" in params or (ROOT / "WINDOW").exists()
    show2 = "SHOW2" in params
    bgfx_path = find_bgfx_path()
    display = video_args(bgfx_path)

    common = build_common_args(mame, params)

    session1 = common + [
        "-autoboot_command",
        f"--S1 {params}".strip(),
        "-cfg_directory",
        str(CFG_P1),
        *display,
    ]
    if window:
        session1 += ["-window"]

    session2 = common + [
        "-autoboot_command",
        f"--S2 {params}".strip(),
        "-cfg_directory",
        str(CFG_P2),
        "-seconds_to_run",
        "-1",
    ]
    if show2:
        session1 += ["-window"]
        session2 += ["-window", *display]
    else:
        session2 += ["-video", "none"]

    if "SYNCINPUT" in params:
        # Both sessions share P1 cfg (useful for debugging).
        session2 = [
            a if a != str(CFG_P2) else str(CFG_P1) for a in session2
        ]

    atexit.register(kill_children)
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    # Headless co-op session first so it is ready when the visible session boots.
    p2 = subprocess.Popen(session2, cwd=ROOT)
    CHILDREN.append(p2)
    time.sleep(0.4)

    p1 = subprocess.Popen(session1, cwd=ROOT)
    CHILDREN.append(p1)
    code = p1.wait()

    kill_children()
    sync_p2_controls()
    return code if code is not None else 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Duo DK — 2-player simultaneous Donkey Kong (MAME)"
    )
    parser.add_argument(
        "params",
        nargs="*",
        help="Optional flags: WINDOW INVINCIBLE SHOW2 SYNCINPUT AUDIT",
    )
    parser.add_argument(
        "--window",
        action="store_true",
        help="Force windowed mode",
    )
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(launch(parse_args()))
