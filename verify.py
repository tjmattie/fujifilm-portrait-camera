"""Exercise the installed virtual camera locally, without a call or recording."""

import ctypes
from pathlib import Path
import subprocess
import sys
import winreg

import numpy as np

from portrait_camera import DLL, NAME, SERVER, USER

try:
    registered = Path(winreg.QueryValue(USER, SERVER))
except FileNotFoundError:
    sys.exit("Camera registration missing. Run setup.ps1 first.")
if registered != DLL:
    sys.exit(f"Run this check from the registered installation at {registered.parent}.")

camera = ctypes.WinDLL(str(DLL))
if camera.PortraitRequested():
    sys.exit("A camera client is active. Retry outside the call with all previews closed.")

# Ignore four seconds of startup. Keep only small grayscale samples in memory.
# Passthrough prevents FFmpeg from inventing duplicate frames to reach 30 fps.
try:
    sample = subprocess.run(
        ["ffmpeg.exe", "-nostdin", "-hide_banner", "-loglevel", "error",
         "-f", "dshow", "-video_size", "1920x1080", "-framerate", "30",
         "-i", "video=" + NAME, "-an", "-ss", "4", "-t", "6",
         "-vf", "scale=160:90", "-pix_fmt", "gray", "-fps_mode", "passthrough",
         "-f", "rawvideo", "pipe:1"],
        capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=25,
    )
except FileNotFoundError:
    sys.exit("FFmpeg is missing from PATH. Check the installation prerequisites.")
except subprocess.TimeoutExpired:
    sys.exit("Camera timed out. Check the tray status and HDMI connection.")
if sample.returncode:
    sys.exit("Virtual camera read failed. " + sample.stderr.decode(errors="replace").strip())
if camera.PortraitRequested():
    sys.exit("Another camera reader is active. Repeat the isolated check when idle.")

frames = np.frombuffer(sample.stdout, dtype=np.uint8).reshape(-1, 160 * 90)
if not len(frames) or (frames.max(axis=1) <= 16).any():
    sys.exit("Black or missing video. Check the panel for Paused or Retrying, HDMI and camera power.")
changes = np.flatnonzero(np.any(frames[1:] != frames[:-1], axis=1)) + 1
longest = np.diff(np.r_[0, changes, len(frames)]).max()
print(f"Local 1080p over 6 s: {len(frames)/6:.1f} fps, "
      f"{len(changes)} image changes, longest identical run {longest} frames.")
if longest >= 30:
    sys.exit("Frozen image for at least 30 frames. Check HDMI and retry with movement in view.")
if len(frames) < 29 * 6:
    sys.exit("Delivery below 29 fps. Check other effects and CPU load, then repeat.")
