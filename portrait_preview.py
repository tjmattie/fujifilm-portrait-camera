"""Controls for the X-S10 HDMI capture card and portrait camera."""

import ctypes as ct
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import struct
import subprocess
import sys
import threading
from time import perf_counter as clock

CONTROLS = r"Local\FujifilmPortrait.4f19ec78.Controls"


def camera_connected():
    # Query present USB devices without opening the X-S10 or the HDMI card.
    cfg = ct.windll.cfgmgr32
    size = ct.c_ulong()
    flags = 0x101  # CM_GETIDLIST_FILTER_ENUMERATOR | CM_GETIDLIST_FILTER_PRESENT
    if cfg.CM_Get_Device_ID_List_SizeW(ct.byref(size), "USB", flags):
        return False
    devices = ct.create_unicode_buffer(size.value)
    if cfg.CM_Get_Device_ID_ListW("USB", devices, size, flags):
        return False
    ids = devices[:].upper()
    return "VID_04CB&PID_02EA" in ids or "VID_534D&PID_2109" in ids


def watch_panel():
    # Keep this parent free of Tk, OpenCV and camera handles. A native crash
    # in the panel must not take down the sign-in listener with it.
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.CreateEventW.restype = ct.c_void_p
    wake = ct.c_void_p(kernel.CreateEventW(None, False, False, CONTROLS))
    if not wake:
        raise ct.WinError(ct.get_last_error())
    hidden = "--tray" in sys.argv
    try:
        if ct.get_last_error() == 183:
            if not hidden:
                kernel.SetEvent(wake)
            return
        while hidden and not camera_connected():
            if kernel.WaitForSingleObject(wake, 1000) == 0:
                hidden = False
        delay = 1000
        while True:
            args = [sys.executable, "-B", str(Path(__file__).resolve()), "--panel"]
            if hidden:
                args.append("--tray")
            started = clock()
            result = subprocess.run(args, creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode == 0:  # Explicit Exit also ends the listener.
                return
            if clock() - started >= 60:
                delay = 1000
            hidden = kernel.WaitForSingleObject(wake, delay) != 0
            delay = min(delay * 2, 60000)
    finally:
        kernel.CloseHandle(wake)


if __name__ == "__main__" and "--panel" not in sys.argv:
    sys.exit(watch_panel())


import tkinter as tk
from tkinter import messagebox
import winreg
from portrait_camera import DLL, SERVER, NAME, USER, RUN, set_startup

HERE = Path(__file__).resolve().parent
import cv2
import numpy as np
from portrait_effects import PortraitEffects


def _camera_registered():
    try:
        return Path(winreg.QueryValue(USER, SERVER)) == DLL
    except FileNotFoundError:
        return False


def open_card():
    ffmpeg = shutil.which("ffmpeg.exe")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is missing. Make sure ffmpeg.exe is on PATH.")
    base = [ffmpeg, "-hide_banner", "-nostdin"]
    devices = subprocess.run(
        base + ["-list_devices", "true", "-f", "dshow", "-i", "dummy"],
        capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=8,
    ).stderr.decode(errors="replace")
    names = re.findall(r'Alternative name "([^"]*vid_534d&pid_2109&mi_00[^"]*)"', devices, re.I)
    if len(names) != 1:
        raise RuntimeError("Connect one USB Video capture card (534D:2109) and reopen the preview.")
    return subprocess.Popen(
        base + ["-loglevel", "error", "-f", "dshow", "-rtbufsize", "64M",
                "-video_size", "1920x1080", "-framerate", "30", "-vcodec", "mjpeg",
                "-i", "video=" + names[0], "-an", "-c:v", "copy", "-flush_packets", "1",
                "-f", "mjpeg", "pipe:1"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


class LiveFeed:
    def __init__(self):
        cv2.ocl.setUseOpenCL(False)
        cv2.setNumThreads(4)
        self.detector = cv2.FaceDetectorYN.create(
            str(HERE / "face_detection_yunet_2023mar.onnx"), "", (320, 192),
            0.72, 0.3, 500, cv2.dnn.DNN_BACKEND_OPENCV, cv2.dnn.DNN_TARGET_CPU,
        )
        self.effects = PortraitEffects()
        self.stop = threading.Event()
        self.fresh = threading.Condition()
        self.latest = self.output = None
        self.view_size = None
        self.face = None
        self.seen = self.detect_at = self.mix = 0
        self.error = ""
        self.camera_status = "Checking Fujifilm Portrait Camera…"
        self.fps = 0
        self.last_frame = clock()
        self.input_count = 0

    def capture(self):
        # Decode the next JPEG while the render thread processes the last one.
        # A single waiting frame bounds latency when the system is busy.
        pending = bytearray()
        try:
            while not self.stop.is_set():
                block = self.card.stdout.read1(262144)
                if not block:
                    error = self.card.stderr.read(1200).decode(errors="replace").strip()
                    if "Could not run graph" in error:
                        raise RuntimeError("USB Video is busy. Select Fujifilm Portrait Camera in both apps.")
                    raise RuntimeError(error or "The USB Video stream closed. Reconnect the capture card.")
                pending.extend(block)
                if len(pending) > 8_000_000:
                    raise RuntimeError("The capture card did not send a valid MJPEG frame.")
                end = pending.find(b"\xff\xd9")
                while end >= 0:
                    frame = cv2.imdecode(np.frombuffer(pending, np.uint8, end+2), cv2.IMREAD_COLOR)
                    del pending[:end+2]
                    self.input_count += 1
                    if frame is not None:
                        with self.fresh:
                            self.latest = frame
                            self.fresh.notify()
                    end = pending.find(b"\xff\xd9")
        except Exception as exc:
            if not self.stop.is_set():
                self.error = str(exc)

    def track(self, frame, now):
        if now < self.detect_at:
            return
        self.detect_at = now + 0.065
        small = cv2.resize(frame, (320, 192), interpolation=cv2.INTER_LINEAR)
        _, faces = self.detector.detect(small)
        if faces is None:
            return
        face = max(faces, key=lambda row: row[2] * row[3])[:14].copy()
        face[::2] *= frame.shape[1] / 320
        face[1::2] *= frame.shape[0] / 192
        if self.face is None or now - self.seen > 0.45:
            self.face = face
        else:
            # Dampen small box changes but follow a deliberate lean quickly.
            movement = np.linalg.norm(face[:4] - self.face[:4]) / max(face[2], 1)
            self.face += min(1.0, 0.28 + 4 * movement) * (face - self.face)
        self.seen = now

    def render(self):
        started = previous = clock()
        inputs = frames = tracked = 0
        intervals = []
        publisher = None
        publishing = False
        i420 = None
        try:
            if _camera_registered():
                try:
                    publisher = ct.WinDLL(str(DLL))
                    publisher.PortraitStart.argtypes = []
                    publisher.PortraitStart.restype = ct.c_uint32
                    publisher.PortraitSend.argtypes = [ct.POINTER(ct.c_ubyte)]
                    publisher.PortraitSend.restype = None
                    publisher.PortraitStop.argtypes = []
                    publisher.PortraitStop.restype = None
                    error = publisher.PortraitStart()
                    if error:
                        raise ct.WinError(error)
                    publishing = True
                    i420 = np.empty((1620, 1920), np.uint8)
                    self.camera_status = "Fujifilm Portrait Camera is sending"
                except Exception as exc:
                    publisher = None
                    self.camera_status = f"Camera unavailable: {exc}"
            else:
                self.camera_status = "Preview only · Camera not registered"
            while not self.stop.is_set():
                with self.fresh:
                    while self.latest is None and not self.stop.is_set():
                        self.fresh.wait()
                    if self.stop.is_set():
                        break
                    frame, self.latest = self.latest, None
                now = clock()
                mode, strength, margin, fade, touchup, light = self.controls
                view_size = self.view_size
                if not view_size:
                    mode = "Effects"
                self.track(frame, now)
                visible = now - self.seen < 0.20 and self.face is not None
                self.mix = min(1, max(0, self.mix + (now-previous) * (5 if visible else -4)))
                if not self.mix:
                    self.face = None
                processing = (publishing or mode != "Original") and self.face is not None
                original = frame.copy() if processing and (mode != "Effects" or self.mix < 1) else frame
                processed = original
                if processing:
                    processed = self.effects.apply(
                        frame, self.face, strength, margin, fade, touchup, light
                    )
                    if self.mix < 1:
                        cv2.addWeighted(processed, self.mix, original, 1-self.mix, 0,
                                        dst=processed)
                if publishing:
                    if processed.shape != (1080, 1920, 3) or processed.dtype != np.uint8:
                        raise RuntimeError("Fujifilm Portrait Camera requires a 1920x1080 BGR frame.")
                    cv2.cvtColor(processed, cv2.COLOR_BGR2YUV_I420, dst=i420)
                    publisher.PortraitSend(i420.ctypes.data_as(ct.POINTER(ct.c_ubyte)))
                if view_size:
                    frame = original if mode == "Original" else processed
                    if mode == "Split":
                        mid = frame.shape[1] // 2
                        frame[:, mid:] = original[:, mid:]  # mirrored below
                        frame[:, mid-1:mid+1] = (219, 238, 155)
                    view = cv2.resize(frame, view_size, interpolation=cv2.INTER_LINEAR)
                    self.output = cv2.flip(view, 1)
                self.last_frame = clock()
                if frames:
                    intervals.append((now-previous)*1000)
                previous = now
                frames += 1
                tracked += int(visible)
                elapsed = self.last_frame - started
                if elapsed >= 5:
                    self.fps = frames/elapsed
                    print(f"{mode} {self.input_count-inputs} received, {frames} rendered, "
                          f"{self.fps:.1f} fps, face {tracked}/{frames}, "
                          f"gap median {statistics.median(intervals or [0]):.1f} ms, "
                          f"max {max(intervals, default=0):.1f} ms", flush=True)
                    inputs, frames, tracked = self.input_count, 0, 0
                    intervals.clear()
                    started = self.last_frame
        except Exception as exc:
            self.error = f"Preview stopped. {exc}"
        finally:
            if publishing:
                try:
                    publisher.PortraitStop()
                except Exception as exc:
                    self.camera_status = f"Fujifilm Portrait Camera stop failed: {exc}"
                else:
                    self.camera_status = "Fujifilm Portrait Camera stopped"

    def start(self):
        self.card = open_card()
        self.last_frame = clock()
        self.workers = [threading.Thread(target=job, daemon=True)
                        for job in (self.capture, self.render)]
        for worker in self.workers:
            worker.start()

    def close(self):
        self.stop.set()
        with self.fresh:
            self.fresh.notify()
        if self.card.poll() is None:
            self.card.terminate()
        self.card.wait(timeout=4)
        for worker in self.workers:
            worker.join(timeout=2)
        self.card.stdout.close()
        self.card.stderr.close()
        print("Capture card released.", flush=True)


def show_preview(root):
    from portrait_tray import PortraitTray

    ink, muted, accent = "#f1f5f6", "#b1c1cd", "#8be7c5"
    bg, panel, raised = "#10161c", "#19232d", "#30404e"
    root.title("Fujifilm Portrait Camera")
    scale = root.winfo_fpixels("1i") / 96
    root.configure(bg=bg)
    root.option_add("*Font", "{Segoe UI} 10")
    root.option_add("*Button.relief", "flat")
    root.option_add("*Button.borderWidth", 0)
    root.option_add("*Button.cursor", "hand2")
    root.option_add("*Button.activeBackground", "#405567")
    root.option_add("*Button.activeForeground", ink)
    registered = _camera_registered()
    camera = ct.WinDLL(str(DLL)) if registered else None
    settings = Path(os.environ["LOCALAPPDATA"]) / "FujifilmPortrait" / "settings.json"
    try:
        saved = json.loads(settings.read_text(encoding="utf-8"))
    except FileNotFoundError:
        saved = {}
    paused = saved.get("paused", False)
    feed = tray = shown = None
    preview = False
    sizes = {False: "", True: ""}
    sliders = {}
    mode = tk.StringVar(value="Effects")
    comparison_hint = "Comparison is local. Calls always receive the effects."
    retry_at = idle_since = refresh = 0
    problem = ""
    last_status = None
    root.protocol("WM_DELETE_WINDOW", root.quit)

    # A second shortcut launch brings the existing controller back from the tray.
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.OpenEventW.restype = ct.c_void_p
    wake = ct.c_void_p(kernel.OpenEventW(0x100000, False, CONTROLS))
    if not wake:
        raise ct.WinError(ct.get_last_error())

    def save():
        values = {key: value.get() for key, value in sliders.items()}
        values["paused"] = paused
        try:
            settings.parent.mkdir(exist_ok=True)
            pending = settings.with_suffix(".tmp")
            pending.write_text(json.dumps(values), encoding="utf-8")
            pending.replace(settings)
        except OSError as exc:
            warning.config(text=f"Could not save preferences. {exc}")
            warning.pack(fill="x", pady=(3, 0))

    def update_controls(*_):
        if feed:
            feed.controls = (mode.get(), *(value.get() for value in sliders.values()))
        if preview:
            hint.config(text="Original on left    /    Effects on right" if mode.get() == "Split"
                        else comparison_hint)

    def change_startup():
        try:
            set_startup(launch.get())
        except OSError as exc:
            launch.set(not launch.get())
            messagebox.showerror(NAME, f"Windows could not change startup.\n{exc}", parent=root)

    def show():
        root.deiconify()
        root.lift()

    def hide():
        if preview:
            toggle_preview()
        root.withdraw()

    def toggle():
        nonlocal paused, retry_at
        paused = not paused
        retry_at = 0
        if paused and preview:
            toggle_preview()
        save()
        stop.config(text="Resume automatic" if paused else "Stop camera")
        compare.config(state="disabled" if paused else "normal")

    def toggle_preview():
        nonlocal preview, shown
        # Keep the compact controls and the comparison at independent sizes.
        if root.state() == "zoomed":
            root.state("normal")
            root.update_idletasks()
        sizes[preview] = f"{root.winfo_width()}x{root.winfo_height()}"
        preview = not preview
        controls.pack_configure(expand=not preview)
        if preview:
            gallery.pack(side="left", fill="both", expand=True, padx=(0, 16))
        else:
            gallery.pack_forget()
            shown = None
        compare.config(text="Hide preview" if preview else "Show preview")
        update_controls()
        root.minsize(panel_width + (16 + min_preview if preview else 0), panel_height)
        root.geometry(sizes[preview])
        root.update_idletasks()
        if 0 <= root.winfo_x() < root.winfo_screenwidth():
            x = root.winfo_screenwidth() - root.winfo_width() - 16
            if x < root.winfo_x():
                root.geometry(f"+{max(0,x)}+{max(0,root.winfo_y())}")

    body = tk.Frame(root, bg=bg)
    body.pack(fill="both", expand=True, padx=16, pady=14)
    controls = tk.Frame(body, bg=bg)
    controls.pack(side="right", fill="x", expand=True)
    heading = tk.Frame(controls, bg=bg)
    heading.pack(fill="x", pady=(0, 3))
    tk.Label(heading, text="Portrait", font=("Segoe UI Semibold", 16), bg=bg,
             fg=ink).pack(side="left")
    badge = tk.Label(heading, text="●  Starting", fg=accent, bg=bg, font=("Segoe UI Semibold", 10))
    badge.pack(side="right")
    detail = tk.Label(controls, text="X-S10    /    1080p", anchor="w", fg=muted, bg=bg,
                      font=("Segoe UI", 9), justify="left", wraplength=round(268*scale))
    detail.pack(fill="x", pady=(0, 12))
    card = tk.Frame(controls, bg=panel, padx=14, pady=8)
    card.pack(fill="x")
    pending_save = None
    for label, low, high, default, unit in [
        ("Outer blur", 0, 36, 14, " px"),
        ("Clear margin", 0, 50, 0, "%"),
        ("Fade width", 10, 100, 99, "%"),
        ("Skin touch-up", 0, 100, 40, "%"),
        ("Auto lighting", 0, 100, 48, "%"),
    ]:
        row = tk.Frame(card, bg=panel)
        row.pack(fill="x", pady=(5, 0))
        tk.Label(row, text=label, bg=panel, fg=ink).pack(side="left")
        value = tk.IntVar(value=saved.get(label, default))
        sliders[label] = value
        number = tk.Label(row, fg=accent, bg=panel, text=f"{value.get()}{unit}")
        number.pack(side="right")

        def adjust(*_, v=value, target=number, suffix=unit):
            nonlocal pending_save
            target.config(text=f"{v.get()}{suffix}")
            update_controls()
            if pending_save:
                root.after_cancel(pending_save)
            pending_save = root.after(300, save)

        value.trace_add("write", adjust)
        tk.Scale(card, variable=value, from_=low, to=high, orient="horizontal",
                 showvalue=False, length=round(254*scale), width=round(10*scale),
                 sliderlength=round(18*scale), bg=accent,
                 troughcolor="#394957", activebackground="#c4f4df", highlightthickness=0,
                 borderwidth=0, sliderrelief="flat").pack(fill="x", pady=(4, 9))
    actions = tk.Frame(controls, bg=bg)
    actions.pack(fill="x", pady=(12, 8))
    compare = tk.Button(actions, text="Show preview", command=toggle_preview,
                        state="disabled" if paused else "normal", bg="#166751", fg=ink, pady=8)
    compare.pack(side="left", expand=True, fill="x", padx=(0, 4))
    stop = tk.Button(actions, text="Resume automatic" if paused else "Stop camera",
                     command=toggle, bg=raised, fg=ink, pady=8)
    stop.pack(side="left", expand=True, fill="x", padx=(4, 0))
    footer = tk.Frame(controls, bg=bg)
    footer.pack(fill="x")
    try:
        with winreg.OpenKey(USER, RUN) as key:
            winreg.QueryValueEx(key, NAME)
        startup = True
    except FileNotFoundError:
        startup = False
    launch = tk.BooleanVar(value=startup)
    tk.Checkbutton(footer, text="Start at sign-in", variable=launch, command=change_startup,
                   bg=bg, fg=muted, activebackground=bg, activeforeground=ink, selectcolor=panel,
                   highlightthickness=0, font=("Segoe UI", 9)).pack(side="left")
    tk.Button(footer, text="Exit", command=root.quit, bg=bg, fg=muted, padx=6).pack(side="right")
    warning = tk.Label(controls, text="", bg=bg, fg="#ffd69e", justify="left", wraplength=274)

    # Keep the comparison image out of the render loop until it is visible.
    width = min(768, root.winfo_screenwidth()-round(384*scale)) // 16 * 16
    height = width * 9 // 16
    gallery = tk.Frame(body, bg=bg)
    bar = tk.Frame(gallery, bg=bg)
    bar.pack(fill="x", pady=(0, 8))
    for name in ("Original", "Split", "Effects"):
        tk.Radiobutton(bar, text=name, indicatoron=False, value=name, variable=mode,
                       bg=raised, fg=ink, activebackground="#435663", activeforeground=ink,
                       selectcolor="#156553", relief="flat", offrelief="flat", borderwidth=0,
                       padx=12, pady=6, command=update_controls).pack(side="left")
    hint = tk.Label(gallery, fg=muted, bg=bg, text=comparison_hint)
    hint.pack(side="bottom", pady=(6, 0))
    stage = tk.Frame(gallery, bg=bg, width=width, height=height)
    stage.pack(fill="both", expand=True)
    view = tk.Canvas(stage, bg="#080b0e", highlightthickness=0)
    view.place(relx=.5, rely=.5, anchor="center", width=width, height=height)
    hwnd = ct.c_void_p(view.winfo_id())
    user32 = ct.windll.user32
    user32.GetDC.restype = ct.c_void_p

    def fit_preview(event):
        nonlocal width, height
        # Exact 16:9 also keeps each 24-bit bitmap row DWORD aligned.
        unit = max(1, min(event.width // 16, event.height // 9))
        width, height = 16 * unit, 9 * unit
        view.place_configure(width=width, height=height)
        if feed and preview:
            feed.view_size = (width, height)

    stage.bind("<Configure>", fit_preview)

    def draw():
        nonlocal feed, shown, refresh, idle_since, retry_at, problem, last_status
        # Native tray messages can arrive inside Tcl's event dispatcher.
        # Schedule their actions only once Tk has returned control to Python.
        while tray and tray.pending:
            root.after_idle(tray.pending.popleft())
        now = clock()
        if now >= refresh:
            if kernel.WaitForSingleObject(wake, 0) == 0:
                show()
            visible = preview and view.winfo_ismapped() and not paused
            requested = visible or (camera and camera.PortraitRequested())
            if requested:
                idle_since = 0
            elif not idle_since:
                idle_since = now
            if feed:
                if feed.error or now - feed.last_frame > (4 if feed.input_count else 10):
                    problem = feed.error or "Check HDMI and USB. Retrying…"
                    retry_at = now + 4
                if paused or problem or (idle_since and now - idle_since > 1):
                    feed.close()
                    feed = shown = None
                    view.delete("all")
            if not requested or paused:
                problem = ""
            if requested and not paused and not feed and now >= retry_at:
                problem = ""
                try:
                    feed = LiveFeed()
                    update_controls()
                    feed.view_size = (width, height) if visible else None
                    feed.start()
                except Exception as exc:
                    feed = None
                    problem = str(exc)
                    retry_at = clock() + 4
            if feed:
                feed.view_size = (width, height) if visible else None
                if not visible:
                    shown = feed.output = None
            if paused:
                state, text = "Paused", "Automatic capture is off"
            elif problem:
                state, text = "Retrying", problem[:155]
            elif not feed:
                state = "Ready" if registered else "Preview only"
                text = "Waiting for a camera request" if registered else "Camera is not registered"
            elif feed.camera_status.startswith("Camera unavailable"):
                state, text = "Unavailable", feed.camera_status[:155]
            elif not feed.input_count:
                state, text = "Starting", "Opening the HDMI capture card…"
            else:
                state = "Sending" if registered else "Preview only"
                tracking = "Tracking face" if now - feed.seen < .2 else "Waiting for face"
                rate = f"   /   {feed.fps:.1f} fps" if feed.fps else ""
                text = f"1080p   /   {tracking}{rate}"
            badge.config(text=f"●  {state}", fg=accent if state in ("Ready", "Sending") else "#ffd69e")
            detail.config(text=text)
            if tray and last_status != (state, paused):
                tray.update(state, paused)
                last_status = (state, paused)
            refresh = now + .2
        if preview and feed and feed.view_size:
            image = feed.output
            # A frame rendered just before a resize still has the old stride.
            if image is not None and image is not shown and image.shape[:2] == (height, width):
                bitmap = struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 24, 0, 0, 0, 0, 0, 0)
                dc = ct.c_void_p(user32.GetDC(hwnd))
                try:
                    ct.windll.gdi32.SetDIBitsToDevice(dc, 0, 0, width, height, 0, 0, 0, height,
                                                     ct.c_void_p(image.ctypes.data), bitmap, 0)
                finally:
                    user32.ReleaseDC(hwnd, dc)
                shown = image
        root.after(10 if preview and feed and feed.view_size else 100, draw)

    try:
        try:
            tray = PortraitTray(root, show, toggle)
        except OSError:
            warning.config(text="Tray unavailable. Keep this window open.")
            warning.pack(fill="x")
        if tray:
            root.protocol("WM_DELETE_WINDOW", hide)
            tk.Button(footer, text="Hide to tray", command=hide, bg=bg, fg=muted,
                      font=("Segoe UI", 9)).pack(side="right", padx=4)
        root.bind("<Escape>", lambda _: toggle_preview() if preview else hide() if tray else root.iconify())
        root.update_idletasks()
        panel_width, panel_height = root.winfo_reqwidth(), root.winfo_reqheight()
        min_preview = max(bar.winfo_reqwidth(), hint.winfo_reqwidth(), 320)
        root.minsize(panel_width, panel_height)
        if "--tray" not in sys.argv or not tray:
            show()
        root.after(0, draw)
        root.mainloop()
    finally:
        if feed:
            feed.close()
        if tray:
            tray.close()
        kernel.CloseHandle(wake)
        save()


if __name__ == "__main__":
    # Render at the display's native scale instead of stretching a 96 DPI window.
    ct.windll.user32.SetProcessDpiAwarenessContext(ct.c_void_p(-4))
    app = tk.Tk()
    app.withdraw()
    try:
        show_preview(app)
    except Exception as exc:
        messagebox.showerror(NAME, str(exc), parent=app)
        raise
    finally:
        app.destroy()
