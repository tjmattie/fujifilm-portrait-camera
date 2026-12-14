"""Exercise the installed virtual camera locally, without a call or recording."""

import ctypes
from pathlib import Path
import sys
import threading
from time import perf_counter
import winreg

import cv2
import numpy as np

from portrait_camera import CLSID, DLL, SERVER, USER
from directshow_capture import open_virtual_capture, virtual_camera_index


def _check_video(result):
    try:
        registered = Path(winreg.QueryValue(USER, SERVER))
    except FileNotFoundError:
        raise RuntimeError("Camera registration missing. Run PortraitSetup.exe install first.") from None
    if registered != DLL:
        raise RuntimeError(f"Run this check from the registered installation at {registered.parent}.")

    camera = ctypes.WinDLL(str(DLL))
    if camera.PortraitRequested():
        raise RuntimeError("A camera client is active. Retry outside the call with all previews closed.")

    capture = open_virtual_capture(virtual_camera_index(CLSID))
    try:
        started = perf_counter()
        samples = []
        while perf_counter() - started < 10:
            ok, frame = capture.read()
            if not ok or frame is None:
                raise RuntimeError("Virtual camera read failed. Check HDMI and camera power.")
            if not camera.PortraitRequested():
                raise RuntimeError("Virtual camera did not activate the portrait app. Check its tray listener.")
            elapsed = perf_counter() - started
            if elapsed >= 4:
                gray = cv2.cvtColor(cv2.resize(frame, (160, 90)), cv2.COLOR_BGR2GRAY)
                samples.append(gray.reshape(-1).copy())
        measured = perf_counter() - started - 4
    finally:
        capture.release()

    if camera.PortraitRequested():
        raise RuntimeError("Virtual camera did not release its video reader after the check. Restart the app.")
    if not samples:
        raise RuntimeError("No video arrived during the six-second measurement.")
    frames = np.stack(samples)
    changes = np.flatnonzero(np.any(frames[1:] != frames[:-1], axis=1)) + 1
    longest = np.diff(np.r_[0, changes, len(frames)]).max()
    fps = len(frames) / measured
    result.append((fps, len(changes), longest))
    if (frames.max(axis=1) <= 16).any():
        raise RuntimeError("Black or missing video. Check the panel for Paused or Retrying, HDMI and camera power.")
    if longest >= 30:
        raise RuntimeError("Frozen image for at least 30 frames. Check HDMI and retry with movement in view.")
    if fps < 29:
        raise RuntimeError("Delivery below 29 fps. Check other effects and CPU load, then repeat.")


def main():
    """Verify local video with a bounded camera-read worker."""
    result = []
    error = []

    def run_check():
        try:
            _check_video(result)
        except Exception as exc:
            error.append(str(exc))

    worker = threading.Thread(target=run_check, name="Local camera verification", daemon=True)
    worker.start()
    worker.join(25)
    if worker.is_alive():
        return "Camera verification exceeded 25 seconds. Restart the app outside any call and retry."
    if result:
        fps, changes, longest = result[0]
        print(f"Local 1080p over 6 s: {fps:.1f} fps, {changes} image changes, "
              f"longest identical run {longest} frames.")
    if error:
        return error[0]
    return None


if __name__ == "__main__":
    problem = main()
    if problem:
        sys.exit(problem)
